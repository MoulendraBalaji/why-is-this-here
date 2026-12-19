"""Tests for optional Hindsight reflect rule biography and memory stats endpoints."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

import api.main as api_main
from api.db import AppDatabase
from api.service import CaseService
from memory.hindsight_store import HindsightServiceError


def _make_completed_case(db: AppDatabase, case_id: str = "case-bio-1", question: str | None = None) -> str:
    q = question or "Can I remove the 30-second delay before retrying a payment?"
    db.reserve_case(case_id=case_id, client_request_id=f"req-{case_id}", question=q)
    db.save_case_result(
        case_id=case_id,
        status="completed",
        stage="done",
        verdict="Keep",
        machine_verdict="Keep",
        payload={
            "verified": {
                "verdict": "Keep",
                "what_was_found": "Retry delay prevents double charges.",
                "what_is_missing": [],
                "who_to_ask": ["Priya Nair"],
                "reason_memory_ids": ["mem-1"],
                "expiry_memory_ids": [],
            },
            "knots": [],
            "transcript": [],
        },
    )
    return case_id


def _build_client(monkeypatch, tmp_path: Path, store_mock: MagicMock) -> tuple[TestClient, AppDatabase]:
    db = AppDatabase(db_path=tmp_path / "bio.db")
    store_mock.bank_id = "tiffinly-reasons"
    service = CaseService(
        db=db,
        memory_store=store_mock,
        llm=MagicMock(),
        coordinator=MagicMock(),
    )
    monkeypatch.setattr(api_main, "_service", service)
    return TestClient(api_main.app), db


def test_biography_success_returns_narrative_without_changing_verdict(monkeypatch, tmp_path: Path) -> None:
    store = MagicMock()
    store.reflect_rule_story.return_value = {
        "ok": True,
        "empty": False,
        "bank_id": "tiffinly-reasons",
        "text": "Added after INC-204 double charges; reason remains active.",
        "based_on": [{"id": "mem-1", "source_id": "INC-204", "text": "Double charge incident"}],
        "latency_ms": 120,
        "error": None,
    }
    client, db = _build_client(monkeypatch, tmp_path, store)
    cid = _make_completed_case(db)

    res = client.post(f"/api/cases/{cid}/biography")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert "INC-204" in body["text"]
    assert body["based_on"][0]["source_id"] == "INC-204"
    assert body["label"] == "Synthesised by Hindsight, from these records"

    # Verdict untouched
    case = db.get_case(cid)
    assert case is not None and case["verdict"] == "Keep"


def test_biography_empty_result_fails_soft(monkeypatch, tmp_path: Path) -> None:
    store = MagicMock()
    store.reflect_rule_story.return_value = {
        "ok": False,
        "empty": True,
        "bank_id": "tiffinly-reasons",
        "text": "",
        "based_on": [],
        "latency_ms": 50,
        "error": "Hindsight returned no narrative for this rule yet.",
    }
    client, db = _build_client(monkeypatch, tmp_path, store)
    cid = _make_completed_case(db)

    res = client.post(f"/api/cases/{cid}/biography")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False
    assert body["empty"] is True
    assert "no narrative" in body["error"].lower()


def test_biography_timeout_fails_soft_and_preserves_verdict(monkeypatch, tmp_path: Path) -> None:
    store = MagicMock()
    store.reflect_rule_story.side_effect = HindsightServiceError(
        "Memory unavailable: Hindsight reflect timed out"
    )
    client, db = _build_client(monkeypatch, tmp_path, store)
    cid = _make_completed_case(db)

    res = client.post(f"/api/cases/{cid}/biography")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False
    assert "timed out" in body["error"].lower()
    assert "verdict above is unaffected" in body["error"].lower()

    case = db.get_case(cid)
    assert case is not None and case["verdict"] == "Keep"


def test_biography_missing_case_returns_404(monkeypatch, tmp_path: Path) -> None:
    store = MagicMock()
    client, _ = _build_client(monkeypatch, tmp_path, store)

    res = client.post("/api/cases/does-not-exist/biography")
    assert res.status_code == 404


def test_memory_stats_counts_and_last_verdicts(monkeypatch, tmp_path: Path) -> None:
    store = MagicMock()
    client, db = _build_client(monkeypatch, tmp_path, store)
    cid = _make_completed_case(db, case_id="case-r1")
    db.add_decision(
        decision_id="dec-1",
        case_id=cid,
        actor_name="Priya Nair",
        action="approve",
        verdict="Keep",
        reason="Still needed.",
        retained_document_id="doc-1",
    )

    res = client.get("/api/memory/stats")
    assert res.status_code == 200
    body = res.json()
    assert body["scope"] == "this session"
    assert body["records_seeded"] == 40
    assert body["cases_inspected"] == 1
    assert body["decisions_recorded"] == 1
    assert body["last_verdicts"]["R1"] == "Keep"
    assert body["last_verdicts"]["R2"] is None
    assert body["last_verdicts"]["R3"] is None
