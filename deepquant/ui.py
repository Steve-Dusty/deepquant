"""
Deep Quant - Terminal UI
========================
Bloomberg Terminal-inspired rich terminal interface for the autonomous
multi-agent quant trading research system.

Uses Rich library for stunning real-time terminal rendering with
multi-pane layout, live event feeds, research trees, and portfolio views.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from rich import box
from rich.align import Align
from rich.columns import Columns
from rich.console import Console, Group
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.progress_bar import ProgressBar
from rich.table import Table
from rich.text import Text
from rich.tree import Tree

if TYPE_CHECKING:
    from deepquant.portfolio import (
        Event,
        Portfolio,
        Position,
        ResearchFinding,
        ResearchTask,
        Trade,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

PIPELINE_LAYERS = [
    "Goal Decomposition",
    "Market Scanning",
    "Technical Analysis",
    "Sentiment Analysis",
    "Fundamental Analysis",
    "Macro Overlay",
    "Cross-Correlation",
    "Risk Assessment",
    "Devil's Advocate",
    "Strategy Synthesis",
    "Execution Planning",
    "Final Verdict",
]

EVENT_COLORS = {
    "agent_start": "yellow",
    "agent_done": "green",
    "handoff": "magenta",
    "finding": "cyan",
    "trade": "bright_green",
    "trade_loss": "red",
    "error": "bold red",
    "goal_change": "bright_yellow",
    "system": "dim white",
    "research": "cyan",
    "risk": "red",
    "position_open": "bright_green",
    "position_close": "bright_red",
}

AGENT_ICONS = {
    "GoalDecomposer": "[bold cyan]\u25c6[/]",
    "MarketScanner": "[bold yellow]\u25c9[/]",
    "TechnicalAnalyst": "[bold green]\u25b2[/]",
    "SentimentAnalyst": "[bold magenta]\u2665[/]",
    "FundamentalAnalyst": "[bold blue]\u25a0[/]",
    "MacroOverlay": "[bold cyan]\u2302[/]",
    "CrossCorrelation": "[bold yellow]\u2194[/]",
    "RiskAssessor": "[bold red]\u26a0[/]",
    "DevilsAdvocate": "[bold red]\u2620[/]",
    "StrategySynthesizer": "[bold green]\u2726[/]",
    "ExecutionPlanner": "[bold bright_white]\u25b6[/]",
    "FinalVerdict": "[bold bright_green]\u2714[/]",
}

# Spinner frames for active tasks
SPINNER_FRAMES = ["\u280b", "\u2819", "\u2839", "\u2838", "\u283c", "\u2834", "\u2826", "\u2827", "\u2807", "\u280f"]

ACCENT = "cyan"
BORDER_STYLE = "bold cyan"
HEADER_STYLE = "bold bright_white"
DIM_STYLE = "dim white"
SUCCESS_STYLE = "bold green"
DANGER_STYLE = "bold red"
WARNING_STYLE = "bold yellow"
HANDOFF_STYLE = "bold magenta"


# ─────────────────────────────────────────────────────────────────────────────
# ASCII Art Banner
# ─────────────────────────────────────────────────────────────────────────────

BANNER = r"""
    ____                   ____                    __
   / __ \___  ___  ____   / __ \__  __ ____ _____ / /_
  / / / / _ \/ _ \/ __ \ / / / / / / / __ `/ __ \/ __/
 / /_/ /  __/  __/ /_/ // /_/ / /_/ / /_/ / / / / /_
/_____/\___/\___/ .___/ \___\_\__,_/\__,_/_/ /_/\__/
               /_/
"""

BANNER_MINI = (
    "[bold cyan]D[/][cyan]EEP[/] [bold cyan]Q[/][cyan]UANT[/]"
)


# ─────────────────────────────────────────────────────────────────────────────
# Helper utilities
# ─────────────────────────────────────────────────────────────────────────────

def _format_uptime(start_time: datetime) -> str:
    """Return a human-readable uptime string like '12m 34s'."""
    now = datetime.now(timezone.utc) if start_time.tzinfo else datetime.now()
    delta = now - start_time
    total_seconds = int(delta.total_seconds())
    if total_seconds < 0:
        return "0s"
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours > 0:
        return f"{hours}h {minutes:02d}m {seconds:02d}s"
    elif minutes > 0:
        return f"{minutes}m {seconds:02d}s"
    else:
        return f"{seconds}s"


def _format_currency(value: float) -> str:
    """Format a float as currency string."""
    if abs(value) >= 1_000_000:
        return f"${value:,.0f}"
    elif abs(value) >= 1_000:
        return f"${value:,.2f}"
    else:
        return f"${value:.2f}"


def _pnl_style(value: float) -> str:
    """Return Rich style string based on P&L value."""
    if value > 0:
        return "bold green"
    elif value < 0:
        return "bold red"
    return "dim white"


def _pnl_text(value: float, prefix: str = "") -> Text:
    """Return a styled Text object for a P&L value."""
    sign = "+" if value > 0 else ""
    txt = Text(f"{prefix}{sign}{value:,.2f}", style=_pnl_style(value))
    return txt


def _pnl_pct_text(pct: float) -> Text:
    """Return a styled Text object for a P&L percentage."""
    sign = "+" if pct > 0 else ""
    txt = Text(f"{sign}{pct:.1f}%", style=_pnl_style(pct))
    return txt


def _get_spinner_frame() -> str:
    """Get the current spinner frame based on time."""
    idx = int(time.time() * 8) % len(SPINNER_FRAMES)
    return SPINNER_FRAMES[idx]


def _mini_bar(value: int, max_val: int, width: int = 10) -> str:
    """Render a tiny horizontal bar chart."""
    if max_val <= 0:
        return "\u2591" * width
    filled = min(int((value / max_val) * width), width)
    return "\u2588" * filled + "\u2591" * (width - filled)


def _truncate(text: str, max_len: int = 40) -> str:
    """Truncate text with ellipsis if too long."""
    if len(text) <= max_len:
        return text
    return text[: max_len - 1] + "\u2026"


def _status_icon(status: str) -> str:
    """Return a colored status icon for a task status."""
    status_lower = status.lower() if status else ""
    if status_lower in ("done", "complete", "completed", "finished"):
        return "[green]\u2713[/green]"
    elif status_lower in ("running", "active", "in_progress", "in-progress"):
        return f"[yellow]{_get_spinner_frame()}[/yellow]"
    elif status_lower in ("pending", "queued", "waiting"):
        return "[dim]\u25cb[/dim]"
    elif status_lower in ("failed", "error"):
        return "[red]\u2717[/red]"
    else:
        return "[dim]\u25cb[/dim]"


def _get_active_agent_count(portfolio: "Portfolio", engine=None) -> int:
    """Count agents that are currently active."""
    if engine is not None and hasattr(engine, "pool"):
        return len(engine.pool.active_agents)
    count = 0
    if hasattr(portfolio, "research_tasks"):
        for task in portfolio.research_tasks:
            status = getattr(task, "status", "").lower()
            if status in ("running", "active", "in_progress", "in-progress"):
                count += 1
    return count


def _get_pipeline_status(portfolio: "Portfolio", engine=None) -> list[tuple[str, str, str]]:
    """
    Determine which pipeline layers are done/running/pending.
    Returns list of (layer_name, status, detail).
    Uses engine.current_layer directly for accuracy.
    """
    current = getattr(engine, "current_layer", 0) if engine else 0
    tickers = getattr(engine, "current_tickers", []) if engine else []
    ticker_str = ", ".join(tickers[:3]) if tickers else ""

    layer_status: list[tuple[str, str, str]] = []
    for i, layer in enumerate(PIPELINE_LAYERS):
        layer_num = i + 1
        if current == 0:
            # Between cycles or not started
            cycle = getattr(portfolio, "cycle_count", 0)
            if cycle > 0:
                layer_status.append((layer, "done", ""))
            else:
                layer_status.append((layer, "pending", ""))
        elif layer_num < current:
            layer_status.append((layer, "done", ""))
        elif layer_num == current:
            layer_status.append((layer, "running", ticker_str))
        else:
            layer_status.append((layer, "pending", ""))

    return layer_status


# ─────────────────────────────────────────────────────────────────────────────
# TerminalUI
# ─────────────────────────────────────────────────────────────────────────────

class TerminalUI:
    """
    Bloomberg Terminal-inspired Rich UI for Deep Quant.

    Multi-pane layout with real-time updates via Rich Live:
      - Header bar with system status
      - Research Tree (left-top) / Live Feed (right-top)
      - Portfolio (left-bottom) / Swarm Status (right-bottom)
      - Footer with controls and stats
    """

    def __init__(self, portfolio: "Portfolio", engine=None) -> None:
        self.portfolio = portfolio
        self.engine = engine
        self.console = Console()
        self._tick = 0

    # ── Header ───────────────────────────────────────────────────────────

    def make_header(self) -> Panel:
        """Sleek one-line header bar with system stats."""
        p = self.portfolio
        agent_count = _get_active_agent_count(p, self.engine)
        cycle = getattr(p, "cycle_count", 0)
        uptime = _format_uptime(p.start_time) if hasattr(p, "start_time") else "0s"
        total_pnl = p.get_total_pnl() if hasattr(p, "get_total_pnl") else 0.0
        capital = getattr(p, "capital", 0.0)

        # Build the header grid
        grid = Table.grid(expand=True, padding=0)
        grid.add_column(justify="left", ratio=3)
        grid.add_column(justify="center", ratio=4)
        grid.add_column(justify="right", ratio=3)

        # Left: brand
        brand = Text()
        brand.append(" DEEP ", style="bold bright_white on blue")
        brand.append(" QUANT ", style="bold bright_white on cyan")
        brand.append(" v0.1 ", style="dim white")

        # Center: stats
        center = Text()
        spinner = _get_spinner_frame()
        center.append(f" {spinner} ", style="bold green")
        center.append(f"{agent_count} agents active", style="bold green")
        center.append("    ", style="dim")
        center.append(f"Cycle: {cycle}", style="bold yellow")
        center.append("    ", style="dim")
        pnl_sign = "+" if total_pnl >= 0 else ""
        pnl_style = "bold green" if total_pnl >= 0 else "bold red"
        center.append(f"P&L: {pnl_sign}${total_pnl:,.2f}", style=pnl_style)
        center.append(f" / ${capital:,.0f}", style="dim white")

        # Right: aerospike status + uptime
        right = Text()
        aero_connected = getattr(p, "aerospike_connected", False)
        if aero_connected:
            right.append("\u25cf ", style="bold green")
            right.append("AERO", style="bold green")
        else:
            right.append("\u25cb ", style="dim")
            right.append("AERO", style="dim")
        right.append("  ", style="dim")
        right.append("\u2191 ", style="bold cyan")
        right.append(uptime, style="bold bright_white")
        right.append("  ", style="dim")

        grid.add_row(brand, center, right)

        return Panel(
            grid,
            box=box.HEAVY,
            style="cyan",
            height=3,
        )

    # ── Research Tree ────────────────────────────────────────────────────

    def make_research_tree(self) -> Panel:
        """Rich Tree showing research branches grouped by task."""
        p = self.portfolio
        goal = getattr(p, "goal", "No goal set")

        root_label = Text()
        root_label.append("\u25c6 ", style="bold cyan")
        root_label.append(_truncate(goal, 30), style="bold bright_white")

        tree = Tree(root_label, guide_style="cyan")

        tasks = getattr(p, "research_tasks", [])
        findings = getattr(p, "findings", {})

        if not tasks and not findings:
            empty = tree.add("[dim]Initializing research pipeline...[/dim]")
            empty.add("[dim yellow]\u25cb Awaiting goal decomposition[/dim yellow]")
        else:
            # Group tasks by branch
            branches: dict[str, list] = {}
            for task in tasks:
                branch_name = getattr(task, "branch", "main") or "main"
                if branch_name not in branches:
                    branches[branch_name] = []
                branches[branch_name].append(task)

            # If no branches from tasks, build from findings
            if not branches and findings:
                for ticker, finding_list in findings.items():
                    branch_label = Text()
                    branch_label.append(f"\u25b8 {ticker} ", style="bold yellow")
                    branch_label.append(f"({len(finding_list)} findings)", style="dim")
                    branch = tree.add(branch_label)
                    for f in finding_list[:5]:
                        layer = getattr(f, "layer", "")
                        agent = getattr(f, "agent", "")
                        score = getattr(f, "score", 0)
                        content = getattr(f, "content", "")

                        leaf_text = Text()
                        leaf_text.append("[green]\u2713[/green] " if score > 0.5 else "[dim]\u25cb[/dim] ")
                        if layer:
                            leaf_text.append(f"{layer}: ", style="cyan")
                        leaf_text.append(_truncate(content, 28), style="dim white")
                        branch.add(leaf_text)

            for branch_name, branch_tasks in branches.items():
                branch_label = Text()
                # Determine branch status
                all_done = all(
                    getattr(t, "status", "").lower() in ("done", "complete", "completed")
                    for t in branch_tasks
                )
                any_running = any(
                    getattr(t, "status", "").lower() in ("running", "active", "in_progress")
                    for t in branch_tasks
                )

                if all_done:
                    branch_label.append("[green]\u2713[/green] ")
                elif any_running:
                    branch_label.append(f"[yellow]{_get_spinner_frame()}[/yellow] ")
                else:
                    branch_label.append("[dim]\u25cb[/dim] ")

                branch_label.append(branch_name, style="bold yellow" if any_running else "bold green" if all_done else "dim white")

                branch_node = tree.add(branch_label)

                for task in branch_tasks[:6]:
                    task_id = getattr(task, "task_id", "")
                    desc = getattr(task, "description", "")
                    status = getattr(task, "status", "pending")
                    priority = getattr(task, "priority", 0)

                    leaf = Text()
                    leaf.append(f"{_status_icon(status)} ")
                    leaf.append(_truncate(desc, 26), style="dim white" if status.lower() == "pending" else "white")
                    if priority and str(priority).lower() == "high":
                        leaf.append(" !", style="bold red")

                    branch_node.add(leaf)

                if len(branch_tasks) > 6:
                    branch_node.add(f"[dim]  ... +{len(branch_tasks) - 6} more[/dim]")

        return Panel(
            tree,
            title="[bold bright_white] RESEARCH TREE [/]",
            title_align="left",
            border_style=ACCENT,
            box=box.ROUNDED,
            padding=(1, 1),
        )

    # ── Live Feed ────────────────────────────────────────────────────────

    def make_live_feed(self) -> Panel:
        """Scrolling event log showing agent activity, color-coded by type."""
        p = self.portfolio
        events = p.get_recent_events(20) if hasattr(p, "get_recent_events") else []

        lines: list[Text] = []

        if not events:
            lines.append(Text("  Waiting for agent activity...", style="dim italic"))
            lines.append(Text(""))
            lines.append(Text("  System initialized. Agents will begin", style="dim"))
            lines.append(Text("  producing events as research starts.", style="dim"))
        else:
            for event in events:
                ts = getattr(event, "timestamp", None)
                event_type = getattr(event, "event_type", "system")
                agent_name = getattr(event, "agent", "system")
                content = getattr(event, "content", "")

                color = EVENT_COLORS.get(event_type, "dim white")

                line = Text()

                # Timestamp
                if ts:
                    if isinstance(ts, datetime):
                        time_str = ts.strftime("%H:%M:%S")
                    else:
                        time_str = str(ts)[-8:]
                else:
                    time_str = "--:--:--"

                line.append(f" {time_str} ", style="dim cyan")

                # Agent icon + name
                agent_icon = AGENT_ICONS.get(agent_name, "[dim]\u25aa[/dim]")
                line.append(f"{agent_icon} ")
                line.append(f"{agent_name:<16s} ", style=f"bold {color}")

                # Event content
                display_content = _truncate(content, 42)
                line.append(display_content, style=color)

                lines.append(line)

        feed_content = Group(*lines)

        return Panel(
            feed_content,
            title="[bold bright_white] LIVE FEED [/]",
            title_align="left",
            subtitle=f"[dim]{len(events)} events[/dim]",
            subtitle_align="right",
            border_style=ACCENT,
            box=box.ROUNDED,
            padding=(0, 1),
        )

    # ── Portfolio Panel ──────────────────────────────────────────────────

    def make_portfolio_panel(self) -> Panel:
        """Rich Table with current positions, P&L, and portfolio summary."""
        p = self.portfolio
        positions = p.get_active_positions() if hasattr(p, "get_active_positions") else {}
        capital = getattr(p, "capital", 0.0)
        total_pnl = p.get_total_pnl() if hasattr(p, "get_total_pnl") else 0.0

        if not positions:
            # Empty state
            content = Table.grid(padding=(1, 2))
            content.add_column(justify="center")

            content.add_row("[dim italic]No positions yet \u2014 researching...[/]")
            content.add_row("")

            cash_text = Text()
            cash_text.append("Cash: ", style="dim")
            cash_text.append(_format_currency(capital), style="bold bright_white")
            content.add_row(cash_text)

            risk = getattr(p, "risk_tolerance", "moderate")
            risk_text = Text()
            risk_text.append("Risk: ", style="dim")
            risk_color = {"low": "green", "moderate": "yellow", "high": "red", "aggressive": "bold red"}.get(
                risk.lower() if risk else "moderate", "yellow"
            )
            risk_text.append(str(risk).title(), style=risk_color)
            content.add_row(risk_text)

            return Panel(
                Align.center(content, vertical="middle"),
                title="[bold bright_white] PORTFOLIO [/]",
                title_align="left",
                border_style=ACCENT,
                box=box.ROUNDED,
                padding=(0, 1),
            )

        # Build positions table
        table = Table(
            box=box.SIMPLE_HEAVY,
            show_edge=False,
            pad_edge=False,
            expand=True,
            row_styles=["", "dim"],
        )

        table.add_column("Ticker", style="bold bright_white", justify="left", min_width=6)
        table.add_column("Side", justify="center", min_width=4)
        table.add_column("Entry", justify="right", min_width=7)
        table.add_column("Current", justify="right", min_width=7)
        table.add_column("P&L", justify="right", min_width=9)
        table.add_column("P&L%", justify="right", min_width=6)
        table.add_column("Score", justify="center", min_width=5)

        # Handle both dict-of-positions and list-of-positions
        if isinstance(positions, dict):
            pos_list = list(positions.values())
        else:
            pos_list = list(positions)

        total_pos_pnl = 0.0
        for pos in pos_list:
            ticker = getattr(pos, "ticker", "???")
            side = getattr(pos, "side", "long")
            entry = getattr(pos, "entry_price", 0.0)
            current = getattr(pos, "current_price", entry)
            pnl = getattr(pos, "pnl", 0.0)
            quantity = getattr(pos, "quantity", 0)
            score = getattr(pos, "score", 0.0)

            total_pos_pnl += pnl

            # Calculate P&L%
            if entry and entry != 0:
                pnl_pct = ((current - entry) / entry) * 100
                if side.lower() == "short":
                    pnl_pct = -pnl_pct
            else:
                pnl_pct = 0.0

            # Side styling
            side_text = Text(side.upper(), style="green" if side.lower() == "long" else "red")

            # Score as bar
            score_val = min(max(score, 0), 1)
            score_blocks = int(score_val * 5)
            score_text = Text()
            score_text.append("\u2588" * score_blocks, style="cyan")
            score_text.append("\u2591" * (5 - score_blocks), style="dim")

            table.add_row(
                ticker,
                side_text,
                f"${entry:,.2f}",
                f"${current:,.2f}",
                _pnl_text(pnl, "$"),
                _pnl_pct_text(pnl_pct),
                score_text,
            )

        # Totals row
        table.add_section()
        total_row_pnl = _pnl_text(total_pos_pnl, "$")
        table.add_row(
            Text("TOTAL", style="bold bright_white"),
            "",
            "",
            "",
            total_row_pnl,
            "",
            "",
        )

        # Assemble with summary
        summary_grid = Table.grid(expand=True, padding=(0, 2))
        summary_grid.add_column(justify="left")
        summary_grid.add_column(justify="right")

        cash_txt = Text()
        cash_txt.append("Cash: ", style="dim")
        cash_txt.append(_format_currency(capital), style="bright_white")

        total_txt = Text()
        total_txt.append("Total P&L: ", style="dim")
        total_sign = "+" if total_pnl >= 0 else ""
        total_txt.append(f"{total_sign}{_format_currency(total_pnl)}", style=_pnl_style(total_pnl))

        summary_grid.add_row(cash_txt, total_txt)

        content = Group(table, Text(""), summary_grid)

        return Panel(
            content,
            title="[bold bright_white] PORTFOLIO [/]",
            title_align="left",
            subtitle=f"[dim]{len(pos_list)} positions[/dim]",
            subtitle_align="right",
            border_style=ACCENT,
            box=box.ROUNDED,
            padding=(0, 1),
        )

    # ── Swarm Status ─────────────────────────────────────────────────────

    def make_swarm_status(self) -> Panel:
        """Visual pipeline showing 12-layer research progress and active agents."""
        p = self.portfolio
        pipeline = _get_pipeline_status(p, self.engine)

        # Count completed
        done_count = sum(1 for _, s, _ in pipeline if s == "done")
        running_count = sum(1 for _, s, _ in pipeline if s == "running")
        total = len(pipeline)

        lines: list[Text] = []

        # Pipeline header
        header = Text()
        header.append("  PIPELINE", style="bold bright_white")
        header.append(f"  {done_count}/{total}", style="dim")
        lines.append(header)
        lines.append(Text(""))

        for layer_name, status, detail in pipeline:
            line = Text("  ")

            if status == "done":
                line.append(" \u2713 ", style="bold green")
                line.append(layer_name, style="green")
            elif status == "running":
                spinner = _get_spinner_frame()
                line.append(f" {spinner} ", style="bold yellow")
                line.append(layer_name, style="bold yellow")
                if detail:
                    line.append(f" ({detail})", style="bold bright_white")
            else:
                line.append(" \u25cb ", style="dim")
                line.append(layer_name, style="dim")

            lines.append(line)

        # Progress bar
        lines.append(Text(""))
        progress_line = Text("  ")
        filled = int((done_count / total) * 20) if total > 0 else 0
        running_blocks = int((running_count / total) * 20) if total > 0 else 0
        empty = 20 - filled - running_blocks

        progress_line.append("\u2588" * filled, style="bold green")
        progress_line.append("\u2593" * running_blocks, style="bold yellow")
        progress_line.append("\u2591" * empty, style="dim")
        progress_line.append(f" {done_count}/{total}", style="dim white")
        lines.append(progress_line)

        # Active agents section
        lines.append(Text(""))
        agents_header = Text()
        agents_header.append("  ACTIVE AGENTS", style="bold bright_white")
        lines.append(agents_header)

        active_agents_shown = False
        if hasattr(p, "research_tasks"):
            for task in p.research_tasks:
                status = getattr(task, "status", "").lower()
                if status in ("running", "active", "in_progress", "in-progress"):
                    desc = getattr(task, "description", "Unknown")
                    branch = getattr(task, "branch", "")
                    agent_line = Text("  ")
                    spinner = _get_spinner_frame()
                    agent_line.append(f"  {spinner} ", style="yellow")
                    agent_line.append(_truncate(desc, 30), style="white")
                    lines.append(agent_line)
                    active_agents_shown = True

        if not active_agents_shown:
            no_agent = Text("  ")
            spinner = _get_spinner_frame()
            no_agent.append(f"  {spinner} ", style="yellow")
            no_agent.append("System processing...", style="dim italic")
            lines.append(no_agent)

        content = Group(*lines)

        return Panel(
            content,
            title="[bold bright_white] SWARM STATUS [/]",
            title_align="left",
            border_style=ACCENT,
            box=box.ROUNDED,
            padding=(0, 0),
        )

    # ── Aerospike Dashboard ──────────────────────────────────────────────

    def make_aerospike_panel(self) -> Panel:
        """Live Aerospike persistence dashboard showing connection status,
        HLL analytics, and data store metrics."""
        p = self.portfolio
        connected = getattr(p, "aerospike_connected", False)
        store = getattr(p, "_store", None)

        lines: list[Text] = []

        # Connection status
        status_line = Text("  ")
        if connected:
            status_line.append("\u25cf ", style="bold green")
            status_line.append("AEROSPIKE", style="bold green")
            status_line.append("  connected", style="dim green")
        else:
            status_line.append("\u25cb ", style="dim red")
            status_line.append("AEROSPIKE", style="dim red")
            status_line.append("  offline (in-memory mode)", style="dim")
        lines.append(status_line)
        lines.append(Text(""))

        if connected and store:
            # HLL Analytics — unique counts
            try:
                analytics = store.get_analytics_summary()
            except Exception:
                analytics = {"unique_tickers": 0, "unique_markets": 0, "unique_agents": 0}

            hll_header = Text("  ")
            hll_header.append("HLL ANALYTICS", style="bold bright_white")
            hll_header.append("  (probabilistic)", style="dim")
            lines.append(hll_header)

            # Unique tickers
            ticker_line = Text("  ")
            ticker_count = analytics.get("unique_tickers", 0)
            ticker_line.append("  Unique tickers:  ", style="dim cyan")
            ticker_line.append(f"{ticker_count}", style="bold bright_white")
            ticker_bar = _mini_bar(ticker_count, 100)
            ticker_line.append(f"  {ticker_bar}", style="cyan")
            lines.append(ticker_line)

            # Unique markets
            market_line = Text("  ")
            market_count = analytics.get("unique_markets", 0)
            market_line.append("  Unique markets:  ", style="dim cyan")
            market_line.append(f"{market_count}", style="bold bright_white")
            market_bar = _mini_bar(market_count, 100)
            market_line.append(f"  {market_bar}", style="cyan")
            lines.append(market_line)

            # Unique agents
            agent_line = Text("  ")
            agent_count = analytics.get("unique_agents", 0)
            agent_line.append("  Unique agents:   ", style="dim cyan")
            agent_line.append(f"{agent_count}", style="bold bright_white")
            lines.append(agent_line)

            lines.append(Text(""))

            # Data store metrics
            store_header = Text("  ")
            store_header.append("PERSISTED DATA", style="bold bright_white")
            lines.append(store_header)

            # Trade count
            try:
                trade_count = store.get_trade_count()
            except Exception:
                trade_count = 0
            trade_line = Text("  ")
            trade_line.append("  Trades (log):    ", style="dim cyan")
            trade_line.append(f"{trade_count}", style="bold bright_white")
            trade_line.append("  CDT List", style="dim")
            lines.append(trade_line)

            # Positions
            pos_line = Text("  ")
            pos_line.append("  Positions:       ", style="dim cyan")
            pos_line.append(f"{len(p.positions)}", style="bold bright_white")
            pos_line.append("  CDT Map", style="dim")
            lines.append(pos_line)

            # Findings
            findings_count = sum(len(v) for v in p.findings.values())
            find_line = Text("  ")
            find_line.append("  Findings:        ", style="dim cyan")
            find_line.append(f"{findings_count}", style="bold bright_white")
            find_line.append("  TTL: 3d", style="dim yellow")
            lines.append(find_line)

            # Events
            event_line = Text("  ")
            event_line.append("  Events:          ", style="dim cyan")
            event_line.append(f"{len(p.events)}", style="bold bright_white")
            event_line.append("  TTL: 7d", style="dim yellow")
            lines.append(event_line)

            lines.append(Text(""))

            # Features in use
            feat_header = Text("  ")
            feat_header.append("AEROSPIKE FEATURES", style="bold bright_white")
            lines.append(feat_header)

            features = [
                ("\u2713", "green", "CDT Map ops", "atomic position updates"),
                ("\u2713", "green", "CDT List ops", "append-only trade log"),
                ("\u2713", "green", "HyperLogLog", "unique tracking (~2KB)"),
                ("\u2713", "green", "Expressions", "server-side filtering"),
                ("\u2713", "green", "TTL expiry", "auto-cleanup findings/events"),
                ("\u2713", "green", "Secondary idx", "score/type queries"),
                ("\u2713", "green", "Batch ops", "multi-key reads"),
            ]
            for icon, color, name, desc in features:
                feat_line = Text("  ")
                feat_line.append(f"  {icon} ", style=f"bold {color}")
                feat_line.append(f"{name:<15s}", style="cyan")
                feat_line.append(desc, style="dim")
                lines.append(feat_line)
        else:
            # Offline guidance
            hint = Text("  ")
            hint.append("  Start Aerospike to enable persistence:\n", style="dim")
            lines.append(hint)
            cmd = Text("  ")
            cmd.append("  docker run -d --name aerospike \\\n", style="dim cyan")
            lines.append(cmd)
            cmd2 = Text("  ")
            cmd2.append("    -p 3000-3002:3000-3002 \\\n", style="dim cyan")
            lines.append(cmd2)
            cmd3 = Text("  ")
            cmd3.append("    aerospike/aerospike-server", style="dim cyan")
            lines.append(cmd3)
            lines.append(Text(""))
            fallback = Text("  ")
            fallback.append("  pip install aerospike", style="dim cyan")
            lines.append(fallback)

        content = Group(*lines)
        return Panel(
            content,
            title="[bold bright_white] AEROSPIKE [/]",
            title_align="left",
            border_style="bright_magenta",
            box=box.ROUNDED,
            padding=(0, 1),
        )

    # ── Footer ───────────────────────────────────────────────────────────

    def make_footer(self) -> Panel:
        """One-line footer with controls and system stats."""
        p = self.portfolio
        cycle = getattr(p, "cycle_count", 0)
        goal = getattr(p, "goal", "")

        grid = Table.grid(expand=True, padding=0)
        grid.add_column(justify="left", ratio=2)
        grid.add_column(justify="center", ratio=3)
        grid.add_column(justify="right", ratio=2)

        left = Text()
        left.append("  Ctrl+C", style="bold cyan")
        left.append(" to change goal", style="dim")

        center = Text()
        center.append(f"Cycle {cycle}", style="dim")
        center.append("  \u2502  ", style="dim cyan")

        # Research depth: count completed tasks vs total
        total_tasks = len(getattr(p, "research_tasks", []))
        done_tasks = sum(
            1 for t in getattr(p, "research_tasks", [])
            if getattr(t, "status", "").lower() in ("done", "complete", "completed")
        )
        center.append(f"Research depth: {done_tasks}/{max(total_tasks, 12)}", style="dim")

        right = Text()
        if goal:
            right.append("Goal: ", style="dim")
            right.append(_truncate(goal, 30), style="dim cyan")
        right.append("  ", style="dim")

        grid.add_row(left, center, right)

        return Panel(
            grid,
            box=box.HEAVY,
            style="dim cyan",
            height=3,
        )

    # ── Layout Assembly ──────────────────────────────────────────────────

    def render(self) -> Layout:
        """
        Assemble all panels into the full terminal layout.
        Returns the complete Layout for Live.update().
        """
        self._tick += 1

        layout = Layout()

        # Main vertical split: header, body, footer
        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="body"),
            Layout(name="footer", size=3),
        )

        # Body: top row and bottom row
        layout["body"].split_column(
            Layout(name="top", ratio=1),
            Layout(name="bottom", ratio=1),
        )

        # Top: research tree (left) + live feed (right)
        layout["top"].split_row(
            Layout(name="research_tree", ratio=2),
            Layout(name="live_feed", ratio=3),
        )

        # Bottom: portfolio (left) + swarm status (center) + aerospike (right)
        layout["bottom"].split_row(
            Layout(name="portfolio", ratio=2),
            Layout(name="swarm_status", ratio=2),
            Layout(name="aerospike", ratio=2),
        )

        # Populate panels
        layout["header"].update(self.make_header())
        layout["research_tree"].update(self.make_research_tree())
        layout["live_feed"].update(self.make_live_feed())
        layout["portfolio"].update(self.make_portfolio_panel())
        layout["swarm_status"].update(self.make_swarm_status())
        layout["aerospike"].update(self.make_aerospike_panel())
        layout["footer"].update(self.make_footer())

        return layout

    def run(self, refresh_per_second: int = 4) -> None:
        """
        Start the live-updating terminal UI.
        Blocks until interrupted with Ctrl+C.
        """
        with Live(
            self.render(),
            console=self.console,
            refresh_per_second=refresh_per_second,
            screen=True,
        ) as live:
            try:
                while True:
                    live.update(self.render())
                    time.sleep(1.0 / refresh_per_second)
            except KeyboardInterrupt:
                pass


# ─────────────────────────────────────────────────────────────────────────────
# Welcome & Onboarding Screens
# ─────────────────────────────────────────────────────────────────────────────

def show_welcome(user_name: str | None = None) -> None:
    """
    Display the gorgeous ASCII art welcome banner for Deep Quant.
    Cyan/blue themed with tagline. Optionally personalized.
    """
    console = Console()
    console.clear()

    # Build the banner with gradient effect
    banner_lines = BANNER.strip("\n").split("\n")
    styled_banner = Text()

    # Cyan gradient shades from bright to dim
    shades = [
        "bold bright_cyan",
        "bold cyan",
        "cyan",
        "bold blue",
        "blue",
        "dim cyan",
    ]

    for i, line in enumerate(banner_lines):
        shade = shades[min(i, len(shades) - 1)]
        styled_banner.append(line + "\n", style=shade)

    # Tagline
    tagline = Text()
    tagline.append("\n")
    tagline.append("       Autonomous Multi-Agent Trading Research Engine\n", style="bold bright_white")
    tagline.append("       ", style="dim")
    tagline.append("\u2500" * 52, style="dim cyan")
    tagline.append("\n\n", style="dim")

    # Version & info
    info_grid = Table.grid(padding=(0, 2))
    info_grid.add_column(justify="right", style="dim cyan")
    info_grid.add_column(justify="left", style="dim white")

    if user_name:
        info_grid.add_row("Trader", f"[bold bright_white]{user_name}[/bold bright_white]")
    info_grid.add_row("Version", "0.1.0-alpha")
    info_grid.add_row("Engine", "Multi-Agent Swarm + Claude")
    info_grid.add_row("Pipeline", f"{len(PIPELINE_LAYERS)}-layer deep research")
    info_grid.add_row("Mode", "Autonomous / Never-stopping")

    content = Group(
        Align.center(styled_banner),
        Align.center(tagline),
        Align.center(info_grid),
        Align.center(Text("\n")),
    )

    subtitle = f"[dim cyan] Welcome back, {user_name} [/dim cyan]" if user_name else "[dim cyan] press any key to continue [/dim cyan]"

    panel = Panel(
        content,
        box=box.DOUBLE,
        border_style="cyan",
        padding=(1, 4),
        title="[bold bright_white on blue]  DEEP QUANT  [/]",
        subtitle=subtitle,
    )

    console.print("")
    console.print(Align.center(panel, width=72))
    console.print("")


def show_menu() -> str:
    """Show the main menu and return the user's choice."""
    console = Console()
    console.print(Panel(
        "  [bold cyan][1][/bold cyan] Start Trading\n"
        "  [bold cyan][2][/bold cyan] Leaderboard\n"
        "  [bold cyan][3][/bold cyan] My Stats\n"
        "  [bold cyan][4][/bold cyan] Logout\n",
        title="[bold bright_white] MENU [/]",
        border_style="cyan",
        box=box.ROUNDED,
        padding=(1, 2),
    ))
    choice = console.input("[bold cyan]>[/bold cyan] ").strip()
    return {"1": "trade", "2": "leaderboard", "3": "stats", "4": "logout"}.get(choice, "trade")


def show_onboarding_result(
    goal: str,
    capital: float,
    risk: str,
    sectors: list[str] | None = None,
) -> None:
    """
    Display the strategy summary after onboarding, before launching the system.

    Shows goal, capital allocation, risk tolerance, and target sectors
    in a styled panel.
    """
    console = Console()

    # Strategy summary table
    table = Table(
        box=box.SIMPLE_HEAVY,
        show_header=False,
        expand=True,
        padding=(0, 2),
        show_edge=False,
    )
    table.add_column("Label", style="bold cyan", justify="right", min_width=18)
    table.add_column("Value", style="bright_white", justify="left")

    table.add_row("\u25c6 Goal", f"[bold bright_white]{goal}[/]")
    table.add_row("")
    table.add_row("\u25b8 Capital", f"[bold bright_white]{_format_currency(capital)}[/]")

    # Risk with color coding
    risk_colors = {
        "low": "green",
        "conservative": "green",
        "moderate": "yellow",
        "medium": "yellow",
        "high": "red",
        "aggressive": "bold red",
    }
    risk_color = risk_colors.get(risk.lower(), "yellow")
    risk_display = risk.title()
    table.add_row("\u25b8 Risk Tolerance", f"[bold {risk_color}]{risk_display}[/]")

    if sectors:
        sectors_display = ", ".join(f"[cyan]{s}[/cyan]" for s in sectors)
        table.add_row("\u25b8 Target Sectors", sectors_display)

    table.add_row("")

    # Pipeline preview
    pipeline_preview = Text()
    pipeline_preview.append("Research Pipeline: ", style="dim")
    for i, layer in enumerate(PIPELINE_LAYERS):
        if i > 0:
            pipeline_preview.append(" \u2192 ", style="dim cyan")
        pipeline_preview.append(layer, style="dim white")

    table.add_row("\u25b8 Pipeline", f"[dim]{len(PIPELINE_LAYERS)} layers[/dim]")

    # Divider
    divider = Text()
    divider.append("\n")
    divider.append("  " + "\u2500" * 50, style="dim cyan")
    divider.append("\n")

    # Status message
    status = Text()
    status.append("\n")
    status.append("  \u25b6 ", style="bold green")
    status.append("Strategy locked in. Launching autonomous research...\n", style="bold bright_white")
    status.append("    Agents will begin deep analysis immediately.\n", style="dim")
    status.append("    The system will trade autonomously based on findings.\n", style="dim")
    status.append("\n")

    content = Group(
        Text(""),
        table,
        divider,
        status,
    )

    panel = Panel(
        content,
        title="[bold bright_white] STRATEGY BRIEFING [/]",
        title_align="left",
        box=box.DOUBLE,
        border_style="cyan",
        padding=(0, 2),
    )

    console.print("")
    console.print(panel)
    console.print("")


def show_shutdown(portfolio: "Portfolio | None" = None) -> None:
    """Display a clean shutdown summary."""
    console = Console()

    lines: list[Text] = []

    header = Text()
    header.append("\n  DEEP QUANT ", style="bold bright_white")
    header.append("- Session Complete\n", style="dim")
    lines.append(header)

    if portfolio:
        total_pnl = portfolio.get_total_pnl() if hasattr(portfolio, "get_total_pnl") else 0.0
        cycle = getattr(portfolio, "cycle_count", 0)
        uptime = _format_uptime(portfolio.start_time) if hasattr(portfolio, "start_time") else "unknown"

        stats = Table.grid(padding=(0, 2))
        stats.add_column(justify="right", style="dim cyan")
        stats.add_column(justify="left")

        stats.add_row("Cycles", f"[bright_white]{cycle}[/]")
        stats.add_row("Uptime", f"[bright_white]{uptime}[/]")

        pnl_sign = "+" if total_pnl >= 0 else ""
        pnl_style_str = "bold green" if total_pnl >= 0 else "bold red"
        stats.add_row("Total P&L", f"[{pnl_style_str}]{pnl_sign}${total_pnl:,.2f}[/]")

        positions = portfolio.get_active_positions() if hasattr(portfolio, "get_active_positions") else {}
        pos_count = len(positions) if positions else 0
        stats.add_row("Positions", f"[bright_white]{pos_count}[/]")

        # Aerospike persistence status
        aero_connected = getattr(portfolio, "aerospike_connected", False)
        if aero_connected:
            stats.add_row("Aerospike", "[bold green]Persisted[/] \u2014 restore with DEEPQUANT_SESSION")
            session_id = getattr(portfolio, "_session_id", "default")
            stats.add_row("Session ID", f"[cyan]{session_id}[/]")
        else:
            stats.add_row("Aerospike", "[dim]Offline (state not saved)[/dim]")

        lines.append(Text(""))
        content = Group(*lines, stats, Text("\n"))
    else:
        lines.append(Text("  Session ended.\n", style="dim"))
        content = Group(*lines)

    panel = Panel(
        content,
        box=box.ROUNDED,
        border_style="dim cyan",
        padding=(0, 2),
    )

    console.print("")
    console.print(panel)
    console.print("")
