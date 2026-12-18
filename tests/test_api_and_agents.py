"""Tests for FastAPI endpoints, SQLite state, duplicate submit, Band stall, teaching, and corrections."""

from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

import api.main as api_main
from agents.band_agents import BandStallError
from api.db import AppDatabase
from api.service import CaseService
from memory.hindsight_store import HindsightMemoryStore
from memory.models import MemoryRecord, RecallBundle, Verdict, VerifiedVerdict


def _make_test_client(tmp_path: Path, coordinator: MagicMock, memory_store: MagicMock, llm: MagicMock) -> TestClient:
    db = AppDatabase(db_path=tmp_path / "test.db")
    svc = CaseService(db=db, memory_store=memory_store, llm=llm, coordinator=coordinator)
    api_main._service = svc
    api_main._rate_limiter = api_main.ClientRateLimiter(max_requests=20, window_seconds=60.0)
    return TestClient(api_main.app)


def _submit_and_wait(client: TestClient, payload: dict) -> dict:
    resp = client.post("/api/cases", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    deadline = time.monotonic() + 3.0
    while data["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.02)
        poll = client.get(f"/api/cases/{data['id']}")
        assert poll.status_code == 200
        data = poll.json()
    return data


def test_duplicate_submit_and_decision_dedup(tmp_path: Path) -> None:
    mem = MemoryRecord(
        id="mem-dec-019",
        text="30s retry delay prevents double charges.",
        source_text="INC-204 full source text",
        context="decision note",
        occurred_at="2025-02-15T16:30:00Z",
        source_id="DEC-019",
        author="Priya Nair",
        score=0.98,
    )
    bundle = RecallBundle(query="30s delay", memories=[mem])
    verified = VerifiedVerdict(
        verdict=Verdict.KEEP,
        reason_memory_ids=["mem-dec-019"],
        what_was_found="30s delay prevents double charges.",
    )

    coordinator = MagicMock()
    coordinator.fetch_room_transcript.return_value = []
    coordinator.run_case_in_room.return_value = {
        "room_id": "room-123",
        "room_url": "https://app.band.ai/chats/room-123",
        "historian_payload": {"bundle": bundle.model_dump(mode="json"), "historian": None},
        "challenger_payload": {"challenger": None, "verified": verified.model_dump(mode="json")},
        "transcript": [{"speaker": "Intake", "content": "Opened case"}],
    }
    coordinator.fetch_room_transcript.return_value = [
        {"speaker": "Intake", "content": "Opened case"},
        {"speaker": "Intake", "content": "Human decision recorded"},
    ]

    memory_store = MagicMock()
    memory_store.health_check.return_value = {"ok": True}
    llm = MagicMock()
    llm.answer_without_memory.return_value = "Without company context, check retry idempotency first."

    client = _make_test_client(tmp_path, coordinator, memory_store, llm)

    # Double submit with same client_request_id
    c1 = _submit_and_wait(client, {"question": "Can I remove 30s delay?", "client_request_id": "req-abc"})
    c2 = _submit_and_wait(client, {"question": "Can I remove 30s delay?", "client_request_id": "req-abc"})
    assert c1["id"] == c2["id"]
    assert coordinator.run_case_in_room.call_count == 1

    case_id = c1["id"]

    # Double click on Approve -> only 1 retain
    d1 = client.post(
        f"/api/cases/{case_id}/decide",
        json={"actor_name": "Priya Nair", "action": "approve", "reason": "Confirmed still needed"},
    )
    d2 = client.post(
        f"/api/cases/{case_id}/decide",
        json={"actor_name": "Priya Nair", "action": "approve", "reason": "Confirmed still needed"},
    )
    assert d1.status_code == 200
    assert d2.status_code == 200
    assert memory_store.retain_record.call_count == 1
    assert len(d2.json()["decisions"]) == 1

    # Mistaken decision -> retain a correction that supersedes it; keep history
    first_dec_id = d2.json()["decisions"][0]["id"]
    d3 = client.post(
        f"/api/cases/{case_id}/decide",
        json={
            "actor_name": "Karthik Reddy",
            "action": "correct",
            "reason": "Idempotency v3 just shipped in prod",
            "override_verdict": "Safe to remove",
            "supersedes_decision_id": first_dec_id,
        },
    )
    assert d3.status_code == 200
    assert memory_store.retain_record.call_count == 2
    assert len(d3.json()["decisions"]) == 2
    assert d3.json()["decisions"][1]["supersedes_decision_id"] == first_dec_id

    # Memory switch (sequential no-memory comparison)
    cmp_res = client.post(f"/api/cases/{case_id}/no-memory")
    assert cmp_res.status_code == 200
    assert "idempotency" in cmp_res.json()["no_memory_answer"]


def test_band_stall_shows_stalled_step_and_allows_retry(tmp_path: Path) -> None:
    bundle = RecallBundle(query="friday dispatch", memories=[])
    verified = VerifiedVerdict(verdict=Verdict.ASK_SOMEONE, what_was_found="Retried successfully.")

    coordinator = MagicMock()
    coordinator.run_case_in_room.side_effect = [
        BandStallError("Challenger", "room-stall-1", "Band room stalled at Challenger after 30s."),
        {
            "room_id": "room-stall-1",
            "room_url": "https://app.band.ai/chats/room-stall-1",
            "historian_payload": {"bundle": bundle.model_dump(mode="json"), "historian": None},
            "challenger_payload": {"challenger": None, "verified": verified.model_dump(mode="json")},
            "transcript": [],
        },
    ]

    client = _make_test_client(tmp_path, coordinator, MagicMock(), MagicMock())
    body = _submit_and_wait(client, {"question": "Can I remove Friday rule?"})
    assert body["status"] == "stalled"
    assert body["stalled_step"] == "Challenger"
    assert body["verdict"] == "Ask someone"

    retried = client.post(f"/api/cases/{body['id']}/retry")
    assert retried.status_code == 200
    assert retried.json()["status"] == "completed"


def test_teaching_path_retains_and_reruns(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("api.service.time.sleep", lambda _: None)
    empty_bundle = RecallBundle(query="Annapurna Dairy", memories=[])
    ask_verdict = VerifiedVerdict(verdict=Verdict.ASK_SOMEONE, what_was_found="Nothing recorded.")

    taught_mem = MemoryRecord(
        id="mem-taught-1",
        text="Requires 2nd finance sign-off for raw milk invoices > ₹50,000.",
        source_text="TAUGHT REASON: Requires 2nd finance sign-off.",
        context="decision note",
        occurred_at="2026-12-17T10:00:00Z",
        source_id="TEACH-1",
        author="Priya Nair",
        score=0.99,
    )
    taught_bundle = RecallBundle(query="Annapurna Dairy", memories=[taught_mem])
    keep_verdict = VerifiedVerdict(
        verdict=Verdict.KEEP,
        reason_memory_ids=["mem-taught-1"],
        what_was_found="Taught reason shows dual sign-off prevents invoice fraud.",
    )

    coordinator = MagicMock()
    coordinator.run_case_in_room.side_effect = [
        {
            "room_id": "room-teach-1",
            "room_url": "https://app.band.ai/chats/room-teach-1",
            "historian_payload": {"bundle": empty_bundle.model_dump(mode="json"), "historian": None},
            "challenger_payload": {"challenger": None, "verified": ask_verdict.model_dump(mode="json")},
            "transcript": [],
        },
        {
            "room_id": "room-teach-2",
            "room_url": "https://app.band.ai/chats/room-teach-2",
            "historian_payload": {"bundle": taught_bundle.model_dump(mode="json"), "historian": None},
            "challenger_payload": {"challenger": None, "verified": keep_verdict.model_dump(mode="json")},
            "transcript": [],
        },
    ]

    memory_store = MagicMock()
    # First recall poll misses (still indexing), second poll returns taught_mem with matching source_id
    memory_store.recall_evidence.side_effect = [
        empty_bundle,
        RecallBundle(
            query="Annapurna Dairy",
            memories=[
                MemoryRecord(
                    id="mem-taught-1",
                    text=taught_mem.text,
                    source_text=taught_mem.source_text,
                    context="decision note",
                    occurred_at="2026-12-17T10:00:00Z",
                    source_id="DEC-201",
                    author="Priya Nair",
                    score=0.99,
                )
            ],
        ),
    ]
    client = _make_test_client(tmp_path, coordinator, memory_store, MagicMock())

    first = _submit_and_wait(client, {"question": "Can I remove second approval for Annapurna Dairy?"})
    assert first["verdict"] == "Ask someone"

    taught = client.post(
        f"/api/cases/{first['id']}/teach",
        json={
            "actor_name": "Priya Nair",
            "source_id": "DEC-201",
            "reason_text": "Requires 2nd finance sign-off for dairy invoices above ₹50,000 after 2024 audit.",
        },
    )
    assert taught.status_code == 200
    body = taught.json()
    assert body["verdict"] == "Keep"
    assert body["payload"]["previous_verdict"] == "Ask someone"
    assert body["payload"]["taught_status"] == "indexed"
    assert body["payload"]["taught_source_id"] == "DEC-201"
    assert memory_store.retain_record.call_count == 1
    assert memory_store.recall_evidence.call_count == 2


def test_teaching_path_returns_saved_still_indexing_on_timeout(tmp_path: Path, monkeypatch) -> None:
    clock = {"now": 0.0}

    def fake_monotonic() -> float:
        return clock["now"]

    def fake_sleep(dt: float) -> None:
        clock["now"] += max(dt, 10.0)

    monkeypatch.setattr("api.service.time.monotonic", fake_monotonic)
    monkeypatch.setattr("api.service.time.sleep", fake_sleep)

    empty_bundle = RecallBundle(query="Annapurna Dairy", memories=[])
    ask_verdict = VerifiedVerdict(verdict=Verdict.ASK_SOMEONE, what_was_found="Nothing recorded.")
    coordinator = MagicMock()
    coordinator.fetch_room_transcript.return_value = []
    coordinator.run_case_in_room.return_value = {
        "room_id": "room-teach-timeout",
        "room_url": "https://app.band.ai/chats/room-teach-timeout",
        "historian_payload": {"bundle": empty_bundle.model_dump(mode="json"), "historian": None},
        "challenger_payload": {"challenger": None, "verified": ask_verdict.model_dump(mode="json")},
        "transcript": [],
    }

    memory_store = MagicMock()
    memory_store.recall_evidence.return_value = empty_bundle
    client = _make_test_client(tmp_path, coordinator, memory_store, MagicMock())

    first = _submit_and_wait(client, {"question": "Can I remove second approval for Annapurna Dairy?"})
    taught = client.post(
        f"/api/cases/{first['id']}/teach",
        json={
            "actor_name": "Priya Nair",
            "reason_text": "Requires 2nd finance sign-off for dairy invoices above ₹50,000.",
        },
    )
    assert taught.status_code == 200
    body = taught.json()
    assert body["status"] == "indexing"
    assert body["payload"]["taught_status"] == "saved_still_indexing"
    assert body["payload"]["previous_verdict"] == "Ask someone"
    assert "still indexing" in body["error_message"].lower()
    # Must NOT re-run evaluation if Hindsight has not indexed the new fact yet
    assert coordinator.run_case_in_room.call_count == 1


def test_stale_running_case_expires_to_error_on_poll_and_dedup(tmp_path: Path) -> None:
    from datetime import datetime, timedelta, timezone

    db = AppDatabase(db_path=tmp_path / "stale.db", stale_running_seconds=120)
    svc = CaseService(db=db, memory_store=MagicMock(), llm=MagicMock(), coordinator=MagicMock())
    api_main._service = svc
    client = TestClient(api_main.app)

    assert db.reserve_case(case_id="case_stuck", client_request_id="req-stuck", question="Can I remove X?")
    old_ts = (datetime.now(timezone.utc) - timedelta(seconds=180)).isoformat()
    with db._connect() as conn:
        conn.execute("UPDATE cases SET updated_at = ?, created_at = ? WHERE id = ?", (old_ts, old_ts, "case_stuck"))

    polled = client.get("/api/cases/case_stuck")
    assert polled.status_code == 200
    assert polled.json()["status"] == "error"
    assert polled.json()["verdict"] == "Ask someone"
    assert "timed out" in polled.json()["error_message"].lower()

    # Duplicate submit on expired request_id returns the expired error state rather than stuck running
    dup = client.post("/api/cases", json={"question": "Can I remove X?", "client_request_id": "req-stuck"})
    assert dup.status_code == 200
    assert dup.json()["id"] == "case_stuck"
    assert dup.json()["status"] == "error"

    # Fresh running case (< 120s) stays running when polled
    assert db.reserve_case(case_id="case_fresh", client_request_id="req-fresh", question="Fresh check?")
    fresh = client.get("/api/cases/case_fresh")
    assert fresh.status_code == 200
    assert fresh.json()["status"] == "running"


def test_decision_validation_and_machine_vs_final_verdict(tmp_path: Path) -> None:
    mem = MemoryRecord(
        id="mem-dec-019",
        text="30s retry delay prevents double charges.",
        source_text="INC-204",
        context="decision note",
        occurred_at="2025-02-15T16:30:00Z",
        source_id="DEC-019",
        author="Priya Nair",
        score=0.98,
    )
    bundle = RecallBundle(query="30s delay", memories=[mem])
    verified = VerifiedVerdict(
        verdict=Verdict.KEEP,
        reason_memory_ids=["mem-dec-019"],
        what_was_found="30s delay prevents double charges.",
    )
    coordinator = MagicMock()
    coordinator.fetch_room_transcript.return_value = []
    coordinator.run_case_in_room.return_value = {
        "room_id": "room-b5",
        "room_url": "https://app.band.ai/chats/room-b5",
        "historian_payload": {"bundle": bundle.model_dump(mode="json"), "historian": None},
        "challenger_payload": {"challenger": None, "verified": verified.model_dump(mode="json")},
        "transcript": [],
    }
    coordinator.fetch_room_transcript.return_value = []
    memory_store = MagicMock()
    client = _make_test_client(tmp_path, coordinator, memory_store, MagicMock())

    # 1. Reject decisions on non-completed cases
    client._transport  # ensure client initialized
    svc = api_main.get_service()
    assert svc.db.reserve_case(case_id="case_not_done", client_request_id="req-nd", question="Pending?")
    bad_non_completed = client.post(
        "/api/cases/case_not_done/decide",
        json={"actor_name": "Priya", "action": "approve", "reason": "Try early"},
    )
    assert bad_non_completed.status_code == 400

    # 2. Completed case: override does NOT overwrite machine_verdict; subsequent approve uses machine_verdict
    created = _submit_and_wait(client, {"question": "Can I remove 30s delay?"})
    cid = created["id"]
    assert created["machine_verdict"] == "Keep"

    # override without override_verdict -> 400
    missing_override = client.post(
        f"/api/cases/{cid}/decide",
        json={"actor_name": "Karthik", "action": "override", "reason": "Want to remove"},
    )
    assert missing_override.status_code == 400

    # valid override -> final_verdict="Safe to remove", machine_verdict stays "Keep"
    overridden = client.post(
        f"/api/cases/{cid}/decide",
        json={
            "actor_name": "Karthik",
            "action": "override",
            "override_verdict": "Safe to remove",
            "reason": "Testing override",
        },
    ).json()
    assert overridden["machine_verdict"] == "Keep"
    assert overridden["verdict"] == "Keep"
    assert overridden["final_verdict"] == "Safe to remove"

    # subsequent approve applies machine_verdict ("Keep"), NOT the previous human override!
    approved = client.post(
        f"/api/cases/{cid}/decide",
        json={"actor_name": "Priya", "action": "approve", "reason": "Restoring machine verdict"},
    ).json()
    assert approved["decisions"][-1]["verdict"] == "Keep"
    assert approved["final_verdict"] == "Keep"

    # invalid supersedes_decision_id -> 400
    bad_super = client.post(
        f"/api/cases/{cid}/decide",
        json={
            "actor_name": "Priya",
            "action": "correct",
            "override_verdict": "Ask someone",
            "supersedes_decision_id": "dec_does_not_exist",
            "reason": "Correction",
        },
    )
    assert bad_super.status_code == 400


def test_internal_error_is_sanitised_and_redacted(tmp_path: Path) -> None:
    from api.service import redact_secrets

    assert "hsk_" not in redact_secrets("failed with hsk_secret_token_12345678")
    assert "gsk_" not in redact_secrets("auth gsk_abc1234567890xyz")
    assert "band_a_" not in redact_secrets("bad band_a_987654321_secret")

    coordinator = MagicMock()
    coordinator.run_case_in_room.side_effect = RuntimeError("db crash with gsk_leaked_key_999999")
    client = _make_test_client(tmp_path, coordinator, MagicMock(), MagicMock())
    body = _submit_and_wait(client, {"question": "Can I remove 30s delay?"})
    assert body["status"] == "error"
    assert body["verdict"] == "Ask someone"
    assert "gsk_leaked_key" not in body["error_message"]
    assert body["id"] in body["error_message"]


def test_health_never_returns_500_when_keys_missing(monkeypatch) -> None:
    api_main._service = None
    monkeypatch.delenv("HINDSIGHT_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("BAND_INTAKE_API_KEY", raising=False)
    monkeypatch.delenv("BAND_HISTORIAN_API_KEY", raising=False)
    monkeypatch.delenv("BAND_CHALLENGER_API_KEY", raising=False)

    client = TestClient(api_main.app)
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is False
    assert data["hindsight"]["status"] == "unconfigured"
    assert data["model"]["status"] == "unconfigured"
    assert data["band"]["status"] == "unconfigured"
    assert "latency_ms" in data["hindsight"]


def test_rate_limiter_active_guard_and_cors_config(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", "https://demo.example.com, http://localhost:5173")
    assert api_main.parse_cors_origins() == ["https://demo.example.com", "http://localhost:5173"]

    limiter = api_main.ClientRateLimiter(max_requests=2, window_seconds=60.0)
    limiter.acquire("client-1")
    # Concurrent active check refused
    try:
        limiter.acquire("client-1")
        assert False, "Expected 429 active guard"
    except api_main.HTTPException as exc:
        assert exc.status_code == 429
    limiter.release("client-1")

    limiter.acquire("client-1")
    limiter.release("client-1")
    # Third request within window refused
    try:
        limiter.acquire("client-1")
        assert False, "Expected 429 rate limit"
    except api_main.HTTPException as exc:
        assert exc.status_code == 429


def test_async_background_case_stages_and_serverless_sync_mode(tmp_path: Path, monkeypatch) -> None:
    import threading

    mem = MemoryRecord(
        id="mem-dec-019",
        text="30s retry delay prevents double charges.",
        source_text="INC-204",
        context="decision note",
        occurred_at="2025-02-15T16:30:00Z",
        source_id="DEC-019",
        author="Priya Nair",
        score=0.98,
    )
    bundle = RecallBundle(query="30s delay", memories=[mem])
    verified = VerifiedVerdict(verdict=Verdict.KEEP, reason_memory_ids=["mem-dec-019"], what_was_found="Keep.")

    gate = threading.Event()
    stages_seen: list[str] = []

    def slow_room(question: str, *, existing_room_id=None, on_stage=None):
        if on_stage:
            on_stage("recalling")
        gate.wait(timeout=2.0)
        if on_stage:
            on_stage("challenging")
        return {
            "room_id": "room-stage",
            "room_url": "https://app.band.ai/chats/room-stage",
            "historian_payload": {"bundle": bundle.model_dump(mode="json"), "historian": None},
            "challenger_payload": {"challenger": None, "verified": verified.model_dump(mode="json")},
            "transcript": [],
        }

    coordinator = MagicMock()
    coordinator.run_case_in_room.side_effect = slow_room
    client = _make_test_client(tmp_path, coordinator, MagicMock(), MagicMock())

    monkeypatch.delenv("VERCEL", raising=False)
    res = client.post("/api/cases", json={"question": "Can I remove 30s delay?"})
    assert res.status_code == 200
    initial = res.json()
    assert initial["status"] == "running"
    assert initial["stage"] in ("room_opened", "recalling")

    gate.set()
    deadline = time.monotonic() + 3.0
    polled = initial
    while polled["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.02)
        polled = client.get(f"/api/cases/{initial['id']}").json()
        stages_seen.append(polled["stage"])

    assert polled["status"] == "completed"
    assert polled["stage"] == "done"

    # With VERCEL=1, POST /api/cases executes synchronously
    monkeypatch.setenv("VERCEL", "1")
    sync_res = client.post("/api/cases", json={"question": "Can I remove 30s delay?"})
    assert sync_res.status_code == 200
    assert sync_res.json()["status"] == "completed"
    assert sync_res.json()["stage"] == "done"


def test_missing_hindsight_key_returns_ask_someone_not_500(tmp_path: Path, monkeypatch) -> None:
    from agents.band_agents import BandRoomCoordinator
    from agents.band_config import BandIdentity, BandTeamConfig

    monkeypatch.delenv("HINDSIGHT_API_KEY", raising=False)
    monkeypatch.setenv("BAND_DISPATCH_MODE", "serverless")
    monkeypatch.setenv("VERCEL", "1")

    fake_rest = MagicMock()
    fake_rest.agent_api_chats.create_agent_chat.return_value.data.id = "room-nokey"
    fake_rest.agent_api_messages.list_agent_chat_messages.return_value.data = []
    monkeypatch.setattr("agents.band_agents.RestClient", lambda *a, **kw: fake_rest)
    cfg = BandTeamConfig(
        intake=BandIdentity(role="intake", agent_id="a", api_key="k", handle="h/a"),
        historian=BandIdentity(role="historian", agent_id="b", api_key="k", handle="h/b"),
        challenger=BandIdentity(role="challenger", agent_id="c", api_key="k", handle="h/c"),
    )

    store = HindsightMemoryStore(api_key="")
    db = AppDatabase(db_path=tmp_path / "nokey.db")
    coordinator = BandRoomCoordinator(
        team_config=cfg,
        memory_store=store,
        llm=MagicMock(),
    )
    service = CaseService(db=db, memory_store=store, llm=MagicMock(), coordinator=coordinator)

    monkeypatch.setattr(api_main, "_service", service)
    api_main._rate_limiter = api_main.ClientRateLimiter(max_requests=20, window_seconds=60.0)
    client = TestClient(api_main.app)
    res = client.post("/api/cases", json={"question": "Can I remove the 30s retry delay?"})
    assert res.status_code == 200
    body = res.json()
    assert body["status"] in ("completed", "error")
    assert body["verdict"] == "Ask someone"
    text_blob = (
        (body.get("error_message") or "")
        + " "
        + (body.get("payload", {}).get("verified", {}).get("what_was_found") or "")
    ).lower()
    assert "memory unavailable" in text_blob or "not configured" in text_blob


def test_hindsight_trace_exposed_in_payload_and_usage(tmp_path: Path) -> None:
    m1 = MemoryRecord(
        id="mem-dec-019",
        text="Mandatory 30s payment retry delay enabled after double-charge incident.",
        source_text="SYNTHETIC | DEC-019: 30s retry delay enabled.",
        context="decision note",
        occurred_at="2025-02-15T16:30:00Z",
        source_id="DEC-019",
        document_id="tiffinly-dec-019",
        author="Priya Nair",
        score=0.99,
    )
    m2 = MemoryRecord(
        id="mem-noise-99",
        text="Unrelated kitchen freezer calibration note.",
        source_text="SYNTHETIC | OPS-099: Freezer temp check.",
        context="ops note",
        occurred_at="2025-03-01T09:00:00Z",
        source_id="OPS-099",
        document_id="tiffinly-ops-099",
        author="Ops",
        score=0.41,
    )
    bundle = RecallBundle(
        query="Can I remove the 30s payment retry delay?",
        memories=[m2, m1],
        bank_id="tiffinly-reasons",
        budget="mid",
        latency_ms=42,
    )
    verified = VerifiedVerdict(
        verdict=Verdict.KEEP,
        reason_memory_ids=["mem-dec-019"],
        what_was_found="30s payment retry delay prevents double charges.",
    )
    coordinator = MagicMock()
    coordinator.fetch_room_transcript.return_value = []
    coordinator.run_case_in_room.return_value = {
        "room_id": "room-hs-1",
        "room_url": "https://app.band.ai/chats/room-hs-1",
        "historian_payload": {"bundle": bundle.model_dump(mode="json"), "historian": None},
        "challenger_payload": {"challenger": None, "verified": verified.model_dump(mode="json")},
        "transcript": [],
    }
    memory_store = MagicMock()
    memory_store.retain_record.return_value = {"success": True, "document_id": "dec-doc-1"}
    client = _make_test_client(tmp_path, coordinator, memory_store, MagicMock())

    res = client.post("/api/cases", json={"question": "Can I remove the 30s payment retry delay?"})
    assert res.status_code == 200
    body = res.json()
    deadline = time.monotonic() + 3.0
    while body["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.02)
        body = client.get(f"/api/cases/{body['id']}").json()

    hs = body["payload"]["hindsight"]
    assert hs["bank_id"] == "tiffinly-reasons"
    assert hs["latency_ms"] == 42
    assert hs["recalled_count"] == 2
    assert hs["cited_count"] == 1
    assert hs["results"][0]["rank"] == 1
    assert hs["results"][0]["source_id"] == "DEC-019"
    assert hs["results"][0]["cited"] is True
    assert hs["results"][0]["citation_roles"] == ["reason"]
    assert hs["results"][1]["source_id"] == "OPS-099"
    assert hs["results"][1]["cited"] is False
    assert hs["usage"][0]["operation"] == "recall"

    dec_res = client.post(
        f"/api/cases/{body['id']}/decide",
        json={"actor_name": "Priya Nair", "action": "approve", "reason": "Still needed"},
    )
    assert dec_res.status_code == 200
    dec_usage = dec_res.json()["payload"]["hindsight"]["usage"]
    assert any(u["operation"] == "retain" for u in dec_usage)
