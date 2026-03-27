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
- **State:** In-memory Portfolio class
- **Future:** Kalshi/Polymarket API, worldmonitor integration, knowledge graph

---

## .env Required

```
OPENAI_API_KEY=sk-...
DEEPQUANT_MODEL=gpt-4.1-nano   # optional, defaults to gpt-4.1-nano
```
