"""Groq JSON client with token caps, 429 retry-after handling, JSON repair, and dev cache."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
from typing import Any, TypeVar

from groq import BadRequestError, Groq, RateLimitError
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

MAX_INPUT_CHARS = 9500  # ~2,400 tokens
MAX_OUTPUT_TOKENS = 600


class GroqServiceError(RuntimeError):
    """Base error for Groq LLM failures."""


class GroqRateLimitError(GroqServiceError):
    """Raised when Groq rate limit (429) persists after one Retry-After retry."""


class GroqMalformedOutputError(GroqServiceError):
    """Raised when Groq returns invalid JSON even after one repair attempt."""


def _extract_json_text(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


def _retry_after_seconds(exc: RateLimitError) -> float:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None) if response is not None else None
    if headers:
        raw = headers.get("retry-after") or headers.get("Retry-After")
        if raw:
            try:
                return min(max(float(raw), 0.5), 12.0)
            except ValueError:
                pass
    return 2.0


class GroqJsonClient:
    """Rate-limit-safe JSON client for ``openai/gpt-oss-120b``."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        *,
        use_cache: bool | None = None,
    ) -> None:
        self.api_key = (api_key or os.environ.get("GROQ_API_KEY") or "").strip()
        self.model = (model or os.environ.get("GROQ_MODEL") or "openai/gpt-oss-120b").strip()
        if use_cache is None:
            self.use_cache = os.environ.get("GROQ_CACHE_ENABLED", "1") == "1"
        else:
            self.use_cache = use_cache
        self._cache: dict[str, dict[str, Any]] = {}
        self._client = Groq(api_key=self.api_key) if self.api_key else None

    def _require_client(self) -> Groq:
        if self._client is None:
            raise GroqServiceError("GROQ_API_KEY is not configured")
        return self._client

    def _call_raw(self, system_prompt: str, user_prompt: str, *, json_mode: bool = True) -> str:
        client = self._require_client()
        trimmed_user = user_prompt[:MAX_INPUT_CHARS]
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": trimmed_user},
            ],
            "max_completion_tokens": MAX_OUTPUT_TOKENS,
            "temperature": 0.0,
        }
        if "gpt-oss" in self.model:
            kwargs["reasoning_effort"] = "low"
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        for attempt in range(2):
            try:
                resp = client.chat.completions.create(**kwargs)
                return resp.choices[0].message.content or ""
            except RateLimitError as exc:
                if attempt == 0:
                    wait_s = _retry_after_seconds(exc)
                    logger.warning("Groq 429 received; honouring retry-after %.2fs (1 retry)", wait_s)
                    time.sleep(wait_s)
                    continue
                raise GroqRateLimitError(
                    "Groq rate limit (429) exceeded after retry-after backoff."
                ) from exc
            except BadRequestError as exc:
                if json_mode and "json_validate_failed" in str(exc):
                    logger.warning("Groq json_validate_failed; retrying without response_format for repair")
                    kwargs.pop("response_format", None)
                    resp = client.chat.completions.create(**kwargs)
                    return resp.choices[0].message.content or ""
                raise GroqServiceError(f"Groq request failed: {exc}") from exc
            except Exception as exc:
                raise GroqServiceError(f"Groq request failed: {exc}") from exc
        raise GroqServiceError("Groq request failed unexpectedly")

    def complete_json(
        self,
        *,
        stage: str,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        cache_key_extra: str = "",
    ) -> T:
        digest = hashlib.sha256(
            f"{stage}|{self.model}|{system_prompt}|{user_prompt}|{cache_key_extra}".encode("utf-8")
        ).hexdigest()
        if self.use_cache and digest in self._cache:
            return schema.model_validate(self._cache[digest])

        raw = self._call_raw(system_prompt, user_prompt, json_mode=True)
        last_err: Exception | None = None
        for repair_idx in range(2):
            try:
                parsed = json.loads(_extract_json_text(raw))
                validated = schema.model_validate(parsed)
                if self.use_cache:
                    self._cache[digest] = validated.model_dump(mode="json")
                return validated
            except (json.JSONDecodeError, ValidationError, TypeError) as exc:
                last_err = exc
                if repair_idx == 0:
                    logger.warning("Malformed JSON from %s (%s); attempting 1 repair", stage, exc)
                    repair_prompt = (
                        f"Your previous JSON output failed validation with error: {exc}\n"
                        f"Previous output:\n{raw[:1800]}\n\n"
                        f"Return ONLY a single valid JSON object matching schema {schema.__name__}."
                    )
                    raw = self._call_raw(system_prompt, repair_prompt, json_mode=True)
                    continue
        raise GroqMalformedOutputError(f"Unparseable JSON from {stage} after 1 repair: {last_err}")

    def answer_without_memory(self, question: str) -> str:
        """Honest baseline answer from the same model with recall turned off."""
        digest = hashlib.sha256(f"no_memory|{self.model}|{question}".encode("utf-8")).hexdigest()
        if self.use_cache and digest in self._cache:
            return str(self._cache[digest]["answer"])

        system_prompt = (
            "You are a senior software and operations engineer answering a colleague's question "
            "about removing an operational or code rule. You have NO access to company incident logs, "
            "emails, or decision history. Give an honest, practical, general engineering assessment "
            "in 3-4 concise sentences: note general risks, what you would want to check, and whether "
            "it generally sounds safe or risky without company context."
        )
        raw = self._call_raw(system_prompt, f"Question: {question}", json_mode=False).strip()
        if self.use_cache:
            self._cache[digest] = {"answer": raw}
        return raw
