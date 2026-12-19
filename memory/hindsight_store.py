"""Single module wrapping Hindsight Cloud for retaining and recalling rule history."""

from __future__ import annotations

import inspect
import logging
import os
import time
from typing import Any

from hindsight_client import Hindsight

from memory.models import MemoryRecord, RecallBundle, RetainRecordInput

logger = logging.getLogger(__name__)


class HindsightServiceError(RuntimeError):
    """Raised when Hindsight cannot serve a memory operation."""


class HindsightQuotaError(HindsightServiceError):
    """Raised when Hindsight returns HTTP 402 / quota exhausted."""


def _is_quota_error(exc: Exception) -> bool:
    text = str(exc).lower()
    status = getattr(exc, "status", None) or getattr(exc, "status_code", None)
    return status == 402 or "402" in text or "payment required" in text or "out of credit" in text or "quota" in text


class HindsightMemoryStore:
    """Thin, typed wrapper around ``hindsight_client.Hindsight``."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        bank_id: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.base_url = (base_url or os.environ.get("HINDSIGHT_BASE_URL") or "https://api.hindsight.ai").strip()
        self.api_key = (api_key or os.environ.get("HINDSIGHT_API_KEY") or "").strip()
        self.bank_id = (bank_id or os.environ.get("HINDSIGHT_BANK_ID") or "tiffinly-reasons").strip()
        self.timeout = timeout

    def _client(self) -> Hindsight:
        if not self.api_key:
            raise HindsightServiceError("HINDSIGHT_API_KEY is not configured")
        return Hindsight(base_url=self.base_url, api_key=self.api_key, timeout=self.timeout)

    def ensure_bank(self, name: str = "Tiffinly rule history") -> None:
        client = self._client()
        try:
            client.create_bank(
                bank_id=self.bank_id,
                name=name,
                mission=(
                    "Preserve dated reasons why operational rules exist, incidents that caused them, "
                    "human approvals/overrides, and facts showing when a reason has expired."
                ),
            )
        except Exception as exc:
            if _is_quota_error(exc):
                raise HindsightQuotaError("Memory unavailable: Hindsight credits exhausted (402)") from exc
            raise HindsightServiceError(f"Memory unavailable: {exc}") from exc
        finally:
            client.close()

    def reset_bank(self, name: str = "Tiffinly rule history") -> None:
        client = self._client()
        try:
            try:
                client.delete_bank(bank_id=self.bank_id)
            except Exception as exc:
                logger.info("delete_bank(%s) ignored during reset: %s", self.bank_id, exc)
            client.create_bank(
                bank_id=self.bank_id,
                name=name,
                mission=(
                    "Preserve dated reasons why operational rules exist, incidents that caused them, "
                    "human approvals/overrides, and facts showing when a reason has expired."
                ),
            )
        except Exception as exc:
            if _is_quota_error(exc):
                raise HindsightQuotaError("Memory unavailable: Hindsight credits exhausted (402)") from exc
            raise HindsightServiceError(f"Memory unavailable during reset: {exc}") from exc
        finally:
            client.close()

    def retain_record(self, record: RetainRecordInput) -> dict[str, Any]:
        client = self._client()
        meta = dict(record.metadata)
        meta.setdefault("source_id", record.source_id)
        meta.setdefault("author", record.author)
        if record.rule_id:
            meta.setdefault("rule_id", record.rule_id)

        try:
            resp = client.retain(
                bank_id=self.bank_id,
                content=record.content,
                context=record.context,
                timestamp=record.timestamp,
                document_id=record.document_id,
                metadata=meta,
                tags=record.tags or None,
                update_mode="replace",
            )
            return {
                "success": bool(getattr(resp, "success", True)),
                "bank_id": self.bank_id,
                "document_id": record.document_id,
                "items_count": getattr(resp, "items_count", 1),
            }
        except Exception as exc:
            if _is_quota_error(exc):
                raise HindsightQuotaError("Memory unavailable: Hindsight credits exhausted (402)") from exc
            raise HindsightServiceError(f"Memory unavailable during retain: {exc}") from exc
        finally:
            client.close()

    def retain_records_batch(self, records: list[RetainRecordInput], batch_size: int = 10) -> int:
        client = self._client()
        total = 0
        try:
            for idx in range(0, len(records), batch_size):
                chunk = records[idx : idx + batch_size]
                items = []
                for rec in chunk:
                    meta = dict(rec.metadata)
                    meta.setdefault("source_id", rec.source_id)
                    meta.setdefault("author", rec.author)
                    if rec.rule_id:
                        meta.setdefault("rule_id", rec.rule_id)
                    items.append(
                        {
                            "content": rec.content,
                            "context": rec.context,
                            "timestamp": rec.timestamp,
                            "document_id": rec.document_id,
                            "metadata": meta,
                            "tags": rec.tags or [],
                        }
                    )
                resp = client.retain_batch(
                    bank_id=self.bank_id,
                    items=items,
                )
                total += getattr(resp, "items_count", len(chunk))
            return total
        except Exception as exc:
            if _is_quota_error(exc):
                raise HindsightQuotaError("Memory unavailable: Hindsight credits exhausted (402)") from exc
            raise HindsightServiceError(f"Memory unavailable during batch retain: {exc}") from exc
        finally:
            client.close()

    def recall_evidence(
        self,
        query: str,
        *,
        budget: str = "mid",
        tags: list[str] | None = None,
        limit: int = 12,
    ) -> RecallBundle:
        client = self._client()
        t0 = time.monotonic()
        try:
            res = client.recall(
                bank_id=self.bank_id,
                query=query,
                budget=budget,
                max_tokens=3000,
                include_chunks=True,
                tags=tags,
                tags_match="any" if tags else "any",
            )
            chunks = res.chunks or {}
            memories: list[MemoryRecord] = []
            seen_ids: set[str] = set()
            for item in res.results or []:
                if not item.id or item.id in seen_ids:
                    continue
                seen_ids.add(item.id)
                meta = dict(item.metadata or {})
                chunk = chunks.get(item.chunk_id) if item.chunk_id else None
                source_text = chunk.text if chunk and getattr(chunk, "text", None) else item.text
                score = 0.0
                if item.scores is not None and getattr(item.scores, "final", None) is not None:
                    score = float(item.scores.final)
                memories.append(
                    MemoryRecord(
                        id=item.id,
                        text=item.text,
                        source_text=source_text,
                        context=item.context or "",
                        occurred_at=item.occurred_start or item.mentioned_at or "",
                        mentioned_at=item.mentioned_at or "",
                        document_id=item.document_id,
                        source_id=meta.get("source_id"),
                        rule_id=meta.get("rule_id"),
                        author=meta.get("author"),
                        tags=list(item.tags or []),
                        score=score,
                        metadata=meta,
                    )
                )
                if len(memories) >= limit:
                    break

            memories.sort(key=lambda m: (m.occurred_at or "9999", m.id))
            return RecallBundle(
                query=query,
                memories=memories,
                bank_id=self.bank_id,
                budget=budget,
                latency_ms=int((time.monotonic() - t0) * 1000),
            )
        except Exception as exc:
            if _is_quota_error(exc):
                raise HindsightQuotaError("Memory unavailable: Hindsight credits exhausted (402)") from exc
            raise HindsightServiceError(f"Memory unavailable during recall: {exc}") from exc
        finally:
            client.close()

    def reflect_rule_story(
        self,
        query: str,
        *,
        budget: str = "mid",
        max_tokens: int = 900,
    ) -> dict[str, Any]:
        """Synthesise an optional narrative biography for a rule via Hindsight reflect.

        Never used to determine verdicts. Fails soft on empty results and returns
        clear service errors on timeouts or quota failures.
        """
        client = self._client()
        t0 = time.monotonic()
        try:
            kwargs: dict[str, Any] = {
                "bank_id": self.bank_id,
                "query": query,
                "budget": budget,
                "max_tokens": max_tokens,
            }
            try:
                sig = inspect.signature(client.reflect)
                if "include_facts" in sig.parameters:
                    kwargs["include_facts"] = True
            except (TypeError, ValueError):
                pass

            resp = client.reflect(**kwargs)
            raw_text = (getattr(resp, "text", None) or "").strip()
            based_on = self._extract_reflect_sources(resp)
            latency_ms = int((time.monotonic() - t0) * 1000)

            if not raw_text:
                return {
                    "ok": False,
                    "empty": True,
                    "bank_id": self.bank_id,
                    "text": "",
                    "based_on": based_on,
                    "latency_ms": latency_ms,
                    "error": "Hindsight returned no narrative for this rule yet.",
                }
            return {
                "ok": True,
                "empty": False,
                "bank_id": self.bank_id,
                "text": raw_text,
                "based_on": based_on,
                "latency_ms": latency_ms,
                "error": None,
            }
        except Exception as exc:
            if _is_quota_error(exc):
                raise HindsightQuotaError("Memory unavailable: Hindsight credits exhausted (402)") from exc
            if isinstance(exc, TimeoutError) or "timeout" in str(exc).lower():
                raise HindsightServiceError("Memory unavailable: Hindsight reflect timed out") from exc
            raise HindsightServiceError(f"Memory unavailable during reflect: {exc}") from exc
        finally:
            client.close()

    @staticmethod
    def _extract_reflect_sources(resp: Any) -> list[dict[str, Any]]:
        sources: list[dict[str, Any]] = []
        raw_based_on = getattr(resp, "based_on", None) or getattr(resp, "facts", None)
        if raw_based_on is None:
            return sources

        items: list[Any] = []
        if isinstance(raw_based_on, dict):
            for key in ("memories", "facts", "observations", "mental_models"):
                val = raw_based_on.get(key)
                if isinstance(val, list):
                    items.extend(val)
        elif isinstance(raw_based_on, list):
            items = list(raw_based_on)
        else:
            for attr in ("memories", "facts", "observations", "mental_models"):
                val = getattr(raw_based_on, attr, None)
                if isinstance(val, list):
                    items.extend(val)

        seen: set[str] = set()
        for item in items:
            if isinstance(item, dict):
                item_id = str(item.get("id") or item.get("memory_id") or "")
                text = str(item.get("text") or item.get("content") or "").strip()
                meta = item.get("metadata") or {}
                ctx = str(item.get("context") or item.get("type") or "")
                occurred = str(item.get("occurred_start") or item.get("occurred_at") or "")
            else:
                item_id = str(getattr(item, "id", "") or getattr(item, "memory_id", "") or "")
                text = str(getattr(item, "text", "") or getattr(item, "content", "") or "").strip()
                meta = dict(getattr(item, "metadata", None) or {})
                ctx = str(getattr(item, "context", "") or getattr(item, "type", "") or "")
                occurred = str(
                    getattr(item, "occurred_start", "") or getattr(item, "occurred_at", "") or ""
                )
            dedup_key = item_id or text[:80]
            if not dedup_key or dedup_key in seen:
                continue
            seen.add(dedup_key)
            sources.append(
                {
                    "id": item_id or None,
                    "source_id": meta.get("source_id") if isinstance(meta, dict) else None,
                    "text": text[:280],
                    "context": ctx,
                    "occurred_at": occurred,
                }
            )
            if len(sources) >= 12:
                break
        return sources

    def health_check(self) -> dict[str, Any]:
        client = self._client()
        try:
            ver = client.get_version()
            return {"ok": True, "api_version": ver.api_version, "bank_id": self.bank_id}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "bank_id": self.bank_id}
        finally:
            client.close()
