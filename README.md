<div align="center">

<img src="frontend/public/logo.svg" alt="TaskPilot logo" width="90" />

# TaskPilot

**Turn scattered work messages into one ranked, ready-to-do task list — with zero LLM calls.**

**Zero LLM** · **6 deterministic pipeline stages** · **17 backend tests passing** · **MIT licensed**

[![CI](https://github.com/Anil-Pradhan-web/TaskPilot/actions/workflows/ci.yml/badge.svg)](https://github.com/Anil-Pradhan-web/TaskPilot/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![Zero LLM](https://img.shields.io/badge/LLM%20calls-zero-111827)
![License](https://img.shields.io/badge/License-MIT-3DA639)

[Overview](#overview) · [Features](#features) · [Architecture](#architecture) · [How It Works](#how-it-works) · [Quick Start](#quick-start) · [API](#api-overview) · [Testing](#testing) · [Limitations](#limitations)

</div>

---

## Overview

Engineering work does not arrive as clean tickets. It shows up as GitHub issues and PRs, Slack messages, customer emails, meeting notes, and calendar invitations. The result is usually duplicate tasks, missing owners, vague descriptions, and no clear answer to **what should be done first**.

**TaskPilot** collects work signals from every connected source into one workspace. It cleans and deduplicates them, checks their quality, ranks them with an explainable deterministic formula, and builds a realistic daily schedule around meetings and focus time.

- **No API keys or model calls.** Every stage is rule-based and deterministic.
- **Explainable rankings.** Every task carries a score breakdown and a readable rationale.
- **End-to-end workflow.** From ingestion and fusion to prioritization, scheduling, incident injection, and task management in one web app.
- **Atomic pipeline runs.** A failed stage rolls back its writes inside a database savepoint, so the workspace never ends up half-updated.

---

## Why "Zero LLM"?

TaskPilot deliberately avoids calling any AI model:

- **Deterministic:** The same input produces the same output, which makes the system testable and repeatable.
- **Explainable:** Every priority score and rank has a transparent reason list.
- **Fast and free:** No model cost, no rate limits from an LLM provider, and no external AI dependency. The demo pipeline runs in under a second on a typical machine.
- **Offline-friendly:** The core pipeline works with local files and SQLite.

The `/health` endpoint reports `config.zero_llm: true`, and `backend/requirements.txt` contains no LLM or ML libraries. The trade-off is that rule-based extraction works best on English text and common work phrases; see [Limitations](#limitations).

---

## Features

| Area | What it does |
|---|---|
| **Multi-source ingestion** | Reads GitHub, Slack, email, calendar, and meeting-note data from the bundled demo dataset, plus custom events and live GitHub issue/PR import |
| **Hidden task detection** | Extracts tasks that were never written as tickets, such as requests buried in Slack, email, or meeting notes |
| **Duplicate fusion** | Merges the same task from different sources using TF-IDF similarity, title matching, shared IDs, and source links |
| **Quality scoring** | Scores each task out of 100 across seven checks and surfaces missing information plus clarification questions |
| **Explainable prioritization** | Ranks tasks with a weighted formula, urgency bands (`P0 Critical`, `P1 High`, `P2 Moderate`), and a readable explanation |
| **Workload alerts** | Flags a developer as overloaded when they have more than 3 active tasks or more than 10 estimated hours |
| **Daily planning** | Builds a 09:00–18:00 schedule around fixed meetings, protected buffer time, focus blocks, breaks, and overflow handling |
| **Incident Desk** | Report an urgent incident from a structured form or `/inject` command; the incremental pipeline updates priorities and the schedule immediately |
| **Task Directory** | Search, filter, sort, paginate, inspect details, and update task statuses from one place |
| **Priority Queue** | Shows the backend-ranked backlog with P0/P1/P2 breakdown, score bars, assignee details, and an accessible evaluation modal |
| **Workspace alerts** | Header notifications summarize pipeline status, overloads, active P0/P1 escalations, and the next scheduled or top-ranked task |
| **Polished UI** | Six responsive pages, dark/light themes, keyboard-accessible controls and modals, stale-data preservation with retry banners, and report export |

### Web App Pages

| Page | Route | Purpose |
|---|---|---|
| **Command Center** | `/` | Workspace overview, pipeline status, key metrics, recent activity, and system brief export |
| **Task Directory** | `/tasks` | Search across titles, descriptions, assignees, IDs, and platforms; filter by status/type/assignee/platform; sort and manage tasks |
| **Task Health** | `/quality` | Inspect quality reports, scores, missing details, and clarification questions |
| **Priority Queue** | `/priority` | View the ranked backlog, urgency spectrum, workload context, and rank explanations |
| **Daily Planner** | `/planner` | Generate and inspect daily schedules and calendar plans |
| **Incident Desk** | `/chat` | Inject urgent tasks with deadline/effort metadata and ask deterministic workspace questions |

---

## Architecture

```mermaid
flowchart TB
    UI["React 18 + Vite<br/>6 pages, shared constants and utilities"] -->|"HTTP / JSON"| API["FastAPI<br/>request IDs, optional API key, rate limits, CORS"]
    API --> ORCH["Orchestrator<br/>runs 6 deterministic stages inside a savepoint"]
    ORCH --> AGENTS["Rule-based pipeline<br/>ingestion, extraction, fusion, quality, priority, planning"]
    ORCH --> DB[("SQLite<br/>events, tasks, quality, priorities, plans, runs")]
    DATA[("data/*.json<br/>demo workspace sources")] --> ORCH
    GH["GitHub REST API"] --> ORCH
```

**Backend:** Python 3.13, FastAPI, Pydantic 2, SQLAlchemy 2, SQLite (WAL mode locally), `httpx` for GitHub import, pytest.

**Frontend:** React 18, Vite 5, Tailwind CSS, React Router, Axios, `react-markdown` + `remark-gfm`, Lucide icons.

**Algorithms:** Python standard library only (`re`, `math`, `difflib`, `concurrent.futures`, SHA-256). No ML or LLM packages.

---

## How It Works

### The six deterministic stages

```mermaid
flowchart LR
    A["1. Ingest<br/>collect signals"] --> B["2. Extract<br/>find tasks"]
    B --> C["3. Fuse<br/>merge duplicates"]
    C --> D["4. Quality<br/>score and question"]
    D --> E["5. Prioritize<br/>rank backlog"]
    E --> F["6. Plan<br/>schedule the day"]
```

| Stage | Input | Output | Method |
|---|---|---|---|
| **1. Ingest** | JSON demo files, custom events, GitHub API | Source events | Unique `(source, source_id)` key prevents duplicate ingestion; missing IDs receive a SHA-256-based ID |
| **2. Extract** | Source events | Task candidates | Rules for action verbs, urgency, severity, deadlines, and owners; Slack, email, and meetings are scanned for hidden tasks |
| **3. Fuse** | Task candidates | Master tasks | TF-IDF similarity, title matching, shared PR/Jira/incident/CVE IDs, and stricter thresholds when assignee or deadline differs |
| **4. Quality** | Master tasks | Quality reports | Seven checks scored 0–100 and averaged; actionability labels include `actionable`, `needs_info`, and `blocked` |
| **5. Prioritize** | Tasks and quality reports | Ranked priorities | Weighted score formula, deterministic boosts/penalties, workload calculation, and readable explanations |
| **6. Plan** | Ranked tasks and meetings | Daily plan | 15-minute interval scheduling with fixed meetings, interrupt buffer, capped 2-hour focus sessions, recovery breaks, and deferred overflow |

### Ranking Formula

Each task receives a score out of 10 from seven weighted factors:

| Factor | Weight |
|---|---:|
| Severity | 24% |
| Production impact | 18% |
| Customer impact | 16% |
| Deadline | 12% |
| Blocker | 10% |
| Business impact | 10% |
| Task quality | 10% |

Adjustments applied after weighting:

- Vague titles are multiplied by **0.55** and reporting-only work by **0.72**.
- Blocked tasks receive **+1.5**, capped at 10.
- Completed tasks receive a fixed **1.0** and are ranked below active work.
- A developer is flagged as **overloaded** when `open_tasks > 3` or `estimated_hours > 10.0`.
- Urgency bands map from backend urgency and score thresholds: **P0 Critical** (score ≥ 8.5 / critical), **P1 High** (score ≥ 7.0 / high), and **P2 Moderate**.

### The Seven Quality Checks

Clear title · reproduction steps or scope · error logs or traces · environment details · expected behavior · severity clarity · ownership.

A task is marked `actionable` at score 55 or above, `needs_info` below 55, or `blocked` when dependencies prevent progress.

### Reliability and Safety

- **Atomic pipeline:** Pipeline stages run inside a database `SAVEPOINT`; a failed stage rolls back its writes and records the failed run.
- **Idempotent ingestion:** Unique event keys and generated fallback IDs keep repeated runs from doubling data.
- **Input validation:** Noise titles such as "todo" or empty strings are rejected, numeric fields are clamped, and blank markers like `"none"` or `"null"` are normalized to `None`.
- **API protection:** Optional constant-time API key check, per-IP sliding-window rate limits on expensive endpoints, request IDs on responses, and generic 500 messages.
- **Workspace refresh integrity:** The frontend normalizes task statuses and platforms, guards stale async requests, and preserves the last good data with a retry banner when a background refresh fails.

---

## Demo Run Results

One full run on the bundled demo data with a fresh SQLite database. These are sample deterministic counts, not performance benchmarks.

| Metric | Result |
|---|---|
| Source events | 52 (GitHub 11, Slack 18, Email 8, Calendar 11, Meetings 4) |
| Task candidates | 61 (11 explicit, 50 hidden) |
| Master tasks after merging | 52 |
| Average quality score | 66.3 / 100 |
| Quality results | 44 actionable, 5 needs info, 3 blocked |
| Full pipeline time | ~0.4 s typical (under 0.5 s measured locally) |

> Counts are deterministic across runs. Timing varies by machine; the reference measurement was taken on Windows with Python 3.13.

---

## Quick Start

### Requirements

- **Python** 3.13 (CI uses 3.13)
- **Node.js** 24 with npm

### Windows: one command

Run `start.bat` in the repository root. It starts the FastAPI backend on port 8000, waits for the health check, and starts the Vite frontend on port 5173. Default settings work without creating a `.env` file.

### Manual Setup

```bash
# Backend (terminal 1)
cd backend
python -m pip install -r requirements.txt
cp .env.example .env        # macOS / Linux / Git Bash
# Windows CMD: copy .env.example .env
# Windows PowerShell: Copy-Item .env.example .env
python -m uvicorn app.main:app --reload --port 8000

# Frontend (terminal 2)
cd frontend
npm install
npm run dev
```

| Service | URL |
|---|---|
| Web app | http://localhost:5173 |
| API docs (Swagger UI) | http://localhost:8000/docs |
| Health check | http://localhost:8000/health |

On first start, TaskPilot seeds the demo dataset and runs the pipeline automatically, so the workspace is populated immediately.

### Environment Configuration

#### Backend (`backend/.env`)

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `development` | Environment label: `development`, `test`, or `production` |
| `DATABASE_URL` | `sqlite:///./taskpilot.db` | SQLAlchemy database connection string |
| `TASKPILOT_API_KEY` | empty | If set, all `/api/v1/*` endpoints except `/api/v1/health` require the `X-API-Key` header |
| `CORS_ORIGINS` | localhost + 127.0.0.1 on ports 5173 and 3000 | Comma-separated allowed frontend origins |
| `RATE_LIMIT_CHAT_PER_MIN` | `30` | Per-IP chat requests per minute |
| `RATE_LIMIT_PIPELINE_PER_MIN` | `10` | Per-IP pipeline runs per minute |
| `TASKPILOT_AUTO_SEED` | `1` (`0` when `APP_ENV=test`) | Run the pipeline on demo data at startup when the database is empty |
| `GITHUB_TOKEN` | empty | Optional token for higher GitHub API rate limits on live import |

#### Frontend (optional `frontend/.env`)

| Variable | Default | Purpose |
|---|---|---|
| `VITE_API_URL` | `http://localhost:8000` in dev, same origin in production | Base origin of the backend API |
| `VITE_API_KEY` | empty | Sent as `X-API-Key` when the backend API key gate is enabled |

---

## API Overview

Interactive documentation is available at `/docs`. Responses use the standard envelope:

```json
{
  "success": true,
  "data": {},
  "message": "OK"
}
```

### Core Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Service/database health and zero-LLM config flags |
| `POST` | `/api/v1/orchestrate/run` | Run the full pipeline in the background |
| `GET` | `/api/v1/orchestrate/status/{run_id}` | Poll a pipeline run's status and stage results |
| `GET` | `/api/v1/orchestrate/latest` | Fetch the latest run summary |
| `POST` | `/api/v1/ingest/events` | Add custom source events, optionally re-run the pipeline |
| `POST` | `/api/v1/ingest/github` | Import issues and PRs from a GitHub repository |
| `GET` | `/api/v1/tasks` | List tasks with optional `status`, `assignee`, and comma-separated `source` filters; includes `priority_score` and `priority_rank` |
| `POST` | `/api/v1/tasks` | Create a task manually |
| `GET` | `/api/v1/tasks/{id}` | Fetch one task with quality, priority breakdown, and context links |
| `PATCH` | `/api/v1/tasks/{id}` | Update task fields |
| `POST` | `/api/v1/tasks/{id}/status` | Update status (`open`, `in_progress`, `blocked`, `done`) and re-rank the backlog |
| `GET` | `/api/v1/tasks/analytics/workload` | Developer workload entries and unassigned open-task count |
| `GET` | `/api/v1/users` | Workspace user directory for assignee labels and filters |
| `GET` | `/api/v1/tasks/ranked` | Ranked tasks with score breakdown, reasons, urgency, platforms, and rank |
| `GET` | `/api/v1/quality/reports` | Quality reports with scores, missing info, and clarification questions |
| `POST` | `/api/v1/daily-plan` | Generate a plan for a user and date |
| `GET` | `/api/v1/daily-plan/{date}` | Read a date's daily plan |
| `GET` | `/api/v1/daily-plans` | List dates that have saved plans |
| `POST` | `/api/v1/chat` | Ask deterministic workspace questions or inject an urgent task |

Stage-level endpoints (`/api/v1/ingest`, `/api/v1/extract`, `/api/v1/fuse`, `/api/v1/quality/evaluate`, `/api/v1/prioritize`, and `/api/v1/planner/*`) are also available in `/docs`.

### Example: Ask the Workspace

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"Top priorities"}'
```

### Example: Inject an Urgent Incident

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Payment checkout returns 503 on Safari",
    "mode": "inject",
    "title": "Payment checkout returns 503 on Safari",
    "source": "incident",
    "priority": "critical",
    "deadline": "2026-12-20",
    "estimated_hours": 2.5,
    "user_id": "user-001"
  }'
```

The chat body also accepts free-form `/inject` commands such as `/inject P1: checkout returns 503`.

### Health Response

```json
{
  "status": "healthy",
  "database": "connected",
  "config": {
    "pipeline_mode": "deterministic",
    "llm_scope": "none",
    "zero_llm": true,
    "api_key_enabled": false
  }
}
```

---

## Project Structure

```text
TaskPilot/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app, middleware, router wiring
│   │   ├── config.py            # Environment and database settings
│   │   ├── database.py          # SQLAlchemy engine and session setup
│   │   ├── models/              # Source events, tasks, priorities, quality, plans, runs
│   │   ├── schemas/             # Pydantic request/response models
│   │   ├── routers/             # Orchestrator, ingest, extract, fuse, quality, prioritize, planner, tasks, chat, users
│   │   └── services/            # Pipeline orchestration and stage services
│   ├── agents/                  # Deterministic extraction, validation, fusion, quality, priority, planning
│   ├── tests/                   # Accuracy, API, and end-to-end tests + golden dataset
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── pages/               # Dashboard, Tasks, Quality, Priority, Planner, ChatPage
│   │   ├── components/          # Layout, dashboard, tasks, priority, quality, planner, common UI
│   │   ├── constants/           # Shared priority, status, platform, workload, chat, pipeline config
│   │   ├── context/             # Theme and live pipeline state
│   │   ├── hooks/               # User directory hook
│   │   ├── services/            # Axios API client and normalized errors
│   │   └── utils/               # Date, format, task, plan, and notification helpers
│   ├── public/logo.svg
│   ├── vite.config.js
│   └── package.json
├── data/                        # Demo workspace JSON files (GitHub, Slack, email, calendar, meetings, users)
├── api/index.py                 # Serverless entry point
├── .github/workflows/ci.yml     # CI: backend tests + frontend production build
├── start.bat                    # Windows one-command dev launcher
├── LICENSE
└── README.md
```

---

## Testing

### Backend

```bash
cd backend
python -m pytest tests -q
```

**17 tests passing** at the time of writing.

| Test file | Coverage |
|---|---|
| `tests/test_accuracy.py` | Golden-dataset extraction, validation, urgency, and deduplication accuracy thresholds |
| `tests/test_pipeline_e2e.py` | Stage execution order, atomic savepoint rollback on failure, scheduler behavior, and unusual input handling |
| `tests/test_api.py` | Health, error handling, API key gate, rate limiting, task CRUD/status/workload, ranked task fields, users directory, GitHub import (mocked), and chat injection |

### Frontend

```bash
cd frontend
npm run build
```

This validates the production Vite bundle. There is currently no automated frontend test runner configured.

### Continuous Integration

GitHub Actions (`.github/workflows/ci.yml`) runs on pushes and pull requests to `main`:

- Backend: Python 3.13 bytecode compile check and the full pytest suite (`test_accuracy.py`, `test_pipeline_e2e.py`, `test_api.py`).
- Frontend: Node.js 24 dependency install and production build (`npm ci && npm run build`).

---

## Limitations

- **Single workspace:** There are no user accounts or roles; only an optional shared API key protects the API.
- **Rules, not semantic understanding:** Unfamiliar wording and non-English text may be missed. This is the cost of the zero-LLM design.
- **SQLite only:** The project has no migration system, and serverless `/tmp` storage is temporary.
- **Limited live connectors:** Only GitHub is fetched live. Slack, email, calendar, and meetings use demo files or the custom events API.
- **Simple planning:** Fixed 09:00–18:00 workday with no time zones. Long tasks are split into labelled sessions; only tasks that fit the selected day are scheduled. Multi-day planning does not account for meetings. The planner uses the workspace backlog for the selected user's calendar rather than filtering strictly by task assignee.
- **Full sync resets demo data:** Manually added tasks may be removed on the next full sync; use incremental injection/event paths when adding work.
- **No frontend automated tests:** CI builds the frontend but does not run UI tests.
- **In-memory rate limits:** Limits reset on restart and are tracked per process.

---

## Next Steps

- Deployment configuration and a durable database for multi-instance hosting
- User accounts, authentication, and roles
- Live connectors for Slack, email, calendar, and Jira
- Larger golden dataset and additional accuracy tests
- Frontend tests and code splitting for the production bundle
- Configurable work hours, holidays, and time zones

---

## Author and License

Built by **[Anil Pradhan](https://github.com/Anil-Pradhan-web)**.

MIT License. See [LICENSE](LICENSE).
