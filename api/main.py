"""FastAPI application for Why Is This Here?"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

logger = logging.getLogger("why_is_this_here.api")

from agents.band_config import BandConfigurationError, load_band_team_config
from api.service import CaseService, redact_secrets
from memory.hindsight_store import HindsightMemoryStore, HindsightServiceError


def parse_cors_origins() -> list[str]:
    raw = (os.environ.get("CORS_ALLOW_ORIGINS") or "").strip()
    if raw:
        return [origin.strip() for origin in raw.split(",") if origin.strip()]
    origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]
    vercel_url = (os.environ.get("VERCEL_URL") or "").strip()
    if vercel_url:
        origins.append(f"https://{vercel_url}")
    return origins


class ClientRateLimiter:
    """Sliding-window rate limiter + active-case lock per client key."""

    def __init__(self, max_requests: int = 8, window_seconds: float = 60.0) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._active_clients: set[str] = set()
        self._lock = threading.Lock()

    def acquire(self, client_key: str) -> None:
        now = time.monotonic()
        with self._lock:
            if client_key in self._active_clients:
                raise HTTPException(
                    status_code=429,
                    detail="A rule check is already running for your session. Please wait for it to finish.",
                    headers={"Retry-After": "3"},
                )
            q = self._hits[client_key]
            cutoff = now - self.window_seconds
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - q[0])))
                raise HTTPException(
                    status_code=429,
                    detail="Too many rule checks submitted in a short window. Please pause a few seconds.",
                    headers={"Retry-After": str(retry_after)},
                )
            q.append(now)
            self._active_clients.add(client_key)

    def release(self, client_key: str) -> None:
        with self._lock:
            self._active_clients.discard(client_key)


app = FastAPI(title="Why Is This Here?", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=parse_cors_origins(),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

_service: CaseService | None = None
_rate_limiter = ClientRateLimiter(
    max_requests=int(os.environ.get("RATE_LIMIT_MAX_CASES", "8")),
    window_seconds=float(os.environ.get("RATE_LIMIT_WINDOW_SECONDS", "60")),
)


def get_service() -> CaseService:
    global _service
    if _service is None:
        _service = CaseService()
    return _service


def _client_key(request: Request) -> str:
    cid = (request.headers.get("x-client-id") or "").strip()
    if cid:
        return f"cid:{cid[:64]}"
    fwd = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if fwd:
        return f"ip:{fwd}"
    return f"ip:{request.client.host if request.client else 'local'}"


class SubmitCaseRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=400)
    client_request_id: str | None = Field(default=None, max_length=120)
    include_no_memory: bool = False


class DecideCaseRequest(BaseModel):
    actor_name: str = Field(..., min_length=2, max_length=80)
    action: Literal["approve", "override", "correct"]
    reason: str = Field(..., min_length=3, max_length=400)
    override_verdict: Literal["Keep", "Safe to remove", "Ask someone"] | None = None
    supersedes_decision_id: str | None = None


class TeachCaseRequest(BaseModel):
    actor_name: str = Field(..., min_length=2, max_length=80)
    reason_text: str = Field(..., min_length=5, max_length=800)
    source_id: str | None = Field(default=None, max_length=40)


@app.get("/api/health")
def health() -> dict:
    # Hindsight check (never raises 500)
    t_h = time.monotonic()
    hindsight_status: dict
    try:
        store = _service.memory_store if _service is not None else HindsightMemoryStore()
        res = store.health_check()
        hindsight_status = {
            "ok": bool(res.get("ok")),
            "status": "up" if res.get("ok") else "down",
            "latency_ms": int((time.monotonic() - t_h) * 1000),
            "bank_id": res.get("bank_id"),
            "api_version": res.get("api_version"),
        }
        if not res.get("ok") and res.get("error"):
            hindsight_status["error"] = redact_secrets(str(res["error"]))
    except HindsightServiceError as exc:
        logger.warning("Hindsight health check unconfigured: %s", redact_secrets(str(exc)))
        hindsight_status = {
            "ok": False,
            "status": "unconfigured",
            "latency_ms": int((time.monotonic() - t_h) * 1000),
            "error": "This service is not configured on the server.",
        }
    except Exception as exc:
        hindsight_status = {
            "ok": False,
            "status": "down",
            "latency_ms": int((time.monotonic() - t_h) * 1000),
            "error": redact_secrets(str(exc)),
        }

    # Model check
    t_m = time.monotonic()
    model_name = (os.environ.get("GROQ_MODEL") or "openai/gpt-oss-120b").strip()
    groq_ok = bool((os.environ.get("GROQ_API_KEY") or "").strip())
    model_status = {
        "ok": groq_ok,
        "status": "configured" if groq_ok else "unconfigured",
        "name": model_name,
        "latency_ms": int((time.monotonic() - t_m) * 1000),
    }

    # Band check
    t_b = time.monotonic()
    dispatch_mode = (os.environ.get("BAND_DISPATCH_MODE") or "websocket").strip().lower()
    try:
        load_band_team_config()
        band_status = {
            "ok": True,
            "status": "configured",
            "mode": dispatch_mode,
            "latency_ms": int((time.monotonic() - t_b) * 1000),
        }
    except BandConfigurationError as exc:
        logger.warning("Band health check unconfigured: %s", redact_secrets(str(exc)))
        band_status = {
            "ok": False,
            "status": "unconfigured",
            "mode": dispatch_mode,
            "latency_ms": int((time.monotonic() - t_b) * 1000),
            "error": "This service is not configured on the server.",
        }

    return {
        "ok": bool(hindsight_status["ok"] and model_status["ok"] and band_status["ok"]),
        "hindsight": hindsight_status,
        "model": model_status,
        "band": band_status,
        "band_dispatch_mode": dispatch_mode,
    }


@app.get("/api/rules")
def list_rules() -> dict:
    try:
        return {"rules": get_service().db.list_rules()}
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Rule store unavailable; verify database state and retry.",
        ) from exc


@app.get("/api/memory/stats")
def memory_stats() -> dict:
    try:
        return get_service().db.get_memory_stats()
    except Exception:
        return {
            "scope": "this session",
            "records_seeded": 0,
            "reasons_taught": 0,
            "decisions_recorded": 0,
            "cases_inspected": 0,
            "last_verdicts": {},
        }


@app.get("/api/suggest")
def suggest_rules(q: str = Query(..., min_length=1)) -> dict:
    return {"suggestions": get_service().db.suggest_rules(q)}


@app.post("/api/cases")
def create_case(request: Request, body: SubmitCaseRequest) -> dict:
    svc = get_service()
    if body.client_request_id:
        existing = svc.db.get_case_by_request_id(body.client_request_id)
        if existing is not None:
            return existing

    ckey = _client_key(request)
    _rate_limiter.acquire(ckey)
    is_serverless = bool(os.environ.get("VERCEL"))
    try:
        return svc.submit_case(
            question=body.question,
            client_request_id=body.client_request_id,
            include_no_memory=body.include_no_memory,
            run_in_background=not is_serverless,
            on_finish=lambda: _rate_limiter.release(ckey),
        )
    except ValueError as exc:
        _rate_limiter.release(ckey)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception:
        _rate_limiter.release(ckey)
        raise


@app.get("/api/cases/{case_id}")
def get_case(case_id: str) -> dict:
    case = get_service().db.get_case(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    return case


@app.post("/api/cases/{case_id}/retry")
def retry_case(case_id: str) -> dict:
    try:
        return get_service().retry_case(case_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/cases/{case_id}/no-memory")
def compare_no_memory(case_id: str) -> dict:
    try:
        return get_service().run_no_memory_comparison(case_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/cases/{case_id}/decide")
def decide_case(case_id: str, body: DecideCaseRequest) -> dict:
    try:
        return get_service().decide_case(
            case_id=case_id,
            actor_name=body.actor_name,
            action=body.action,
            reason=body.reason,
            override_verdict=body.override_verdict,
            supersedes_decision_id=body.supersedes_decision_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/cases/{case_id}/teach")
def teach_case(case_id: str, body: TeachCaseRequest) -> dict:
    try:
        return get_service().teach_missing_reason(
            case_id=case_id,
            actor_name=body.actor_name,
            reason_text=body.reason_text,
            source_id=body.source_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/cases/{case_id}/biography")
def rule_biography(case_id: str) -> dict:
    try:
        return get_service().generate_rule_biography(case_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# Serve built Vite static files when running locally outside Vercel
WEB_DIST = ROOT / "web" / "dist"
if WEB_DIST.exists():
    assets_dir = WEB_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> FileResponse:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = WEB_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(WEB_DIST / "index.html"))
