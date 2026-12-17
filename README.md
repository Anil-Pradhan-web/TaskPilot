<p align="center">
  <img src="frontend/public/logo.svg" alt="TaskPilot logo" width="96" height="96" />
</p>

<h1 align="center">TaskPilot</h1>

<p align="center">
  <strong>Turn scattered engineering signals into a quality-checked, ranked, and scheduled backlog — deterministically, with zero LLM calls.</strong>
</p>

<p align="center">
  <a href="https://github.com/Anil-Pradhan-web/TaskPilot/actions/workflows/ci.yml"><img src="https://github.com/Anil-Pradhan-web/TaskPilot/actions/workflows/ci.yml/badge.svg" alt="TaskPilot CI"></a>
  <img src="https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square" alt="Python 3.13">
  <img src="https://img.shields.io/badge/FastAPI-0.128.0-009688?style=flat-square" alt="FastAPI 0.128.0">
  <img src="https://img.shields.io/badge/React-18-61DAFB?style=flat-square" alt="React 18">
  <img src="https://img.shields.io/badge/Node.js-20-339933?style=flat-square" alt="Node.js 20">
  <img src="https://img.shields.io/badge/SQLite-003B57?style=flat-square" alt="SQLite">
  <img src="https://img.shields.io/badge/LLM-zero%20calls-111827?style=flat-square" alt="Zero LLM calls">
</p>

<p align="center">
  <a href="#why-taskpilot">Why TaskPilot</a> ·
  <a href="#what-it-does">Features</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#pipeline-in-detail">Pipeline</a> ·
  <a href="#getting-started">Getting started</a> ·
  <a href="#api-reference">API</a> ·
  <a href="#testing--ci">Testing</a> ·
  <a href="#security--operations">Security</a>
</p>

---

## Why TaskPilot

Engineering work rarely arrives as a clean ticket. A pull request sits in GitHub, a teammate asks for help in Slack, a customer escalation lands in email, and a meeting note contains one actionable line. The real backlog is spread across those channels — with duplicates, missing owners, vague titles, and no shared priority order.

TaskPilot is a local-first workflow engine and web console that consolidates those inputs into one backlog:

1. **Capture** explicit tasks and implicit commitments from GitHub, Slack, email, calendar events, and meeting notes.
2. **Normalize and deduplicate** them into master tasks linked back to their source evidence.
3. **Audit completeness** and produce clarification questions for missing reproduction steps, environment, acceptance criteria, or ownership.
4. **Rank** work with a transparent weighted matrix and flag overloaded assignees.
5. **Plan** a capacity-aware day around fixed meetings and a reserved buffer.

### Deterministic by design

The analysis pipeline is **deterministic and zero-LLM**. `GET /health` reports `pipeline_mode: "deterministic"`, `llm_scope: "none"`, and `zero_llm: true`. There are no model dependencies in `backend/requirements.txt` and no model-client or prompt modules in the current tree. Grouping, quality scores, priority scores, and schedules are computed with rule engines, TF-IDF/entity matching, weighted formulas, and interval scheduling — so results are reproducible and every ranked task includes a readable rationale.

---

## What it does

| Capability | Implemented behavior |
|---|---|
| **Multi-source ingestion** | Loads bundled JSON datasets for `github`, `slack`, `email`, `calendar`, and `meetings`; accepts custom external events via API; fetches live GitHub issues/PRs from the GitHub REST API with an optional `GITHUB_TOKEN`. Events are keyed by `(source, source_id)` for idempotent ingestion. |
| **Explicit + hidden task extraction** | Extracts structured tasks from GitHub/Jira/incident/manual events plus rule-based hidden tasks from Slack, email, and meeting text using action-verb, severity, urgency, FYI, and deadline patterns. Assignees are resolved against `data/users.json`. |
| **Validation layer** | `TaskValidator` rejects short, noise, punctuation-only, and duplicate titles; normalizes urgency/status; clamps confidence and estimated hours; coerces `"none"`/`"null"` values to `None`. |
| **Cross-source fusion** | TF-IDF cosine similarity, title sequence/Jaccard matching, content overlap, and shared entity references (PR/Jira/incident/CVE IDs) cluster candidates into `MasterTask` records with evidence-linked `TaskContextLink` rows. |
| **Quality audit** | Seven-dimension 0–100 linting score with missing-info tags, up to three clarification questions, and an actionability state: `actionable`, `needs_info`, or `blocked`. |
| **Transparent prioritization** | Weighted seven-factor matrix plus blocker boost and vague-title/reporting-work multipliers. Generates a human-readable explanation and reason list, ranks active work ahead of done work, and flags overloaded developers. |
| **Daily and multi-day planning** | Generates a daily plan from `09:00`–`18:00` that protects calendar meetings, reserves buffer time, inserts recovery breaks, caps focus blocks at 2 h, and reports overflow. A separate endpoint performs multi-day deadline-aware bin packing at 8 h/day. |
| **Incident & Task Desk** | Deterministic chat endpoint: answers workspace questions (priorities, blocked work, quality gaps, statistics, schedule), finds related tasks with TF-IDF search, or injects an urgent task via `/inject ...` / structured form and re-runs the incremental pipeline. |
| **Web console** | Six-view React app with dark/light theme, global search, task filters, detail modals, quality gauge, priority rationale modal, planner calendar, incident form, pipeline polling, and text report export. |

---

## Architecture

```mermaid
flowchart TB
    subgraph UI["Frontend: React 18 + Vite 5"]
        WEB["Six workspace views<br/>Command Center · Task Directory · Task Health<br/>Priority Queue · Daily Planner · Incident Desk"]
        AXIOS["Axios client<br/>base URL + /api/v1<br/>optional X-API-Key header"]
        WEB --> AXIOS
    end

    subgraph API["FastAPI edge: app/main.py"]
        MW["HTTP middleware<br/>X-Request-ID · optional X-API-Key gate<br/>60 s sliding-window rate limits · CORS"]
        ROUTES["Routers: /api/v1/* and health"]
        ERR["Global exception handler<br/>generic 500 envelope"]
        MW --> ROUTES
        ERR -.-> ROUTES
    end

    AXIOS -->|HTTP/JSON| MW

    subgraph CORE["Deterministic workflow core: app/services"]
        ORCH["OrchestratorService<br/>WorkflowRun tracking<br/>atomic SAVEPOINT per run"]
        S1["1 · Ingestion"]
        S2["2 · Extraction + TaskValidator"]
        S3["3 · Fusion"]
        S4["4 · Quality"]
        S5["5 · Prioritization"]
        S6["6 · Planning"]
        ORCH --> S1 --> S2 --> S3 --> S4 --> S5 --> S6
    end

    ROUTES --> ORCH
    ROUTES --> S2
    ROUTES --> S3
    ROUTES --> S4
    ROUTES --> S5
    ROUTES --> S6

    subgraph INPUTS["Inputs"]
        JSON[("data/*.json<br/>bundled demo datasets")]
        GH["GitHub REST API v3<br/>optional token"]
        CUSTOM["Custom events<br/>Incident Desk injection"]
    end

    subgraph ALGO["Agents: backend/agents"]
        A2["ExtractionAgent<br/>rule-based NLP"]
        A3["FusionAgent<br/>TF-IDF + entity graph"]
        A4["QualityAgent<br/>7-dimension linter"]
        A5["PrioritizationAgent<br/>weighted matrix"]
        A6["PlanningAgent<br/>interval scheduler"]
    end

    JSON --> S1
    GH --> S1
    CUSTOM --> S1
    S2 -.-> A2
    S3 -.-> A3
    S4 -.-> A4
    S5 -.-> A5
    S6 -.-> A6

    subgraph STORE["SQLite via SQLAlchemy 2"]
        T1[("SourceEvent")]
        T2[("TaskCandidate")]
        T3[("MasterTask + TaskContextLink")]
        T4[("QualityReport")]
        T5[("PriorityScore")]
        T6[("DailyPlan + TimeSlot")]
        T7[("WorkflowRun")]
    end

    S1 --> T1
    S2 --> T1
    S2 --> T2
    S3 --> T2
    S3 --> T3
    S4 --> T3
    S4 --> T4
    S5 --> T4
    S5 --> T5
    S6 --> T5
    S6 --> T6
    ORCH --> T7
```

### Pipeline run lifecycle

The **Sync Tasks** button and `POST /api/v1/orchestrate/run` schedule the pipeline as a FastAPI background task and record progress in `WorkflowRun`. Stage writes execute inside a nested transaction (`SAVEPOINT`); if a stage fails, those writes are rolled back and the failed run is recorded.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI as React console
    participant API as FastAPI /api/v1
    participant BG as Background task
    participant OR as OrchestratorService
    participant DB as SQLite

    User->>UI: Click "Sync Tasks"
    UI->>API: POST /orchestrate/run
    API->>DB: create WorkflowRun(status=running)
    API-->>UI: { run_id, status: "running" }
    API->>BG: schedule run_pipeline_task(run_id)
    BG->>OR: run_full_pipeline(existing_run_id=run_id)
    loop ingestion → extraction → fusion → quality → prioritization → planning
        OR->>DB: stage writes inside SAVEPOINT
    end
    OR->>DB: commit run status=completed
    Note over OR,DB: On stage failure, stage writes roll back and run status=failed
    UI->>API: GET /orchestrate/latest (polled every 4 s)
    API-->>UI: latest_run + aggregate metrics
```

---

## Pipeline in detail

| # | Stage | Input → output | Deterministic method |
|---|---|---|---|
| 1 | **Ingestion** | Bundled JSON, custom events, or GitHub issues/PRs → `SourceEvent` | Normalizes source-specific fields; deduplicates by `(source, source_id)`; falls back to a SHA-256-derived ID when no ID exists; a full pipeline run calls ingestion with `clear=True`. |
| 2 | **Extraction** | `SourceEvent` → `TaskCandidate` (explicit or hidden) | Structured extraction for GitHub/Jira/incident/manual/explicit events; rule-based extraction for Slack, email, and meetings using action verbs, keywords, FYI filters, urgency/severity lexicons, and deadline parsing; hidden extraction runs in a 4-worker `ThreadPoolExecutor`. |
| 3 | **Fusion** | Candidates → `MasterTask` + `TaskContextLink` | TF-IDF cosine built over the candidate corpus, blended with title sequence/Jaccard, content Jaccard/overlap, and shared artifact entities; assignee/deadline mismatches raise the duplicate threshold and apply confidence penalties. |
| 4 | **Quality** | `MasterTask` → `QualityReport` | Seven independent 0–100 checks averaged into an overall score; missing fields and clarification questions are generated from low-scoring dimensions. |
| 5 | **Prioritization** | Tasks + quality scores → `PriorityScore` | Weighted factor matrix, blocker boost, vague-title and reporting-work multipliers, active-first ranking, and workload overload detection. |
| 6 | **Planning** | Ranked active tasks + calendar meetings → `DailyPlan` + `TimeSlot` | Fixed workday window (`09:00`–`18:00`), meeting protection, 15-minute breaks, 0.75–2 h task blocks, overflow reporting, and load status. |

<details>
<summary><strong>Validation, quality, prioritization, and scheduling rules</strong></summary>

### Validation rules (`agent_2_validation.py`)

- Rejects titles shorter than 10 characters, noise patterns such as `test`, `todo`, `update`, `fix this`, `follow up`, or titles with fewer than 5 alphanumeric characters.
- Truncates titles longer than 200 characters; filters duplicate normalized titles within a batch.
- Coerces urgency to `low`, `medium`, `high`, or `critical` (fallback `medium`) and status to `open`, `in_progress`, `blocked`, or `done` (fallback `open`).
- Clamps confidence to `0.0–1.0`, estimated hours to `0.25–40.0`, and converts blank assignee/deadline markers (`none`, `null`, `unknown`, `n/a`) to `None`.

### Quality dimensions (`agent_4_quality_agent.py`)

| Dimension | Signals / scoring (0–100) |
|---|---|
| Clear title | `90`: ≥24 chars, starts with an action verb, avoids "this issue"; `75`: ≥18 chars; `40`: otherwise |
| Reproduction / scope | `85`: reproduction/root-cause keywords; `72`: ≥2 bullet lines or scope keywords; `65`: non-defect description ≥40 chars; `30`: otherwise |
| Error logs / diagnostics | `88`: stack trace, exception, CVSS, connection/oom evidence; `68`: error/log/alert/500/503 terms; `65`: non-defect; `25`: otherwise |
| Environment | `85` with environment keywords such as production, staging, mobile, Kubernetes, database, browser; `35` otherwise |
| Expected behavior | `85`: expected/actual/acceptance criteria/requirements/verify/must terms; `62`: should/need to/needs/ensure; `35` otherwise |
| Severity clarity | `92` for critical/P0/SEV1/outage/CVSS 9-class text; `78` high; `60` medium; `45` low |
| Ownership | `90` when an assignee is present, `20` otherwise |

`overall_score` is the rounded mean of the seven dimensions. `actionability` is `blocked` when the status is `blocked` or the text mentions blocked/waiting-on/missing-credentials terms; otherwise `needs_info` when the score is `< 55`, and `actionable` from `55` upward. Defect-aware checks apply to `bug`, `incident`, and `security` task types.

### Prioritization matrix (`agent_5_prioritization_agent.py`)

| Factor | Weight | Notes |
|---|---:|---|
| Severity | 24% | Urgency map (`critical` 9.6, `high` 8.2, `medium` 5.4, `low` 2.8), keyword elevation, incident/security floor, CVSS parsing |
| Production impact | 18% | Outage/500/503/SSL/CVE/failover/timeout terms score highest; production/staging/payment terms next; baseline 4.0 |
| Customer impact | 16% | Numeric affected users/customers/accounts (`≥20` → 9.4, `≥5` → 8.8, otherwise 8.2); all-customer/SLA terms → 9.2; generic customer terms → 8.2; baseline 3.8 |
| Deadline | 12% | ISO-date distance from the reference date (latest source timestamp by default): overdue/today 9.6, +1 day 9.0, ≤3 days 8.4, ≤7 days 7.4, >7 days 6.0; no deadline 4.0 |
| Blocker | 10% | Blocker terms 9.2; dependency/credentials/certificate terms 7.8; baseline 3.0 |
| Business impact | 10% | `max(customer, production) × 0.95 + 0.4` rounded to one decimal |
| Quality factor | 10% | Quality report score divided by 10, clamped to `1.0–10.0` |

The weighted total is multiplied by `0.55` for vague titles (under 12 characters or starting with vague prefixes such as `todo`, `update`, `fix this`) and by `0.72` for reporting-work tasks classified as `request`. A blocked status or blocker keyword applies a **+1.5** boost to the overall score, capped at `10.0`, and sets the blocker score to `10.0`. Completed/merged tasks receive a fixed score of `1.0/10`. Ranking places active tasks before done tasks, then sorts by descending overall score. Workload marks a developer overloaded when they have more than 3 open tasks or more than 10 estimated hours.

### Planning rules (`agent_6_planning_agent.py`, `agent_6_planning_service.py`)

- Working day: `09:00`–`18:00`; standard capacity is `8.0` hours.
- Daily capacity: `max(0, 8.0 − meeting hours − buffer_hours)`. Meetings are calendar events for the selected date whose attendees include the user; default request values are `user-001`, date `2026-07-14`, and `buffer_hours: 1.0`.
- Meetings remain fixed blocks. Ranked active tasks skip work already scheduled on other dates and receive focus blocks clamped to `0.75–2.0` hours. If a high-priority task (`score ≥ 7.5`) does not fully fit, it can use the remaining capacity when at least `0.75` hours are left.
- Free intervals are searched from the cursor in 15-minute steps without overlapping meetings, tasks, or breaks. Up to two 15-minute recovery breaks are inserted after task blocks.
- Tasks that cannot fit are returned in `overflow_tasks`. `load_status` is `overloaded` when overflow exists, `moderate` when planned hours exceed 75% of available hours, and `healthy` otherwise.
- `POST /api/v1/planner/schedule?start_date=YYYY-MM-DD` sorts non-done tasks by normalized deadline then priority and packs their estimated hours into 8-hour days from `start_date`, stopping at each deadline and emitting an overflow entry if hours remain. It does not subtract meetings and does not duplicate tasks already scheduled in other day plans.

</details>

---

## Demo run snapshot

The following figures were measured by running the full pipeline once against the bundled `data/*.json` dataset on a fresh temporary SQLite database during the repository verification on 2026-12-17. They are sample outputs for this demo dataset, not benchmarks or guarantees.

| Metric | Verified demo-run result |
|---|---|
| Source events ingested | **52** — GitHub 11 · Slack 18 · Email 8 · Calendar 11 · Meeting notes 4 |
| Task candidates extracted | **61** — 11 explicit + 50 hidden |
| Master tasks after fusion | **52** — 61 candidates clustered; 9 signals merged into existing clusters |
| Task statuses | 47 `open` · 2 `done` · 3 `blocked` |
| Quality reports | **52** — average **66.3/100**; 44 `actionable` · 5 `needs_info` · 3 `blocked` |
| Priority scores | **52** ranked tasks |
| Daily plan | **2026-07-14** — available 5.5 h, planned 4.0 h, `load_status: overloaded`; 6 slots: 3 meeting, 2 task, 1 buffer |
| Full pipeline wall time | **392 ms** on the local verification run (machine-dependent sample, not a benchmark) |

---

## Tech stack

| Layer | Technologies |
|---|---|
| **Backend runtime** | Python 3.13 in CI · FastAPI 0.128.0 · Uvicorn `[standard]` 0.40.0 · Pydantic 2.12.5 |
| **Data & persistence** | SQLAlchemy 2.0.49 · SQLite (`data` JSON files for demo ingestion; SQLite WAL locally, `DELETE` journal mode in serverless mode) |
| **Integrations & config** | `httpx` 0.28.1 (GitHub REST API) · `python-dotenv` 1.2.1 |
| **Deterministic algorithms** | Pure Python standard library (`re`, `math`, `difflib`, `concurrent.futures`, SHA-256) — no ML or LLM packages |
| **Frontend** | React `^18.3.1` · Vite `^5.2.11` · Tailwind CSS `^4.0.0-alpha.16` with `@tailwindcss/vite` · React Router DOM `^6.23.1` · Axios `^1.7.2` · lucide-react `^0.395.0` · react-markdown `^10.1.0` + remark-gfm `^4.0.1` |
| **Testing & CI** | pytest 9.0.3 · GitHub Actions workflow (`.github/workflows/ci.yml`) with Python 3.13 and Node.js 20 |

---

## Repository layout

```text
TaskPilot/
├── .github/workflows/ci.yml          # Backend tests + frontend production build
├── api/index.py                      # Serverless entrypoint exporting the FastAPI app
├── backend/
│   ├── agents/
│   │   ├── agent_2_extraction_agent.py
│   │   ├── agent_2_validation.py
│   │   ├── agent_3_fusion_agent.py
│   │   ├── agent_4_quality_agent.py
│   │   ├── agent_5_prioritization_agent.py
│   │   └── agent_6_planning_agent.py
│   ├── app/
│   │   ├── main.py                   # FastAPI app, middleware, health, startup
│   │   ├── config.py                 # Env loading, CORS, paths, serverless handling
│   │   ├── database.py               # Engine, SQLite pragmas, seeding, session factory
│   │   ├── logging_config.py
│   │   ├── models/                   # source_event, task, quality_report, priority_score, daily_plan, workflow_run
│   │   ├── routers/                  # router_0_orchestrator.py … router_8_chat.py
│   │   ├── schemas/                  # common, ingestion, task, plan
│   │   └── services/                 # agent_0_orchestrator_service.py … agent_6_planning_service.py
│   ├── tests/
│   │   ├── test_accuracy.py
│   │   ├── test_pipeline_e2e.py
│   │   ├── test_api.py
│   │   └── golden_dataset.json
│   ├── .env.example
│   └── requirements.txt
├── data/                             # calendar, emails, github_data, meeting_notes, slack_data, users
├── frontend/
│   ├── public/                       # logo.png, logo.svg
│   ├── src/
│   │   ├── pages/                    # Dashboard, Tasks, Quality, Priority, Planner, ChatPage
│   │   ├── components/               # layout, dashboard, tasks, quality, priority, planner, common
│   │   ├── context/ThemeContext.jsx
│   │   ├── services/api.js
│   │   ├── App.jsx · main.jsx · index.css
│   ├── index.html
│   ├── package.json · package-lock.json
│   └── vite.config.js
├── logs/                             # Runtime log directory (gitignored content)
├── start.bat                         # Windows one-command local launcher
├── requirements.txt                  # Forwards to backend/requirements.txt
├── .gitignore
├── pyrightconfig.json
└── README.md
```

Runtime artifacts such as `*.db`, `*.db-wal`, `*.db-shm`, `logs/`, and `.env` files are ignored by Git.

---

## Getting started

### Prerequisites

- **Python** available as `python` (CI uses Python 3.13).
- **Node.js 20** and `npm` (CI uses Node.js 20).
- **Windows one-command launcher only:** `python`, `npm`, and `curl.exe` available on `PATH`.

### Option A — Windows launcher

From the repository root, run `start.bat` (or double-click it). It:

1. Verifies `python` and `npm` are on `PATH`.
2. Opens a backend terminal in `backend/` running `python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000`.
3. Polls `http://localhost:8000/health` for up to ~30 seconds.
4. Opens a frontend terminal in `frontend/` running `npm run dev`.
5. Prints `http://localhost:8000` and `http://localhost:5173`, and reports if the backend did not become ready within the timeout.

### Option B — Manual setup

**1. Backend** (run from `backend/` so the `app` package resolves and the default relative SQLite path points there):

```bash
cd backend
python -m pip install -r requirements.txt
# Optional: create local config
# Windows: copy .env.example .env
cp .env.example .env
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

You can also install from the repository root with `pip install -r requirements.txt`, which forwards to `backend/requirements.txt`.

- API base: `http://localhost:8000`
- Health check: `http://localhost:8000/health`
- Interactive API docs: `http://localhost:8000/docs` (FastAPI defaults)

**2. Frontend** (in a second terminal):

```bash
cd frontend
npm install        # or: npm ci
npm run dev        # http://localhost:5173
```

Production build:

```bash
cd frontend
npm run build      # writes frontend/dist
npm run preview    # serve the production build locally
```

### First-run behavior

On startup, `setup_logging()` and `init_db()` run. `init_db()` creates missing tables (and applies SQLite column upgrades for existing databases), then `seed_if_empty()` runs the full deterministic pipeline against the bundled demo JSON when `MasterTask` count is `0` and auto-seed is enabled (`TASKPILOT_AUTO_SEED=1`, which is the default unless `APP_ENV=test`). With auto-seed disabled or a non-empty database, startup skips seeding.

To reset local state, stop the servers and either remove the SQLite file or start once with `CLEAN_DB_ON_STARTUP=true` (this deletes all pipeline rows and, if auto-seed is enabled, rebuilds from the demo dataset).

---

## Configuration

Backend configuration is loaded with `python-dotenv`: `backend/.env` is read first, then a repository-root `.env` without overriding variables already set. Environment variables set in the process take precedence over `.env` files. Secrets are blank in `backend/.env.example`; `.env` files are gitignored.

### Backend environment variables

| Variable | Default / example | Purpose |
|---|---|---|
| `APP_ENV` | `development` (lowercased) | Environment label. `test` changes the auto-seed default to `0`. |
| `DATABASE_URL` | `sqlite:///./taskpilot.db` | SQLAlchemy database URL. When running in serverless mode, SQLite URLs are forced to `sqlite:////tmp/taskpilot.db`. |
| `TASKPILOT_API_KEY` | empty | Optional API key gate. When non-empty, every `/api/v1/*` request except `/api/v1/health` (and `OPTIONS`) must send a matching `X-API-Key` header. |
| `CORS_ORIGINS` | `.env.example`: `http://localhost:5173,http://localhost:3000`; code fallback also adds `127.0.0.1` on both ports | Comma-separated allowed origins; `*` allows all origins. |
| `RATE_LIMIT_CHAT_PER_MIN` | `30` | Per-IP limit in a 60-second sliding window for `POST /api/v1/chat`. |
| `RATE_LIMIT_PIPELINE_PER_MIN` | `10` | Per-IP limit in a 60-second sliding window for `POST /api/v1/orchestrate/run`. |
| `TASKPILOT_AUTO_SEED` | `1` when unset, except `0` when `APP_ENV=test` | Runs the full pipeline at startup when the database has no master tasks. Set `0` to disable. |
| `GITHUB_TOKEN` | empty | Optional bearer token used by `POST /api/v1/ingest/github` for higher GitHub REST API rate limits. |

Additional runtime flags read in code:

| Variable | Behavior |
|---|---|
| `DATA_DIR` | Directory containing JSON source files and the resolved DB/log location. Defaults to `data/` in the repository; serverless mode defaults to `/tmp/data`. In serverless mode, existing `data/*.json` files are copied into `DATA_DIR` when missing. |
| `CLEAN_DB_ON_STARTUP=true` | Deletes all pipeline tables during startup. Destructive; intended for resets/testing. |
| `VERCEL` or `AWS_LAMBDA_FUNCTION_NAME` | Enables serverless mode: SQLite moves to `/tmp/taskpilot.db`, `DATA_DIR` defaults to `/tmp/data`, file logging is skipped, and SQLite journal mode switches from WAL to `DELETE`. |

### Frontend environment variables

`frontend/src/services/api.js` reads two optional Vite variables (no `frontend/.env.example` is checked in):

| Variable | Default behavior | Purpose |
|---|---|---|
| `VITE_API_URL` | Development: `http://localhost:8000`; production: same-origin (`""`) | Base URL **without** `/api/v1`; the client strips a trailing slash and appends `/api/v1`. |
| `VITE_API_KEY` | empty | Sent as `X-API-Key` on API requests. Vite embeds these values in the client bundle, so treat this as a lightweight gate, not a server secret. |

The Vite dev server is configured for port `5173` and proxies `/api` to `http://localhost:8000` in `frontend/vite.config.js`.

---

## API reference

### Conventions

- Normal handler responses use the envelope `{ "success": true, "data": ..., "message": "..." }`.
- Middleware rejections (401/429) and the global exception handler (500) return `{ "success": false, "message": "...", "data": null }`. FastAPI `HTTPException` and validation errors use `{ "detail": ... }` (404 missing resources, 400 invalid date, 409 concurrent pipeline, 422 request validation).
- Every response carries `X-Request-ID` (echoed from the request header if supplied, otherwise generated).
- Rate-limit responses include `Retry-After`.
- When `TASKPILOT_API_KEY` is set, add `X-API-Key: <key>` to `/api/v1/*` requests except `/api/v1/health`.

### System and orchestration

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | Returns `{ "message": "TaskPilot AI API", "version": "1.1.0" }`. |
| `GET` | `/health`, `/api/health`, `/api/v1/health` | Database readiness probe with `status` (`healthy`/`unhealthy`), `database`, and `config` (`pipeline_mode`, `llm_scope`, `zero_llm`, `api_key_enabled`). Returns HTTP 200 or 503. |
| `POST` | `/api/v1/orchestrate/run` | Starts the full pipeline as a background task and returns `run_id`, `status: "running"`, `completed_agents: []`. Returns 409 if an active run started less than 5 minutes ago; older stuck runs are marked failed and replaced. |
| `GET` | `/api/v1/orchestrate/status/{run_id}` | Returns run status, timestamps, `current_agent`, `agents_completed`, and error. 404 if unknown. |
| `GET` | `/api/v1/orchestrate/latest` | Latest run plus aggregates: `total_runs`, `avg_quality_score`, `average_latency`, `environment`, `pipeline_mode`. |

### Ingestion and stage routes

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/v1/ingest` | Ingest bundled JSON for `sources` (default `["github", "slack", "email", "calendar", "meetings"]`). Runs with `clear=True`, replacing prior pipeline data. |
| `POST` | `/api/v1/ingest/events` | Ingest `1–200` custom events (`events`) with optional `clear` and `run_pipeline`. If `run_pipeline` is true and new events arrive, runs the orchestrator synchronously (incremental unless `clear` is true) and returns `pipeline_status`. |
| `POST` | `/api/v1/ingest/github` | Fetches issues/PRs from GitHub REST API v3 for `repo` in `owner/name` format. Optional `state` (`open`/`closed`/`all`, default `open`), `limit` (`1–50`, default `20`), and `clear`. Returns 404/502 for upstream failures and 422 for malformed repo input. |
| `GET` | `/api/v1/ingest/status` | Returns `{ "total_events": count }`. |
| `POST` | `/api/v1/extract` | Runs extraction (`include_hidden`, default `true`; `min_confidence`, default `0.5`) and returns counts plus validation statistics and candidate rows. |
| `GET` | `/api/v1/extract/results` | Lists stored `TaskCandidate` rows with totals for explicit and hidden candidates. |
| `POST` | `/api/v1/fuse` | Clusters candidates into master tasks; returns `input_candidates`, `master_tasks`, and `duplicates_merged`. |
| `POST` | `/api/v1/quality/evaluate` | Recomputes quality reports; returns counts by actionability, average score, and reports. |
| `GET` | `/api/v1/quality/reports` | Lists all quality reports with score, `missing_info`/`missing_fields`, clarification questions, and actionability. |
| `POST` | `/api/v1/prioritize` | Recomputes priority scores and ranks; returns `total_ranked`, `ranked_tasks`, and `workload`. |

Standalone stage routes are available for direct control, but they do not record a `WorkflowRun` or wrap the whole sequence in the orchestrator's atomic savepoint. Prefer `/api/v1/orchestrate/run`, `/api/v1/ingest/events` with `run_pipeline: true`, or Incident Desk injection for end-to-end runs.

### Tasks and analytics

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/v1/tasks` | Lists tasks. Optional query filters: `status`, `assignee`, `source` (comma-separated platform names, e.g. `github,slack`). Returns `{ "total": n, "tasks": [...] }`. |
| `POST` | `/api/v1/tasks` | Creates a manual task: stores a `SourceEvent`, `MasterTask`, `TaskContextLink`, and `QualityReport`, then re-ranks the backlog. Returns the task plus its priority score/rank. |
| `GET` | `/api/v1/tasks/ranked` | Returns ranked tasks with scores, factor scores, reasons, explanation, and source platforms. |
| `GET` | `/api/v1/tasks/{task_id}` | Returns `task`, `quality` (including breakdown), `priority` (including factors and explanation), and `context_links`. 404 when missing. |
| `PATCH` | `/api/v1/tasks/{task_id}` | Partially updates editable task fields and recomputes prioritization. 404 when missing. |
| `POST` | `/api/v1/tasks/{task_id}/status` | Sets `status` to `open`, `in_progress`, `blocked`, or `done`. 404 when missing, 422 for invalid status. |
| `GET` | `/api/v1/tasks/analytics/workload` | Returns per-assignee open task count, blocked count, estimated hours, and `overloaded` flag (`open_tasks > 3` or `estimated_hours > 10`), plus `unassigned_open`. |

<details>
<summary><strong>Task payload shapes</strong></summary>

**Create task (`POST /api/v1/tasks`)**

| Field | Type / bounds | Default |
|---|---|---|
| `title` | string, 3–200 chars (required) | — |
| `description` | string | `""` |
| `task_type` | string | `"request"` |
| `urgency` | `low` / `medium` / `high` / `critical` | `"medium"` |
| `status` | `open` / `in_progress` / `blocked` / `done` | `"open"` |
| `assignee`, `deadline` | optional strings | `None` |
| `estimated_hours` | number, `0.25–40.0` | `1.5` |
| `source` | string | `"manual"` |

**Update task (`PATCH /api/v1/tasks/{task_id}`)**: any of `title`, `description`, `task_type`, `status`, `urgency`, `assignee`, `deadline`, `estimated_hours` (same bounds where applicable).

**Status update (`POST /api/v1/tasks/{task_id}/status`)**: `{ "status": "open" | "in_progress" | "blocked" | "done" }`.

**Custom event (`POST /api/v1/ingest/events`)**: each event accepts `source` (`github`, `jira`, `slack`, `email`, `meeting`, `calendar`, `incident`; default `incident`), optional `source_id`, required `title` (3–300 chars), `content` (≤10,000 chars), `author`, `timestamp`, `priority`, `status`, `assignee`, `deadline`, `labels` (≤25), and `metadata` object.

</details>

### Planner

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/v1/daily-plan` | Generates or replaces the daily plan for `user_id` (default `user-001`), `date` (`YYYY-MM-DD`, default `2026-07-14`), and `buffer_hours` (default `1.0`). Returns slots, focus tasks, remaining tasks, recommendations, and overflow. Invalid dates return 400. |
| `GET` | `/api/v1/daily-plan/{date}` | Returns the stored plan or a `not_found: true` payload with empty slots; invalid date returns 400. |
| `GET` | `/api/v1/daily-plans` | Lists stored plan dates. |
| `GET` | `/api/v1/planner/calendar` | Returns tasks with deadlines grouped by date in `YYYY-MM-DD` keys, sorted by priority score descending. |
| `GET` | `/api/v1/planner/day/{date}` | Returns task titles/scores for the date: planned task slots when a plan exists, otherwise tasks whose deadline matches the date. |
| `POST` | `/api/v1/planner/schedule?start_date=YYYY-MM-DD` | Returns a multi-day deadline-aware 8 h/day allocation map (`date -> [{task_id, title, hours, overflow?}]`). |

### Incident & Task Desk chat

`POST /api/v1/chat` accepts:

| Field | Bounds / default |
|---|---|
| `message` | required string, 1–4000 chars |
| `mode` | optional string, ≤32 chars (`"inject"` activates injection mode) |
| `title`, `description` | optional strings, ≤200 / ≤4000 chars |
| `source`, `priority` | optional strings, ≤32 chars |
| `assignee`, `deadline` | optional strings, ≤100 / ≤64 chars |
| `estimated_hours` | optional number, `0.25–100.0` |
| `context` | optional object |

- **Injection mode** triggers when `mode` is `"inject"` or the message starts with `/inject`, `inject ...`, `add task ...`, or `new defect/incident ...`. Source is normalized to `incident`, `slack`, `github`, `email`, or `manual` (default `incident`). The handler stores a `SourceEvent` with `ingestion_run_id="chat-inject"`, runs the pipeline incrementally (existing events/candidates retained, new event extracted, fusion → quality → prioritization → planning rebuilt), and returns the reply plus `task_id`, `rank`, `overall_score`, and `engine: "deterministic_pipeline"`.
- **Telemetry mode** answers deterministic queries about priorities, deficient quality tasks, task statistics, blocked tasks, and daily schedule; otherwise it ranks matching tasks with `FusionAgent.search_tasks` (TF-IDF cosine + phrase boost, top 3) and returns a task match or workspace summary. Engine is `deterministic_tfidf_telemetry` or `deterministic_pipeline`; no model call occurs.

<details>
<summary><strong>Example requests</strong></summary>

```bash
# Start a full pipeline run, then inspect the latest run
curl -X POST http://localhost:8000/api/v1/orchestrate/run
curl http://localhost:8000/api/v1/orchestrate/latest

# Inject an urgent issue through the Incident Desk
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"/inject P1 task: Payment checkout returns 503 on Safari"}'

# Submit a custom event and run the incremental pipeline immediately
curl -X POST http://localhost:8000/api/v1/ingest/events \
  -H "Content-Type: application/json" \
  -d '{"events":[{"source":"email","title":"Checkout 503 for 40 customers","content":"P0 outage in production checkout","priority":"critical"}],"run_pipeline":true}'

# Fetch issues from a live GitHub repository
curl -X POST http://localhost:8000/api/v1/ingest/github \
  -H "Content-Type: application/json" \
  -d '{"repo":"octo-org/service-api","state":"open","limit":10}'

# Generate a daily plan for the default demo user
curl -X POST http://localhost:8000/api/v1/daily-plan \
  -H "Content-Type: application/json" \
  -d '{"user_id":"user-001","date":"2026-07-14","buffer_hours":1.0}'
```

If `TASKPILOT_API_KEY` is configured, add `-H "X-API-Key: <key>"` to every `/api/v1/*` call. On Windows, use `curl.exe` or the PowerShell equivalent and adjust JSON quoting for your shell.

</details>

---

## Frontend workspace

| Route | View | Implemented UI |
|---|---|---|
| `/` | **Command Center** (`Dashboard`) | KPI cards (total tasks, hidden/extracted tasks, average quality, top priority), pipeline status, workspace metrics, recent activity, text system brief export (`TaskPilot_System_Report_<date>.txt`), and automatic 4-second refresh. |
| `/tasks` | **Task Directory** (`Tasks`) | Filters for status, type, assignee, and source platform; header search via `?q=`; task cards; task detail modal with quality breakdown, priority factor breakdown, context links, and status selector. |
| `/quality` | **Task Health** (`Quality`) | Overall quality gauge, pass rate, deficient count, total audited, completeness spectrum, title/ID search, All/Deficient/Passing filters, and reports sorted lowest score first with missing fields and clarification questions. |
| `/priority` | **Priority Queue** (`Priority`) | Ranked task cards (featured rank #1), average urgency score, urgency spectrum, and an explanation modal showing rationale and factor data. |
| `/planner` | **Daily Planner** (`Planner`) | Month calendar with planned-day markers, date selection, Build Schedule action for unplanned dates, focus agenda, timeline, backlog queue, recommendations, overflow list, schedule-rules modal, and task detail modal. |
| `/chat` | **Incident Desk** (`ChatPage`) | Urgent issue form (title, source, priority P0/P1/P2, assignee), markdown-rendered task assistant with quick prompts and `/inject`, scheduled-focus panel with done/reopen toggles, and workspace summary. |

Global shell features: responsive sidebar navigation, header task search, dark/light theme toggle stored in `localStorage` (first load falls back to OS preference), workspace alerts (pipeline state, overloaded assignees, critical/high urgency items, upcoming scheduled task), and a **Sync Tasks** button that calls `POST /api/v1/orchestrate/run` and polls run status.

---

## Testing & CI

### Run locally

```bash
# Backend test suite (from backend/)
python -m pytest tests -q
```

Verified result during the audit: **14 passed** (the suite emits deprecation warnings from FastAPI `on_event` and `datetime.utcnow`; see limitations).

```bash
# Frontend production build (from frontend/)
npm run build
```

Verified result: build succeeds (Vite reports a >500 kB chunk-size advisory for the main JS bundle).

### What the tests cover

| Test file | Tests | Focus |
|---|---:|---|
| `backend/tests/test_accuracy.py` | 3 | Deterministic extraction against `golden_dataset.json`: asserts recall ≥ 85%, precision ≥ 85%, urgency accuracy ≥ 85%, deduplication accuracy ≥ 85%, and validation keeps 3 valid tasks while filtering 6 noise samples. |
| `backend/tests/test_pipeline_e2e.py` | 4 | Full pipeline stage order and structural invariants; atomic rollback on injected stage failure; scheduler using the DB calendar and respecting start date; unseen-domain email extraction and malformed-input handling. |
| `backend/tests/test_api.py` | 7 | Health payload and removed debug route; HTTP error semantics and API key gate; chat rate limiting; task CRUD validation and workload analytics; quality/planner/custom ingestion/mocked GitHub ingestion; deterministic telemetry and TF-IDF lookup; `/inject` mode and preserved seed files. |

### CI workflow

`.github/workflows/ci.yml` runs on pushes and pull requests to `main`:

- **backend-tests**: Python 3.13 → `pip install --no-cache-dir -r requirements.txt` → `python -m compileall -q app agents tests` → `python -m pytest tests/test_accuracy.py tests/test_pipeline_e2e.py tests/test_api.py -v` with `APP_ENV=test` and `TASKPILOT_AUTO_SEED=0`.
- **frontend-build**: Node.js 20 → `npm ci && npm run build` in `frontend/`.

---

## Security & operations

### Current safeguards

- **Optional API key boundary:** Setting `TASKPILOT_API_KEY` protects `/api/v1/*` (except `/api/v1/health` and `OPTIONS`) using `hmac.compare_digest` on the `X-API-Key` header. `/health`, `/api/health`, and `/api/v1/health` stay reachable for probes. When the key is unset, the API is open; `/health` reports `api_key_enabled: false`.
- **Per-IP rate limiting:** Thread-safe in-memory sliding-window limiter (60-second window) on `POST /api/v1/chat` (default 30/min) and `POST /api/v1/orchestrate/run` (default 10/min), returning HTTP 429 with `Retry-After`.
- **CORS:** Allow-list from `CORS_ORIGINS`; credentials are disabled; allowed methods are GET/POST/PATCH/PUT/DELETE/OPTIONS; allowed headers include `Content-Type`, `Authorization`, `X-API-Key`, and `X-Request-ID`.
- **Request tracing:** Every response gets `X-Request-ID`; HTTP logs include request ID, method, path, status, and duration in milliseconds.
- **Error handling:** 404/400/409/422 semantics are tested; unexpected exceptions are logged server-side and return a generic 500 envelope without exposing tracebacks.
- **Data integrity:** SQLite foreign keys are enabled per connection (`PRAGMA foreign_keys=ON`); unique constraints guard event identity and context links; the orchestrator wraps all six stages in a nested transaction and rolls back stage mutations on failure.
- **Input validation:** Pydantic schemas enforce field types, string length caps, enum values, repo format, event batch size (`1–200`), and numeric hour bounds. ORM queries use SQLAlchemy parameter binding.
- **Secret hygiene:** `.env` files and SQLite/log artifacts are gitignored; `.env.example` contains no secrets; `GITHUB_TOKEN` is read server-side only.

### Operational notes

- **Full sync reloads the demo dataset.** The full pipeline (`POST /api/v1/orchestrate/run`) and `POST /api/v1/ingest` call ingestion with `clear=True`, deleting pipeline rows and re-ingesting the bundled `data/*.json` files. Manually created tasks and chat-injected events are discarded on the next full sync. Use `/api/v1/ingest/events` with `run_pipeline: true` or Incident Desk injection for incremental additions, or replace the demo loader path for production data.
- **Intended for a local or controlled environment.** Database defaults to local SQLite; `CLEAN_DB_ON_STARTUP=true` wipes tables on boot.
- **Serverless caveat.** `api/index.py` exports the FastAPI app for serverless hosting and `config.py`/`database.py` include serverless fallbacks (`/tmp` SQLite and data copies, no file logging, `DELETE` journal mode). However, no deployment manifest (such as `vercel.json`), Dockerfile, or Procfile is present in the current tree, and `/tmp` SQLite is ephemeral and not shared across instances — do not treat the current setup as durable production persistence.
- **In-memory limiter scope.** Rate-limit counters are per-process and reset on restart; there is no trusted-proxy/forwarded-header handling in the app. Place a reverse proxy in front for public deployments.
- **Frontend key visibility.** `VITE_API_KEY` is embedded in the built JavaScript bundle. It is not a secret; use network controls or a real auth layer for sensitive deployments.
- **Seed files are not modified by API flows.** Chat injection adds new `SourceEvent` rows without writing back to `data/*.json` (covered by a test that hashes the seed files before and after injection).

---

## Limitations & possible next steps

### Current limitations

- **Single-workspace, no user accounts or RBAC:** there is no authentication layer beyond the optional shared `TASKPILOT_API_KEY`; all data belongs to one workspace, with a default user (`user-001`) used by the planner.
- **Rule-based, not semantic:** extraction depends on keyword/action-verb/regex rules and English-oriented stopwords; unfamiliar phrasing or non-English inputs may be missed. This is intentional for the zero-LLM deterministic design.
- **SQLite-first persistence:** only SQLite is installed in `backend/requirements.txt`; serverless `/tmp` storage is ephemeral. There is no migration framework or multi-instance locking.
- **Connector coverage:** live outbound GitHub ingestion is implemented for issues/PRs over REST; other sources use bundled JSON files or the custom-events API. Jira exists as an accepted event source/type but has no dedicated live connector.
- **Planning assumptions:** daily scheduling uses a fixed `09:00`–`18:00` window, an 8-hour workday, single `buffer_hours`, and a single daily plan per user/date. Multi-day bin packing ignores meetings and does not model time zones.
- **UI and build:** no frontend unit or end-to-end tests are present; CI builds the bundle only. `npm run build` warns that the main JS chunk exceeds 500 kB.
- **Stage endpoints are not atomic end-to-end:** direct calls to `/extract`, `/fuse`, `/quality/evaluate`, or `/prioritize` bypass the orchestrator's single savepoint and `WorkflowRun` tracking.
- **Explanation label mismatch:** the summarization code applies a `+1.5` blocker boost to the overall score, while the generated reason string currently says "Blocker boost applied (+2.0)".
- **Deprecation warnings:** the backend tests emit warnings for FastAPI's `on_event("startup")` and several `datetime.utcnow()` calls; they are warnings, not failures.

### Possible next steps (not implemented)

- Add deployment manifests/routing (for example `vercel.json`) and a durable database configuration (with the appropriate driver) for multi-instance or serverless hosting.
- Add workspace accounts, roles, per-user planning, and an audit trail.
- Add live webhook/API connectors for Slack, email, calendar, and Jira while keeping ingestion idempotent.
- Move rate limiting and pipeline-run locking to shared storage (for example Redis or the database) for multi-process deployments.
- Expand deterministic extraction/scoring rule coverage and the golden accuracy dataset; align the blocker boost label with the computed boost.
- Add frontend tests and route-level code splitting to reduce the Vite bundle warning.
- Make workday hours, time zones, buffers, and meeting subtraction configurable for multi-day scheduling.
- Migrate startup handling from `on_event` to FastAPI lifespan and timestamps from `datetime.utcnow()` to timezone-aware UTC.

---

## Author

Built and maintained by **[Anil Pradhan](https://github.com/Anil-Pradhan-web)**.

---

## License

MIT License — Copyright (c) 2026 Anil Pradhan. See [LICENSE](LICENSE) for details.
