"""Hour 0-2 technical spike: verifies Hindsight, Groq, and Band connectivity."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from groq import Groq
from hindsight_client import Hindsight

from band.client.rest import (
    ChatMessageRequest,
    ChatMessageRequestMentionsItem,
    ChatRoomRequest,
    ParticipantRequest,
    RestClient,
)

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def check_hindsight() -> None:
    base_url = os.environ["HINDSIGHT_BASE_URL"]
    api_key = os.environ["HINDSIGHT_API_KEY"]
    bank_id = "tiffinly-reasons-spike"

    client = Hindsight(base_url=base_url, api_key=api_key, timeout=30.0)
    version = client.get_version()
    print(f"[Hindsight] Connected to {base_url} (api_version={version.api_version})")

    client.create_bank(bank_id=bank_id, name="Tiffinly spike check")
    try:
        client.retain(
            bank_id=bank_id,
            content=(
                "INC-204 (2025-03-12): Double-charge reports from 14 customers on Razorpay "
                "callbacks; added 30s retry delay before retrying failed payments."
            ),
            context="incident report",
            timestamp="2025-03-12T09:15:00Z",
            document_id="spike-inc-204",
            metadata={"rule_id": "R1", "source_id": "INC-204", "author": "Priya Nair"},
            tags=["rule:R1"],
        )
        res = client.recall(
            bank_id=bank_id,
            query="Why is there a 30s delay before retrying a payment?",
            budget="mid",
            include_chunks=True,
        )
        assert res.results, "Expected at least one recalled fact from Hindsight"
        first = res.results[0]
        print(
            f"[Hindsight] Recalled {len(res.results)} memories; "
            f"first_id={first.id}, source_id={first.metadata.get('source_id') if first.metadata else None}, "
            f"chunks={len(res.chunks or {})}"
        )
    finally:
        client.delete_bank(bank_id=bank_id)
        client.close()


def check_groq() -> None:
    model = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
    client = Groq(api_key=os.environ["GROQ_API_KEY"])
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {
                "role": "system",
                "content": "Respond only with a valid JSON object matching {\"status\": \"ok\", \"model\": \"...\"}.",
            },
            {"role": "user", "content": "Confirm JSON mode works."},
        ],
        response_format={"type": "json_object"},
        max_tokens=600,
        temperature=0.0,
    )
    payload = json.loads(resp.choices[0].message.content)
    print(f"[Groq] {model} JSON reply OK: {payload}")


def check_band() -> None:
    intake_key = os.environ.get("BAND_INTAKE_API_KEY") or os.environ.get("BAND_API_KEY")
    if not intake_key:
        raise RuntimeError("Missing BAND_API_KEY / BAND_INTAKE_API_KEY in .env")

    rc = RestClient(api_key=intake_key)
    me = rc.agent_api_identity.get_agent_me().data
    chat = rc.agent_api_chats.create_agent_chat(chat=ChatRoomRequest()).data
    rc.agent_api_participants.add_agent_chat_participant(
        chat.id,
        participant=ParticipantRequest(participant_id=me.owner_uuid),
    )
    msg = rc.agent_api_messages.create_agent_chat_message(
        chat.id,
        message=ChatMessageRequest(
            content=f"@{me.owner_uuid} [Spike] Intake created room for Why Is This Here?",
            mentions=[ChatMessageRequestMentionsItem(id=me.owner_uuid)],
        ),
    ).data
    print(
        f"[Band] Identity={me.handle} ({me.id}) created room={chat.id} "
        f"and posted message={msg.id}"
    )

    has_three = all(
        os.environ.get(k)
        for k in (
            "BAND_INTAKE_API_KEY",
            "BAND_HISTORIAN_API_KEY",
            "BAND_CHALLENGER_API_KEY",
        )
    )
    if not has_three:
        print(
            "[Band] NOTICE: Only 1 Band agent credential is currently in .env. "
            "Add BAND_INTAKE_*, BAND_HISTORIAN_*, and BAND_CHALLENGER_* (or agent_config.yaml) "
            "to enable the 3-identity room handoff."
        )


def main() -> int:
    check_hindsight()
    check_groq()
    check_band()
    print("[Spike] All configured checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
