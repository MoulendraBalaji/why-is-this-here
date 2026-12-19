#!/usr/bin/env python3
"""Standard-library CI guard script for Why Is This Here?

Posts a rule-removal question to /api/cases, polls until completion, prints the
verdict and cited summary, and exits with:
  0  -> Safe to remove
  1  -> Keep
  2  -> Ask someone
  3  -> Any error, incomplete status, or timeout
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from typing import Any

EXIT_SAFE_TO_REMOVE = 0
EXIT_KEEP = 1
EXIT_ASK_SOMEONE = 2
EXIT_ERROR = 3

VERDICT_EXIT_CODES = {
    "Safe to remove": EXIT_SAFE_TO_REMOVE,
    "Keep": EXIT_KEEP,
    "Ask someone": EXIT_ASK_SOMEONE,
}


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw else {}


def run_check(
    question: str,
    *,
    api_base: str = "http://127.0.0.1:8000",
    timeout_s: float = 90.0,
    poll_interval_s: float = 1.0,
    request_fn=_http_json,
) -> tuple[int, str]:
    base = api_base.rstrip("/")
    deadline = time.monotonic() + timeout_s
    req_id = f"ci-{uuid.uuid4().hex[:12]}"

    try:
        case = request_fn(
            f"{base}/api/cases",
            method="POST",
            payload={
                "question": question,
                "client_request_id": req_id,
                "include_no_memory": False,
            },
            timeout=min(30.0, max(5.0, timeout_s)),
        )
    except urllib.error.HTTPError as exc:
        return EXIT_ERROR, f"Error: HTTP {exc.code} calling {base}/api/cases"
    except Exception as exc:
        return EXIT_ERROR, f"Error: Could not reach {base}/api/cases ({exc})"

    case_id = case.get("id")
    if not case_id:
        return EXIT_ERROR, "Error: API response did not include a case id."

    while case.get("status") == "running":
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return EXIT_ERROR, f"Error: Timed out after {timeout_s:.0f}s waiting for case {case_id}."
        time.sleep(min(poll_interval_s, max(0.0, remaining)))
        try:
            case = request_fn(
                f"{base}/api/cases/{case_id}",
                method="GET",
                payload=None,
                timeout=min(30.0, max(5.0, deadline - time.monotonic())),
            )
        except urllib.error.HTTPError as exc:
            return EXIT_ERROR, f"Error: HTTP {exc.code} polling case {case_id}"
        except Exception as exc:
            return EXIT_ERROR, f"Error: Polling failed for case {case_id} ({exc})"

    status = case.get("status")
    if status != "completed":
        err_msg = case.get("error_message") or f"Case status was '{status}'."
        return EXIT_ERROR, f"Error: Case {case_id} did not complete ({err_msg})"

    verified = (case.get("payload") or {}).get("verified") or {}
    verdict = case.get("verdict") or verified.get("verdict")
    if verdict not in VERDICT_EXIT_CODES:
        return EXIT_ERROR, f"Error: Case {case_id} returned unknown verdict '{verdict}'."

    summary = verified.get("what_was_found") or "No summary returned."
    who_to_ask = verified.get("who_to_ask") or []
    missing = verified.get("what_is_missing") or []

    lines = [
        f"Verdict: {verdict}",
        f"Case ID: {case_id}",
        f"Question: {question}",
        f"Summary: {summary}",
    ]
    if missing:
        lines.append(f"Missing: {'; '.join(str(m) for m in missing)}")
    if who_to_ask:
        lines.append(f"Who to ask: {', '.join(str(p) for p in who_to_ask)}")
    lines.append("Advisory only. Synthetic demo data.")
    return VERDICT_EXIT_CODES[verdict], "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check whether a rule has an active recorded reason before removing it."
    )
    parser.add_argument("question", help='Question to inspect, e.g. "Can I remove the 30s retry delay?"')
    parser.add_argument(
        "--api-base",
        default=os.environ.get("WHY_API_BASE", "http://127.0.0.1:8000"),
        help="Base URL of the Why Is This Here? API (env: WHY_API_BASE).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=90.0,
        help="Maximum seconds to wait for completion (default: 90).",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=1.0,
        help="Seconds between status polls (default: 1.0).",
    )
    args = parser.parse_args(argv)

    code, message = run_check(
        args.question,
        api_base=args.api_base,
        timeout_s=args.timeout,
        poll_interval_s=args.poll_interval,
    )
    stream = sys.stderr if code == EXIT_ERROR else sys.stdout
    print(message, file=stream)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
