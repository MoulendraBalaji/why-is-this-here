"""Custom Band adapters and Intake room coordinator for Why Is This Here?"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
import uuid
from collections.abc import Callable
from typing import Any

from band import Agent, PlatformMessage
from band.client.rest import (
    ChatMessageRequest,
    ChatMessageRequestMentionsItem,
    ChatRoomRequest,
    ParticipantRequest,
    RestClient,
)
from band.core.protocols import AgentToolsProtocol
from band.core.simple_adapter import SimpleAdapter

from agents.band_config import BandTeamConfig, load_band_team_config
from agents.llm import GroqJsonClient, GroqMalformedOutputError, GroqRateLimitError, GroqServiceError
from agents.verdict import enforce_verdict_rules, run_challenger_step, run_historian_step
from memory.hindsight_store import HindsightMemoryStore, HindsightServiceError
from memory.models import ChallengerOutput, HistorianOutput, RecallBundle, Verdict, VerifiedVerdict

logger = logging.getLogger(__name__)

DATA_BLOCK_RE = re.compile(r"\[WHY_JSON\](.*?)\[/WHY_JSON\]", re.DOTALL)


class BandStallError(RuntimeError):
    """Raised when a Band room participant fails to reply within the timeout."""

    def __init__(self, stalled_step: str, room_id: str, message: str) -> None:
        super().__init__(message)
        self.stalled_step = stalled_step
        self.room_id = room_id


def _encode_room_message(
    plain_text: str,
    tag: str,
    payload: dict[str, Any],
    *,
    run_id: str | None = None,
) -> str:
    envelope: dict[str, Any] = {"stage": tag, "data": payload}
    if run_id:
        envelope["run_id"] = run_id
    compact = json.dumps(envelope, ensure_ascii=False, separators=(",", ":"))
    return f"{plain_text}\n\n[WHY_JSON]{compact}[/WHY_JSON]"


def strip_wire_block(content: str) -> str:
    return DATA_BLOCK_RE.sub("", content or "").strip()


def extract_wire_payload(content: str) -> dict[str, Any] | None:
    match = DATA_BLOCK_RE.search(content or "")
    if not match:
        return None
    try:
        parsed = json.loads(match.group(1))
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def _extract_question_from_intake(content: str) -> str:
    payload = extract_wire_payload(content)
    if payload and isinstance(payload.get("data"), dict):
        q = payload["data"].get("question")
        if isinstance(q, str) and q.strip():
            return q.strip()
    cleaned = strip_wire_block(content)
    cleaned = re.sub(r"@\S+", "", cleaned).strip()
    return cleaned


def run_historian_payload(
    *,
    question: str,
    memory_store: HindsightMemoryStore,
    llm: GroqJsonClient,
) -> dict[str, Any]:
    bundle: RecallBundle
    try:
        bundle = memory_store.recall_evidence(question, budget="mid", limit=10)
    except HindsightServiceError as exc:
        bundle = RecallBundle(query=question, memories=[], unavailable_reason=str(exc))
        return {
            "question": question,
            "bundle": bundle.model_dump(mode="json"),
            "historian": None,
            "error_type": "memory_unavailable",
            "error_message": str(exc),
        }

    try:
        historian = run_historian_step(llm, question, bundle)
        return {
            "question": question,
            "bundle": bundle.model_dump(mode="json"),
            "historian": historian.model_dump(mode="json"),
            "error_type": None,
            "error_message": None,
        }
    except GroqRateLimitError as exc:
        return {
            "question": question,
            "bundle": bundle.model_dump(mode="json"),
            "historian": None,
            "error_type": "rate_limit",
            "error_message": str(exc),
        }
    except (GroqMalformedOutputError, GroqServiceError) as exc:
        return {
            "question": question,
            "bundle": bundle.model_dump(mode="json"),
            "historian": None,
            "error_type": "malformed_or_llm",
            "error_message": str(exc),
        }


def format_historian_plain(question: str, payload: dict[str, Any]) -> str:
    bundle = RecallBundle.model_validate(payload["bundle"])
    if payload.get("error_type") == "memory_unavailable":
        return f"Historian: Memory unavailable while checking '{question}'. ({payload.get('error_message')})"
    if not bundle.memories:
        return f"Historian: I searched Hindsight for '{question}' and found no relevant historical records."
    hist_raw = payload.get("historian")
    if hist_raw:
        hist = HistorianOutput.model_validate(hist_raw)
        sources = [m.source_id or m.id[:8] for m in bundle.memories[:4]]
        return (
            f"Historian: Recalled {len(bundle.memories)} records (sources: {', '.join(sources)}). "
            f"{hist.plain_summary}"
        )
    return (
        f"Historian: Recalled {len(bundle.memories)} records for '{question}', "
        f"but model analysis hit an error ({payload.get('error_message')})."
    )


def run_challenger_payload(
    *,
    historian_payload: dict[str, Any],
    llm: GroqJsonClient,
) -> dict[str, Any]:
    question = str(historian_payload.get("question") or "")
    bundle = RecallBundle.model_validate(historian_payload["bundle"])
    hist_raw = historian_payload.get("historian")
    historian = HistorianOutput.model_validate(hist_raw) if hist_raw else None

    if historian_payload.get("error_type") == "memory_unavailable":
        verified = enforce_verdict_rules(bundle=bundle, historian=None, challenger=None)
        return {"challenger": None, "verified": verified.model_dump(mode="json")}

    if historian_payload.get("error_type") == "rate_limit":
        verified = enforce_verdict_rules(
            bundle=bundle,
            historian=historian,
            challenger=None,
            rate_limited_reason=str(historian_payload.get("error_message") or "Groq rate limit reached."),
        )
        return {"challenger": None, "verified": verified.model_dump(mode="json")}

    if historian is None:
        verified = enforce_verdict_rules(
            bundle=bundle,
            historian=None,
            challenger=None,
            malformed_reason=str(historian_payload.get("error_message") or "Historian output unavailable."),
        )
        return {"challenger": None, "verified": verified.model_dump(mode="json")}

    try:
        challenger = run_challenger_step(llm, question, bundle, historian)
        verified = enforce_verdict_rules(bundle=bundle, historian=historian, challenger=challenger)
        return {
            "challenger": challenger.model_dump(mode="json"),
            "verified": verified.model_dump(mode="json"),
        }
    except GroqRateLimitError as exc:
        verified = enforce_verdict_rules(
            bundle=bundle,
            historian=historian,
            challenger=None,
            rate_limited_reason=str(exc),
        )
        return {"challenger": None, "verified": verified.model_dump(mode="json")}
    except (GroqMalformedOutputError, GroqServiceError) as exc:
        verified = enforce_verdict_rules(
            bundle=bundle,
            historian=historian,
            challenger=None,
            malformed_reason=str(exc),
        )
        return {"challenger": None, "verified": verified.model_dump(mode="json")}


def format_challenger_plain(result_payload: dict[str, Any]) -> str:
    verified = VerifiedVerdict.model_validate(result_payload["verified"])
    if verified.verdict is None:
        return f"Challenger: Withheld verdict — {verified.verdict_withheld_reason}"
    label = verified.verdict.value
    guard = f" [Guardrail: {'; '.join(verified.guardrail_notes)}]" if verified.guardrail_notes else ""
    return f"Challenger verdict: {label}. {verified.what_was_found}{guard}"


class HistorianAdapter(SimpleAdapter[Any]):
    """Custom Band adapter: recalls Hindsight, runs 1 Groq JSON call, @mentions Challenger."""

    def __init__(
        self,
        *,
        challenger_id: str,
        challenger_label: str = "Challenger",
        memory_store: HindsightMemoryStore | None = None,
        llm: GroqJsonClient | None = None,
    ) -> None:
        super().__init__()
        self.challenger_id = challenger_id
        self.challenger_label = challenger_label
        self.memory_store = memory_store or HindsightMemoryStore()
        self.llm = llm or GroqJsonClient()

    async def on_message(
        self,
        msg: PlatformMessage,
        tools: AgentToolsProtocol,
        history: Any,
        participants_msg: str | None,
        contacts_msg: str | None,
        *,
        is_session_bootstrap: bool,
        room_id: str,
    ) -> None:
        incoming = extract_wire_payload(msg.content) or {}
        run_id = incoming.get("run_id") or (
            incoming.get("data", {}).get("run_id")
            if isinstance(incoming.get("data"), dict)
            else None
        )
        question = _extract_question_from_intake(msg.content)
        logger.info("[Historian] room=%s run_id=%s processing question=%r", room_id, run_id, question)
        payload = await asyncio.to_thread(
            run_historian_payload,
            question=question,
            memory_store=self.memory_store,
            llm=self.llm,
        )
        plain = format_historian_plain(question, payload)
        body = _encode_room_message(
            f"{plain}\n\n@{self.challenger_label} please test whether this reason still holds.",
            "historian",
            payload,
            run_id=run_id,
        )
        await tools.send_message(content=body, mentions=[self.challenger_id])


class ChallengerAdapter(SimpleAdapter[Any]):
    """Custom Band adapter: tests expiry/contradictions, enforces verdict rules, posts verdict."""

    def __init__(
        self,
        *,
        intake_id: str,
        intake_label: str = "Intake",
        llm: GroqJsonClient | None = None,
    ) -> None:
        super().__init__()
        self.intake_id = intake_id
        self.intake_label = intake_label
        self.llm = llm or GroqJsonClient()

    async def on_message(
        self,
        msg: PlatformMessage,
        tools: AgentToolsProtocol,
        history: Any,
        participants_msg: str | None,
        contacts_msg: str | None,
        *,
        is_session_bootstrap: bool,
        room_id: str,
    ) -> None:
        wire = extract_wire_payload(msg.content)
        run_id = wire.get("run_id") if isinstance(wire, dict) else None
        if not wire or wire.get("stage") != "historian":
            logger.warning("[Challenger] room=%s received message without historian payload", room_id)
            verified = VerifiedVerdict(
                verdict=Verdict.ASK_SOMEONE,
                what_was_found="Historian evidence payload was missing.",
                what_is_missing=["Historian recall output"],
                who_to_ask=["Rule owner"],
                guardrail_notes=["Challenger cannot issue Safe to remove without Historian evidence."],
            )
            result_payload = {"challenger": None, "verified": verified.model_dump(mode="json")}
        else:
            historian_payload = wire["data"]
            result_payload = await asyncio.to_thread(
                run_challenger_payload,
                historian_payload=historian_payload,
                llm=self.llm,
            )
            result_payload["historian_payload"] = historian_payload

        plain = format_challenger_plain(result_payload)
        body = _encode_room_message(
            f"@{self.intake_label} {plain}",
            "challenger",
            result_payload,
            run_id=run_id,
        )
        await tools.send_message(content=body, mentions=[self.intake_id])


class BandRoomCoordinator:
    """Intake's voice (no LLM): creates room, adds participants, drives/waits for Historian -> Challenger."""

    def __init__(
        self,
        team_config: BandTeamConfig | None = None,
        *,
        memory_store: HindsightMemoryStore | None = None,
        llm: GroqJsonClient | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        self.config = team_config or load_band_team_config()
        self.memory_store = memory_store or HindsightMemoryStore()
        self.llm = llm or GroqJsonClient()
        self.timeout_seconds = timeout_seconds
        self.dispatch_mode = (os.environ.get("BAND_DISPATCH_MODE") or "websocket").strip().lower()

    def _rest(self, api_key: str) -> RestClient:
        return RestClient(base_url=self.config.rest_url, api_key=api_key)

    def create_case_room(self, question: str, *, run_id: str | None = None) -> dict[str, str]:
        attempt_id = run_id or uuid.uuid4().hex[:12]
        intake_rc = self._rest(self.config.intake.api_key)
        me = intake_rc.agent_api_identity.get_agent_me().data
        room = intake_rc.agent_api_chats.create_agent_chat(chat=ChatRoomRequest()).data
        room_id = room.id

        for pid in (me.owner_uuid, self.config.historian.agent_id, self.config.challenger.agent_id):
            if pid:
                try:
                    intake_rc.agent_api_participants.add_agent_chat_participant(
                        room_id,
                        participant=ParticipantRequest(participant_id=pid),
                    )
                except Exception as exc:
                    logger.debug("add_agent_chat_participant(%s) note: %s", pid, exc)

        intake_prompt = _encode_room_message(
            f"@Historian New case opened: \"{question}\"\nPlease recall the history and reasons for this rule.",
            "intake",
            {"question": question, "run_id": attempt_id},
            run_id=attempt_id,
        )
        intake_rc.agent_api_messages.create_agent_chat_message(
            room_id,
            message=ChatMessageRequest(
                content=intake_prompt,
                mentions=[ChatMessageRequestMentionsItem(id=self.config.historian.agent_id)],
            ),
        )
        return {
            "room_id": room_id,
            "room_url": f"{self.config.rest_url.rstrip('/')}/chats/{room_id}",
            "run_id": attempt_id,
        }

    def run_case_in_room(
        self,
        question: str,
        *,
        existing_room_id: str | None = None,
        on_stage: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        run_id = uuid.uuid4().hex[:12]
        if existing_room_id:
            room_id = existing_room_id
            room_url = f"{self.config.rest_url.rstrip('/')}/chats/{room_id}"
            intake_rc = self._rest(self.config.intake.api_key)
            intake_rc.agent_api_messages.create_agent_chat_message(
                room_id,
                message=ChatMessageRequest(
                    content=_encode_room_message(
                        f"@Historian Retrying case: \"{question}\"",
                        "intake",
                        {"question": question, "run_id": run_id},
                        run_id=run_id,
                    ),
                    mentions=[ChatMessageRequestMentionsItem(id=self.config.historian.agent_id)],
                ),
            )
        else:
            created = self.create_case_room(question, run_id=run_id)
            room_id = created["room_id"]
            room_url = created["room_url"]

        if on_stage:
            on_stage("recalling")

        if self.dispatch_mode == "serverless":
            return self._drive_serverless_turns(
                room_id=room_id,
                room_url=room_url,
                question=question,
                run_id=run_id,
                on_stage=on_stage,
            )
        return self._await_websocket_turns(
            room_id=room_id,
            room_url=room_url,
            run_id=run_id,
            on_stage=on_stage,
        )

    def _drive_serverless_turns(
        self,
        *,
        room_id: str,
        room_url: str,
        question: str,
        run_id: str | None = None,
        on_stage: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        """Execute Historian and Challenger turns via their distinct Band credentials when no WS worker runs."""
        historian_rc = self._rest(self.config.historian.api_key)
        challenger_rc = self._rest(self.config.challenger.api_key)

        hist_payload = run_historian_payload(
            question=question,
            memory_store=self.memory_store,
            llm=self.llm,
        )
        hist_plain = format_historian_plain(question, hist_payload)
        historian_rc.agent_api_messages.create_agent_chat_message(
            room_id,
            message=ChatMessageRequest(
                content=_encode_room_message(
                    f"{hist_plain}\n\n@Challenger please test whether this reason still holds.",
                    "historian",
                    hist_payload,
                    run_id=run_id,
                ),
                mentions=[ChatMessageRequestMentionsItem(id=self.config.challenger.agent_id)],
            ),
        )
        if on_stage:
            on_stage("challenging")

        chal_payload = run_challenger_payload(historian_payload=hist_payload, llm=self.llm)
        chal_plain = format_challenger_plain(chal_payload)
        challenger_rc.agent_api_messages.create_agent_chat_message(
            room_id,
            message=ChatMessageRequest(
                content=_encode_room_message(
                    f"@Intake {chal_plain}",
                    "challenger",
                    chal_payload,
                    run_id=run_id,
                ),
                mentions=[ChatMessageRequestMentionsItem(id=self.config.intake.agent_id)],
            ),
        )

        transcript = self.fetch_room_transcript(room_id)
        if on_stage:
            on_stage("done")
        return {
            "room_id": room_id,
            "room_url": room_url,
            "historian_payload": hist_payload,
            "challenger_payload": chal_payload,
            "transcript": transcript,
        }

    def _await_websocket_turns(
        self,
        *,
        room_id: str,
        room_url: str,
        run_id: str,
        on_stage: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        intake_rc = self._rest(self.config.intake.api_key)
        challenger_rc = self._rest(self.config.challenger.api_key)
        deadline = time.monotonic() + self.timeout_seconds
        hist_payload: dict[str, Any] | None = None
        chal_payload: dict[str, Any] | None = None
        challenging_emitted = False
        hist_deadline_reset = False
        poll_interval = 0.8

        while time.monotonic() < deadline:
            # Challenger sees messages mentioning @Challenger (from Historian)
            for m in challenger_rc.agent_api_messages.list_agent_messages(room_id, page_size=50).data:
                wire = extract_wire_payload(getattr(m, "content", "") or "")
                if wire and wire.get("stage") == "historian" and wire.get("run_id") == run_id:
                    hist_payload = wire.get("data")
                    if not hist_deadline_reset:
                        # Give Challenger its own full silence budget once Historian hands off
                        deadline = time.monotonic() + self.timeout_seconds
                        hist_deadline_reset = True
                        poll_interval = 0.8
                    if not challenging_emitted and on_stage:
                        on_stage("challenging")
                        challenging_emitted = True

            # Intake sees messages mentioning @Intake (from Challenger)
            for m in intake_rc.agent_api_messages.list_agent_messages(room_id, page_size=50).data:
                wire = extract_wire_payload(getattr(m, "content", "") or "")
                if wire and wire.get("stage") == "challenger" and wire.get("run_id") == run_id:
                    chal_data = wire.get("data") or {}
                    if hist_payload is None and isinstance(chal_data.get("historian_payload"), dict):
                        hist_payload = chal_data["historian_payload"]
                    chal_payload = chal_data

            if hist_payload is not None and chal_payload is not None:
                if on_stage:
                    on_stage("done")
                return {
                    "room_id": room_id,
                    "room_url": room_url,
                    "historian_payload": hist_payload,
                    "challenger_payload": chal_payload,
                    "transcript": self.fetch_room_transcript(room_id),
                }
            time.sleep(poll_interval)
            poll_interval = min(poll_interval * 1.35, 3.0)

        stalled_step = "Historian" if hist_payload is None else "Challenger"
        raise BandStallError(
            stalled_step=stalled_step,
            room_id=room_id,
            message=(
                f"Band room stalled at {stalled_step} after {int(self.timeout_seconds)}s. "
                f"Ensure the {stalled_step} agent worker is online and retry."
            ),
        )

    def post_human_decision(
        self,
        *,
        room_id: str,
        actor_name: str,
        action: str,
        reason: str,
        verdict: str,
    ) -> None:
        intake_rc = self._rest(self.config.intake.api_key)
        me = intake_rc.agent_api_identity.get_agent_me().data
        text = (
            f"Human decision recorded by {actor_name}: {action.upper()} "
            f"(verdict: {verdict}). Reason: {reason}"
        )
        target_id = me.owner_uuid or self.config.challenger.agent_id
        intake_rc.agent_api_messages.create_agent_chat_message(
            room_id,
            message=ChatMessageRequest(
                content=text,
                mentions=[ChatMessageRequestMentionsItem(id=target_id)],
            ),
        )

    def fetch_room_transcript(self, room_id: str) -> list[dict[str, Any]]:
        seen_ids: set[str] = set()
        raw_msgs: list[Any] = []
        for identity in (self.config.historian, self.config.challenger, self.config.intake):
            try:
                rc = self._rest(identity.api_key)
                for m in rc.agent_api_messages.list_agent_messages(room_id, page_size=50).data:
                    mid = getattr(m, "id", "") or ""
                    if mid and mid not in seen_ids:
                        seen_ids.add(mid)
                        raw_msgs.append(m)
            except Exception as exc:
                logger.debug("fetch_room_transcript(%s) ignored: %s", identity.role, exc)

        raw_msgs.sort(key=lambda m: str(getattr(m, "inserted_at", "") or ""))
        transcript: list[dict[str, Any]] = []
        for m in raw_msgs:
            sender_id = getattr(m, "sender_id", "") or ""
            if sender_id == self.config.intake.agent_id:
                speaker = "Intake"
            elif sender_id == self.config.historian.agent_id:
                speaker = "Historian"
            elif sender_id == self.config.challenger.agent_id:
                speaker = "Challenger"
            else:
                speaker = getattr(m, "sender_name", None) or "Participant"
            transcript.append(
                {
                    "id": getattr(m, "id", ""),
                    "speaker": speaker,
                    "content": strip_wire_block(getattr(m, "content", "") or ""),
                    "created_at": str(getattr(m, "inserted_at", "") or ""),
                }
            )
        return transcript


def build_band_agents(
    team_config: BandTeamConfig | None = None,
    *,
    memory_store: HindsightMemoryStore | None = None,
    llm: GroqJsonClient | None = None,
) -> tuple[Agent, Agent]:
    cfg = team_config or load_band_team_config()
    store = memory_store or HindsightMemoryStore()
    client = llm or GroqJsonClient()

    historian_agent = Agent.create(
        adapter=HistorianAdapter(
            challenger_id=cfg.challenger.agent_id,
            challenger_label="Challenger",
            memory_store=store,
            llm=client,
        ),
        agent_id=cfg.historian.agent_id,
        api_key=cfg.historian.api_key,
        ws_url=cfg.ws_url,
        rest_url=cfg.rest_url,
    )
    challenger_agent = Agent.create(
        adapter=ChallengerAdapter(
            intake_id=cfg.intake.agent_id,
            intake_label="Intake",
            llm=client,
        ),
        agent_id=cfg.challenger.agent_id,
        api_key=cfg.challenger.api_key,
        ws_url=cfg.ws_url,
        rest_url=cfg.rest_url,
    )
    return historian_agent, challenger_agent
