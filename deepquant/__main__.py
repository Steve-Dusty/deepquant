"""
Deep Quant — Entry Point
=========================
Orchestrates: Auth0 login → Menu → v2 Engine + UI → DB tracking → Leaderboard.

Usage:
    python -m deepquant              # normal (auth + menu)
    python -m deepquant --no-auth    # skip auth, use demo profile
    python -m deepquant login        # force re-login
    python -m deepquant logout       # clear tokens
    python -m deepquant leaderboard  # show leaderboard directly
"""

import json
import os
import re
import sys
import threading
import time

from dotenv import load_dotenv
from rich.console import Console
from rich.live import Live

console = Console()


def _find_and_load_env():
    search = os.getcwd()
    for _ in range(10):
        candidate = os.path.join(search, ".env")
        if os.path.isfile(candidate):
            load_dotenv(candidate)
            return
        parent = os.path.dirname(search)
        if parent == search:
            break
        search = parent
    load_dotenv()


def _get_profile(no_auth: bool):
    from deepquant.auth import ensure_authenticated, demo_user
    if no_auth:
        return demo_user()
    return ensure_authenticated()


def _run_onboarding() -> dict:
    """LLM-powered onboarding — one conversation round, then start trading."""
    from deepquant.agents import AgentPool, suppress_logging
    suppress_logging()

    pool = AgentPool()

    # First exchange: agent introduces itself and asks questions
    response = pool.onboarder.run(
        "Hi, I want to start trading prediction markets. "
        "Ask me 2-3 quick questions about my goals, risk appetite, and capital, "
        "then output a JSON block with keys: goal, capital, risk_tolerance, sectors, ready."
    )

    # Check if it already returned JSON
    config = _try_extract_config(response)
    if config:
        return config

    # Get user's answer
    console.print()
    user_msg = console.input("[bold cyan]You>[/bold cyan] ").strip()
    if not user_msg:
        user_msg = "Moderate risk, $100k, crypto and economics. Let's go."

    # Second exchange: force the agent to produce JSON config NOW
    response = pool.onboarder.run(
        f"{user_msg}\n\n"
        "Great, you have everything you need. NOW output the JSON config block immediately. "
        "Format: {\"goal\": \"...\", \"capital\": 100000, \"risk_tolerance\": \"moderate\", "
        "\"sectors\": [\"crypto\"], \"ready\": true}"
    )

    config = _try_extract_config(response)
    if config:
        return config

    # LLM didn't produce JSON — parse user input as fallback
    return _parse_user_config(user_msg)


def _try_extract_config(response: str) -> dict | None:
    json_match = re.search(r'\{[^{}]*"ready"\s*:\s*true[^{}]*\}', response, re.DOTALL | re.IGNORECASE)
    if json_match:
        try:
            config = json.loads(json_match.group())
            if config.get("ready"):
                return config
        except json.JSONDecodeError:
            pass
    return None


def _parse_user_config(user_msg: str) -> dict:
    lower = user_msg.lower()
    sectors = []
    for s in ["crypto", "sports", "politics", "economics", "tech", "weather", "entertainment", "finance", "ai"]:
        if s in lower:
            sectors.append(s)
    risk = "moderate"
    if any(w in lower for w in ["aggress", "yolo", "max", "high"]):
        risk = "aggressive"
    elif any(w in lower for w in ["safe", "conserv", "low", "careful"]):
        risk = "conservative"
    capital = 100000
    cap_match = re.search(r'(\d[\d,]*)\s*k?\b', lower)
    if cap_match:
        val = int(cap_match.group(1).replace(',', ''))
        if val < 1000:
            val *= 1000
        capital = val
    return {
        "goal": user_msg[:120],
        "capital": capital,
        "risk_tolerance": risk,
        "sectors": sectors or ["crypto", "economics"],
        "ready": True,
    }


def _run_trading_session(profile):
    """Run the v1 conversational engine — agents debate visibly in real-time."""
    import deepquant.db as db
    from deepquant.leaderboard import show_session_summary

    # Import the v1 main module which has the visible agent conversations
    from deepquant.main import (
        _suppress_noise, run_onboarding, run_market_discovery, run_yes_no_debate,
        run_judgment, run_portfolio_monitor, parse_markets, parse_trade_decision,
        show_portfolio_table, Portfolio as V1Portfolio, console as v1_console,
        _log_event, _write_dashboard_state,
    )

    _suppress_noise()

    # v1 onboarding — agents talk to user visibly
    config = run_onboarding()
    goal = config.get("goal", "Trade prediction markets")
    capital = float(config.get("capital", 100_000))
    risk = config.get("risk_tolerance", "moderate")
    sectors = config.get("sectors", ["crypto", "economics"])

    portfolio = V1Portfolio(capital=capital)

    # DB session
    session_id = db.start_session(goal, capital, risk, sectors)

    v1_console.print()
    from rich.panel import Panel as RPanel
    from rich import box
    v1_console.print(RPanel(
        f"[bold green]SWARM INITIALIZED[/bold green]\n\n"
        f"Goal: {goal}\nCapital: ${portfolio.capital:,.0f}\n"
        f"Risk: {risk}\nSectors: {', '.join(sectors)}\n\n"
        f"[dim]Agents will now trade. You'll see them debate in real-time. Ctrl+C to stop.[/dim]",
        border_style="green", box=box.DOUBLE,
    ))
    time.sleep(2)

    # v1 trading loop — visible agent conversations
    from datetime import datetime
    while True:
        try:
            portfolio.cycle += 1
            _log_event("Engine", "cycle_start", f"Starting cycle {portfolio.cycle}")
            _write_dashboard_state(portfolio, "idle", 0, goal)

            v1_console.print(RPanel(
                f"[bold white]═══ TRADING CYCLE {portfolio.cycle} ═══[/bold white]\n"
                f"[dim]{datetime.now().strftime('%H:%M:%S')} | "
                f"Capital: ${portfolio.capital:,.0f} | "
                f"Positions: {len(portfolio.positions)} | "
                f"Trades: {len(portfolio.trades)}[/dim]",
                border_style="bright_white", box=box.DOUBLE,
            ))

            # Phase 1: Market Discovery — 3 scanners + aggregator debate
            _log_event("MarketScanner", "agent_start", "Scanning prediction markets")
            _write_dashboard_state(portfolio, "discovery", 1, goal)
            scanner_result = run_market_discovery(goal, sectors)
            markets = parse_markets(scanner_result)
            _log_event("MarketScanner", "agent_done", f"Found {len(markets)} markets")

            if not markets:
                v1_console.print("[yellow]No markets found. Rescanning...[/yellow]")
                time.sleep(5)
                continue

            v1_console.print(RPanel(
                "\n".join([
                    f"  [{i+1}] {m['question'][:70]}\n"
                    f"      YES @ {m['market_yes_price']}¢ | {m['category']}"
                    for i, m in enumerate(markets)
                ]),
                title="[bold]Markets Discovered[/bold]",
                border_style="magenta", box=box.ROUNDED,
            ))

            # Phase 2 & 3: Debate + Judge each market — visible agent conversations
            for market in markets:
                q = market["question"]
                price = market["market_yes_price"]

                _log_event("YES-Advocate", "agent_start", f"Debating: {q[:50]}")
                _write_dashboard_state(portfolio, "debate", 3, goal)
                debate_result = run_yes_no_debate(q, price)
                _log_event("YES-Advocate", "agent_done", "Debate complete")

                _log_event("Chief-Judge", "agent_start", f"Judging: {q[:50]}")
                _write_dashboard_state(portfolio, "judgment", 6, goal)
                judgment = run_judgment(q, price, str(debate_result))
                _log_event("Chief-Judge", "agent_done", "Verdict delivered")

                _write_dashboard_state(portfolio, "risk", 7, goal)
                decision = parse_trade_decision(str(judgment))
                _log_event("Risk-Manager", "agent_done", f"{'TRADE' if decision else 'NO TRADE'}")

                if decision:
                    _log_event("TradeExecutor", "trade_executed", f"BUY {decision['side']} on {q[:40]}")
                    pos = portfolio.execute_trade(
                        market=q, side=decision["side"],
                        probability=decision["probability"],
                        market_price=price, edge=decision["edge"],
                        size_pct=decision["size_pct"],
                    )
                    v1_console.print(RPanel(
                        f"[bold green]TRADE EXECUTED[/bold green]\n\n"
                        f"  {decision['side']} on: {q[:65]}\n"
                        f"  Entry: {price}¢ | Our prob: {decision['probability']}% | Edge: +{decision['edge']}%\n"
                        f"  Cost: ${pos['cost']:,.0f} | Contracts: {pos['contracts']}",
                        border_style="green", box=box.HEAVY,
                    ))
                    # Record to DB
                    db.record_trade(
                        session_id=session_id, ticker=q[:60],
                        action=f"BUY_{decision['side']}", price=price / 100,
                        quantity=pos["contracts"], reason=f"Edge: +{decision['edge']}%",
                    )
                else:
                    v1_console.print(RPanel(
                        f"[dim]NO TRADE — Edge insufficient or risk rejected[/dim]\n{q[:70]}",
                        border_style="dim", box=box.ROUNDED,
                    ))

            show_portfolio_table(portfolio)
            _write_dashboard_state(portfolio, "monitor", 8, goal)

            if portfolio.positions:
                _log_event("Portfolio-Monitor", "agent_start", f"Monitoring {len(portfolio.positions)} positions")
                run_portfolio_monitor(portfolio)
                _log_event("Portfolio-Monitor", "agent_done", "Review complete")

            _log_event("Engine", "cycle_complete", f"Cycle {portfolio.cycle} done")
            _write_dashboard_state(portfolio, "idle", 0, goal)

            v1_console.print(RPanel(
                f"[dim]Cycle {portfolio.cycle} complete. Next cycle in 5s... Ctrl+C to stop.[/dim]",
                border_style="dim",
            ))
            time.sleep(5)

        except KeyboardInterrupt:
            break
        except Exception as exc:
            v1_console.print(f"[bold red]Error in cycle {portfolio.cycle}:[/bold red] {exc}")
            time.sleep(3)
            continue

    # Finalize session
    db.end_session(
        session_id=session_id,
        cycles=portfolio.cycle,
        final_capital=portfolio.capital,
        final_pnl=portfolio.capital - portfolio.starting_capital,
    )

    show_portfolio_table(portfolio)
    stats = db.get_my_stats()
    session_data = {
        "cycle_count": portfolio.cycle,
        "trade_count": len(portfolio.trades),
        "final_capital": portfolio.capital,
        "final_pnl": portfolio.capital - portfolio.starting_capital,
    }
    show_session_summary(profile.name, session_data, stats)


def main():
    _find_and_load_env()

    args = sys.argv[1:]
    no_auth = "--no-auth" in args

    # Handle subcommands
    if "logout" in args:
        from deepquant.auth import logout
        logout()
        return

    if "login" in args:
        from deepquant.auth import login
        login()
        return

    # Authenticate
    profile = _get_profile(no_auth)

    # Initialize DB
    import deepquant.db as db
    db.upsert_user(profile)

    # Direct leaderboard access
    if "leaderboard" in args:
        from deepquant.leaderboard import show_leaderboard
        show_leaderboard(profile.name, db.get_my_stats())
        return

    # Welcome + menu loop
    from deepquant.ui import show_welcome, show_menu
    from deepquant.leaderboard import show_leaderboard, show_my_stats

    show_welcome(profile.name)

    while True:
        choice = show_menu()

        if choice == "trade":
            _run_trading_session(profile)

        elif choice == "leaderboard":
            show_leaderboard(profile.name, db.get_my_stats())

        elif choice == "stats":
            show_my_stats(profile.name, db.get_my_stats())

        elif choice == "logout":
            from deepquant.auth import logout
            logout()
            break

    console.print("[dim]Deep Quant terminated. Goodbye.[/dim]")


main()
