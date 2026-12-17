<div align="center">

<img src="frontend/public/logo.svg" alt="TaskPilot logo" width="90" />

# TaskPilot

**Turn scattered work messages into one ranked, ready-to-do task list. No LLM needed.**

[![CI](https://github.com/Anil-Pradhan-web/TaskPilot/actions/workflows/ci.yml/badge.svg)](https://github.com/Anil-Pradhan-web/TaskPilot/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![Zero LLM](https://img.shields.io/badge/LLM%20calls-zero-111827)

[The Problem](#the-problem) · [Features](#features) · [How It Works](#how-it-works) · [Challenges](#challenges-and-how-i-solved-them) · [Quick Start](#quick-start) · [API](#api-overview) · [Tests](#testing) · [Limitations](#limitations)

</div>

---

## The Problem

Work for an engineer does not arrive as clean tickets.

- A pull request waits on GitHub.
- A teammate asks for help on Slack.
- A customer problem arrives by email.
- One useful line is hidden in meeting notes.

The result: duplicate tasks, missing owners, vague titles, and no clear order of what to do first.

**TaskPilot collects all of these into one backlog, cleans it up, ranks it, and plans your day around your meetings.**

> **Screenshots:** add 3-4 images here (Command Center, Priority Queue, Daily Planner, Incident Desk).
> Example: `![Priority Queue](docs/images/priority.png)`

---

## Features

| Feature | What it does |
|---|---|
| **Many sources** | Reads GitHub, Slack, email, calendar, and meeting notes. Can also fetch live GitHub issues and PRs |
| **Hidden task finder** | Finds tasks that nobody wrote as a ticket, such as "can you check the payment error?" in a Slack message |
| **Duplicate merging** | Combines the same task coming from different places into one, and keeps links back to every source |
| **Quality check** | Scores each task out of 100 on seven points and asks up to three questions about what is missing |
| **Smart ranking** | Ranks tasks with a clear formula and explains why each task got its rank |
| **Daily planner** | Builds a 09:00-18:00 plan around your meetings, with breaks and a safety buffer |
| **Incident Desk** | Type `/inject P1: checkout returns 503` and the whole backlog re-ranks |
| **Web app** | Six pages with dark/light theme, search, filters, and a report export |

---

## Why "zero LLM"?

TaskPilot does **not** call any AI model. This was a choice, not a limit:

- **Same input gives the same output.** Results can be repeated and tested.
- **Every rank can be explained.** Each task shows the reasons behind its score.
- **It is free and fast.** No API keys, no rate limits, no model cost. A full run on the demo data takes under half a second on my machine.
- **It works offline.**

The `/health` endpoint reports `zero_llm: true`, and `requirements.txt` has no model packages.

The trade-off: the rules work best on English text and common phrases. See [Limitations](#limitations).

---

## How It Works

### The six steps

```mermaid
flowchart LR
    A["1. Ingest<br/>collect events"] --> B["2. Extract<br/>find tasks"]
    B --> C["3. Fuse<br/>merge duplicates"]
    C --> D["4. Quality<br/>score and question"]
    D --> E["5. Prioritize<br/>rank tasks"]
    E --> F["6. Plan<br/>schedule the day"]
```

| Step | Input | Output | Method |
|---|---|---|---|
| 1. Ingest | JSON files, custom events, GitHub API | Source events | Unique key `(source, source_id)` so the same event is never stored twice |
| 2. Extract | Source events | Task candidates | Rules for action verbs, urgency words, deadlines. Slack, email, and meetings are checked for hidden tasks |
| 3. Fuse | Candidates | Master tasks | TF-IDF similarity, title matching, and shared IDs (PR, Jira, incident, CVE) |
| 4. Quality | Master tasks | Quality reports | Seven checks, each scored 0-100, then averaged |
| 5. Prioritize | Tasks and quality | Ranked list | Weighted formula plus boosts and penalties |
| 6. Plan | Ranked tasks and meetings | Daily plan | Interval scheduling in 15-minute steps |

### Architecture

```mermaid
flowchart TB
    UI["React 18 + Vite<br/>6 pages"] -->|"HTTP / JSON"| API["FastAPI<br/>request ID, optional API key, rate limits, CORS"]
    API --> ORCH["Orchestrator<br/>runs the 6 steps"]
    ORCH --> AGENTS["Rule-based stages<br/>extraction, fusion, quality, priority, planning"]
    ORCH --> DB[("SQLite<br/>events, tasks, scores, plans, runs")]
    DATA[("data/*.json")] --> ORCH
    GH["GitHub REST API"] --> ORCH
```

### How a task gets its rank

Each task gets a score out of 10 from seven weighted factors:

| Factor | Weight |
|---|---:|
| Severity | 24% |
| Production impact | 18% |
| Customer impact | 16% |
| Deadline | 12% |
| Blocker | 10% |
| Business impact | 10% |
| Task quality | 10% |

Then:
- Vague titles are multiplied by **0.55** and reporting-only work by **0.72**.
- A blocked task gets **+1.5** (maximum 10).
- Finished tasks get a fixed 1.0 so they sit at the bottom.
- A developer is flagged as **overloaded** with more than 3 open tasks or more than 10 estimated hours.

### The seven quality checks

Clear title · reproduction steps or scope · error logs · environment · expected behavior · severity clarity · ownership.

A task is `actionable` (score 55 or more), `needs_info` (below 55), or `blocked`.

---

## Demo Run Results

One full run on the bundled demo data (fresh SQLite database, one run on my machine). These are sample numbers, not benchmarks.

| Metric | Result |
|---|---|
| Source events | 52 (GitHub 11, Slack 18, Email 8, Calendar 11, Meetings 4) |
| Task candidates | 61 (11 explicit, 50 hidden) |
| Master tasks after merging | 52 |
| Average quality score | 66.3 / 100 |
| Quality results | 44 actionable, 5 needs info, 3 blocked |
| Full pipeline time | 392 ms |

---

## Challenges and How I Solved Them

These are the real problems behind the project and the choices I made.

### 1. The same task shows up in five places
**Problem:** A bug can appear as a GitHub issue, a Slack message, and an email, with different wording each time.
**Solution:** I combine TF-IDF similarity, title matching, text overlap, and shared IDs like PR or incident numbers. If the assignee or deadline differs, the match threshold gets stricter. Every merged task keeps links back to its sources.

### 2. Many tasks are never written as tasks
**Problem:** "Can someone look at the checkout error before the demo?" is a task, but it is chat text.
**Solution:** Rule-based extraction looks for action verbs, urgency words, severity words, and deadlines, and filters out "FYI" messages. The checks run in parallel across events.

### 3. Rankings that nobody can explain
**Problem:** A black-box score is hard to trust.
**Solution:** A fixed weighted formula where every rank comes with a readable reason list.

### 4. A failed run should not leave a broken database
**Problem:** If step 4 crashes after steps 1-3 wrote data, the backlog is half updated.
**Solution:** The orchestrator runs the pipeline inside a database `SAVEPOINT`. If a step fails, its writes are rolled back and the failed run is recorded. A test checks this by injecting a failure.

### 5. Running the same input twice should not double the data
**Problem:** Re-ingesting events can create duplicates.
**Solution:** Every event has a unique `(source, source_id)` key. If there is no ID, a SHA-256-based one is generated.

### 6. A realistic day plan
**Problem:** Meetings are fixed, focus time is limited, and work always overflows.
**Solution:** The planner protects meetings, reserves buffer time, caps focus blocks at 2 hours, adds short breaks, and returns tasks that do not fit as `overflow`. The load status is `healthy`, `moderate`, or `overloaded`.

### 7. Messy or bad input
**Problem:** Titles like "todo", empty strings, or values like `"none"` and `"null"` break pipelines.
**Solution:** A validation layer rejects noise titles, clamps numbers to safe ranges, and turns blank markers into `None`.

### 8. Protecting a simple API
**Problem:** Open endpoints can be abused, even in a small project.
**Solution:** Optional API key (constant-time comparison), per-IP rate limits on the expensive endpoints, request IDs on every response, and a generic 500 message so internals are not exposed.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.13, FastAPI, Uvicorn, Pydantic 2 |
| Database | SQLAlchemy 2, SQLite (WAL mode locally) |
| Algorithms | Python standard library only (`re`, `math`, `difflib`, `concurrent.futures`, SHA-256). No ML or LLM packages |
| Integrations | `httpx` for the GitHub REST API |
| Frontend | React 18, Vite 5, Tailwind CSS, React Router, Axios, react-markdown |
| Testing and CI | pytest, GitHub Actions |

---

## Quick Start

**You need:** Python (CI uses 3.13) and Node.js 24.

### Windows, one command

Run `start.bat`. It starts the backend and frontend and waits for the health check.

### Manual setup

```bash
# Backend
cd backend
python -m pip install -r requirements.txt
cp .env.example .env
python -m uvicorn app.main:app --reload --port 8000

# Frontend (new terminal)
cd frontend
npm install
npm run dev
```

| What | URL |
|---|---|
| App | http://localhost:5173 |
| API docs | http://localhost:8000/docs |
| Health | http://localhost:8000/health |

On first start, the app runs the pipeline on the demo data so you see results immediately.

### Main settings (`backend/.env`)

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./taskpilot.db` | Database |
| `TASKPILOT_API_KEY` | empty | If set, `/api/v1/*` needs an `X-API-Key` header |
| `CORS_ORIGINS` | localhost:5173, localhost:3000 | Allowed frontends |
| `GITHUB_TOKEN` | empty | Higher rate limits for live GitHub import |
| `TASKPILOT_AUTO_SEED` | `1` | Run the pipeline on the demo data at first start |

---

## API Overview

Interactive docs are at `/docs`. Main endpoints:

| Method | Endpoint | What it does |
|---|---|---|
| `POST` | `/api/v1/orchestrate/run` | Run the full pipeline in the background |
| `GET` | `/api/v1/orchestrate/latest` | Latest run and summary numbers |
| `POST` | `/api/v1/ingest/events` | Add custom events, optionally re-run the pipeline |
| `POST` | `/api/v1/ingest/github` | Import issues and PRs from a repo |
| `GET` | `/api/v1/tasks/ranked` | Ranked tasks with reasons |
| `GET` | `/api/v1/tasks/{id}` | One task with quality, priority, and source links |
| `POST` | `/api/v1/daily-plan` | Build a plan for a date |
| `POST` | `/api/v1/chat` | Ask about the backlog, or `/inject` an urgent task |

Example:

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"/inject P1 task: Payment checkout returns 503 on Safari"}'
```

---

## Testing

```bash
cd backend
python -m pytest tests -q
```

**14 tests**, all passing at the time of writing. Update this number when it changes.

| Test file | What it checks |
|---|---|
| `test_accuracy.py` | Extraction against a golden dataset. Recall, precision, urgency accuracy, and dedup accuracy must each be at least 85% |
| `test_pipeline_e2e.py` | Stage order, rollback when a stage fails, scheduler behavior, handling of unusual input |
| `test_api.py` | Health, errors, API key gate, rate limiting, task create/update, GitHub import (mocked), chat |

**CI** (GitHub Actions) runs the backend tests and a production build of the frontend on every push and pull request to `main`.

---

## Limitations

- **One workspace, no accounts.** There is only an optional shared API key.
- **Rules, not meaning.** Unfamiliar wording and non-English text may be missed. This is the cost of having no LLM.
- **SQLite only.** Serverless `/tmp` storage is temporary, and there are no migrations.
- **Limited live connectors.** Only GitHub is fetched live. Slack, email, calendar, and meetings use demo files or the custom events API.
- **Simple planning.** Fixed 09:00-18:00 day, no time zones. The multi-day planner ignores meetings.
- **A full sync resets the demo data.** Manually added tasks are removed on the next full sync. Use the incremental paths to add tasks.
- **No frontend tests.** CI only builds the frontend.
- **Rate limits are in memory.** They reset on restart and are per process.

## Next Steps

- Deployment config and a durable database for multi-instance hosting
- User accounts and roles
- Live connectors for Slack, email, calendar, and Jira
- Larger golden dataset for the accuracy tests
- Frontend tests and code splitting
- Configurable work hours and time zones

---

## Author and License

Built by **[Anil Pradhan](https://github.com/Anil-Pradhan-web)**.

MIT License. See [LICENSE](LICENSE).
