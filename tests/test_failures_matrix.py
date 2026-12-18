"""End-to-end failure matrix and seed integrity tests (Section 9 & 10)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

import api.main as api_main
from agents.band_agents import BandRoomCoordinator, BandStallError, run_challenger_payload, run_historian_payload
from agents.band_config import BandIdentity, BandTeamConfig
from agents.llm import GroqRateLimitError
from api.db import AppDatabase
from api.service import CaseService
from data.tiffinly_seed import build_tiffinly_records
from memory.hindsight_store import HindsightQuotaError
from memory.models import HistorianOutput, MemoryRecord, RecallBundle, Verdict


def test_seed_dataset_has_40_synthetic_records_without_expected_verdicts() -> None:
    records = build_tiffinly_records()
    assert len(records) == 40
    doc_ids = [r.document_id for r in records]
    assert len(set(doc_ids)) == 40
    for rec in records:
        lower = rec.content.lower()
        assert "safe to remove" not in lower
        assert "ask someone" not in lower
        assert "expected verdict" not in lower
        assert "annapurna" not in lower
        assert "second approval" not in lower


def test_hindsight_402_yields_memory_unavailable_and_ask_someone() -> None:
    store = MagicMock()
    store.recall_evidence.side_effect = HindsightQuotaError("Memory unavailable: Hindsight credits exhausted (402)")
    llm = MagicMock()

    hist_payload = run_historian_payload(question="Can I remove 30s delay?", memory_store=store, llm=llm)
    chal_payload = run_challenger_payload(historian_payload=hist_payload, llm=llm)

    verified = chal_payload["verified"]
    assert verified["verdict"] == Verdict.ASK_SOMEONE.value
    assert "Memory unavailable" in verified["what_was_found"]
    llm.complete_json.assert_not_called()


def test_challenger_429_preserves_evidence_without_verdict() -> None:
    mem = MemoryRecord(
        id="mem-1",
        text="30s delay prevents double charges.",
        source_text="INC-204 full log",
        context="incident report",
        occurred_at="2025-02-14T08:42:00Z",
        source_id="INC-204",
        author="Priya Nair",
        score=0.95,
    )
    bundle = RecallBundle(query="30s delay", memories=[mem])
    hist = HistorianOutput(rule_summary="30s delay", reason_found=True, plain_summary="Prevents double charges.")
    hist_payload = {
        "question": "Can I remove 30s delay?",
        "bundle": bundle.model_dump(mode="json"),
        "historian": hist.model_dump(mode="json"),
        "error_type": None,
        "error_message": None,
    }
    llm = MagicMock()
    llm.complete_json.side_effect = GroqRateLimitError("Groq rate limit (429) exceeded after retry-after backoff.")

    chal_payload = run_challenger_payload(historian_payload=hist_payload, llm=llm)
    verified = chal_payload["verified"]
    assert verified["verdict"] is None
    assert "rate limit" in verified["verdict_withheld_reason"].lower()


def test_band_websocket_stall_identifies_stalled_agent(monkeypatch) -> None:
    cfg = BandTeamConfig(
        intake=BandIdentity(role="intake", agent_id="id-in", api_key="k-in"),
        historian=BandIdentity(role="historian", agent_id="id-hi", api_key="k-hi"),
        challenger=BandIdentity(role="challenger", agent_id="id-ch", api_key="k-ch"),
    )
    coord = BandRoomCoordinator(team_config=cfg, memory_store=MagicMock(), llm=MagicMock(), timeout_seconds=0.05)

    fake_rc = MagicMock()
    # Case 1: neither Historian nor Challenger replied -> stalls at Historian
    fake_rc.agent_api_messages.list_agent_messages.return_value = SimpleNamespace(data=[])
    monkeypatch.setattr(coord, "_rest", lambda _key: fake_rc)
    monkeypatch.setattr("agents.band_agents.time.sleep", lambda _: None)

    try:
        coord._await_websocket_turns(room_id="room-1", room_url="https://app.band.ai/chats/room-1", run_id="run-1")
        assert False, "Expected BandStallError"
    except BandStallError as exc:
        assert exc.stalled_step == "Historian"

    # Case 2: Historian replied, Challenger silent -> stalls at Challenger
    hist_msg = SimpleNamespace(
        content='Historian replied\n\n[WHY_JSON]{"stage":"historian","run_id":"run-1","data":{"question":"q"}}[/WHY_JSON]'
    )
    fake_rc.agent_api_messages.list_agent_messages.return_value = SimpleNamespace(data=[hist_msg])
    try:
        coord._await_websocket_turns(room_id="room-2", room_url="https://app.band.ai/chats/room-2", run_id="run-1")
        assert False, "Expected BandStallError"
    except BandStallError as exc:
        assert exc.stalled_step == "Challenger"


def test_band_retry_ignores_stale_run_id_and_backs_off(monkeypatch) -> None:
    cfg = BandTeamConfig(
        intake=BandIdentity(role="intake", agent_id="id-in", api_key="k-in"),
        historian=BandIdentity(role="historian", agent_id="id-hi", api_key="k-hi"),
        challenger=BandIdentity(role="challenger", agent_id="id-ch", api_key="k-ch"),
    )
    coord = BandRoomCoordinator(team_config=cfg, memory_store=MagicMock(), llm=MagicMock(), timeout_seconds=10.0)

    stale_hist = SimpleNamespace(
        id="m-old-1",
        sender_id="id-hi",
        inserted_at="2026-01-01T00:00:00Z",
        content='Old hist\n\n[WHY_JSON]{"stage":"historian","run_id":"run-old","data":{"marker":"stale"}}[/WHY_JSON]',
    )
    stale_chal = SimpleNamespace(
        id="m-old-2",
        sender_id="id-ch",
        inserted_at="2026-01-01T00:00:01Z",
        content='Old chal\n\n[WHY_JSON]{"stage":"challenger","run_id":"run-old","data":{"marker":"stale"}}[/WHY_JSON]',
    )
    fresh_hist = SimpleNamespace(
        id="m-new-1",
        sender_id="id-hi",
        inserted_at="2026-01-01T00:01:00Z",
        content='New hist\n\n[WHY_JSON]{"stage":"historian","run_id":"run-new","data":{"marker":"fresh"}}[/WHY_JSON]',
    )
    fresh_chal = SimpleNamespace(
        id="m-new-2",
        sender_id="id-ch",
        inserted_at="2026-01-01T00:01:01Z",
        content='New chal\n\n[WHY_JSON]{"stage":"challenger","run_id":"run-new","data":{"marker":"fresh"}}[/WHY_JSON]',
    )

    poll_calls = {"count": 0}
    sleeps: list[float] = []

    class FakeMessages:
        def list_agent_messages(self, room_id: str, page_size: int = 50):
            poll_calls["count"] += 1
            # First two poll cycles (challenger + intake = 2 calls) only contain stale run-old messages
            if poll_calls["count"] <= 2:
                return SimpleNamespace(data=[stale_hist, stale_chal])
            return SimpleNamespace(data=[stale_hist, stale_chal, fresh_hist, fresh_chal])

    fake_rc = SimpleNamespace(agent_api_messages=FakeMessages())
    monkeypatch.setattr(coord, "_rest", lambda _key: fake_rc)
    monkeypatch.setattr("agents.band_agents.time.sleep", lambda s: sleeps.append(s))

    result = coord._await_websocket_turns(
        room_id="room-retry",
        room_url="https://app.band.ai/chats/room-retry",
        run_id="run-new",
    )
    assert result["historian_payload"]["marker"] == "fresh"
    assert result["challenger_payload"]["marker"] == "fresh"
    assert len(sleeps) >= 1
    assert sleeps[0] == 0.8


def test_vague_rule_returns_closest_suggestions(tmp_path: Path) -> None:
    db = AppDatabase(db_path=tmp_path / "test.db")
    svc = CaseService(db=db, memory_store=MagicMock(), llm=MagicMock(), coordinator=MagicMock())
    api_main._service = svc
    client = TestClient(api_main.app)

    resp = client.get("/api/suggest", params={"q": "friday meridian"})
    assert resp.status_code == 200
    suggestions = resp.json()["suggestions"]
    assert suggestions[0]["id"] == "R2"
