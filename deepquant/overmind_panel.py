"""
Deep Quant — Overmind Integration Panel
========================================
Fetches live data from the Overmind observability API and renders
Rich terminal dashboards showing agent costs, performance, improvements,
and suggestions.

Subcommands:
    /overmind            Full dashboard (costs + agents + improvements)
    /overmind cost       Per-agent and per-cycle cost breakdown
    /overmind agents     Agent discovery & performance stats
    /overmind suggest    Active suggestions and prompt improvements
    /overmind traces     Recent trace browser
    /overmind help       Show available commands
"""

import os
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from rich import box
from rich.align import Align
from rich.columns import Columns
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

# ─── Config ──────────────────────────────────────────────────────────────────

OVERMIND_API_URL = os.environ.get("OVERMIND_API_URL", "http://localhost:8000")
OVERMIND_API_KEY = os.environ.get("OVERMIND_API_KEY", "")
OVERMIND_PROJECT_ID = os.environ.get("OVERMIND_PROJECT_ID", "")

_TIMEOUT = 8.0  # seconds

# ─── Auth — JWT session (the REST API requires JWT, not raw API key) ─────────

_jwt_token: str = ""
_project_id: str = OVERMIND_PROJECT_ID


def _login() -> str:
    """Login with default admin creds and return a JWT. Cached for the session."""
    global _jwt_token, _project_id
    if _jwt_token:
        return _jwt_token
    try:
        resp = httpx.post(
            f"{OVERMIND_API_URL}/api/v1/iam/users/login",
            json={"email": "admin", "password": "admin"},
            timeout=_TIMEOUT,
        )
        if resp.status_code == 200:
            _jwt_token = resp.json().get("access_token", "")
            # Auto-detect project ID if not set
            if not _project_id and _jwt_token:
                proj_resp = httpx.get(
                    f"{OVERMIND_API_URL}/api/v1/iam/projects/",
                    headers={"Authorization": f"Bearer {_jwt_token}"},
                    timeout=_TIMEOUT,
                )
                if proj_resp.status_code == 200:
                    projects = proj_resp.json()
                    if isinstance(projects, list) and projects:
                        _project_id = projects[0].get("project_id", "")
                    elif isinstance(projects, dict):
                        items = projects.get("projects", projects.get("items", []))
                        if items:
                            _project_id = items[0].get("project_id", "")
    except Exception:
        pass
    return _jwt_token


def _headers() -> dict[str, str]:
    token = _login()
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def _api_get(path: str, params: dict | None = None) -> dict | list | None:
    """Hit the Overmind REST API. Returns parsed JSON or None on failure."""
    try:
        # Ensure we're logged in and have a project ID before making requests
        _login()
        url = f"{OVERMIND_API_URL}/api/v1{path}"
        params = params or {}
        if _project_id and "project_id" not in params:
            params["project_id"] = _project_id
        resp = httpx.get(url, headers=_headers(), params=params, timeout=_TIMEOUT)
        if resp.status_code == 200:
            return resp.json()
        # JWT might have expired — retry once
        if resp.status_code == 401:
            global _jwt_token
            _jwt_token = ""
            _login()
            if _project_id and "project_id" not in params:
                params["project_id"] = _project_id
            resp = httpx.get(url, headers=_headers(), params=params, timeout=_TIMEOUT)
            if resp.status_code == 200:
                return resp.json()
        return None
    except Exception:
        return None


def is_overmind_reachable() -> bool:
    """Quick health check — is the Overmind API up?"""
    try:
        resp = httpx.get(f"{OVERMIND_API_URL}/health", timeout=3.0)
        return resp.status_code == 200
    except Exception:
        return False


# ─── Data Fetchers ───────────────────────────────────────────────────────────

def _fetch_traces(limit: int = 25) -> list[dict]:
    data = _api_get("/traces/list", {"limit": limit})
    if isinstance(data, dict):
        return data.get("traces", data.get("items", []))
    if isinstance(data, list):
        return data
    return []


def _fetch_agents() -> list[dict]:
    data = _api_get("/agents/")
    if isinstance(data, dict):
        return data.get("data", data.get("agents", data.get("items", [])))
    if isinstance(data, list):
        return data
    return []


def _fetch_suggestions() -> list[dict]:
    data = _api_get("/suggestions/")
    if isinstance(data, dict):
        return data.get("data", data.get("suggestions", data.get("items", [])))
    if isinstance(data, list):
        return data
    return []


def _fetch_jobs(status: str = "") -> list[dict]:
    params = {"limit": 25}
    if status:
        params["status"] = status
    data = _api_get("/jobs/", params)
    if isinstance(data, dict):
        return data.get("data", data.get("jobs", data.get("items", [])))
    if isinstance(data, list):
        return data
    return []


def _fetch_prompts() -> list[dict]:
    data = _api_get("/prompts/")
    if isinstance(data, dict):
        return data.get("data", data.get("prompts", data.get("items", [])))
    if isinstance(data, list):
        return data
    return []


# ─── Cost Aggregation Helpers ────────────────────────────────────────────────

def _aggregate_costs(traces: list[dict]) -> dict[str, Any]:
    """Aggregate cost/token/latency stats from traces and their spans."""
    total_cost = 0.0
    total_prompt_tokens = 0
    total_completion_tokens = 0
    total_latency_ms = 0.0
    trace_count = len(traces)
    agent_costs: dict[str, dict] = {}  # agent_name -> {cost, tokens, calls, latency_ms}

    for trace in traces:
        spans = trace.get("spans", [])
        if not spans:
            # Trace-level fallback
            t_cost = trace.get("total_cost", 0) or 0
            total_cost += t_cost
            continue

        for span in spans:
            attrs = span.get("attributes", span.get("span_attributes", {})) or {}
            cost = float(attrs.get("gen_ai.response.cost", 0) or 0)
            p_tok = int(attrs.get("gen_ai.usage.prompt_tokens", 0) or 0)
            c_tok = int(attrs.get("gen_ai.usage.completion_tokens", 0) or 0)
            dur = float(span.get("duration_ms", 0) or 0)

            total_cost += cost
            total_prompt_tokens += p_tok
            total_completion_tokens += c_tok
            total_latency_ms += dur

            # Attribute to agent
            agent = (
                attrs.get("gen_ai.agent.name")
                or span.get("operation_name", "")
                or attrs.get("application_name", "unknown")
            )
            if agent not in agent_costs:
                agent_costs[agent] = {"cost": 0.0, "tokens": 0, "calls": 0, "latency_ms": 0.0}
            agent_costs[agent]["cost"] += cost
            agent_costs[agent]["tokens"] += p_tok + c_tok
            agent_costs[agent]["calls"] += 1
            agent_costs[agent]["latency_ms"] += dur

    return {
        "total_cost": total_cost,
        "total_prompt_tokens": total_prompt_tokens,
        "total_completion_tokens": total_completion_tokens,
        "total_tokens": total_prompt_tokens + total_completion_tokens,
        "avg_latency_ms": total_latency_ms / max(trace_count, 1),
        "trace_count": trace_count,
        "agent_costs": agent_costs,
    }


# ─── Renderers ───────────────────────────────────────────────────────────────

def _render_header(console: Console):
    console.print()
    console.print(Panel(
        Align.center(Text("OVERMIND", style="bold bright_magenta")),
        subtitle="[dim]Agent Performance Infrastructure[/dim]",
        border_style="bright_magenta",
        box=box.DOUBLE,
        padding=(0, 2),
    ))


def render_cost_dashboard(console: Console):
    """Render per-agent cost breakdown and totals."""
    _render_header(console)
    console.print("[dim]Fetching cost data from Overmind...[/dim]")

    traces = _fetch_traces(limit=50)
    if not traces:
        console.print(Panel(
            "[yellow]No traces found yet.[/yellow]\n"
            "[dim]Run a few trading cycles — Overmind auto-captures every LLM call.[/dim]",
            border_style="yellow", box=box.ROUNDED,
        ))
        return

    stats = _aggregate_costs(traces)

    # Summary panel
    console.print(Panel(
        f"[bold]Total Cost:[/bold]  ${stats['total_cost']:.4f}\n"
        f"[bold]Traces:[/bold]      {stats['trace_count']}\n"
        f"[bold]Tokens:[/bold]      {stats['total_tokens']:,}  "
        f"(prompt: {stats['total_prompt_tokens']:,} / completion: {stats['total_completion_tokens']:,})\n"
        f"[bold]Avg Latency:[/bold] {stats['avg_latency_ms']:.0f}ms per trace",
        title="[bold bright_magenta]Cost Summary[/bold bright_magenta]",
        border_style="bright_magenta", box=box.HEAVY,
    ))

    # Per-agent table
    agent_costs = stats["agent_costs"]
    if agent_costs:
        table = Table(
            title="[bold]Per-Agent Cost Breakdown[/bold]",
            box=box.HEAVY, border_style="magenta",
            show_lines=True, padding=(0, 1),
        )
        table.add_column("Agent", style="bold white", min_width=20)
        table.add_column("Calls", justify="right", style="cyan")
        table.add_column("Tokens", justify="right")
        table.add_column("Cost", justify="right", style="yellow")
        table.add_column("Avg Latency", justify="right", style="dim")
        table.add_column("Cost/Call", justify="right", style="bright_yellow")

        sorted_agents = sorted(agent_costs.items(), key=lambda x: x[1]["cost"], reverse=True)
        for name, data in sorted_agents:
            avg_lat = data["latency_ms"] / max(data["calls"], 1)
            cost_per_call = data["cost"] / max(data["calls"], 1)
            table.add_row(
                name[:30],
                str(data["calls"]),
                f"{data['tokens']:,}",
                f"${data['cost']:.4f}",
                f"{avg_lat:.0f}ms",
                f"${cost_per_call:.5f}",
            )

        # Totals row
        table.add_section()
        total_calls = sum(d["calls"] for d in agent_costs.values())
        table.add_row(
            "[bold]TOTAL[/bold]",
            f"[bold]{total_calls}[/bold]",
            f"[bold]{stats['total_tokens']:,}[/bold]",
            f"[bold yellow]${stats['total_cost']:.4f}[/bold yellow]",
            "", "",
        )
        console.print(table)

    console.print()


def render_agents_dashboard(console: Console):
    """Render agent discovery and performance stats."""
    _render_header(console)
    console.print("[dim]Fetching agent data from Overmind...[/dim]")

    agents = _fetch_agents()
    if not agents:
        console.print(Panel(
            "[yellow]No agents discovered yet.[/yellow]\n"
            "[dim]Overmind auto-discovers agents after ~10 traced calls per prompt template.[/dim]",
            border_style="yellow", box=box.ROUNDED,
        ))
        return

    table = Table(
        title="[bold]Discovered Agents[/bold]",
        box=box.HEAVY, border_style="magenta",
        show_lines=True, padding=(0, 1),
    )
    table.add_column("Agent", style="bold white", min_width=22)
    table.add_column("Status", justify="center")
    table.add_column("Traces", justify="right", style="cyan")
    table.add_column("Avg Score", justify="right")
    table.add_column("Description", style="dim", max_width=45)

    for agent in agents:
        name = agent.get("name", agent.get("slug", "unknown"))
        status = agent.get("status", "active")
        analytics = agent.get("analytics", {})
        total_spans = analytics.get("total_spans", agent.get("trace_count", 0))
        scored_spans = analytics.get("scored_spans", 0)
        avg_score = analytics.get("avg_score", agent.get("avg_score", None))
        est_cost = analytics.get("total_estimated_cost", 0)
        avg_latency = analytics.get("avg_latency_ms", 0)
        desc = agent.get("description", "")[:45]

        status_str = "[green]active[/green]" if status == "active" else f"[dim]{status}[/dim]"
        if avg_score is not None and scored_spans > 0:
            score_str = f"{avg_score:.2f} ({scored_spans}/{total_spans})"
        else:
            score_str = f"[dim]0/{total_spans}[/dim]"

        table.add_row(name, status_str, str(total_spans), score_str, desc)

    console.print(table)
    console.print()


def render_suggestions_dashboard(console: Console):
    """Render improvement suggestions — prompt improvements, model swaps, etc."""
    _render_header(console)
    console.print("[dim]Fetching suggestions & improvements from Overmind...[/dim]")

    suggestions = _fetch_suggestions()
    prompts = _fetch_prompts()
    jobs = _fetch_jobs()

    # ── Active Prompt Improvements ──
    pending_prompts = [p for p in prompts if p.get("status") == "pending"]
    if pending_prompts:
        console.print(Panel(
            "[bold bright_green]Prompt Improvements Ready[/bold bright_green]",
            border_style="green", box=box.HEAVY,
        ))
        for p in pending_prompts:
            slug = p.get("slug", "unknown")
            version = p.get("version", "?")
            improvement = p.get("improvement_summary", p.get("change_summary", ""))
            score_before = p.get("score_before", p.get("baseline_score"))
            score_after = p.get("score_after", p.get("improved_score"))

            lines = [f"[bold]{slug}[/bold] v{version}"]
            if improvement:
                lines.append(f"[dim]Change:[/dim] {improvement[:120]}")
            if score_before is not None and score_after is not None:
                delta = float(score_after) - float(score_before)
                direction = "[green]+[/green]" if delta > 0 else "[red]"
                lines.append(
                    f"[dim]Score:[/dim] {score_before:.2f} -> {score_after:.2f}  "
                    f"({direction}{delta:+.2f}[/{'green' if delta > 0 else 'red'}])"
                )
            lines.append("[dim]Status: pending — accept or reject in Overmind UI[/dim]")
            console.print(Panel("\n".join(lines), border_style="green", box=box.ROUNDED))
    else:
        console.print(Panel(
            "[dim]No pending prompt improvements yet.\n"
            "Overmind generates these after collecting enough scored traces.[/dim]",
            title="[bold]Prompt Improvements[/bold]",
            border_style="dim", box=box.ROUNDED,
        ))

    # ── Suggestions (model swaps, cost reductions, etc.) ──
    if suggestions:
        table = Table(
            title="[bold]Suggestions[/bold]",
            box=box.HEAVY, border_style="bright_magenta",
            show_lines=True, padding=(0, 1),
        )
        table.add_column("Type", style="bold")
        table.add_column("Agent/Prompt", style="white")
        table.add_column("Recommendation", max_width=50)
        table.add_column("Impact", justify="right", style="bright_green")
        table.add_column("Status", justify="center")

        for s in suggestions:
            stype = s.get("type", s.get("suggestion_type", "improvement"))
            target = s.get("agent_name", s.get("prompt_slug", ""))
            rec = s.get("recommendation", s.get("description", ""))[:50]
            impact = s.get("impact_score", s.get("estimated_impact", ""))
            status = s.get("status", "new")

            impact_str = f"{impact}" if impact else "[dim]—[/dim]"
            status_style = {
                "new": "[cyan]new[/cyan]",
                "accepted": "[green]accepted[/green]",
                "rejected": "[red]rejected[/red]",
            }.get(status, f"[dim]{status}[/dim]")

            table.add_row(stype, target, rec, impact_str, status_style)

        console.print(table)
    else:
        console.print(Panel(
            "[dim]No suggestions yet. Overmind generates these from backtesting and evaluation data.[/dim]",
            title="[bold]Suggestions[/bold]",
            border_style="dim", box=box.ROUNDED,
        ))

    # ── Active Jobs (backtesting, prompt improvement, evaluation) ──
    active_jobs = [j for j in jobs if j.get("status") in ("running", "pending", "in_progress")]
    if active_jobs:
        console.print(Panel(
            "[bold]Active Overmind Jobs[/bold]",
            border_style="cyan", box=box.HEAVY,
        ))
        for j in active_jobs:
            jtype = j.get("type", j.get("job_type", "unknown"))
            status = j.get("status", "unknown")
            created = j.get("created_at", "")
            console.print(f"  [cyan]{jtype}[/cyan] — {status} [dim](started {created})[/dim]")
        console.print()

    console.print()


def render_traces_dashboard(console: Console):
    """Render recent trace browser."""
    _render_header(console)
    console.print("[dim]Fetching recent traces from Overmind...[/dim]")

    traces = _fetch_traces(limit=15)
    if not traces:
        console.print(Panel(
            "[yellow]No traces yet.[/yellow]\n"
            "[dim]Traces appear automatically as deepquant agents make LLM calls.[/dim]",
            border_style="yellow", box=box.ROUNDED,
        ))
        return

    table = Table(
        title="[bold]Recent Traces[/bold]",
        box=box.HEAVY, border_style="magenta",
        show_lines=False, padding=(0, 1),
    )
    table.add_column("#", style="dim", width=3)
    table.add_column("Time", style="dim", width=10)
    table.add_column("Agent/Operation", style="bold white", min_width=22)
    table.add_column("Model", style="cyan", width=18)
    table.add_column("Tokens", justify="right", width=8)
    table.add_column("Cost", justify="right", style="yellow", width=9)
    table.add_column("Latency", justify="right", width=8)
    table.add_column("Score", justify="center", width=7)

    for i, trace in enumerate(traces, 1):
        # Overmind OTLP trace format uses nanosecond timestamps and ResourceAttributes
        start_nano = trace.get("StartTimeUnixNano", 0)
        if start_nano:
            try:
                dt = datetime.fromtimestamp(start_nano / 1e9, tz=timezone.utc)
                time_str = dt.strftime("%H:%M:%S")
            except (ValueError, OSError):
                time_str = ""
        else:
            created = trace.get("created_at", trace.get("start_time", ""))
            try:
                dt = datetime.fromisoformat(str(created).replace("Z", "+00:00"))
                time_str = dt.strftime("%H:%M:%S")
            except (ValueError, AttributeError):
                time_str = ""

        # Extract from ResourceAttributes or SpanAttributes
        res_attrs = trace.get("ResourceAttributes", {}) or {}
        span_attrs = trace.get("SpanAttributes", {}) or {}
        attrs = {**res_attrs, **span_attrs}

        agent = (
            attrs.get("gen_ai.agent.name")
            or attrs.get("service.name")
            or trace.get("ScopeName", "")
            or trace.get("operation_name", "—")
        )
        model = attrs.get("gen_ai.request.model", attrs.get("llm.request.model", "—"))
        p_tok = int(attrs.get("gen_ai.usage.prompt_tokens", 0) or 0)
        c_tok = int(attrs.get("gen_ai.usage.completion_tokens", 0) or 0)
        tokens = p_tok + c_tok
        cost = float(attrs.get("gen_ai.response.cost", 0) or 0)

        dur_nano = trace.get("DurationNano", 0)
        dur_ms = dur_nano / 1e6 if dur_nano else 0

        score = trace.get("score", trace.get("evaluation_score", None))
        score_str = f"{score:.1f}" if score is not None else "[dim]—[/dim]"

        table.add_row(
            str(i), time_str, str(agent)[:22], str(model)[:18],
            f"{tokens:,}" if tokens else "—",
            f"${cost:.4f}" if cost else "—",
            f"{dur_ms:.0f}ms" if dur_ms else "—",
            score_str,
        )

    console.print(table)
    console.print(f"[dim]Showing {len(traces)} most recent traces. Full browser at {OVERMIND_API_URL}[/dim]")
    console.print()


def render_full_dashboard(console: Console):
    """Render the complete Overmind dashboard — costs + agents + improvements."""
    if not is_overmind_reachable():
        console.print(Panel(
            "[bold red]Overmind API not reachable[/bold red]\n\n"
            f"[dim]Expected at: {OVERMIND_API_URL}[/dim]\n"
            "[dim]Start it with:[/dim] cd overmind && make run\n"
            "[dim]Then set OVERMIND_API_KEY in your .env[/dim]",
            border_style="red", box=box.DOUBLE,
        ))
        return

    render_cost_dashboard(console)
    render_agents_dashboard(console)
    render_suggestions_dashboard(console)


def render_help(console: Console):
    """Show available /overmind commands."""
    _render_header(console)
    table = Table(box=box.ROUNDED, border_style="bright_magenta", show_header=False, padding=(0, 2))
    table.add_column("Command", style="bold cyan", min_width=22)
    table.add_column("Description")
    table.add_row("/overmind", "Full dashboard (cost + agents + improvements)")
    table.add_row("/overmind cost", "Per-agent and per-cycle cost breakdown")
    table.add_row("/overmind agents", "Discovered agents & performance scores")
    table.add_row("/overmind suggest", "Prompt improvements & model swap suggestions")
    table.add_row("/overmind traces", "Recent trace browser")
    table.add_row("/overmind help", "This help message")
    console.print(table)
    console.print()


# ─── Cycle Ticker (inline, called after each trading cycle) ──────────────────

def render_cycle_ticker(console: Console, cycle_num: int):
    """Compact one-line cost ticker shown after each trading cycle."""
    traces = _fetch_traces(limit=10)
    if not traces:
        return

    stats = _aggregate_costs(traces)
    agent_count = len(stats["agent_costs"])
    console.print(
        f"  [bright_magenta]overmind[/bright_magenta] "
        f"[dim]cycle {cycle_num}:[/dim] "
        f"${stats['total_cost']:.4f} spent "
        f"[dim]|[/dim] {stats['total_tokens']:,} tokens "
        f"[dim]|[/dim] {stats['trace_count']} traces "
        f"[dim]|[/dim] {agent_count} agents tracked"
    )


# ─── Command Router ─────────────────────────────────────────────────────────

COMMAND_MAP = {
    "": render_full_dashboard,
    "cost": render_cost_dashboard,
    "costs": render_cost_dashboard,
    "agents": render_agents_dashboard,
    "agent": render_agents_dashboard,
    "suggest": render_suggestions_dashboard,
    "suggestions": render_suggestions_dashboard,
    "improve": render_suggestions_dashboard,
    "improvements": render_suggestions_dashboard,
    "traces": render_traces_dashboard,
    "trace": render_traces_dashboard,
    "help": render_help,
}


def handle_command(console: Console, raw_input: str) -> bool:
    """Parse and execute an /overmind command.

    Returns True if the input was an overmind command (handled),
    False if it was not (pass through to normal handling).
    """
    stripped = raw_input.strip().lower()

    # Match /overmind or /om
    if stripped.startswith("/overmind"):
        sub = stripped[len("/overmind"):].strip()
    elif stripped.startswith("/om"):
        sub = stripped[len("/om"):].strip()
    else:
        return False

    renderer = COMMAND_MAP.get(sub)
    if renderer:
        renderer(console)
    else:
        console.print(f"[red]Unknown subcommand:[/red] {sub}")
        render_help(console)

    return True
