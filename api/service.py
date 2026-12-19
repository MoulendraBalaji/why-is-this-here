"""Case orchestration service: Hindsight + Band room + Groq + SQLite + structured logging."""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from agents.band_agents import BandRoomCoordinator, BandStallError
from agents.band_config import BandConfigurationError
from agents.llm import GroqJsonClient
from api.db import AppDatabase
from memory.hindsight_store import HindsightMemoryStore, HindsightServiceError
from memory.models import RecallBundle, RetainRecordInput, Verdict, VerifiedVerdict

logger = logging.getLogger("why_is_this_here.case")

_SECRET_PATTERNS = [
    re.compile(r"hsk_[A-Za-z0-9_-]{8,}"),
    re.compile(r"gsk_[A-Za-z0-9_-]{8,}"),
    re.compile(r"band_a_[A-Za-z0-9_-]{8,}"),
    re.compile(r"(Bearer\s+)[A-Za-z0-9._-]+", re.IGNORECASE),
    re.compile(r"((?:api_key|apikey|token|secret)\s*[=:]\s*)\S+", re.IGNORECASE),
]


def redact_secrets(text: str) -> str:
    redacted = text or ""
    for pat in _SECRET_PATTERNS:
        if pat.groups:
            redacted = pat.sub(r"\1[REDACTED]", redacted)
        else:
            redacted = pat.sub("[REDACTED]", redacted)
    return redacted


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _build_timeline_knots(
    bundle: RecallBundle,
    verified: VerifiedVerdict,
) -> list[dict[str, Any]]:
    reason_set = set(verified.reason_memory_ids)
    expiry_set = set(verified.expiry_memory_ids)
    contradiction_set = set(verified.contradiction_memory_ids)
    claims_by_mid: dict[str, list[str]] = {}
    claim_kinds: dict[str, str] = {}
    for c in verified.valid_claims:
        claims_by_mid.setdefault(c.memory_id, []).append(c.claim)
        claim_kinds.setdefault(c.memory_id, c.kind)

    knots: list[dict[str, Any]] = []
    for mem in bundle.memories:
        if mem.id in expiry_set:
            role = "expiry"
        elif mem.id in contradiction_set:
            role = "contradiction"
        elif mem.id in reason_set:
            role = "reason"
        else:
            role = claim_kinds.get(mem.id) or (mem.context or "evidence")

        knots.append(
            {
                "memory_id": mem.id,
                "occurred_at": mem.occurred_at,
                "context": mem.context,
                "source_id": mem.source_id or mem.document_id or mem.id[:8],
                "author": mem.author or "Unknown",
                "summary": mem.text,
                "source_text": mem.source_text,
                "role": role,
                "is_fray_point": mem.id == verified.fray_at_memory_id,
                "claims": claims_by_mid.get(mem.id, []),
                "score": mem.score,
            }
        )
    knots.sort(key=lambda k: (k["occurred_at"] or "9999", k["memory_id"]))
    return knots


def _build_hindsight_payload(
    bundle: RecallBundle,
    verified: VerifiedVerdict,
) -> dict[str, Any]:
    reason_set = set(verified.reason_memory_ids)
    expiry_set = set(verified.expiry_memory_ids)
    contradiction_set = set(verified.contradiction_memory_ids)
    claim_set = {c.memory_id for c in verified.valid_claims}
    cited_ids = reason_set | expiry_set | contradiction_set | claim_set

    ranked = sorted(
        bundle.memories,
        key=lambda m: (-float(m.score or 0.0), m.occurred_at or "9999", m.id),
    )
    results: list[dict[str, Any]] = []
    for idx, mem in enumerate(ranked, start=1):
        roles: list[str] = []
        if mem.id in reason_set:
            roles.append("reason")
        if mem.id in expiry_set:
            roles.append("expiry")
        if mem.id in contradiction_set:
            roles.append("contradiction")
        if not roles and mem.id in claim_set:
            roles.append("evidence")

        results.append(
            {
                "rank": idx,
                "memory_id": mem.id,
                "document_id": mem.document_id,
                "source_id": mem.source_id or mem.document_id or mem.id[:8],
                "author": mem.author or "Unknown",
                "context": mem.context or "record",
                "occurred_at": mem.occurred_at,
                "score": round(float(mem.score or 0.0), 4),
                "fact": mem.text,
                "source_text": mem.source_text,
                "cited": mem.id in cited_ids,
                "citation_roles": roles,
                "tags": list(mem.tags or []),
            }
        )

    detail = (
        f"Recalled {len(bundle.memories)} records from bank '{bundle.bank_id}' "
        f"(budget={bundle.budget}, include_chunks=True); cited {sum(1 for r in results if r['cited'])}."
    )
    if bundle.unavailable_reason:
        detail = bundle.unavailable_reason

    return {
        "bank_id": bundle.bank_id,
        "operation": "recall",
        "budget": bundle.budget,
        "query": bundle.query,
        "latency_ms": bundle.latency_ms,
        "recalled_count": len(bundle.memories),
        "cited_count": sum(1 for r in results if r["cited"]),
        "unavailable_reason": bundle.unavailable_reason,
        "results": results,
        "usage": [
            {
                "operation": "recall",
                "target": f"bank:{bundle.bank_id}",
                "detail": detail,
            }
        ],
    }


class CaseService:
    """Coordinates case evaluation, retries, human decisions, teaching, and no-memory comparison."""

    def __init__(
        self,
        *,
        db: AppDatabase | None = None,
        memory_store: HindsightMemoryStore | None = None,
        llm: GroqJsonClient | None = None,
        coordinator: BandRoomCoordinator | None = None,
    ) -> None:
        self.db = db or AppDatabase()
        self.memory_store = memory_store or HindsightMemoryStore()
        self.llm = llm or GroqJsonClient()
        self._coordinator = coordinator

    def _get_coordinator(self) -> BandRoomCoordinator:
        if self._coordinator is not None:
            return self._coordinator
        return BandRoomCoordinator(memory_store=self.memory_store, llm=self.llm)

    def submit_case(
        self,
        *,
        question: str,
        client_request_id: str | None = None,
        include_no_memory: bool = False,
        run_in_background: bool = False,
        on_finish: Callable[[], None] | None = None,
    ) -> dict[str, Any]:
        cleaned = question.strip()
        if not cleaned:
            if on_finish:
                on_finish()
            raise ValueError("Question cannot be empty.")

        if client_request_id:
            existing = self.db.get_case_by_request_id(client_request_id)
            if existing is not None:
                logger.info(
                    '{"event":"duplicate_submit_deduped","client_request_id":"%s","case_id":"%s"}',
                    client_request_id,
                    existing["id"],
                )
                if on_finish:
                    on_finish()
                return existing

        case_id = f"case_{uuid.uuid4().hex[:12]}"
        reserved = self.db.reserve_case(
            case_id=case_id,
            client_request_id=client_request_id,
            question=cleaned,
        )
        if not reserved and client_request_id:
            existing = self.db.get_case_by_request_id(client_request_id)
            if existing is not None:
                if on_finish:
                    on_finish()
                return existing

        if run_in_background:
            def _worker() -> None:
                try:
                    self._execute_case(
                        case_id=case_id,
                        question=cleaned,
                        existing_room_id=None,
                        include_no_memory=include_no_memory,
                    )
                finally:
                    if on_finish:
                        on_finish()

            t = threading.Thread(target=_worker, name=f"case-{case_id}", daemon=True)
            t.start()
            return self.db.get_case(case_id)  # type: ignore[return-value]

        try:
            return self._execute_case(
                case_id=case_id,
                question=cleaned,
                existing_room_id=None,
                include_no_memory=include_no_memory,
            )
        finally:
            if on_finish:
                on_finish()

    def retry_case(self, case_id: str) -> dict[str, Any]:
        existing = self.db.get_case(case_id)
        if not existing:
            raise KeyError(f"Case '{case_id}' not found")
        return self._execute_case(
            case_id=case_id,
            question=existing["question"],
            existing_room_id=existing.get("room_id"),
            include_no_memory=False,
        )

    def _execute_case(
        self,
        *,
        case_id: str,
        question: str,
        existing_room_id: str | None,
        include_no_memory: bool,
    ) -> dict[str, Any]:
        t0 = time.monotonic()
        try:
            coordinator = self._get_coordinator()
            room_res = coordinator.run_case_in_room(
                question,
                existing_room_id=existing_room_id,
                on_stage=lambda s: self.db.update_case_stage(case_id, s),
            )
            bundle = RecallBundle.model_validate(room_res["historian_payload"]["bundle"])
            verified = VerifiedVerdict.model_validate(room_res["challenger_payload"]["verified"])
            knots = _build_timeline_knots(bundle, verified)
            hindsight_trace = _build_hindsight_payload(bundle, verified)

            payload = {
                "historian": room_res["historian_payload"].get("historian"),
                "challenger": room_res["challenger_payload"].get("challenger"),
                "verified": verified.model_dump(mode="json"),
                "knots": knots,
                "hindsight": hindsight_trace,
                "transcript": room_res.get("transcript", []),
                "suggestions": self.db.suggest_rules(question) if verified.verdict == Verdict.ASK_SOMEONE else [],
            }
            verdict_val = verified.verdict.value if verified.verdict else None

            no_memory_ans = None
            if include_no_memory:
                # Sequential after the memory-backed pass to respect Groq TPM limits
                no_memory_ans = self.llm.answer_without_memory(question)

            self.db.save_case_result(
                case_id=case_id,
                status="completed",
                room_id=room_res["room_id"],
                room_url=room_res["room_url"],
                verdict=verdict_val,
                payload=payload,
                no_memory_answer=no_memory_ans,
            )
            logger.info(
                '{"event":"case_completed","case_id":"%s","room_id":"%s","verdict":%r,"recalled":%d,"rejected":%d,"duration_ms":%d}',
                case_id,
                room_res["room_id"],
                verdict_val,
                len(bundle.memories),
                len(verified.rejected_invented_ids),
                int((time.monotonic() - t0) * 1000),
            )
        except BandStallError as exc:
            safe_msg = redact_secrets(str(exc))
            self.db.save_case_result(
                case_id=case_id,
                status="stalled",
                room_id=exc.room_id,
                room_url=f"https://app.band.ai/chats/{exc.room_id}",
                verdict=Verdict.ASK_SOMEONE.value,
                stalled_step=exc.stalled_step,
                error_message=safe_msg,
                payload={
                    "verified": VerifiedVerdict(
                        verdict=Verdict.ASK_SOMEONE,
                        what_was_found=safe_msg,
                        what_is_missing=[f"{exc.stalled_step} response inside Band room"],
                        who_to_ask=["Operator running Band agents"],
                        guardrail_notes=[f"Band handoff stalled at {exc.stalled_step}."],
                    ).model_dump(mode="json"),
                    "knots": [],
                    "transcript": [],
                },
            )
        except BandConfigurationError as exc:
            logger.warning(
                "Band configuration missing for case %s: %s",
                case_id,
                redact_secrets(str(exc)),
            )
            safe_msg = "This service is not configured on the server."
            self.db.save_case_result(
                case_id=case_id,
                status="error",
                verdict=Verdict.ASK_SOMEONE.value,
                stalled_step="BandConfig",
                error_message=safe_msg,
                payload={
                    "verified": VerifiedVerdict(
                        verdict=Verdict.ASK_SOMEONE,
                        what_was_found=safe_msg,
                        what_is_missing=["Three Band agent credentials (Intake, Historian, Challenger)"],
                        who_to_ask=["Team lead / app.band.ai/agents setup"],
                    ).model_dump(mode="json"),
                    "knots": [],
                    "transcript": [],
                },
            )
        except HindsightServiceError as exc:
            raw_msg = redact_secrets(str(exc))
            logger.warning("Hindsight error for case %s: %s", case_id, raw_msg)
            lowered = raw_msg.lower()
            if (
                "not configured" in lowered
                or "hindsight_api_key" in lowered
                or "hindsight_base_url" in lowered
            ):
                safe_msg = "Memory unavailable: This service is not configured on the server."
            else:
                safe_msg = raw_msg
                if "memory unavailable" not in safe_msg.lower():
                    safe_msg = f"Memory unavailable: {safe_msg}"
            self.db.save_case_result(
                case_id=case_id,
                status="error",
                verdict=Verdict.ASK_SOMEONE.value,
                stalled_step="Hindsight",
                error_message=safe_msg,
                payload={
                    "verified": VerifiedVerdict(
                        verdict=Verdict.ASK_SOMEONE,
                        what_was_found=safe_msg,
                        what_is_missing=["Hindsight memory service connection"],
                        who_to_ask=["Team lead / Hindsight configuration"],
                        guardrail_notes=["Memory unavailable — verdict withheld at Ask someone."],
                    ).model_dump(mode="json"),
                    "knots": [],
                    "transcript": [],
                },
            )
        except Exception as exc:
            logger.exception("Unhandled error in case %s: %s", case_id, redact_secrets(str(exc)))
            generic_msg = (
                f"Internal evaluation error on case {case_id}. "
                "Please retry or check server logs for details."
            )
            self.db.save_case_result(
                case_id=case_id,
                status="error",
                verdict=Verdict.ASK_SOMEONE.value,
                error_message=generic_msg,
                payload={
                    "verified": VerifiedVerdict(
                        verdict=Verdict.ASK_SOMEONE,
                        what_was_found=generic_msg,
                        what_is_missing=["Completed evaluation"],
                        who_to_ask=["Engineering on-call"],
                    ).model_dump(mode="json"),
                    "knots": [],
                    "transcript": [],
                },
            )

        return self.db.get_case(case_id)  # type: ignore[return-value]

    def run_no_memory_comparison(self, case_id: str) -> dict[str, Any]:
        case = self.db.get_case(case_id)
        if not case:
            raise KeyError(f"Case '{case_id}' not found")
        if not case.get("no_memory_answer"):
            answer = self.llm.answer_without_memory(case["question"])
            self.db.set_no_memory_answer(case_id, answer)
        return self.db.get_case(case_id)  # type: ignore[return-value]

    def decide_case(
        self,
        *,
        case_id: str,
        actor_name: str,
        action: str,
        reason: str,
        override_verdict: str | None = None,
        supersedes_decision_id: str | None = None,
    ) -> dict[str, Any]:
        case = self.db.get_case(case_id)
        if not case:
            raise KeyError(f"Case '{case_id}' not found")
        if case.get("status") != "completed":
            raise ValueError("Decisions can only be recorded on completed cases.")

        actor = actor_name.strip()
        why = reason.strip()
        if not actor or not why:
            raise ValueError("Named human actor and one-line reason are required.")

        if action in ("override", "correct") and not override_verdict:
            raise ValueError(f"override_verdict is required when action is '{action}'.")

        existing_decisions = case.get("decisions", [])
        if supersedes_decision_id:
            if not any(d["id"] == supersedes_decision_id for d in existing_decisions):
                raise ValueError(
                    f"supersedes_decision_id '{supersedes_decision_id}' does not belong to this case."
                )

        if existing_decisions and not supersedes_decision_id and action != "correct":
            # Guard against duplicate decision retains on double-click
            last = existing_decisions[-1]
            if last["actor_name"] == actor and last["reason"] == why and last["action"] == action:
                return case

        machine_verdict = case.get("machine_verdict") or case.get("verdict") or Verdict.ASK_SOMEONE.value
        applied_verdict = machine_verdict if action == "approve" else str(override_verdict)
        decision_id = f"dec_{uuid.uuid4().hex[:10]}"
        doc_id = f"decision-{case_id}-{decision_id}"
        supersede_note = f" (supersedes {supersedes_decision_id})" if supersedes_decision_id else ""

        content = (
            f"HUMAN DECISION ({action.upper()}{supersede_note}) on {case['question']} | "
            f"By: {actor} | Verdict applied: {applied_verdict} | Reason: {why}"
        )
        self.memory_store.retain_record(
            RetainRecordInput(
                document_id=doc_id,
                content=content,
                context="human decision",
                timestamp=_utc_now(),
                source_id=decision_id.upper(),
                author=actor,
                tags=["human_decision:true", f"case:{case_id}"],
                metadata={
                    "case_id": case_id,
                    "action": action,
                    "verdict": applied_verdict,
                    "supersedes_decision_id": supersedes_decision_id or "",
                },
            )
        )

        self.db.add_decision(
            decision_id=decision_id,
            case_id=case_id,
            actor_name=actor,
            action=action,
            verdict=applied_verdict,
            reason=why,
            retained_document_id=doc_id,
            supersedes_decision_id=supersedes_decision_id,
        )
        self.db.set_final_verdict(case_id, applied_verdict)

        payload = dict(case.get("payload") or {})
        hindsight_block = dict(payload.get("hindsight") or {})
        usage_list = list(hindsight_block.get("usage") or [])
        usage_list.append(
            {
                "operation": "retain",
                "target": doc_id,
                "detail": f"Human {action} ({applied_verdict}) by {actor} retained as decision note.",
            }
        )
        hindsight_block["usage"] = usage_list
        payload["hindsight"] = hindsight_block

        if case.get("room_id"):
            try:
                self._get_coordinator().post_human_decision(
                    room_id=case["room_id"],
                    actor_name=actor,
                    action=action,
                    reason=why,
                    verdict=applied_verdict,
                )
                payload["transcript"] = self._get_coordinator().fetch_room_transcript(case["room_id"])
            except Exception as exc:
                logger.warning("Could not post decision to Band room %s: %s", case["room_id"], exc)

        self.db.save_case_result(
            case_id=case_id,
            status=case["status"],
            verdict=machine_verdict,
            machine_verdict=machine_verdict,
            final_verdict=applied_verdict,
            payload=payload,
        )

        return self.db.get_case(case_id)  # type: ignore[return-value]

    def _wait_for_taught_memory(
        self,
        *,
        question: str,
        doc_id: str,
        source_id: str,
        case_id: str,
        timeout_s: float = 25.0,
    ) -> bool:
        deadline = time.monotonic() + timeout_s
        interval = 0.8
        while time.monotonic() < deadline:
            try:
                bundle = self.memory_store.recall_evidence(
                    question,
                    budget="low",
                    tags=[f"case:{case_id}"],
                    limit=10,
                )
                if any(
                    m.document_id == doc_id or m.source_id == source_id
                    for m in bundle.memories
                ):
                    return True
            except HindsightServiceError as exc:
                logger.warning("Recall check while polling taught doc %s failed: %s", doc_id, exc)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(interval, remaining))
            interval = min(interval * 1.25, 2.0)
        return False

    def teach_missing_reason(
        self,
        *,
        case_id: str,
        actor_name: str,
        reason_text: str,
        source_id: str | None = None,
        poll_timeout_s: float = 25.0,
    ) -> dict[str, Any]:
        case = self.db.get_case(case_id)
        if not case:
            raise KeyError(f"Case '{case_id}' not found")

        actor = actor_name.strip()
        text = reason_text.strip()
        if not actor or not text:
            raise ValueError("Your name and the missing reason are required.")

        previous_verdict = case.get("verdict")
        src = (source_id or f"TEACH-{uuid.uuid4().hex[:6].upper()}").strip()
        doc_id = f"taught-{case_id}-{uuid.uuid4().hex[:8]}"
        self.memory_store.retain_record(
            RetainRecordInput(
                document_id=doc_id,
                content=f"TAUGHT REASON | {src} by {actor}: For rule '{case['question']}' — {text}",
                context="decision note",
                timestamp=_utc_now(),
                source_id=src,
                author=actor,
                tags=["taught:true", f"case:{case_id}"],
                metadata={"case_id": case_id, "taught": "true"},
            )
        )

        indexed = self._wait_for_taught_memory(
            question=case["question"],
            doc_id=doc_id,
            source_id=src,
            case_id=case_id,
            timeout_s=poll_timeout_s,
        )
        if not indexed:
            payload = dict(case.get("payload") or {})
            payload["previous_verdict"] = previous_verdict
            payload["taught_status"] = "saved_still_indexing"
            payload["taught_source_id"] = src
            payload["taught_document_id"] = doc_id
            hindsight_block = dict(payload.get("hindsight") or {})
            usage_list = list(hindsight_block.get("usage") or [])
            usage_list.append(
                {
                    "operation": "retain+poll",
                    "target": doc_id,
                    "detail": f"Retained {src} by {actor}; recall indexing still pending.",
                }
            )
            hindsight_block["usage"] = usage_list
            payload["hindsight"] = hindsight_block
            self.db.save_case_result(
                case_id=case_id,
                status="indexing",
                verdict=previous_verdict,
                error_message="Saved to Hindsight, still indexing. Re-check in a few seconds.",
                payload=payload,
            )
            return self.db.get_case(case_id)  # type: ignore[return-value]

        rerun = self.submit_case(
            question=case["question"],
            client_request_id=f"teach_rerun_{case_id}_{uuid.uuid4().hex[:8]}",
            include_no_memory=False,
        )
        rerun_payload = dict(rerun.get("payload") or {})
        rerun_payload["previous_verdict"] = previous_verdict
        rerun_payload["taught_status"] = "indexed"
        rerun_payload["taught_source_id"] = src
        rerun_payload["taught_document_id"] = doc_id
        hindsight_block = dict(rerun_payload.get("hindsight") or {})
        usage_list = list(hindsight_block.get("usage") or [])
        usage_list.insert(
            0,
            {
                "operation": "retain+poll",
                "target": doc_id,
                "detail": f"Retained {src} by {actor} and confirmed indexed via recall polling before re-run.",
            },
        )
        hindsight_block["usage"] = usage_list
        rerun_payload["hindsight"] = hindsight_block
        self.db.save_case_result(
            case_id=rerun["id"],
            status=rerun["status"],
            verdict=rerun.get("verdict"),
            stalled_step=rerun.get("stalled_step"),
            error_message=rerun.get("error_message"),
            payload=rerun_payload,
        )
        return self.db.get_case(rerun["id"])  # type: ignore[return-value]

    def generate_rule_biography(self, case_id: str) -> dict[str, Any]:
        """Call Hindsight reflect to produce an optional, non-authoritative rule narrative."""
        case = self.db.get_case(case_id)
        if not case:
            raise KeyError(f"Case '{case_id}' not found")

        label = "Synthesised by Hindsight, from these records"
        prompt = (
            "Tell the story of this rule: why it exists, what changed, "
            f"and whether the reason still holds. Rule question: {case['question']}"
        )
        try:
            res = self.memory_store.reflect_rule_story(query=prompt)
            return {
                "ok": bool(res.get("ok")),
                "empty": bool(res.get("empty")),
                "case_id": case_id,
                "bank_id": res.get("bank_id") or self.memory_store.bank_id,
                "text": res.get("text") or "",
                "based_on": list(res.get("based_on") or []),
                "latency_ms": res.get("latency_ms"),
                "label": label,
                "error": res.get("error"),
            }
        except HindsightServiceError as exc:
            raw_msg = redact_secrets(str(exc))
            logger.warning("Reflect biography failed for case %s: %s", case_id, raw_msg)
            lowered = raw_msg.lower()
            if (
                "not configured" in lowered
                or "hindsight_api_key" in lowered
                or "hindsight_base_url" in lowered
            ):
                safe_msg = "This service is not configured on the server."
            elif "timed out" in lowered or "timeout" in lowered:
                safe_msg = "Hindsight story synthesis timed out. The verdict above is unaffected."
            else:
                safe_msg = "Hindsight story synthesis is temporarily unavailable. The verdict above is unaffected."
            return {
                "ok": False,
                "empty": False,
                "case_id": case_id,
                "bank_id": self.memory_store.bank_id,
                "text": "",
                "based_on": [],
                "latency_ms": None,
                "label": label,
                "error": safe_msg,
            }
        except Exception as exc:
            logger.warning("Unexpected reflect error for case %s: %s", case_id, redact_secrets(str(exc)))
            return {
                "ok": False,
                "empty": False,
                "case_id": case_id,
                "bank_id": self.memory_store.bank_id,
                "text": "",
                "based_on": [],
                "latency_ms": None,
                "label": label,
                "error": "Hindsight story synthesis is temporarily unavailable. The verdict above is unaffected.",
            }
