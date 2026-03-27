# Deep Quant — Agent Assignments

## What We're Building

An autonomous prediction market trading swarm (Kalshi/Polymarket style) that:
- Asks the user what they want to trade via conversational onboarding
- Discovers markets, debates YES/NO, judges, executes, monitors — in a never-stopping loop
- Uses **real Swarms framework architectures** — agents talk to each other in natural language
- The terminal output IS the UI — you see every agent's Rich panel, handoff, debate, and decision
- User can interrupt (Ctrl+C), change goals, and the swarm adapts

---

## Agent 1 — Main App & UI (Claude Opus instance 1)

**Owner:** This instance

**Responsibilities:**
- `deepquant/main.py` — the full application: onboarding, trading loop, Ctrl+C interrupt handling
- `deepquant/prompts.py` — all agent system prompts
- `deepquant/__init__.py`, `deepquant/__main__.py` — package entry points
- Ensuring all swarms architectures are wired up and visible
- The overall trading loop logic (discover → debate → judge → trade → monitor → repeat)
- Parsing agent outputs into trade decisions
- Portfolio state tracking

**Swarms architectures currently used:**
1. `MixtureOfAgents` — Market Discovery (3 parallel scanners + aggregator)
2. `GroupChat` — YES/NO Debate (4 agents, 3 rounds: Researcher, YES Advocate, NO Advocate, Sentiment)
3. `SequentialWorkflow` — Judgment pipeline (Judge → Risk Manager)
4. `HierarchicalSwarm` — Portfolio Monitoring (Director delegates to specialists)

**Swarms architectures to add:**
5. `AgentRearrange` — Fan-out research (one researcher fans out to multiple analysts)
6. `DebateWithJudge` — Built-in pro/con + judge for individual market evaluation
7. `MajorityVoting` — Consensus voting on final trade decisions
8. Agent `handoffs` — Director agent delegating via the handoff tool

**Key files:**
```
deepquant/
├── __init__.py          # Package init
├── __main__.py          # python -m deepquant entry
├── main.py              # THE app — onboarding, loop, all swarm orchestration
└── prompts.py           # All agent system prompts
```

**How to run:**
```bash
cd ~/hackathons/deep-quant
python -m deepquant
```

**Key design decisions:**
- NO custom dashboard — the swarms Rich panels ARE the UI (`print_on=True`, `streaming_on=True`)
- Agents are created with `verbose=True` so you see full handoff/delegation panels
- The onboarding is conversational (an actual agent chats with you, not hardcoded prompts)
- The loop NEVER stops — each cycle discovers new markets, debates them, trades, monitors
- Ctrl+C pauses and lets user change strategy, then resumes

---

## Agent 2 — (Unassigned)

**Potential responsibilities:**
- Real data integration (Kalshi API, Polymarket API, news feeds)
- Connection to `~/hackathons/worldmonitor` for live event data
- Knowledge graph / website backend
- Additional swarm architectures and agent specializations
- Performance tracking, Brier scores, model calibration

---

## Architecture Overview

```
User Input (conversational)
    │
    ▼
┌─────────────────────────────────────────────┐
│  PHASE 1: MARKET DISCOVERY                  │
│  Architecture: MixtureOfAgents              │
│  Scanner-Alpha ─┐                           │
│  Scanner-Beta  ─┼──▶ Market-Aggregator      │
│  Scanner-Gamma ─┘                           │
└─────────────────────────────────────────────┘
    │ Top 3 markets
    ▼
┌─────────────────────────────────────────────┐
│  PHASE 2: YES/NO DEBATE (per market)        │
│  Architecture: GroupChat (3 rounds)         │
│  Research-Analyst ◄──► YES-Advocate         │
│       ▲                    ▲                │
│       ▼                    ▼                │
│  Sentiment-Analyst ◄──► NO-Advocate         │
└─────────────────────────────────────────────┘
    │ Debate transcript
    ▼
┌─────────────────────────────────────────────┐
│  PHASE 3: JUDGMENT & RISK                   │
│  Architecture: SequentialWorkflow           │
│  Chief-Judge ──▶ Risk-Manager               │
│  (verdict)       (approve/reject)           │
└─────────────────────────────────────────────┘
    │ Trade decision
    ▼
┌─────────────────────────────────────────────┐
│  PHASE 4: EXECUTION                         │
│  Paper trade executed, portfolio updated    │
└─────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────┐
│  PHASE 5: PORTFOLIO MONITORING              │
│  Architecture: HierarchicalSwarm            │
│  Director ──▶ Portfolio-Monitor             │
│           ──▶ Update-Researcher             │
└─────────────────────────────────────────────┘
    │
    ▼
  Loop back to Phase 1 (never stops)
```

---

## Tech Stack

- **Framework:** Swarms (multi-agent orchestration)
- **LLM:** gpt-4.1-nano (fast/cheap for demos), configurable via DEEPQUANT_MODEL env var
- **Terminal UI:** Swarms native Rich panels (print_on=True, streaming_on=True)
- **State:** In-memory Portfolio class + Aerospike persistence (optional)
- **Database:** Aerospike (optional — falls back to in-memory if unavailable)
- **Future:** Kalshi/Polymarket API, worldmonitor integration, knowledge graph

---

## .env Required

```
OPENAI_API_KEY=sk-...
DEEPQUANT_MODEL=gpt-4.1-nano   # optional, defaults to gpt-4.1-nano
```

---

## Aerospike Setup (Optional)

Aerospike gives DeepQuant persistent storage so your positions, trades, and research survive app restarts. If you skip this, the app still works — it just runs in-memory like before.

### 1. Start Docker Desktop

Open Docker Desktop and make sure it's running.

### 2. Start Aerospike

```bash
docker run -d --name aerospike -p 3000-3002:3000-3002 \
  -v ./aerospike.conf:/opt/aerospike/etc/aerospike.conf \
  container.aerospike.com/aerospike/aerospike-server \
  --config-file /opt/aerospike/etc/aerospike.conf
```

The `aerospike.conf` file is already in the repo. It enables TTL support (auto-expiring records).

### 3. Install the Python client

```bash
pip install aerospike
```

### 4. Run DeepQuant

```bash
python -m deepquant
```

If Aerospike is running, you'll see a green "AERO" indicator in the header and an AEROSPIKE panel in the bottom-right of the UI. If it's not running, the app works normally in memory-only mode.

### 5. Demo the Aerospike features

```bash
python3 demo_aerospike.py
```

Interactive walkthrough that shows all 7 Aerospike features with live data. Good for presenting to judges.

### Troubleshooting

- **"Failed to connect"** — Make sure Docker is running and the container is up: `docker ps | grep aerospike`
- **Container won't start** — If port 3000 is taken: `docker rm -f aerospike` and try again
- **No `aerospike` module** — Run `pip install aerospike`
- **App works but AERO shows offline** — Both the Docker container AND the pip package are needed

---

## Overmind Setup (Agent Observability & Optimization)

Overmind traces every LLM call your agents make, scores them with an LLM judge, and suggests prompt/model improvements. It runs fully locally via Docker — each team member needs their own instance.

### 1. Clone and start Overmind

```bash
git clone https://github.com/overmind-core/overmind.git ~/overmind
cd ~/overmind
cp .env.example .env
```

Edit `~/overmind/.env` and add your OpenAI key (same one you use for deepquant):
```
OPENAI_API_KEY=sk-...
```

> **Note:** If the Docker build fails on `ghcr.io/astral-sh/uv`, edit `~/overmind/Dockerfile` and change
> `COPY --from=ghcr.io/astral-sh/uv:0.11.0` to `COPY --from=astral/uv:0.11.0`

Then start it:
```bash
make run
```

First run takes a few minutes. It spins up 6 containers (postgres, valkey, api, celery-worker, celery-beat, frontend), runs migrations, and creates a default admin user.

### 2. Grab your API key

Check the API container logs for the auto-generated token:
```bash
docker compose logs api | grep "API token"
```

It will look like: `ovr_core_4e8c80c83189...`

Or log into the UI at `http://localhost:5173` with `admin` / `admin` and find it in project settings.

### 3. Install the Python SDK

```bash
pip install overmind-sdk httpx
```

### 4. Add to your deepquant `.env`

```
OVERMIND_API_KEY=ovr_core_your_token_here
OVERMIND_API_URL=http://localhost:8000
```

### 5. Run deepquant

```bash
cd ~/sponsors/deepquant   # or wherever the repo is
python -m deepquant
```

You should see `overmind connected` at startup. Every agent LLM call is now traced.

### 6. View the dashboards

**Web UI:** `http://localhost:5173` — login with `admin` / `admin`, click Traces or Agents

**Terminal:** Press `Ctrl+C` to pause deepquant, then type any of these:

| Command | What it shows |
|---|---|
| `/overmind` | Full dashboard (cost + agents + improvements) |
| `/overmind cost` | Per-agent cost/token/latency breakdown |
| `/overmind agents` | Discovered agents with scores |
| `/overmind suggest` | Prompt improvements & model swap suggestions |
| `/overmind traces` | Recent trace browser |
| `/overmind help` | Command reference |

`/om` works as shorthand for `/overmind`.

### What Overmind does automatically

- **Traces** every LLM call with full input/output, tokens, cost, latency
- **Discovers agents** from prompt templates after ~10 calls
- **Scores spans** via LLM judge on quality criteria
- **Suggests prompt improvements** — generates better prompts, replays against historical traces, compares scores
- **Backtests models** — replays traces through alternative models (e.g. gpt-5-mini, claude-haiku) to find cost/quality wins

### Troubleshooting

- **`overmind init skipped: No Overmind API key`** — `OVERMIND_API_KEY` not in your `.env` or `.env` has parse errors (no backticks, no markdown)
- **Terminal shows "No agents" but web UI works** — Restart deepquant so it picks up the fixed `overmind_panel.py`
- **Scores are 0/N** — Give Celery a few minutes; evaluation tasks run periodically
- **`make run` fails on ghcr.io** — See the Dockerfile fix note in step 1
- **Port 5432 already in use** — Another Postgres is running; stop it or change the port in `docker-compose.yml`
