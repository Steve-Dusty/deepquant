"""
Deep Quant — Leaderboard
=========================
Rich terminal leaderboard with mock traders + real user stats.
"""

from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich import box

console = Console()

# Mock traders with realistic stats
MOCK_TRADERS = [
    {"name": "QuantWolf",       "pnl": 18420,  "trades": 87,  "win_rate": 0.64, "cycles": 42, "best": 6200},
    {"name": "AlphaSeeker",     "pnl": 12100,  "trades": 54,  "win_rate": 0.58, "cycles": 31, "best": 4800},
    {"name": "DegenCapital",    "pnl": 9850,   "trades": 112, "win_rate": 0.51, "cycles": 58, "best": 3100},
    {"name": "BayesianBet",     "pnl": 7200,   "trades": 38,  "win_rate": 0.68, "cycles": 22, "best": 5500},
    {"name": "NashEquilibrium", "pnl": 5400,   "trades": 45,  "win_rate": 0.56, "cycles": 19, "best": 2900},
    {"name": "SharpeShooter",   "pnl": 3900,   "trades": 63,  "win_rate": 0.52, "cycles": 35, "best": 2100},
    {"name": "BlackSwan_",      "pnl": 2100,   "trades": 29,  "win_rate": 0.45, "cycles": 14, "best": 7800},
    {"name": "KellyKriterion",  "pnl": 1350,   "trades": 41,  "win_rate": 0.54, "cycles": 20, "best": 1800},
    {"name": "MonteCarlo99",    "pnl": 800,    "trades": 33,  "win_rate": 0.48, "cycles": 16, "best": 1200},
    {"name": "VolSurfer",       "pnl": -200,   "trades": 27,  "win_rate": 0.41, "cycles": 12, "best": 900},
    {"name": "TailRiskTom",     "pnl": -1500,  "trades": 51,  "win_rate": 0.39, "cycles": 28, "best": 600},
    {"name": "MeanReversion",   "pnl": -2800,  "trades": 44,  "win_rate": 0.36, "cycles": 25, "best": 400},
    {"name": "FOMO_Trader",     "pnl": -4200,  "trades": 78,  "win_rate": 0.33, "cycles": 40, "best": 200},
    {"name": "PaperHandsPete",  "pnl": -6100,  "trades": 95,  "win_rate": 0.28, "cycles": 52, "best": -50},
    {"name": "YOLOswaggins",    "pnl": -9500,  "trades": 130, "win_rate": 0.22, "cycles": 65, "best": -300},
]


def _pnl_text(value: float) -> Text:
    sign = "+" if value > 0 else ""
    style = "bold green" if value > 0 else "bold red" if value < 0 else "dim"
    return Text(f"{sign}${value:,.0f}", style=style)


def _pct_text(value: float) -> Text:
    style = "green" if value >= 0.5 else "yellow" if value >= 0.4 else "red"
    return Text(f"{value:.0%}", style=style)


def show_leaderboard(user_name: str, user_stats: dict) -> None:
    """Display the leaderboard with mock traders + real user."""
    # Build combined list
    all_traders = []
    for m in MOCK_TRADERS:
        all_traders.append({**m, "is_you": False})

    all_traders.append({
        "name": user_name,
        "pnl": user_stats.get("total_pnl", 0),
        "trades": user_stats.get("total_trades", 0),
        "win_rate": user_stats.get("win_rate", 0),
        "cycles": user_stats.get("total_cycles", 0),
        "best": user_stats.get("best_pnl", 0),
        "is_you": True,
    })

    # Sort by P&L descending
    all_traders.sort(key=lambda t: t["pnl"], reverse=True)

    table = Table(
        title="[bold bright_white] DEEP QUANT LEADERBOARD [/]",
        box=box.HEAVY,
        border_style="cyan",
        show_lines=True,
        padding=(0, 1),
        expand=True,
    )

    table.add_column("#", style="bold", justify="right", width=4)
    table.add_column("Trader", style="bold bright_white", min_width=18)
    table.add_column("Total P&L", justify="right", min_width=12)
    table.add_column("Win Rate", justify="center", min_width=8)
    table.add_column("Trades", justify="right", min_width=7)
    table.add_column("Cycles", justify="right", min_width=7)
    table.add_column("Best Session", justify="right", min_width=12)

    for i, t in enumerate(all_traders, 1):
        rank_style = "bold yellow" if i <= 3 else "dim"
        rank_prefix = {1: "  ", 2: "  ", 3: "  "}.get(i, "")

        name = t["name"]
        if t["is_you"]:
            name_text = Text(f"{name} (YOU)", style="bold cyan")
            row_style = "on grey11"
        else:
            name_text = Text(name)
            row_style = ""

        table.add_row(
            Text(f"{rank_prefix}{i}", style=rank_style),
            name_text,
            _pnl_text(t["pnl"]),
            _pct_text(t["win_rate"]),
            str(t["trades"]),
            str(t["cycles"]),
            _pnl_text(t["best"]),
            style=row_style,
        )

    console.print()
    console.print(table)
    console.print()


def show_my_stats(user_name: str, stats: dict) -> None:
    """Display personal performance stats."""
    lines = []
    lines.append(f"[bold bright_white]{user_name}[/bold bright_white]\n")
    lines.append(f"  Sessions:    [bold]{stats.get('total_sessions', 0)}[/bold]")
    lines.append(f"  Cycles:      [bold]{stats.get('total_cycles', 0)}[/bold]")
    lines.append(f"  Trades:      [bold]{stats.get('total_trades', 0)}[/bold]")

    pnl = stats.get("total_pnl", 0)
    pnl_style = "bold green" if pnl > 0 else "bold red" if pnl < 0 else "dim"
    sign = "+" if pnl > 0 else ""
    lines.append(f"  Total P&L:   [{pnl_style}]{sign}${pnl:,.2f}[/{pnl_style}]")

    wr = stats.get("win_rate", 0)
    wr_style = "green" if wr >= 0.5 else "yellow" if wr >= 0.4 else "red"
    lines.append(f"  Win Rate:    [{wr_style}]{wr:.0%}[/{wr_style}]")

    best = stats.get("best_pnl", 0)
    lines.append(f"  Best Session:[bold green] +${best:,.2f}[/bold green]")
    worst = stats.get("worst_pnl", 0)
    lines.append(f"  Worst Session:[bold red] ${worst:,.2f}[/bold red]")
    lines.append(f"  Avg P&L:     [bold]${stats.get('avg_pnl', 0):,.2f}[/bold]")

    console.print(Panel(
        "\n".join(lines),
        title="[bold bright_white] MY STATS [/]",
        border_style="cyan",
        box=box.DOUBLE,
        padding=(1, 2),
    ))
    console.print()


def show_session_summary(
    user_name: str,
    session: dict,
    stats: dict,
) -> None:
    """Show end-of-session summary with leaderboard ranking."""
    pnl = session.get("final_pnl", 0) or 0
    pnl_style = "bold green" if pnl > 0 else "bold red" if pnl < 0 else "dim"
    sign = "+" if pnl > 0 else ""

    console.print(Panel(
        f"[bold bright_white]Session Complete[/bold bright_white]\n\n"
        f"  Cycles:   [bold]{session.get('cycle_count', 0)}[/bold]\n"
        f"  Trades:   [bold]{session.get('trade_count', 0)}[/bold]\n"
        f"  Capital:  [bold]${session.get('final_capital', 0):,.2f}[/bold]\n"
        f"  P&L:      [{pnl_style}]{sign}${pnl:,.2f}[/{pnl_style}]",
        title="[bold bright_white] SESSION RESULTS [/]",
        border_style="green" if pnl >= 0 else "red",
        box=box.DOUBLE,
        padding=(1, 2),
    ))

    # Show leaderboard with updated stats
    show_leaderboard(user_name, stats)
