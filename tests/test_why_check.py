"""Unit tests for scripts/why_check.py exit codes and polling."""

from __future__ import annotations

import urllib.error

from scripts.why_check import (
    EXIT_ASK_SOMEONE,
    EXIT_ERROR,
    EXIT_KEEP,
    EXIT_SAFE_TO_REMOVE,
    run_check,
)


def _make_fake(responses: list[dict | Exception]):
    idx = {"i": 0}

    def fake_request(url: str, *, method: str = "GET", payload=None, timeout: float = 30.0):
        item = responses[idx["i"]]
        idx["i"] = min(idx["i"] + 1, len(responses) - 1)
        if isinstance(item, Exception):
            raise item
        return item

    return fake_request


def test_exit_code_safe_to_remove() -> None:
    fake = _make_fake(
        [
            {"id": "c1", "status": "running"},
            {
                "id": "c1",
                "status": "completed",
                "verdict": "Safe to remove",
                "payload": {"verified": {"verdict": "Safe to remove", "what_was_found": "Desk reopened."}},
            },
        ]
    )
    code, msg = run_check("Can I remove Friday skip?", request_fn=fake, poll_interval_s=0.0)
    assert code == EXIT_SAFE_TO_REMOVE
    assert "Verdict: Safe to remove" in msg
    assert "Desk reopened." in msg


def test_exit_code_keep() -> None:
    fake = _make_fake(
        [
            {
                "id": "c2",
                "status": "completed",
                "verdict": "Keep",
                "payload": {"verified": {"verdict": "Keep", "what_was_found": "Double-charge risk active."}},
            }
        ]
    )
    code, msg = run_check("Can I remove 30s delay?", request_fn=fake, poll_interval_s=0.0)
    assert code == EXIT_KEEP
    assert "Verdict: Keep" in msg


def test_exit_code_ask_someone() -> None:
    fake = _make_fake(
        [
            {
                "id": "c3",
                "status": "completed",
                "verdict": "Ask someone",
                "payload": {
                    "verified": {
                        "verdict": "Ask someone",
                        "what_was_found": "No history recorded.",
                        "who_to_ask": ["Finance Lead"],
                    }
                },
            }
        ]
    )
    code, msg = run_check("Can I remove vendor approval?", request_fn=fake, poll_interval_s=0.0)
    assert code == EXIT_ASK_SOMEONE
    assert "Finance Lead" in msg


def test_exit_code_error_on_http_failure() -> None:
    err = urllib.error.HTTPError("http://x/api/cases", 503, "Service Unavailable", hdrs=None, fp=None)  # type: ignore[arg-type]
    fake = _make_fake([err])
    code, msg = run_check("Any rule?", request_fn=fake, poll_interval_s=0.0)
    assert code == EXIT_ERROR
    assert "HTTP 503" in msg


def test_exit_code_error_on_incomplete_case() -> None:
    fake = _make_fake(
        [
            {
                "id": "c4",
                "status": "error",
                "error_message": "Memory unavailable.",
                "verdict": "Ask someone",
            }
        ]
    )
    code, msg = run_check("Any rule?", request_fn=fake, poll_interval_s=0.0)
    assert code == EXIT_ERROR
    assert "Memory unavailable" in msg


def test_exit_code_error_on_timeout() -> None:
    fake = _make_fake([{"id": "c5", "status": "running"}])
    code, msg = run_check("Any rule?", request_fn=fake, timeout_s=0.0, poll_interval_s=0.0)
    assert code == EXIT_ERROR
    assert "Timed out" in msg
