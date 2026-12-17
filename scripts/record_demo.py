"""Record real 1920x1080 footage of the live Why Is This Here? app for the 90s demo video.

Follows Section 12:
1. Beat 1 (Memory OFF vs Memory ON Keep): 30s payment retry delay + double-charge knot source.
2. Beat 2 (Friday rule fraying + Safe to remove + Human Approve): Meridian FinServe.
3. Beat 3 (Vendor approval Ask someone -> Live Teaching -> Re-ask): Annapurna Dairy.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.band_config import BandConfigurationError, load_band_team_config

CLIPS_DIR = ROOT / "video" / "public" / "clips"
RAW_DIR = CLIPS_DIR / "raw"
BASE_URL = "http://127.0.0.1:8000"


def _wait_for_server(timeout_s: float = 20.0) -> None:
    import httpx

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            r = httpx.get(f"{BASE_URL}/api/health", timeout=2.0)
            if r.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.5)
    raise RuntimeError("FastAPI server did not become healthy within 20s.")


def _transcode_webm_to_mp4(webm_path: Path, mp4_path: Path) -> float:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(webm_path),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "30",
            "-an",
            str(mp4_path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(mp4_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return float(probe.stdout.strip())


def record_all(beat3_only: bool = False) -> None:
    load_dotenv(ROOT / ".env")
    try:
        load_band_team_config()
    except BandConfigurationError as exc:
        print(f"[Record Demo] BLOCKED: {exc}", file=sys.stderr)
        sys.exit(2)

    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    if not beat3_only:
        if RAW_DIR.exists():
            shutil.rmtree(RAW_DIR)
        RAW_DIR.mkdir(parents=True, exist_ok=True)
    else:
        b3_dir = RAW_DIR / "beat3"
        if b3_dir.exists():
            shutil.rmtree(b3_dir)
        b3_dir.mkdir(parents=True, exist_ok=True)

    python_exe = str(ROOT / ".venv" / "Scripts" / "python.exe")
    env = os.environ.copy()
    env.setdefault("BAND_DISPATCH_MODE", "websocket")

    runner_proc = subprocess.Popen([python_exe, "-m", "agents.runner"], cwd=str(ROOT), env=env)
    server_proc = subprocess.Popen(
        [python_exe, "-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=str(ROOT),
        env=env,
    )

    try:
        _wait_for_server()
        time.sleep(3.0)  # Let Band WebSocket workers connect

        v1_path = next((RAW_DIR / "beat1").glob("*.webm"), None)
        v2_path = next((RAW_DIR / "beat2").glob("*.webm"), None)

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)

            if not beat3_only:
                # --- Beat 1: Memory OFF vs Memory ON Keep (R1) ---
                ctx1 = browser.new_context(
                    viewport={"width": 1920, "height": 1080},
                    record_video_dir=str(RAW_DIR / "beat1"),
                    record_video_size={"width": 1920, "height": 1080},
                )
                page = ctx1.new_page()
                page.goto(BASE_URL, wait_until="networkidle")
                page.wait_for_timeout(1200)
                page.get_by_role("button", name="Memory comparison:").click()
                page.wait_for_timeout(600)
                page.get_by_role("button", name="R1").click()
                page.wait_for_selector(".verdict-tag", timeout=60000)
                page.wait_for_timeout(1500)
                first_knot = page.locator(".knot-btn").first
                first_knot.click()
                page.wait_for_timeout(2500)
                v1_path = Path(page.video.path())
                ctx1.close()

                # --- Beat 2: Friday dispatch frays -> Safe to remove -> Human approves (R2) ---
                ctx2 = browser.new_context(
                    viewport={"width": 1920, "height": 1080},
                    record_video_dir=str(RAW_DIR / "beat2"),
                    record_video_size={"width": 1920, "height": 1080},
                )
                page = ctx2.new_page()
                page.goto(BASE_URL, wait_until="networkidle")
                page.wait_for_timeout(800)
                page.get_by_role("button", name="R2").click()
                page.wait_for_selector(".verdict-tag", timeout=60000)
                page.wait_for_timeout(1800)
                page.locator(".fray-callout").first.scroll_into_view_if_needed()
                page.wait_for_timeout(1200)
                page.get_by_placeholder("Your name (required)").fill("Meera Krishnan")
                page.get_by_placeholder("One-line reason for this decision").fill(
                    "Confirmed Meridian Tower-B Friday desk open; removing skip filter."
                )
                page.get_by_role("button", name="Approve verdict").click()
                page.wait_for_selector(".decision-row", timeout=20000)
                page.wait_for_timeout(2000)
                v2_path = Path(page.video.path())
                ctx2.close()

            # --- Beat 3: Vendor approval Ask someone -> Teach live -> Re-ask (R3) ---
            ctx3 = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                record_video_dir=str(RAW_DIR / "beat3"),
                record_video_size={"width": 1920, "height": 1080},
            )
            page = ctx3.new_page()
            page.goto(BASE_URL, wait_until="networkidle")
            page.wait_for_timeout(800)
            page.get_by_role("button", name="R3").click()
            page.wait_for_selector(".verdict-tag", timeout=60000)
            page.wait_for_timeout(1800)
            page.get_by_placeholder("Your name (e.g. Priya Nair)").fill("Priya Nair")
            page.get_by_placeholder("Source ID (optional, e.g. DEC-201)").fill("DEC-201")
            page.get_by_placeholder("Why does this rule exist (or why has that reason ended)?").fill(
                "Annapurna Dairy invoices above ₹50,000 require second finance sign-off after the 2024 duplicate-billing audit."
            )
            page.get_by_role("button", name="Record reason & re-ask").click()
            page.wait_for_selector(".verdict-keep", timeout=90000)
            page.wait_for_timeout(3000)
            v3_path = Path(page.video.path())
            ctx3.close()
            browser.close()

        for name, raw_p in [
            ("beat1_memory_off_keep.mp4", v1_path),
            ("beat2_friday_fray_approve.mp4", v2_path),
            ("beat3_vendor_teach_rerun.mp4", v3_path),
        ]:
            assert raw_p is not None and raw_p.exists(), f"Missing raw video for {name}"
            out_mp4 = CLIPS_DIR / name
            dur = _transcode_webm_to_mp4(raw_p, out_mp4)
            print(f"[Clip] {out_mp4.name}: {dur:.2f}s")

    finally:
        server_proc.terminate()
        runner_proc.terminate()
        server_proc.wait(timeout=5)
        runner_proc.wait(timeout=5)


if __name__ == "__main__":
    record_all(beat3_only="--beat3-only" in sys.argv)
