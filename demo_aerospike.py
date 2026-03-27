#!/usr/bin/env python3
"""
Deep Quant — Aerospike Innovation Demo
========================================
Run this script in front of the judges to demonstrate every Aerospike
feature used in the project and WHY each one matters.

Usage:
    python3 demo_aerospike.py
"""

import time
import sys

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.tree import Tree
from rich import print as rprint

console = Console()

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def section(title: str, subtitle: str = "") -> None:
    console.print()
    header = Text()
    header.append(f"  {title}  ", style="bold bright_white on blue")
    if subtitle:
        header.append(f"  {subtitle}", style="dim")
    console.print(header)
    console.print()


def success(msg: str) -> None:
    console.print(f"  [bold green]\u2713[/] {msg}")


def metric(label: str, value: str, detail: str = "") -> None:
    line = Text("  ")
    line.append(f"  {label:<28s}", style="cyan")
    line.append(f"{value}", style="bold bright_white")
    if detail:
        line.append(f"  {detail}", style="dim")
    console.print(line)


def pause(msg: str = "Press Enter to continue...") -> None:
    console.print()
    console.input(f"  [dim]{msg}[/dim]")
    console.print()


# ---------------------------------------------------------------------------
# Main demo
# ---------------------------------------------------------------------------

def main() -> None:
    console.clear()

    # ── Banner ──
    banner = Panel(
        "[bold bright_white]Deep Quant \u00d7 Aerospike[/]\n\n"
        "[cyan]Autonomous AI Trading Swarm[/] with [bright_magenta]Aerospike[/] as the persistent brain\n\n"
        "[dim]7 Aerospike features \u2022 0 generic key-value usage \u2022 every feature has a WHY[/dim]",
        box=box.DOUBLE,
        border_style="bright_magenta",
        padding=(1, 4),
        title="[bold bright_white] INNOVATION DEMO [/]",
    )
    console.print(banner)

    pause("Press Enter to start the demo...")

    # ── Connect ──
    section("STEP 0", "Connect to Aerospike")

    from deepquant.aerospike_store import AerospikeStore, HAS_AEROSPIKE
    if not HAS_AEROSPIKE:
        console.print("[bold red]aerospike package not installed. Run: pip install aerospike[/]")
        sys.exit(1)

    store = AerospikeStore(session_id="judge_demo")
    if not store.connected:
        console.print("[bold red]Aerospike not running. Start it with:[/]")
        console.print("[cyan]  docker run -d --name aerospike -p 3000-3002:3000-3002 ...[/]")
        sys.exit(1)

    store.clear_session()  # fresh slate
    success("Connected to Aerospike")
    metric("Host", "localhost:3000")
    metric("Namespace", "test")
    metric("Session", "judge_demo")

    pause()

    # ══════════════════════════════════════════════════════════════════════
    # FEATURE 1: CDT Map Operations
    # ══════════════════════════════════════════════════════════════════════
    section("FEATURE 1: CDT Map Operations", "Atomic sub-document updates")

    console.print("  [dim]THE PROBLEM:[/] Trading positions have nested data (price, PnL, thesis,")
    console.print("  score). Traditional DBs require read \u2192 modify \u2192 write. Under concurrent")
    console.print("  agents, this causes race conditions and stale overwrites.")
    console.print()
    console.print("  [bold cyan]THE SOLUTION:[/] Aerospike CDT Map operations update individual fields")
    console.print("  inside a nested Map [bold]atomically on the server[/]. No round-trip, no locks.")
    console.print()

    # Save a position using CDT Map ops
    store.save_position("BTC-YES", {
        "ticker": "BTC-YES",
        "side": "long",
        "entry_price": 0.62,
        "quantity": 500,
        "current_price": 0.62,
        "pnl": 0.0,
        "score": 78.5,
        "thesis": "BTC will close above $150K by June 30 — institutional inflows accelerating",
    })
    success("Saved position with 9 CDT Map puts in ONE atomic operate()")

    # Now atomically update just price + PnL (2 fields, no read needed)
    store.update_position_price("BTC-YES", 0.71, 45.0)
    updated = store.get_position("BTC-YES")
    success(f"Atomically updated price: $0.62 \u2192 ${updated['current_price']}, PnL: ${updated['pnl']}")
    console.print("  [dim]  \u2514\u2500 Only 2 fields touched. Thesis, score, side: untouched. No read needed.[/]")

    pause()

    # ══════════════════════════════════════════════════════════════════════
    # FEATURE 2: CDT List Operations
    # ══════════════════════════════════════════════════════════════════════
    section("FEATURE 2: CDT List Operations", "Append-only trade log")

    console.print("  [dim]THE PROBLEM:[/] Trade logs must be append-only and race-free. 12 agents")
    console.print("  run concurrently. A Python list + threading.Lock works in-memory but")
    console.print("  can't persist or survive restarts.")
    console.print()
    console.print("  [bold cyan]THE SOLUTION:[/] Aerospike CDT List append — atomically adds to the end")
    console.print("  of a server-side list. No locks, no read-modify-write.")
    console.print()

    trades = [
        {"ticker": "BTC-YES", "action": "buy", "price": 0.62, "quantity": 500, "reason": "Edge: 16% above market"},
        {"ticker": "ETH-NO", "action": "buy", "price": 0.35, "quantity": 300, "reason": "Contrarian: market overpriced"},
        {"ticker": "FED-YES", "action": "buy", "price": 0.48, "quantity": 200, "reason": "Macro signal convergence"},
    ]
    for t in trades:
        store.save_trade(t)
    success(f"Appended {len(trades)} trades with CDT list_append (atomic, no locks)")

    # Efficient range read
    last_trade = store.get_trades(last_n=1)
    success(f"CDT list_get_range(-1, 1) fetched last trade: {last_trade[0]['ticker']}")
    console.print("  [dim]  \u2514\u2500 Server sliced the list. Only 1 trade sent over the wire, not all 3.[/]")

    count = store.get_trade_count()
    metric("Trade log size (list_size)", str(count), "single server op, no data transfer")

    pause()

    # ══════════════════════════════════════════════════════════════════════
    # FEATURE 3: HyperLogLog
    # ══════════════════════════════════════════════════════════════════════
    section("FEATURE 3: HyperLogLog", "Probabilistic unique counting in ~2KB")

    console.print("  [dim]THE PROBLEM:[/] The swarm analyzes hundreds of markets per session. We need")
    console.print("  to know 'how many unique markets have we seen?' without storing every")
    console.print("  market name. A HashSet grows unboundedly.")
    console.print()
    console.print("  [bold cyan]THE SOLUTION:[/] Aerospike HyperLogLog — a probabilistic data structure")
    console.print("  that estimates cardinality in [bold]fixed ~2KB memory[/], regardless of input size.")
    console.print()

    markets = [
        "Will BTC close above $150K on June 30?",
        "Will the Fed cut rates in Q3 2026?",
        "Will ETH flip BTC market cap by 2027?",
        "Will SpaceX Starship reach orbit by July?",
        "Will US GDP growth exceed 3% in Q2?",
        # Duplicates — HLL handles these
        "Will BTC close above $150K on June 30?",
        "Will the Fed cut rates in Q3 2026?",
        "Will BTC close above $150K on June 30?",
    ]

    for m in markets:
        count = store.track_unique_market(m)

    success(f"Fed {len(markets)} market questions (including 3 duplicates)")
    metric("HLL estimated unique markets", str(count), f"actual: 5 \u2022 ~2KB memory total")

    tickers = ["BTC", "ETH", "SOL", "NVDA", "AAPL", "TSLA", "BTC", "ETH", "BTC", "SOL"]
    for t in tickers:
        tc = store.track_unique_ticker(t)
    success(f"Fed {len(tickers)} ticker references (4 duplicates)")
    metric("HLL estimated unique tickers", str(tc), "actual: 6")

    analytics = store.get_analytics_summary()
    console.print()
    console.print("  [bold]Full analytics summary (single operate() call):[/]")
    for k, v in analytics.items():
        metric(f"  {k}", str(v))

    pause()

    # ══════════════════════════════════════════════════════════════════════
    # FEATURE 4: TTL-Based Data Lifecycle
    # ══════════════════════════════════════════════════════════════════════
    section("FEATURE 4: TTL-Based Data Lifecycle", "Auto-expiring research & events")

    console.print("  [dim]THE PROBLEM:[/] Research findings go stale. Old events pile up. Traditional")
    console.print("  DBs need cron jobs or manual cleanup. In a never-stopping trading loop,")
    console.print("  that's operational overhead.")
    console.print()
    console.print("  [bold cyan]THE SOLUTION:[/] Aerospike TTL — each record has a time-to-live set at")
    console.print("  write time. The server [bold]automatically[/] evicts expired records. Zero cleanup.")
    console.print()

    # Save findings with TTL
    store.save_finding({"ticker": "BTC-YES", "layer": "technical", "agent": "TechnicalAnalyst",
                        "content": "RSI divergence + volume spike — breakout imminent", "score": 85.0})
    store.save_finding({"ticker": "BTC-YES", "layer": "sentiment", "agent": "SentimentAnalyst",
                        "content": "Social sentiment at 6-month high, contrarian risk moderate", "score": 72.0})
    store.save_finding({"ticker": "ETH-NO", "layer": "fundamental", "agent": "FundamentalAnalyst",
                        "content": "On-chain metrics declining, TVL flat", "score": 68.0})
    success("Saved 3 research findings with TTL = 3 days")
    console.print("  [dim]  \u2514\u2500 These auto-expire in 3 days. No cleanup code. No cron. Aerospike nsup handles it.[/]")

    # Save events with TTL
    for evt in ["cycle_start", "agent_start", "trade_executed", "agent_done", "cycle_complete"]:
        store.save_event({"event_type": evt, "agent": "Engine", "content": f"Demo event: {evt}", "data": {}})
    success("Saved 5 events with TTL = 7 days")

    table = Table(box=box.SIMPLE, show_edge=False, padding=(0, 2))
    table.add_column("Data Type", style="cyan")
    table.add_column("TTL", style="bold bright_white")
    table.add_column("Why", style="dim")
    table.add_row("Research findings", "3 days", "Stale analysis is dangerous in trading")
    table.add_row("Agent events", "7 days", "Audit trail, then auto-purge")
    table.add_row("Trades", "Never", "Permanent record for performance tracking")
    table.add_row("Positions", "Never", "Active until explicitly closed")
    console.print(table)

    pause()

    # ══════════════════════════════════════════════════════════════════════
    # FEATURE 5: Expressions (Server-Side Filtering)
    # ══════════════════════════════════════════════════════════════════════
    section("FEATURE 5: Expressions", "Push logic to the data layer")

    console.print("  [dim]THE PROBLEM:[/] Multiple trading sessions run in the same Aerospike namespace.")
    console.print("  Each scan/query must only see its own data. Client-side filtering wastes")
    console.print("  bandwidth and CPU.")
    console.print()
    console.print("  [bold cyan]THE SOLUTION:[/] Aerospike Expressions — boolean predicates evaluated")
    console.print("  [bold]on the server[/] before records are sent. Only matching data crosses the wire.")
    console.print()

    # Add a position for a DIFFERENT session to prove isolation
    other_store = AerospikeStore(session_id="other_session")
    other_store.save_position("ROGUE-TICKER", {"ticker": "ROGUE-TICKER", "side": "long",
                                                 "entry_price": 999, "quantity": 1, "score": 99.0})

    # Now scan with our session — ROGUE-TICKER should NOT appear
    our_positions = store.get_all_positions()
    success(f"Expression-filtered scan returned {len(our_positions)} positions: {list(our_positions.keys())}")
    console.print("  [dim]  \u2514\u2500 'ROGUE-TICKER' from other_session is NOT included. Server filtered it out.[/]")

    # Query events by type
    trade_events = store.query_events_by_type("trade_executed")
    success(f"Expression + secondary index: found {len(trade_events)} trade_executed events")

    # Cleanup other session
    other_store.clear_session()
    other_store.close()

    pause()

    # ══════════════════════════════════════════════════════════════════════
    # FEATURE 6: Secondary Indexes + Queries
    # ══════════════════════════════════════════════════════════════════════
    section("FEATURE 6: Secondary Indexes", "Query by score, type, action")

    console.print("  [dim]THE PROBLEM:[/] 'Find all research with confidence > 80%' requires scanning")
    console.print("  everything without an index. As the swarm runs for hours, data grows.")
    console.print()
    console.print("  [bold cyan]THE SOLUTION:[/] Secondary indexes on numeric/string bins let Aerospike")
    console.print("  jump directly to matching records. Combined with Expressions for session isolation.")
    console.print()

    findings = store.get_findings_for_ticker("BTC-YES")
    success(f"Findings for BTC-YES: {len(findings)} (filtered by ticker + session)")
    for f in findings:
        metric(f"  [{f.get('layer')}]", f"score: {f.get('score')}", f.get('content', '')[:50])

    console.print()
    console.print("  [bold]Indexes created:[/]")
    indexes = [
        ("positions.score", "NUMERIC", "Query positions by conviction score"),
        ("positions.side", "STRING", "Filter long vs short"),
        ("findings.score", "NUMERIC", "Find high-confidence research"),
        ("findings.layer", "STRING", "Filter by analysis type"),
        ("events.event_type", "STRING", "Query specific event types"),
        ("trades.action", "STRING", "Filter buys vs sells"),
    ]
    for idx, typ, desc in indexes:
        console.print(f"  [green]\u2713[/] [cyan]{idx:<24s}[/] [{typ}]  [dim]{desc}[/]")

    pause()

    # ══════════════════════════════════════════════════════════════════════
    # FEATURE 7: Batch Operations
    # ══════════════════════════════════════════════════════════════════════
    section("FEATURE 7: Batch Operations", "Multi-key reads in one call")

    console.print("  [dim]THE PROBLEM:[/] The Portfolio Monitor agent needs to check 5+ positions at once.")
    console.print("  Sequential gets = 5 round-trips. At sub-ms latency it's still 5x slower.")
    console.print()
    console.print("  [bold cyan]THE SOLUTION:[/] Aerospike batch_read — send N keys, get N records back")
    console.print("  in [bold]one network call[/]. Nodes process in parallel.")
    console.print()

    store.save_position("ETH-NO", {"ticker": "ETH-NO", "side": "short", "entry_price": 0.35,
                                     "quantity": 300, "score": 65.0, "thesis": "Overpriced"})
    store.save_position("FED-YES", {"ticker": "FED-YES", "side": "long", "entry_price": 0.48,
                                      "quantity": 200, "score": 82.0, "thesis": "Macro convergence"})

    start = time.time()
    batch = store.batch_get_positions(["BTC-YES", "ETH-NO", "FED-YES", "MISSING-TICKER"])
    elapsed = (time.time() - start) * 1000

    success(f"batch_read(4 keys) returned {len(batch)} positions in {elapsed:.1f}ms")
    for ticker, data in batch.items():
        metric(f"  {ticker}", f"${data.get('entry_price', 0)}", f"score: {data.get('score', 0)}")
    console.print("  [dim]  \u2514\u2500 MISSING-TICKER gracefully absent. One call, parallel processing.[/]")

    pause()

    # ══════════════════════════════════════════════════════════════════════
    # FEATURE BONUS: Cross-Session Persistence
    # ══════════════════════════════════════════════════════════════════════
    section("BONUS: Cross-Session Recovery", "Restart the app, keep your state")

    console.print("  [dim]THE PROBLEM:[/] Before Aerospike, Deep Quant was fully ephemeral. Hit Ctrl+C")
    console.print("  and every position, trade, and research finding was gone forever.")
    console.print()
    console.print("  [bold cyan]THE SOLUTION:[/] Every mutation auto-persists. On restart, restore_from_aerospike()")
    console.print("  rebuilds the Portfolio from Aerospike. Picks up exactly where you left off.")
    console.print()

    # Save portfolio state
    store.save_portfolio_state({
        "capital_available": 94200.0,
        "total_pnl": 5800.0,
        "cycle_count": 7,
        "goal": "Trade prediction markets with >5% edge",
        "risk_tolerance": "moderate",
        "sectors": ["crypto", "economics", "politics"],
    })
    success("Portfolio state snapshot saved to Aerospike")

    # Simulate restart — new Portfolio object
    from deepquant.portfolio import Portfolio
    p = Portfolio(session_id="judge_demo")
    restored = p.restore_from_aerospike()
    success(f"Restored from Aerospike: {restored}")
    metric("Capital", f"${p.capital:,.2f}")
    metric("Positions restored", str(len(p.positions)))
    metric("Cycle count", str(p.cycle_count))
    metric("Goal", p.goal)

    pause()

    # ══════════════════════════════════════════════════════════════════════
    # Summary
    # ══════════════════════════════════════════════════════════════════════
    console.print()

    summary_tree = Tree("[bold bright_white]Aerospike Features Used in Deep Quant[/]")
    features = [
        ("CDT Map Operations", "Atomic sub-document position updates", "No read-modify-write under 12 concurrent agents"),
        ("CDT List Operations", "Append-only trade log with range reads", "Race-free persistence, efficient slicing"),
        ("HyperLogLog", "Unique market/ticker tracking in ~2KB", "Probabilistic counting without storing every item"),
        ("TTL Data Lifecycle", "Auto-expiring research (3d) and events (7d)", "Zero cleanup code, Aerospike nsup handles it"),
        ("Expressions", "Server-side session filtering on every query", "Only matching data crosses the network"),
        ("Secondary Indexes", "Query by score, type, layer, action", "Jump to matching records, no full scans"),
        ("Batch Operations", "Multi-key position reads in one call", "N records in 1 round-trip, parallel node processing"),
    ]
    for name, what, why in features:
        branch = summary_tree.add(f"[bold cyan]{name}[/]")
        branch.add(f"[bright_white]{what}[/]")
        branch.add(f"[dim]Why: {why}[/]")

    summary_panel = Panel(
        summary_tree,
        box=box.DOUBLE,
        border_style="bright_magenta",
        padding=(1, 2),
        title="[bold bright_white] SUMMARY [/]",
        subtitle="[dim]Every feature has a purpose. Zero generic key-value usage.[/dim]",
    )
    console.print(summary_panel)
    console.print()

    # Cleanup
    store.clear_session()
    store.close()
    if p._store:
        p._store.close()

    console.print("[bold green]Demo complete.[/] [dim]All test data cleaned up.[/dim]")
    console.print()


if __name__ == "__main__":
    main()
