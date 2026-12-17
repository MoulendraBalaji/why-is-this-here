"""Terminal check for Phase 2: runs R1, R2, R3 against live Hindsight + Groq + verdict rules."""

from __future__ import annotations

import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.llm import GroqJsonClient
from agents.verdict import enforce_verdict_rules, run_challenger_step, run_historian_step
from data.tiffinly_seed import SAMPLE_RULES
from memory.hindsight_store import HindsightMemoryStore


def main() -> int:
    load_dotenv(ROOT / ".env")
    store = HindsightMemoryStore()
    llm = GroqJsonClient()

    for rule in SAMPLE_RULES:
        print("=" * 72)
        print(f"RULE {rule['id']}: {rule['question']}")
        bundle = store.recall_evidence(rule["question"], budget="mid", limit=8)
        for m in bundle.memories:
            print(f"  - [{m.score:.3f}] {m.id[:8]}.. ({m.occurred_at[:10]}) src={m.source_id} | {m.text[:100]}")

        historian = run_historian_step(llm, rule["question"], bundle)
        challenger = run_challenger_step(llm, rule["question"], bundle, historian)
        verified = enforce_verdict_rules(bundle=bundle, historian=historian, challenger=challenger)
        print(f"VERDICT: {verified.verdict}")
        print(f"  Reasons: {verified.reason_memory_ids}")
        print(f"  Expiry : {verified.expiry_memory_ids}")
        print(f"  Found  : {verified.what_was_found}")
        print(f"  Missing: {verified.what_is_missing}")
        print(f"  Guard  : {verified.guardrail_notes}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
