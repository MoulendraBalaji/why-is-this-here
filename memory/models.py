"""Typed domain models for Hindsight memory records and verdict evaluation."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class Verdict(StrEnum):
    KEEP = "Keep"
    SAFE_TO_REMOVE = "Safe to remove"
    ASK_SOMEONE = "Ask someone"


class RetainRecordInput(BaseModel):
    document_id: str
    content: str
    context: str
    timestamp: str
    rule_id: str | None = None
    source_id: str
    author: str
    tags: list[str] = Field(default_factory=list)
    metadata: dict[str, str] = Field(default_factory=dict)


class MemoryRecord(BaseModel):
    id: str
    text: str
    source_text: str
    context: str = ""
    occurred_at: str = ""
    mentioned_at: str = ""
    document_id: str | None = None
    source_id: str | None = None
    rule_id: str | None = None
    author: str | None = None
    tags: list[str] = Field(default_factory=list)
    score: float = 0.0
    metadata: dict[str, Any] = Field(default_factory=dict)


class RecallBundle(BaseModel):
    query: str
    memories: list[MemoryRecord] = Field(default_factory=list)
    unavailable_reason: str | None = None
    bank_id: str = "tiffinly-reasons"
    budget: str = "mid"
    latency_ms: int | None = None


class ClaimCitation(BaseModel):
    claim: str
    memory_id: str
    kind: str = "evidence"  # origin | incident | decision | expiry | contradiction | evidence


class HistorianOutput(BaseModel):
    rule_summary: str
    reason_found: bool = False
    timeline_claims: list[ClaimCitation] = Field(default_factory=list)
    missing_info: list[str] = Field(default_factory=list)
    who_to_ask: list[str] = Field(default_factory=list)
    plain_summary: str = ""


class ChallengerOutput(BaseModel):
    proposed_verdict: Verdict = Verdict.ASK_SOMEONE
    reason_memory_ids: list[str] = Field(default_factory=list)
    expiry_memory_ids: list[str] = Field(default_factory=list)
    contradiction_memory_ids: list[str] = Field(default_factory=list)
    claims: list[ClaimCitation] = Field(default_factory=list)
    challenges: list[str] = Field(default_factory=list)
    missing_info: list[str] = Field(default_factory=list)
    who_to_ask: list[str] = Field(default_factory=list)
    plain_summary: str = ""


class VerifiedVerdict(BaseModel):
    verdict: Verdict | None = Verdict.ASK_SOMEONE
    verdict_withheld_reason: str | None = None
    reason_memory_ids: list[str] = Field(default_factory=list)
    expiry_memory_ids: list[str] = Field(default_factory=list)
    contradiction_memory_ids: list[str] = Field(default_factory=list)
    valid_claims: list[ClaimCitation] = Field(default_factory=list)
    rejected_invented_ids: list[str] = Field(default_factory=list)
    what_was_found: str = ""
    what_is_missing: list[str] = Field(default_factory=list)
    who_to_ask: list[str] = Field(default_factory=list)
    fray_at_memory_id: str | None = None
    guardrail_notes: list[str] = Field(default_factory=list)
