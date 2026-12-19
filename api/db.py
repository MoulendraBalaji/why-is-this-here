"""SQLite persistence for rules, cases, decisions, and duplicate-submit locks."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from data.tiffinly_seed import SAMPLE_RULES, build_tiffinly_records

ROOT = Path(__file__).resolve().parent.parent


def default_db_path() -> Path:
    if os.environ.get("APP_DB_PATH"):
        return Path(os.environ["APP_DB_PATH"])
    if os.environ.get("VERCEL"):
        return Path("/tmp/why_is_this_here.db")
    return ROOT / "data" / "app.db"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


STALE_RUNNING_SECONDS = 120


class AppDatabase:
    def __init__(self, db_path: Path | None = None, stale_running_seconds: int = STALE_RUNNING_SECONDS) -> None:
        self.db_path = db_path or default_db_path()
        self.stale_running_seconds = stale_running_seconds
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS rules (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    question TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS cases (
                    id TEXT PRIMARY KEY,
                    client_request_id TEXT UNIQUE,
                    question TEXT NOT NULL,
                    status TEXT NOT NULL,
                    stage TEXT NOT NULL DEFAULT 'room_opened',
                    stalled_step TEXT,
                    error_message TEXT,
                    room_id TEXT,
                    room_url TEXT,
                    verdict TEXT,
                    machine_verdict TEXT,
                    final_verdict TEXT,
                    payload_json TEXT NOT NULL,
                    no_memory_answer TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS decisions (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    actor_name TEXT NOT NULL,
                    action TEXT NOT NULL,
                    verdict TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    supersedes_decision_id TEXT,
                    retained_document_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(case_id) REFERENCES cases(id)
                );
                """
            )
            cols = {
                r["name"]
                for r in conn.execute("PRAGMA table_info(cases)").fetchall()
            }
            if "machine_verdict" not in cols:
                conn.execute("ALTER TABLE cases ADD COLUMN machine_verdict TEXT")
            if "final_verdict" not in cols:
                conn.execute("ALTER TABLE cases ADD COLUMN final_verdict TEXT")
            if "stage" not in cols:
                conn.execute("ALTER TABLE cases ADD COLUMN stage TEXT NOT NULL DEFAULT 'room_opened'")
            now = _utc_now()
            for rule in SAMPLE_RULES:
                conn.execute(
                    "INSERT OR IGNORE INTO rules (id, title, question, created_at) VALUES (?, ?, ?, ?)",
                    (rule["id"], rule["title"], rule["question"], now),
                )

    def list_rules(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT id, title, question, created_at FROM rules ORDER BY id").fetchall()
            return [dict(r) for r in rows]

    def suggest_rules(self, query: str, limit: int = 3) -> list[dict[str, Any]]:
        rules = self.list_rules()
        q = query.lower().strip()
        scored: list[tuple[float, dict[str, Any]]] = []
        for rule in rules:
            hay = f"{rule['title']} {rule['question']}".lower()
            ratio = SequenceMatcher(None, q, hay).ratio()
            overlap = len(set(q.split()) & set(hay.split())) * 0.25
            scored.append((ratio + overlap, rule))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [item[1] for item in scored[:limit]]

    def _expire_if_stale(self, conn: sqlite3.Connection, row: sqlite3.Row) -> sqlite3.Row:
        if row["status"] != "running":
            return row
        ts_raw = row["updated_at"] or row["created_at"]
        try:
            updated = datetime.fromisoformat(ts_raw)
            if updated.tzinfo is None:
                updated = updated.replace(tzinfo=timezone.utc)
        except ValueError:
            return row
        now_dt = datetime.now(timezone.utc)
        if now_dt - updated <= timedelta(seconds=self.stale_running_seconds):
            return row

        existing_payload = json.loads(row["payload_json"] or "{}")
        if not existing_payload.get("verified"):
            existing_payload["verified"] = {
                "verdict": "Ask someone",
                "what_was_found": "Case evaluation timed out before finishing.",
                "what_is_missing": ["Completed Historian and Challenger evaluation"],
                "who_to_ask": ["Rule owner / engineering on-call"],
                "guardrail_notes": ["Stale running case expired after 120s."],
            }
        existing_payload.setdefault("knots", [])
        existing_payload.setdefault("transcript", [])
        now_iso = now_dt.isoformat()
        conn.execute(
            """
            UPDATE cases
            SET status = 'error',
                stalled_step = COALESCE(stalled_step, 'Timeout'),
                error_message = COALESCE(error_message, 'Case timed out after 120 seconds. Please retry.'),
                verdict = COALESCE(verdict, 'Ask someone'),
                payload_json = ?,
                updated_at = ?
            WHERE id = ? AND status = 'running'
            """,
            (json.dumps(existing_payload, ensure_ascii=False), now_iso, row["id"]),
        )
        refreshed = conn.execute("SELECT * FROM cases WHERE id = ?", (row["id"],)).fetchone()
        return refreshed or row

    def get_case_by_request_id(self, client_request_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM cases WHERE client_request_id = ?",
                (client_request_id,),
            ).fetchone()
            if not row:
                return None
            row = self._expire_if_stale(conn, row)
            return self._hydrate_case(conn, row)

    def get_case(self, case_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
            if not row:
                return None
            row = self._expire_if_stale(conn, row)
            return self._hydrate_case(conn, row)

    def reserve_case(self, *, case_id: str, client_request_id: str | None, question: str) -> bool:
        """Atomically reserve a client_request_id so duplicate submits map to the same case."""
        now = _utc_now()
        with self._connect() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO cases (
                        id, client_request_id, question, status, stage, payload_json, created_at, updated_at
                    ) VALUES (?, ?, ?, 'running', 'room_opened', '{}', ?, ?)
                    """,
                    (case_id, client_request_id, question, now, now),
                )
                return True
            except sqlite3.IntegrityError:
                return False

    def update_case_stage(self, case_id: str, stage: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE cases SET stage = ?, updated_at = ? WHERE id = ?",
                (stage, _utc_now(), case_id),
            )

    def save_case_result(
        self,
        *,
        case_id: str,
        status: str,
        payload: dict[str, Any],
        stage: str | None = None,
        room_id: str | None = None,
        room_url: str | None = None,
        verdict: str | None = None,
        machine_verdict: str | None = None,
        final_verdict: str | None = None,
        stalled_step: str | None = None,
        error_message: str | None = None,
        no_memory_answer: str | None = None,
    ) -> None:
        now = _utc_now()
        resolved_stage = stage or ("done" if status == "completed" else "room_opened")
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE cases
                SET status = ?,
                    stage = COALESCE(?, stage),
                    stalled_step = ?,
                    error_message = ?,
                    room_id = COALESCE(?, room_id),
                    room_url = COALESCE(?, room_url),
                    verdict = ?,
                    machine_verdict = COALESCE(?, machine_verdict),
                    final_verdict = COALESCE(?, final_verdict),
                    payload_json = ?,
                    no_memory_answer = COALESCE(?, no_memory_answer),
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    status,
                    resolved_stage if stage is not None or status == "completed" else None,
                    stalled_step,
                    error_message,
                    room_id,
                    room_url,
                    verdict,
                    machine_verdict if machine_verdict is not None else verdict,
                    final_verdict,
                    json.dumps(payload, ensure_ascii=False),
                    no_memory_answer,
                    now,
                    case_id,
                ),
            )

    def set_final_verdict(self, case_id: str, final_verdict: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE cases SET final_verdict = ?, updated_at = ? WHERE id = ?",
                (final_verdict, _utc_now(), case_id),
            )

    def set_no_memory_answer(self, case_id: str, answer: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE cases SET no_memory_answer = ?, updated_at = ? WHERE id = ?",
                (answer, _utc_now(), case_id),
            )

    def add_decision(
        self,
        *,
        decision_id: str,
        case_id: str,
        actor_name: str,
        action: str,
        verdict: str,
        reason: str,
        retained_document_id: str,
        supersedes_decision_id: str | None = None,
    ) -> dict[str, Any]:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO decisions (
                    id, case_id, actor_name, action, verdict, reason,
                    supersedes_decision_id, retained_document_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    decision_id,
                    case_id,
                    actor_name,
                    action,
                    verdict,
                    reason,
                    supersedes_decision_id,
                    retained_document_id,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM decisions WHERE id = ?", (decision_id,)).fetchone()
            return dict(row)

    def list_decisions(self, case_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM decisions WHERE case_id = ? ORDER BY created_at ASC",
                (case_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_memory_stats(self) -> dict[str, Any]:
        """Return additive session counts and last verdict per sample rule.

        Fails soft to zeros if the database cannot be queried.
        """
        try:
            records_seeded = len(build_tiffinly_records())
        except Exception:
            records_seeded = 0

        empty_stats: dict[str, Any] = {
            "scope": "this session",
            "records_seeded": records_seeded,
            "reasons_taught": 0,
            "decisions_recorded": 0,
            "cases_inspected": 0,
            "last_verdicts": {r["id"]: None for r in SAMPLE_RULES},
        }
        try:
            with self._connect() as conn:
                cases_inspected = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM cases WHERE status = 'completed'"
                    ).fetchone()[0]
                )
                decisions_recorded = int(
                    conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]
                )
                payload_rows = conn.execute(
                    "SELECT payload_json FROM cases WHERE payload_json LIKE '%taught_status%'"
                ).fetchall()
                reasons_taught = 0
                for prow in payload_rows:
                    try:
                        parsed = json.loads(prow["payload_json"] or "{}")
                        if parsed.get("taught_status"):
                            reasons_taught += 1
                    except (ValueError, TypeError):
                        continue

                last_verdicts: dict[str, str | None] = {}
                for rule in SAMPLE_RULES:
                    row = conn.execute(
                        """
                        SELECT final_verdict, machine_verdict, verdict
                        FROM cases
                        WHERE status = 'completed' AND question = ?
                        ORDER BY updated_at DESC
                        LIMIT 1
                        """,
                        (rule["question"],),
                    ).fetchone()
                    if row:
                        last_verdicts[rule["id"]] = (
                            row["final_verdict"] or row["machine_verdict"] or row["verdict"]
                        )
                    else:
                        last_verdicts[rule["id"]] = None

            return {
                "scope": "this session",
                "records_seeded": records_seeded,
                "reasons_taught": reasons_taught,
                "decisions_recorded": decisions_recorded,
                "cases_inspected": cases_inspected,
                "last_verdicts": last_verdicts,
            }
        except Exception:
            return empty_stats

    def _hydrate_case(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        payload = json.loads(data.pop("payload_json") or "{}")
        decisions = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM decisions WHERE case_id = ? ORDER BY created_at ASC",
                (data["id"],),
            ).fetchall()
        ]
        data["payload"] = payload
        data["decisions"] = decisions
        return data
