"""Run Historian and Challenger Band agents concurrently over WebSockets."""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from band import configure_logging

from agents.band_agents import build_band_agents
from agents.band_config import BandConfigurationError


async def run_workers() -> None:
    load_dotenv(ROOT / ".env")
    configure_logging(level=logging.INFO)
    historian, challenger = build_band_agents()
    await asyncio.gather(
        historian.run(install_signal_handlers=False),
        challenger.run(install_signal_handlers=False),
    )


def main() -> int:
    try:
        asyncio.run(run_workers())
        return 0
    except BandConfigurationError as exc:
        print(f"[Band Runner] Configuration error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
