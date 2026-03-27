"""
Deep Quant — Autonomous Prediction Market Trading Swarm
========================================================
Uses Swarms multi-agent architectures: GroupChat debates, HierarchicalSwarm
delegation, MixtureOfAgents analysis, SequentialWorkflow pipelines.

Agents talk to each other in natural language. You see everything.
It never stops trading.
"""

import json
import os
import re
import sys
import time
from datetime import datetime

from dotenv import load_dotenv
from loguru import logger as loguru_logger
from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from rich import box
from rich.align import Align
from rich.table import Table

from swarms import Agent
from swarms.structs.groupchat import GroupChat
from swarms.structs.mixture_of_agents import MixtureOfAgents
from swarms import SequentialWorkflow
from swarms.structs.hiearchical_swarm import HierarchicalSwarm
from swarms import AgentRearrange

from deepquant.prompts import (
    ONBOARDING_PROMPT,
    MARKET_SCANNER_PROMPT,
    YES_ADVOCATE_PROMPT,
    NO_ADVOCATE_PROMPT,
    RESEARCH_ANALYST_PROMPT,
    SENTIMENT_ANALYST_PROMPT,
    JUDGE_PROMPT,
    RISK_MANAGER_PROMPT,
    PORTFOLIO_MONITOR_PROMPT,
)
from deepquant.overmind_panel import (
    handle_command as overmind_handle_command,
    render_cycle_ticker as overmind_cycle_ticker,
    is_overmind_reachable,
)
from deepquant.data_feeds import DataFeed

# ─── Dashboard State Bridge ──────────────────────────────────────────────
_STATE_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "agent_workspace", "deepquant_state.json")
_events_log: list[dict] = []

def _log_event(agent: str, event_type: str, content: str) -> None:
    _events_log.append({
        "timestamp": datetime.now().isoformat(),
        "type": event_type,
        "agent": agent,
        "content": content,
    })
    if len(_events_log) > 100:
        _events_log.pop(0)

def _write_dashboard_state(
    portfolio: "Portfolio",
    current_phase: str = "",
    phase_num: int = 0,
    goal: str = "",
) -> None:
    """Write state JSON for the WorldMonitor dashboard."""
    NODES = [
        {"id": "MarketScanner", "group": "scan", "layer": 1, "active": False, "done": False},
        {"id": "YES-Advocate", "group": "analysis", "layer": 2, "active": False, "done": False},
        {"id": "NO-Advocate", "group": "analysis", "layer": 3, "active": False, "done": False},
        {"id": "Research-Analyst", "group": "analysis", "layer": 4, "active": False, "done": False},
        {"id": "Sentiment-Analyst", "group": "analysis", "layer": 5, "active": False, "done": False},
        {"id": "Chief-Judge", "group": "synthesis", "layer": 6, "active": False, "done": False},
        {"id": "Risk-Manager", "group": "risk", "layer": 7, "active": False, "done": False},
        {"id": "Portfolio-Monitor", "group": "execution", "layer": 8, "active": False, "done": False},
    ]
    EDGES = [
        {"source": "MarketScanner", "target": "YES-Advocate", "active": False},
        {"source": "MarketScanner", "target": "NO-Advocate", "active": False},
        {"source": "MarketScanner", "target": "Research-Analyst", "active": False},
        {"source": "MarketScanner", "target": "Sentiment-Analyst", "active": False},
        {"source": "YES-Advocate", "target": "Chief-Judge", "active": False},
        {"source": "NO-Advocate", "target": "Chief-Judge", "active": False},
        {"source": "Research-Analyst", "target": "Chief-Judge", "active": False},
        {"source": "Sentiment-Analyst", "target": "Chief-Judge", "active": False},
        {"source": "Chief-Judge", "target": "Risk-Manager", "active": False},
        {"source": "Risk-Manager", "target": "Portfolio-Monitor", "active": False},
    ]
    PHASE_MAP = {
        "discovery": 1, "debate": 3, "judgment": 6, "risk": 7, "monitor": 8, "idle": 0,
    }
    PHASE_NAMES = {
        0: "Idle", 1: "Market Discovery", 3: "YES/NO Debate",
        6: "Judgment", 7: "Risk Check", 8: "Monitoring",
    }
    layer = PHASE_MAP.get(current_phase, phase_num)
    for n in NODES:
        n["active"] = n["layer"] == layer
        n["done"] = n["layer"] < layer if layer > 0 else False
    for e in EDGES:
        src_layer = next((n["layer"] for n in NODES if n["id"] == e["source"]), 0)
        e["active"] = src_layer <= layer and layer > 0

    positions = []
    for p in portfolio.positions:
        positions.append({
            "ticker": p.get("market", "?")[:40],
            "side": p.get("side", "?"),
            "entryPrice": p.get("entry_price", 0),
            "currentPrice": p.get("entry_price", 0),
            "quantity": p.get("contracts", 0),
            "pnl": 0,
            "score": p.get("our_probability", 0),
            "thesis": p.get("market", ""),
        })

    trades = []
    for t in portfolio.trades[-20:]:
        trades.append({
            "timestamp": t.get("timestamp", ""),
            "ticker": t.get("market", "?")[:40],
            "action": f"BUY {t.get('side', '?')}",
            "price": t.get("entry_price", 0),
            "quantity": t.get("contracts", 0),
        })

    state = {
        "timestamp": time.time(),
        "cycle": portfolio.cycle,
        "currentLayer": layer,
        "layerName": PHASE_NAMES.get(layer, current_phase),
        "capital": portfolio.capital,
        "initialCapital": portfolio.starting_capital,
        "totalPnl": portfolio.capital - portfolio.starting_capital,
        "goal": goal,
        "riskTolerance": "",
        "tickers": [p.get("market", "")[:30] for p in portfolio.positions[-5:]],
        "positions": positions,
        "trades": trades,
        "events": _events_log[-50:],
        "graph": {"nodes": NODES, "edges": EDGES},
        "activeAgents": [n["id"] for n in NODES if n["active"]],
    }
    try:
        os.makedirs(os.path.dirname(_STATE_PATH), exist_ok=True)
        with open(_STATE_PATH, "w") as f:
            json.dump(state, f, default=str)
    except Exception:
        pass

# ─── Config ───────────────────────────────────────────────────────────────────
MODEL = os.environ.get("DEEPQUANT_MODEL", "gpt-4.1-nano")
console = Console()

BANNER = r"""
 ____                    ___                    _
|  _ \  ___  ___ _ __   / _ \ _   _  __ _ _ __ | |_
| | | |/ _ \/ _ \ '_ \ | | | | | | |/ _` | '_ \| __|
| |_| |  __/  __/ |_) || |_| | |_| | (_| | | | | |_
|____/ \___|\___| .__/  \__\_\\__,_|\__,_|_| |_|\__|
                |_|
"""


def _suppress_noise():
    """Silence swarms' verbose logging so agent Rich panels shine through."""
    loguru_logger.disable("swarms")
    for name in ["swarms", "litellm", "httpx", "openai", "httpcore", "urllib3"]:
        import logging
        logging.getLogger(name).setLevel(logging.CRITICAL)


# ─── Agent Factory ────────────────────────────────────────────────────────────

def make_agent(name: str, prompt: str, model: str = None, **kwargs) -> Agent:
    """Create a swarms Agent with visible Rich output."""
    defaults = dict(
        agent_name=name,
        system_prompt=prompt + f"\n\nCurrent date: {datetime.now().strftime('%B %d, %Y %H:%M')}",
        model_name=model or MODEL,
        max_loops=1,
        streaming_on=True,     # Token-by-token Rich Live panels
        print_on=True,         # Show Rich panel for every response
        verbose=True,          # Extra logging between panels
        dynamic_temperature_enabled=True,
        max_tokens=2048,
    )
    defaults.update(kwargs)
    return Agent(**defaults)


# ─── Portfolio Tracker ─────────────────────────────────────────────────────────
# Thin wrapper around dict-based positions for the Swarms trading loop.
# Kept intentionally simple — the full dataclass-based Portfolio lives in
# portfolio.py and is used by engine.py for the 12-layer pipeline.

class Portfolio:
    """Tracks positions, P&L, and trade history for the Swarms trading loop."""

    def __init__(self, capital: float = 100_000):
        self.starting_capital = capital
        self.capital = capital
        self.positions: list[dict] = []
        self.trades: list[dict] = []
        self.cycle = 0

    def execute_trade(self, market: str, side: str, probability: float,
                      market_price: float, edge: float, size_pct: float):
        cost = self.capital * (size_pct / 100)
        if cost > self.capital:
            cost = self.capital * 0.05  # fallback to 5%
        self.capital -= cost
        position = {
            "market": market,
            "side": side,
            "entry_price": market_price / 100,
            "cost": cost,
            "contracts": int(cost / (market_price / 100)) if market_price > 0 else 0,
            "our_probability": probability,
            "edge": edge,
            "timestamp": datetime.now().isoformat(),
        }
        self.positions.append(position)
        self.trades.append(position)
        _log_event("TradeExecutor", "trade_executed", f"BUY {side} on {market[:40]}")
        _write_dashboard_state(self, "risk", 7, "")
        return position

    def summary_str(self) -> str:
        lines = [f"Capital: ${self.capital:,.2f} | Positions: {len(self.positions)} | Trades: {len(self.trades)}"]
        for p in self.positions[-5:]:
            lines.append(f"  {p['side'].upper()} {p['market'][:60]} @ {p['entry_price']:.0%} | ${p['cost']:,.0f}")
        return "\n".join(lines)


# ─── Swarm Architectures ─────────────────────────────────────────────────────

def run_onboarding() -> dict:
    """Conversational onboarding via a single agent with interactive mode."""
    console.print(Panel(
        Align.center(Text(BANNER, style="bold cyan")),
        subtitle="[dim]Autonomous Prediction Market Trading Swarm • Powered by Swarms[/dim]",
        border_style="cyan", box=box.DOUBLE, padding=(1, 2),
    ))
    console.print()
    console.print("[bold cyan]Deep Quant[/bold cyan] will ask you a few questions to calibrate the swarm.\n")

    onboarder = make_agent("Onboarding-Concierge", ONBOARDING_PROMPT, streaming_on=True)
    # Interactive conversation loop
    config = None
    user_msg = "Hi, I want to start trading prediction markets. Help me set up."
    for _ in range(5):
        response = onboarder.run(user_msg)
        # Try to extract JSON config from response
        json_match = re.search(r'\{[^{}]*"ready"\s*:\s*true[^{}]*\}', response, re.DOTALL | re.IGNORECASE)
        if json_match:
            try:
                config = json.loads(json_match.group())
                break
            except json.JSONDecodeError:
                pass
        # Get user input for next round
        console.print()
        user_msg = console.input("[bold cyan]You>[/bold cyan] ")
        if not user_msg.strip():
            user_msg = "Sounds good, let's go with moderate risk and $100k on crypto and economics."

    if not config:
        config = {"goal": "Trade prediction markets", "capital": 100000,
                  "risk_tolerance": "moderate", "sectors": ["crypto", "economics"], "ready": True}
    return config


def run_market_discovery(goal: str, sectors: list[str]) -> str:
    """
    ARCHITECTURE: MixtureOfAgents
    Multiple scanners search in parallel, aggregator picks the best markets.
    """
    console.print(Panel(
        "[bold]PHASE 1: MARKET DISCOVERY[/bold]\n"
        "[dim]Architecture: MixtureOfAgents — 3 parallel scanners + aggregator[/dim]",
        border_style="magenta", box=box.HEAVY,
    ))

    scanner1 = make_agent("Scanner-Alpha", MARKET_SCANNER_PROMPT +
        f"\nFocus on: {', '.join(sectors[:2]) if sectors else 'all categories'}. Goal: {goal}")
    scanner2 = make_agent("Scanner-Beta", MARKET_SCANNER_PROMPT +
        f"\nFocus on: economics, politics. Look for contrarian opportunities. Goal: {goal}")
    scanner3 = make_agent("Scanner-Gamma", MARKET_SCANNER_PROMPT +
        f"\nFocus on: crypto, tech, emerging trends. Goal: {goal}")

    aggregator = make_agent("Market-Aggregator",
        "You are the Market Aggregator. You receive market scans from 3 different scanners. "
        "Pick the TOP 3 most tradeable markets with the highest edge potential. "
        "Output them as a JSON array with fields: question, market_yes_price, category, rationale."
        f"\n\nCurrent date: {datetime.now().strftime('%B %d, %Y')}")

    moa = MixtureOfAgents(
        agents=[scanner1, scanner2, scanner3],
        aggregator_agent=aggregator,
        layers=1,
        output_type="final",
    )

    result = moa.run(
        f"Scan prediction markets for the best trading opportunities.\n"
        f"User goal: {goal}\nSectors: {', '.join(sectors) if sectors else 'all'}\n"
        f"Find markets with mispriced probabilities where we have edge."
    )
    return result


def run_yes_no_debate(market_question: str, market_price: int, real_data_context: str = "") -> str:
    """
    ARCHITECTURE: GroupChat
    YES Advocate, NO Advocate, Research Analyst, and Sentiment Analyst
    debate the market question in a group chat. 3 rounds.
    """
    console.print(Panel(
        f"[bold]PHASE 2: YES/NO DEBATE[/bold]\n"
        f"[dim]Architecture: GroupChat — 4 agents, 3 rounds of debate[/dim]\n\n"
        f'[bold white]"{market_question}"[/bold white]\n'
        f"[dim]Market price: YES @ {market_price}¢ | NO @ {100 - market_price}¢[/dim]",
        border_style="yellow", box=box.HEAVY,
    ))

    yes_agent = make_agent("YES-Advocate", YES_ADVOCATE_PROMPT)
    no_agent = make_agent("NO-Advocate", NO_ADVOCATE_PROMPT)
    researcher = make_agent("Research-Analyst", RESEARCH_ANALYST_PROMPT)
    sentiment = make_agent("Sentiment-Analyst", SENTIMENT_ANALYST_PROMPT)

    debate = GroupChat(
        name="Prediction-Market-Debate",
        description=f"Debate: {market_question}",
        agents=[researcher, yes_agent, no_agent, sentiment],
        max_loops=3,
        speaker_function="round-robin-speaker",
    )

    data_block = f"\n\n{real_data_context}" if real_data_context else ""
    result = debate.run(
        f"We are evaluating this prediction market:\n"
        f'"{market_question}"\n'
        f"Current market price: YES @ {market_price}¢ (implies {market_price}% probability)\n\n"
        f"@Research-Analyst: Start with objective data and base rates.\n"
        f"@YES-Advocate: Then make your strongest YES case.\n"
        f"@NO-Advocate: Then tear it apart with your NO case.\n"
        f"@Sentiment-Analyst: Provide sentiment analysis and contrarian signals."
        f"{data_block}"
    )
    return result


def run_judgment(market_question: str, market_price: int, debate_result: str, real_data_context: str = "") -> str:
    """
    ARCHITECTURE: SequentialWorkflow
    Judge analyzes the debate → Risk Manager approves/rejects.
    """
    console.print(Panel(
        "[bold]PHASE 3: JUDGMENT & RISK[/bold]\n"
        "[dim]Architecture: SequentialWorkflow — Judge → Risk Manager[/dim]",
        border_style="green", box=box.HEAVY,
    ))

    judge = make_agent("Chief-Judge", JUDGE_PROMPT)
    risk_mgr = make_agent("Risk-Manager", RISK_MANAGER_PROMPT)

    workflow = SequentialWorkflow(
        name="judgment-pipeline",
        agents=[judge, risk_mgr],
        max_loops=1,
    )

    data_block = f"\n\nREAL-TIME DATA:\n{real_data_context}" if real_data_context else ""
    result = workflow.run(
        f"MARKET: {market_question}\n"
        f"MARKET PRICE: YES @ {market_price}¢\n\n"
        f"DEBATE TRANSCRIPT:\n{debate_result[:3000]}\n\n"
        f"Judge: Analyze the debate and produce your verdict.\n"
        f"Risk Manager: Review the Judge's trade recommendation and approve or reject."
        f"{data_block}"
    )
    return result


def run_portfolio_monitor(portfolio: Portfolio) -> str:
    """
    ARCHITECTURE: HierarchicalSwarm
    Director reviews portfolio, delegates research to specialists.
    """
    if not portfolio.positions:
        return "No open positions to monitor."

    console.print(Panel(
        "[bold]MONITORING: PORTFOLIO REVIEW[/bold]\n"
        "[dim]Architecture: HierarchicalSwarm — Director delegates to specialists[/dim]",
        border_style="blue", box=box.HEAVY,
    ))

    monitor = make_agent("Portfolio-Monitor", PORTFOLIO_MONITOR_PROMPT)
    researcher = make_agent("Update-Researcher", RESEARCH_ANALYST_PROMPT +
        "\nYou are researching updates on existing positions. Check if the thesis still holds.")

    swarm = HierarchicalSwarm(
        name="Portfolio-Review",
        agents=[monitor, researcher],
        max_loops=1,
        director_model_name=MODEL,
        feedback_director_model_name=MODEL,
    )

    result = swarm.run(
        f"Review the current portfolio and recommend any changes:\n\n{portfolio.summary_str()}"
    )
    return result


# ─── Trade Execution ─────────────────────────────────────────────────────────

def parse_trade_decision(judgment_text: str) -> dict | None:
    """Extract trade decision from Judge + Risk Manager output."""
    text = judgment_text.upper()

    # Find verdict
    side = None
    if "BUY YES" in text:
        side = "YES"
    elif "BUY NO" in text:
        side = "NO"
    elif "NO TRADE" in text or "REJECTED" in text:
        return None

    if not side:
        return None

    # Extract numbers
    prob_match = re.search(r'MY PROBABILITY[:\s]*(\d+)', text)
    edge_match = re.search(r'EDGE[:\s]*[+-]?(\d+)', text)
    size_match = re.search(r'POSITION SIZE[:\s]*(\d+)', text)

    return {
        "side": side,
        "probability": int(prob_match.group(1)) if prob_match else 55,
        "edge": int(edge_match.group(1)) if edge_match else 5,
        "size_pct": int(size_match.group(1)) if size_match else 5,
    }


def parse_markets(scanner_output: str) -> list[dict]:
    """Extract market questions from scanner output."""
    markets = []
    # Try JSON extraction
    json_match = re.search(r'\[[\s\S]*\]', scanner_output)
    if json_match:
        try:
            parsed = json.loads(json_match.group())
            if isinstance(parsed, list):
                for m in parsed:
                    if isinstance(m, dict) and "question" in m:
                        markets.append({
                            "question": m["question"],
                            "market_yes_price": int(m.get("market_yes_price", 50)),
                            "category": m.get("category", "general"),
                        })
        except json.JSONDecodeError:
            pass

    # Fallback: generate some markets if parsing failed
    if not markets:
        markets = [
            {"question": "Will Bitcoin close above $150,000 by June 30, 2026?",
             "market_yes_price": 42, "category": "crypto"},
            {"question": "Will the Federal Reserve cut interest rates before July 2026?",
             "market_yes_price": 68, "category": "economics"},
            {"question": "Will NVIDIA stock price exceed $200 by end of Q2 2026?",
             "market_yes_price": 55, "category": "tech"},
        ]

    return markets[:3]


# ─── Main Loop ────────────────────────────────────────────────────────────────

def show_portfolio_table(portfolio: Portfolio):
    """Rich table showing current portfolio state."""
    table = Table(
        title="[bold]PORTFOLIO STATE[/bold]",
        box=box.HEAVY, border_style="cyan",
        show_lines=True, padding=(0, 1),
    )
    table.add_column("Market", style="white", max_width=55)
    table.add_column("Side", style="bold")
    table.add_column("Entry", justify="right")
    table.add_column("Our Prob", justify="right")
    table.add_column("Edge", justify="right")
    table.add_column("Cost", justify="right", style="yellow")

    for p in portfolio.positions:
        side_style = "bold green" if p["side"] == "YES" else "bold red"
        table.add_row(
            p["market"][:55],
            Text(p["side"], style=side_style),
            f"{p['entry_price']:.0%}",
            f"{p['our_probability']}%",
            f"+{p['edge']}%",
            f"${p['cost']:,.0f}",
        )

    table.add_section()
    table.add_row(
        f"[bold]Cash: ${portfolio.capital:,.0f}[/bold]", "", "", "", "",
        f"[bold]${sum(p['cost'] for p in portfolio.positions):,.0f}[/bold]",
    )
    console.print(table)
    console.print()


def main():
    # ── Setup ──
    # Find .env
    search = os.getcwd()
    for _ in range(10):
        candidate = os.path.join(search, ".env")
        if os.path.isfile(candidate):
            load_dotenv(candidate)
            break
        parent = os.path.dirname(search)
        if parent == search:
            break
        search = parent
    else:
        load_dotenv()

    _suppress_noise()

    if not os.environ.get("OPENAI_API_KEY"):
        console.print("[bold red]ERROR:[/bold red] OPENAI_API_KEY not set. Export it or add to .env")
        sys.exit(1)

    # ── Overmind Integration ──
    _overmind_active = False
    try:
        import overmind_sdk
        overmind_sdk.init(
            service_name="deepquant",
            environment=os.environ.get("DEEPQUANT_ENV", "development"),
            providers=["openai", "anthropic"],
        )
        if is_overmind_reachable():
            console.print(
                "[bright_magenta]overmind[/bright_magenta] "
                "[green]connected[/green] — tracing all agent LLM calls. "
                "[dim]Type /overmind during pause to view dashboard.[/dim]"
            )
            _overmind_active = True
        else:
            console.print(
                "[bright_magenta]overmind[/bright_magenta] "
                "[yellow]SDK loaded, API not reachable[/yellow] — "
                "[dim]traces will be sent once Overmind is running.[/dim]"
            )
            _overmind_active = True  # SDK still buffers traces
    except ImportError:
        console.print(
            "[dim]overmind SDK not installed — run 'pip install overmind-sdk' "
            "for agent tracing & optimization.[/dim]"
        )
    except Exception as exc:
        console.print(f"[dim]overmind init skipped: {exc}[/dim]")

    # ── Phase 0: Onboarding ──
    config = run_onboarding()
    goal = config.get("goal", "Trade prediction markets")
    capital = config.get("capital", 100_000)
    sectors = config.get("sectors", ["crypto", "economics"])
    portfolio = Portfolio(capital=float(capital))

    # ── Data Feeds (real market data via APIs) ──
    data_feed = DataFeed()
    console.print()
    console.print("[bold cyan]Pulling live market data...[/bold cyan]")
    feed_counts = data_feed.refresh(console=console)

    console.print()
    console.print(Panel(
        f"[bold green]SWARM INITIALIZED[/bold green]\n\n"
        f"Goal: {goal}\n"
        f"Capital: ${portfolio.capital:,.0f}\n"
        f"Risk: {config.get('risk_tolerance', 'moderate')}\n"
        f"Sectors: {', '.join(sectors)}\n"
        f"Data: {data_feed.summary_str()}\n\n"
        f"[dim]The swarm will now trade continuously. Ctrl+C to interrupt.[/dim]",
        border_style="green", box=box.DOUBLE,
    ))
    time.sleep(2)

    # ── The Never-Stopping Loop ──
    while True:
        try:
            portfolio.cycle += 1
            _log_event("Engine", "cycle_start", f"Starting cycle {portfolio.cycle}")
            _write_dashboard_state(portfolio, "idle", 0, goal)
            console.print(Panel(
                f"[bold white]═══ TRADING CYCLE {portfolio.cycle} ═══[/bold white]\n"
                f"[dim]{datetime.now().strftime('%H:%M:%S')} | "
                f"Capital: ${portfolio.capital:,.0f} | "
                f"Positions: {len(portfolio.positions)} | "
                f"Trades: {len(portfolio.trades)}[/dim]",
                border_style="bright_white", box=box.DOUBLE,
            ))

            # ── Refresh real data at the top of each cycle ──
            data_feed.refresh(console=console)

            # ── Phase 1: Market Discovery (MixtureOfAgents) ──
            _log_event("MarketScanner", "agent_start", "Scanning prediction markets")
            _write_dashboard_state(portfolio, "discovery", 1, goal)
            # Try real prediction markets first, fall back to LLM discovery
            real_markets = data_feed.get_prediction_markets()
            if real_markets:
                markets = real_markets[:3]
                console.print(Panel(
                    f"[bold green]Using REAL prediction markets[/bold green] "
                    f"({len(real_markets)} found from Kalshi/Polymarket)",
                    border_style="green", box=box.ROUNDED,
                ))
            else:
                scanner_result = run_market_discovery(goal, sectors)
                markets = parse_markets(scanner_result)
            _log_event("MarketScanner", "agent_done", f"Found {len(markets)} markets")

            if not markets:
                console.print("[yellow]No tradeable markets found. Rescanning...[/yellow]")
                time.sleep(5)
                continue

            # Show discovered markets
            console.print(Panel(
                "\n".join([
                    f"  [{i+1}] {m['question'][:70]}\n"
                    f"      YES @ {m['market_yes_price']}¢ | {m['category']}"
                    for i, m in enumerate(markets)
                ]),
                title="[bold]Markets Discovered[/bold]",
                border_style="magenta", box=box.ROUNDED,
            ))

            # ── Phase 2 & 3: Debate + Judge each market ──
            for market in markets:
                q = market["question"]
                price = market["market_yes_price"]

                # GroupChat debate (with real data context)
                _log_event("YES-Advocate", "agent_start", f"Debating: {q[:50]}")
                _log_event("NO-Advocate", "agent_start", f"Debating: {q[:50]}")
                _log_event("Research-Analyst", "agent_start", f"Researching: {q[:50]}")
                _log_event("Sentiment-Analyst", "agent_start", f"Sentiment: {q[:50]}")
                _write_dashboard_state(portfolio, "debate", 3, goal)
                debate_ctx = data_feed.get_debate_context(q) + "\n\n" + data_feed.get_sentiment_context()
                debate_result = run_yes_no_debate(q, price, real_data_context=debate_ctx)
                _log_event("YES-Advocate", "agent_done", "Debate complete")
                _log_event("NO-Advocate", "agent_done", "Debate complete")

                # Sequential judgment (with real research context)
                _log_event("Chief-Judge", "agent_start", f"Judging: {q[:50]}")
                _write_dashboard_state(portfolio, "judgment", 6, goal)
                research_ctx = data_feed.get_research_context()
                judgment = run_judgment(q, price, str(debate_result), real_data_context=research_ctx)
                _log_event("Chief-Judge", "agent_done", "Verdict delivered")
                _log_event("Risk-Manager", "agent_start", "Reviewing trade")
                _write_dashboard_state(portfolio, "risk", 7, goal)

                # Parse and execute trade
                decision = parse_trade_decision(str(judgment))
                _log_event("Risk-Manager", "agent_done", f"Decision: {'TRADE' if decision else 'NO TRADE'}")
                _write_dashboard_state(portfolio, "risk", 7, goal)
                if decision:
                    _log_event("TradeExecutor", "trade_executed", f"BUY {decision['side']} on {q[:40]}")
                    pos = portfolio.execute_trade(
                        market=q,
                        side=decision["side"],
                        probability=decision["probability"],
                        market_price=price,
                        edge=decision["edge"],
                        size_pct=decision["size_pct"],
                    )
                    console.print(Panel(
                        f"[bold green]TRADE EXECUTED[/bold green]\n\n"
                        f"  {decision['side']} on: {q[:65]}\n"
                        f"  Entry: {price}¢ | Our prob: {decision['probability']}% | Edge: +{decision['edge']}%\n"
                        f"  Cost: ${pos['cost']:,.0f} | Contracts: {pos['contracts']}",
                        border_style="green", box=box.HEAVY,
                    ))
                else:
                    console.print(Panel(
                        f"[dim]NO TRADE — Edge insufficient or risk rejected[/dim]\n{q[:70]}",
                        border_style="dim", box=box.ROUNDED,
                    ))

            # ── Portfolio Summary ──
            show_portfolio_table(portfolio)
            _write_dashboard_state(portfolio, "monitor", 8, goal)

            # ── Phase 4: Portfolio Monitoring (HierarchicalSwarm) ──
            if portfolio.positions:
                _log_event("Portfolio-Monitor", "agent_start", f"Monitoring {len(portfolio.positions)} positions")
                _write_dashboard_state(portfolio, "monitor", 8, goal)
                run_portfolio_monitor(portfolio)
                _log_event("Portfolio-Monitor", "agent_done", "Portfolio review complete")

            _log_event("Engine", "cycle_complete", f"Cycle {portfolio.cycle} done — {len(portfolio.trades)} total trades")
            _write_dashboard_state(portfolio, "idle", 0, goal)

            # ── Overmind cycle ticker ──
            if _overmind_active:
                overmind_cycle_ticker(console, portfolio.cycle)

            # ── Brief pause, then next cycle ──
            console.print(Panel(
                f"[dim]Cycle {portfolio.cycle} complete. Starting next cycle in 5s...\n"
                f"Press Ctrl+C to change strategy, type /overmind to view dashboard, or exit.[/dim]",
                border_style="dim",
            ))
            time.sleep(5)

        except KeyboardInterrupt:
            console.print()
            console.print(Panel(
                "[bold yellow]SWARM PAUSED[/bold yellow]",
                border_style="yellow", box=box.DOUBLE,
            ))
            console.print("  [1] Change goal")
            console.print("  [2] Resume trading")
            console.print("  [3] Exit")
            if _overmind_active:
                console.print()
                console.print("  [dim]/overmind          — full dashboard[/dim]")
                console.print("  [dim]/overmind cost     — cost breakdown[/dim]")
                console.print("  [dim]/overmind agents   — agent stats[/dim]")
                console.print("  [dim]/overmind suggest  — improvements[/dim]")
                console.print("  [dim]/overmind traces   — recent traces[/dim]")

            # Command loop — stays in pause until user resumes or exits
            while True:
                choice = console.input("\n[bold cyan]>[/bold cyan] ").strip()

                # Handle /overmind commands
                if choice.startswith("/"):
                    if overmind_handle_command(console, choice):
                        continue  # stay in pause, let them run more commands
                    else:
                        console.print(f"[dim]Unknown command: {choice}[/dim]")
                        continue

                if choice == "1":
                    new_goal = console.input("[bold cyan]New goal>[/bold cyan] ").strip()
                    if new_goal:
                        goal = new_goal
                        console.print(f"[green]Goal updated: {goal}[/green]")
                    break  # resume trading
                elif choice == "3":
                    console.print()
                    show_portfolio_table(portfolio)
                    if _overmind_active:
                        console.print("[bright_magenta]Final Overmind Summary:[/bright_magenta]")
                        overmind_cycle_ticker(console, portfolio.cycle)
                    console.print(Panel(
                        f"[bold]Final Results[/bold]\n\n"
                        f"Cycles: {portfolio.cycle}\n"
                        f"Trades: {len(portfolio.trades)}\n"
                        f"Remaining capital: ${portfolio.capital:,.0f}",
                        border_style="cyan", box=box.DOUBLE,
                    ))
                    console.print("[dim]Deep Quant terminated. Goodbye.[/dim]")
                    sys.exit(0)
                else:
                    # choice 2 or anything else → resume
                    break
            continue

        except Exception as exc:
            console.print(f"[bold red]Error in cycle {portfolio.cycle}:[/bold red] {exc}")
            console.print("[dim]Recovering and continuing...[/dim]")
            time.sleep(3)
            continue


if __name__ == "__main__":
    main()
