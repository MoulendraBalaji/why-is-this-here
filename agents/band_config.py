"""Configuration loader for the three Band identities (Intake, Historian, Challenger)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent


class BandConfigurationError(RuntimeError):
    """Raised when the three required Band agent credentials are incomplete."""


class BandIdentity(BaseModel):
    role: Literal["intake", "historian", "challenger"]
    agent_id: str
    api_key: str
    handle: str = ""


class BandTeamConfig(BaseModel):
    intake: BandIdentity
    historian: BandIdentity
    challenger: BandIdentity
    rest_url: str = "https://app.band.ai"
    ws_url: str = "wss://app.band.ai/api/v1/socket/websocket"


def load_band_team_config(config_path: Path | None = None) -> BandTeamConfig:
    path = config_path or (ROOT / "agent_config.yaml")
    yaml_agents: dict[str, dict[str, str]] = {}
    if path.exists():
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if isinstance(raw, dict) and isinstance(raw.get("agents"), dict):
            yaml_agents = raw["agents"]

    def _resolve(role: Literal["intake", "historian", "challenger"]) -> BandIdentity:
        prefix = f"BAND_{role.upper()}"
        entry = yaml_agents.get(role, {}) if isinstance(yaml_agents.get(role), dict) else {}
        agent_id = (os.environ.get(f"{prefix}_AGENT_ID") or entry.get("agent_id") or "").strip()
        api_key = (os.environ.get(f"{prefix}_API_KEY") or entry.get("api_key") or "").strip()
        handle = (os.environ.get(f"{prefix}_HANDLE") or entry.get("handle") or "").strip()

        if not agent_id or not api_key:
            raise BandConfigurationError(
                f"Missing Band credentials for '{role}'. Set {prefix}_AGENT_ID and {prefix}_API_KEY "
                f"in .env or add '{role}' to agent_config.yaml."
            )
        return BandIdentity(role=role, agent_id=agent_id, api_key=api_key, handle=handle)

    return BandTeamConfig(
        intake=_resolve("intake"),
        historian=_resolve("historian"),
        challenger=_resolve("challenger"),
        rest_url=(os.environ.get("BAND_REST_URL") or "https://app.band.ai").strip(),
        ws_url=(os.environ.get("BAND_WS_URL") or "wss://app.band.ai/api/v1/socket/websocket").strip(),
    )
