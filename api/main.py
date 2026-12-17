"""FastAPI application for Why Is This Here?"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

from api.service import CaseService

app = FastAPI(title="Why Is This Here?", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

_service: CaseService | None = None


def get_service() -> CaseService:
    global _service
    if _service is None:
        _service = CaseService()
    return _service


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
    svc = get_service()
    hindsight_health = svc.memory_store.health_check()
    return {
        "ok": True,
        "hindsight": hindsight_health,
        "model": os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b"),
        "band_dispatch_mode": os.environ.get("BAND_DISPATCH_MODE", "websocket"),
    }


@app.get("/api/rules")
def list_rules() -> dict:
    return {"rules": get_service().db.list_rules()}


@app.get("/api/suggest")
def suggest_rules(q: str = Query(..., min_length=1)) -> dict:
    return {"suggestions": get_service().db.suggest_rules(q)}


@app.post("/api/cases")
def create_case(body: SubmitCaseRequest) -> dict:
    try:
        return get_service().submit_case(
            question=body.question,
            client_request_id=body.client_request_id,
            include_no_memory=body.include_no_memory,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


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
