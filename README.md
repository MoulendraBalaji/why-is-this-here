# Why Is This Here?

> **"It remembers why, and it notices when why has expired."**

**Live Deployment:** https://why-is-this-here-omega.vercel.app *(Note: on Vercel, SQLite lives in ephemeral `/tmp` per serverless instance, so follow-up actions like Approve, Teach, or Retry can return 404 after a cold start; the UI offers a one-click re-run. Hindsight memory itself stays persistent.)*  
**Repository:** https://github.com/MoulendraBalaji/why-is-this-here

An operations and engineering rule-inspection agent built for **HackwithHyderabad 4.0**. Before anyone deletes a mysterious rule, timeout, or business exception, **Why Is This Here?** recalls why it was created, checks whether that reason still holds, and records the human decision back into memory.

## Architecture

```mermaid
flowchart LR
  UI["React Inspection Tag UI (web/)"] --> API["FastAPI + SQLite (api/)"]
  API --> Intake["Band: Intake (no LLM)"]
  Intake -->|"@Historian"| Historian["Band: Historian (band-sdk)"]
  Historian -->|recall| Hindsight["Hindsight Cloud (hindsight-client)"]
  Historian -->|1 JSON call| Groq["Groq openai/gpt-oss-120b"]
  Historian -->|"@Challenger"| Challenger["Band: Challenger (band-sdk)"]
  Challenger -->|1 JSON call| Groq
  Challenger --> Guardrails["Code Verdict Guardrails (agents/verdict.py)"]
  Guardrails --> API
  API -->|"Approve / Override / Teach"| Hindsight
```

### How Hindsight Is Used
- **Bank:** `tiffinly-reasons` (seeded with 40 synthetic dated records over 18 months for **Tiffinly**, a fictional Hyderabad meal-subscription business).
- **Retain (`retain` / `retain_batch`):** Stores incident reports, error logs, chat excerpts, decision notes, vendor emails, human approvals/overrides, and newly taught reasons using stable `document_id`s, ISO timestamps, tags, and metadata (`rule_id`, `source_id`, `author`).
- **Recall (`recall` with `include_chunks=True`):** Retrieves relevant facts AND original source chunks so every knot on the vertical cord opens its verbatim source record.
- **Result-wise trace & usage ledger (`payload.hindsight`):** Every case surfaces the exact records returned by Hindsight (rank, relevance `score`, `source_id`, `document_id`, `latency_ms`, and whether each record was cited or context-only) alongside every `recall` / `retain` operation triggered during inspection, live teaching, and sign-off.
- **Optional rule biography (`reflect`):** Clicking **"Tell me the story"** calls `POST /api/cases/{id}/biography`, which uses Hindsight `reflect` to synthesise a plain-language narrative of why the rule exists and what changed. It is **never** used to decide the verdict — verdicts stay strictly deterministic and rule-based over cited `recall` records so an LLM summary can never invent a "Safe to remove" outcome.
- **Teaching loop & superseding corrections:** When memory returns `Ask someone`, recording the missing reason retains a new decision note in Hindsight, polls recall until indexed, and immediately re-runs the question. Mistaken human decisions retain a superseding correction without erasing history.

### Code-Enforced Verdict Guardrails (`agents/verdict.py`)
- **Keep:** A recorded reason exists (citing a recalled memory ID) and nothing shows it has ended. Age alone never expires a reason.
- **Safe to remove:** A recorded reason exists **AND** a later recorded fact shows that reason has ended. Both memory IDs must be cited from the current recall.
- **Ask someone:** Anything else — empty recall, weak match, contradicting records, Hindsight unavailable (`402`/network), unparseable JSON after one repair attempt, or rejected invented memory IDs.
- **Groq 429:** Honours `Retry-After` once, then displays recalled evidence without issuing a verdict.
- **Band stall (30s):** Reports which agent (`Historian` or `Challenger`) stalled and offers retry; never fakes a handoff.

## Folder Structure

- `agents/` — Band config, custom `SimpleAdapter` workers (`HistorianAdapter`, `ChallengerAdapter`), `BandRoomCoordinator` (`Intake`), Groq JSON client, and deterministic verdict rules.
- `api/` — FastAPI app (`api/main.py`, `api/index.py`), SQLite state (`api/db.py`), and case orchestration (`api/service.py`).
- `memory/` — Single Hindsight Cloud wrapper (`memory/hindsight_store.py`) and Pydantic domain models (`memory/models.py`).
- `data/` — Synthetic Tiffinly 40-record dataset and idempotent `seed` / `reset` CLI (`data/tiffinly_seed.py`).
- `web/` — React + Vite + plain CSS inspection-tag UI.
- `tests/` — Verdict rule, API, Band stall, teaching-path, CI check, biography, and failure-matrix tests.
- `scripts/why_check.py` — Standard-library CI guard script (`0` Safe to remove, `1` Keep, `2` Ask someone, `3` error/timeout).
- `docs/integration.md` — Example GitHub Actions workflow using `scripts/why_check.py` (unverified example).
- `docs/screenshots/` — UI captures across desktop (`1440px`), tablet (`1024px`), and mobile (`390px`) for all key states.

## Interface Captures

> Screenshots were captured in fixture mode (canned data), not from a live run.

- Home screen (`1440px` / `1024px` / `390px`): [`home-1440.png`](docs/screenshots/home-1440.png), [`home-1024.png`](docs/screenshots/home-1024.png), [`home-390.png`](docs/screenshots/home-390.png)
- Verdict **Keep** with side-by-side no-memory comparison & expanded source: [`keep-1440.png`](docs/screenshots/keep-1440.png), [`keep-1024.png`](docs/screenshots/keep-1024.png), [`keep-390.png`](docs/screenshots/keep-390.png)
- Verdict **Safe to remove** with frayed cord: [`remove-1440.png`](docs/screenshots/remove-1440.png), [`remove-390.png`](docs/screenshots/remove-390.png)
- Verdict **Ask someone** & live learning moment: [`ask-1440.png`](docs/screenshots/ask-1440.png), [`ask-390.png`](docs/screenshots/ask-390.png), [`taught-1440.png`](docs/screenshots/taught-1440.png)
- Failure & recovery states: [`stalled-1440.png`](docs/screenshots/stalled-1440.png), [`error-1440.png`](docs/screenshots/error-1440.png), [`offline-1440.png`](docs/screenshots/offline-1440.png)

## Local Setup

1. **Python environment (3.11+)**
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt -r requirements-dev.txt
   ```

2. **Environment & Band agent credentials**
   - Copy `.env.example` to `.env` and fill in `HINDSIGHT_BASE_URL`, `HINDSIGHT_API_KEY`, `GROQ_API_KEY`, and the 3 Band agent IDs/keys (`Intake`, `Historian`, `Challenger` from `https://app.band.ai/agents`), or copy `agent_config.example.yaml` to `agent_config.yaml`.

3. **Seed Hindsight memory**
   ```bash
   python -m data.tiffinly_seed seed
   # To wipe and re-seed:
   python -m data.tiffinly_seed reset
   ```

4. **Run the Band agent workers**
   ```bash
   python -m agents.runner
   ```

5. **Run FastAPI & Vite**
   ```bash
   uvicorn api.main:app --reload --port 8000
   # In a second terminal:
   cd web && npm install && npm run dev
   # For UI work without spending API quota (uses canned cases in web/src/fixtures.js):
   VITE_USE_FIXTURES=1 npm run dev
   ```

6. **Run tests & build**
   ```bash
   pytest -q
   node --test web/src/api.test.mjs
   cd web && npm run build
   ```

7. **Record & render the 1920x1080 demo video**
   ```bash
   python scripts/record_demo.py
   cd video && npx remotion render src/index.ts DemoVideo out/why-is-this-here-demo.mp4
   ```

## Band Dispatch Modes
- **`websocket` (recommended for live demo & local run):** `python -m agents.runner` keeps two separate persistent `band-sdk` agent processes (`Historian` and `Challenger`) online over WebSockets. `Intake` opens a Band room and mentions `@Historian`; `Historian` recalls Hindsight and mentions `@Challenger`; if either worker goes offline, the handoff stalls at 30s and never fakes a completion.
- **`serverless` (Vercel):** `Intake`, `Historian`, and `Challenger` run inside the same API request using their three distinct Band credentials and post each step into the real Band room over REST. This has weaker process isolation than separate live WebSocket workers and is surfaced in the header status indicator.

## Who This Is For and Why They Would Pay
- **Engineering teams inheriting legacy config:** timeouts, retry backoffs, feature flags, and rate limits whose original authors have moved on.
- **Finance and operations leads:** exception rules for billing, vendor approvals, fulfillment cutoffs, and client-specific SLAs where removing the wrong rule triggers real rework or duplicate charges.
- **Onboarding and audits:** new teammates and reviewers need dated source evidence and a human sign-off trail explaining *why* a guardrail exists and *who* approved changing it.

## Adoption Path
1. **Export decision records (included):** client-side Markdown export (**Download decision record** and **Copy as PR comment**) attaches the verdict, evidence timeline, missing info, and human sign-off to pull requests or change tickets — even after a serverless cold start.
2. **Run a CI check (included as script + example):** [`scripts/why_check.py`](scripts/why_check.py) checks a rule question from CI with standard exit codes; see [`docs/integration.md`](docs/integration.md) for an unverified GitHub Actions example.
3. **Connect real systems later:** replace the synthetic dataset with read-only ingestion from existing incident postmortems, ticket systems, and change-management logs.

## Known Limitations
- **Depends on recorded reasons:** If nobody ever wrote down why a rule was created, memory cannot invent it — the app returns **Ask someone** until a human records the reason.
- **Synthetic dataset:** Tiffinly is a fictional company created for demonstration purposes and is clearly labelled as synthetic in memory and UI.
- **Advisory only:** The app never edits production config, flags, or external systems; it only recalls evidence, evaluates expiry, and records human decisions.
- **Persistent single-process requirement for live demos:** Locally, SQLite persists cases and decisions in `data/app.db`. When deployed on Vercel (`VERCEL=1`), SQLite lives in ephemeral `/tmp/why_is_this_here.db` per serverless instance, so `decide`, `teach`, and `retry` can return 404 after a cold start. Run the live demo on a single persistent process (`uvicorn api.main:app` + `python -m agents.runner`).
- **Three Band identities required:** Live Band rooms require three distinct remote agents registered in `app.band.ai/agents`.
- **Groq free-tier rate limits:** `openai/gpt-oss-120b` free tier is ~8,000 TPM / 10 RPM / 100 RPD. Calls are capped (`max_completion_tokens=600`, `reasoning_effort="low"`) and sequential during Memory Switch comparison, with an optional response cache (`GROQ_CACHE_ENABLED=1`).
