# Why Is This Here?

> **"It remembers why, and it notices when why has expired."**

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
- **Teaching loop & superseding corrections:** When memory returns `Ask someone`, recording the missing reason retains a new decision note in Hindsight and immediately re-runs the question. Mistaken human decisions retain a superseding correction without erasing history.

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
- `tests/` — Verdict rule, API, Band stall, teaching-path, and failure-matrix tests.

## Local Setup

1. **Python environment (3.11+)**
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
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
   ```

6. **Run tests**
   ```bash
   pytest -v
   ```

## Known Limitations
- **Three Band identities required:** Local WebSocket mode (`BAND_DISPATCH_MODE=websocket`) requires three distinct remote agents registered in `app.band.ai/agents` and `agents.runner` running.
- **Groq free-tier rate limits:** `openai/gpt-oss-120b` free tier is ~8,000 TPM / 10 RPM / 100 RPD. Calls are capped (`max_completion_tokens=600`, `reasoning_effort="low"`) and sequential during Memory Switch comparison, with an optional response cache (`GROQ_CACHE_ENABLED=1`).
- **Serverless SQLite on Vercel:** When deployed to Vercel (`VERCEL=1`), SQLite persists in ephemeral `/tmp/why_is_this_here.db` per instance while durable memory lives in Hindsight Cloud.
- **Synthetic dataset:** Tiffinly is a fictional company created for demonstration purposes.
