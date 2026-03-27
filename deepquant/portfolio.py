"""
Deep Quant - Portfolio State Management
Manages positions, trades, research findings, and events with thread-safe access.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class Event:
    """A timestamped event produced by any agent in the pipeline."""
    timestamp: datetime
    event_type: str
    agent: str
    content: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class Position:
    """An open portfolio position (long or short)."""
    ticker: str
    side: str  # "long" | "short"
    entry_price: float
    quantity: int
    current_price: float
    pnl: float
    score: float
    thesis: str
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def update_price(self, price: float) -> None:
        """Recalculate PnL after a price update."""
        self.current_price = price
        if self.side == "long":
            self.pnl = (self.current_price - self.entry_price) * self.quantity
        else:
            self.pnl = (self.entry_price - self.current_price) * self.quantity


@dataclass
class Trade:
    """A completed trade record."""
    timestamp: datetime
    ticker: str
    action: str  # "buy" | "sell" | "short" | "cover"
    price: float
    quantity: int
    reason: str


@dataclass
class ResearchFinding:
    """A single research output from an analysis agent."""
    ticker: str
    layer: str
    agent: str
    content: str
    score: float
    timestamp: datetime = field(default_factory=datetime.utcnow)


@dataclass
class ResearchTask:
    """A decomposed research task to be executed by the pipeline."""
    task_id: str
    description: str
    priority: str  # "high" | "medium" | "low"
    status: str = "pending"  # "pending" | "in_progress" | "done"
    branch: str = "general"  # "sector_scan" | "technical" | "fundamental" | "sentiment" | "macro"


# ---------------------------------------------------------------------------
# Portfolio manager
# ---------------------------------------------------------------------------

class Portfolio:
    """Central state manager for the Deep Quant system.

    All mutations to the events list are protected by a threading.Lock so that
    multiple agents running concurrently can safely record events.
    """

    def __init__(
        self,
        capital: float = 100_000.0,
        goal: str = "",
        risk_tolerance: str = "moderate",
        sectors: list[str] | None = None,
    ) -> None:
        # Core financials
        self.capital: float = capital
        self.initial_capital: float = capital

        # Collections
        self.positions: dict[str, Position] = {}
        self.trades: list[Trade] = []
        self.findings: dict[str, list[ResearchFinding]] = {}
        self.research_tasks: list[ResearchTask] = []
        self.events: list[Event] = []

        # User config
        self.goal: str = goal
        self.risk_tolerance: str = risk_tolerance
        self.sectors: list[str] = sectors or []

        # Runtime state
        self.cycle_count: int = 0
        self.start_time: datetime = datetime.utcnow()

        # Callbacks
        self.on_trade_callback = None

        # Thread safety
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    def add_event(
        self,
        event_type: str,
        agent: str,
        content: str,
        data: dict[str, Any] | None = None,
    ) -> Event:
        """Record an event (thread-safe)."""
        event = Event(
            timestamp=datetime.utcnow(),
            event_type=event_type,
            agent=agent,
            content=content,
            data=data or {},
        )
        with self._lock:
            self.events.append(event)
        return event

    def get_recent_events(self, n: int = 20) -> list[Event]:
        """Return the *n* most recent events (thread-safe read)."""
        with self._lock:
            return list(self.events[-n:])

    # ------------------------------------------------------------------
    # Positions
    # ------------------------------------------------------------------

    def add_position(
        self,
        ticker: str,
        side: str,
        entry_price: float,
        quantity: int,
        score: float = 0.0,
        thesis: str = "",
    ) -> Position:
        """Open a new position and deduct capital."""
        cost = entry_price * quantity
        if side == "long":
            self.capital -= cost

        position = Position(
            ticker=ticker,
            side=side,
            entry_price=entry_price,
            quantity=quantity,
            current_price=entry_price,
            pnl=0.0,
            score=score,
            thesis=thesis,
        )
        self.positions[ticker] = position

        self.add_event(
            event_type="position_opened",
            agent="portfolio",
            content=f"Opened {side} {quantity} {ticker} @ {entry_price:.2f}",
            data={"ticker": ticker, "side": side, "entry_price": entry_price, "quantity": quantity},
        )
        return position

    def close_position(self, ticker: str, exit_price: float, reason: str = "") -> Trade | None:
        """Close an existing position, return capital, and log a trade."""
        if ticker not in self.positions:
            return None

        pos = self.positions.pop(ticker)
        pos.update_price(exit_price)

        # Return capital
        if pos.side == "long":
            self.capital += exit_price * pos.quantity
        else:
            # For shorts, P&L is already computed; return margin + pnl
            self.capital += (pos.entry_price * pos.quantity) + pos.pnl

        action = "sell" if pos.side == "long" else "cover"
        trade = Trade(
            timestamp=datetime.utcnow(),
            ticker=ticker,
            action=action,
            price=exit_price,
            quantity=pos.quantity,
            reason=reason or f"Closed {pos.side} position",
        )
        self.trades.append(trade)

        self.add_event(
            event_type="position_closed",
            agent="portfolio",
            content=f"Closed {pos.side} {pos.quantity} {ticker} @ {exit_price:.2f} | PnL: {pos.pnl:+.2f}",
            data={"ticker": ticker, "exit_price": exit_price, "pnl": pos.pnl},
        )
        return trade

    def get_active_positions(self) -> dict[str, Position]:
        """Return a copy of all currently open positions."""
        return dict(self.positions)

    # ------------------------------------------------------------------
    # Trades
    # ------------------------------------------------------------------

    def add_trade(
        self,
        ticker: str,
        action: str,
        price: float,
        quantity: int,
        reason: str = "",
    ) -> Trade:
        """Record a trade without modifying positions (for external tracking)."""
        trade = Trade(
            timestamp=datetime.utcnow(),
            ticker=ticker,
            action=action,
            price=price,
            quantity=quantity,
            reason=reason,
        )
        self.trades.append(trade)

        self.add_event(
            event_type="trade",
            agent="portfolio",
            content=f"{action.upper()} {quantity} {ticker} @ {price:.2f}",
            data={"ticker": ticker, "action": action, "price": price, "quantity": quantity},
        )

        if self.on_trade_callback:
            try:
                self.on_trade_callback(trade)
            except Exception:
                pass  # never crash the engine over a callback

        return trade

    # ------------------------------------------------------------------
    # Research
    # ------------------------------------------------------------------

    def add_finding(
        self,
        ticker: str,
        layer: str,
        agent: str,
        content: str,
        score: float = 0.0,
    ) -> ResearchFinding:
        """Store a research finding keyed by ticker."""
        finding = ResearchFinding(
            ticker=ticker,
            layer=layer,
            agent=agent,
            content=content,
            score=score,
        )
        self.findings.setdefault(ticker, []).append(finding)

        self.add_event(
            event_type="research",
            agent=agent,
            content=f"[{layer}] {ticker}: score={score:+.1f}",
            data={"ticker": ticker, "layer": layer, "score": score},
        )
        return finding

    # ------------------------------------------------------------------
    # Research Tasks
    # ------------------------------------------------------------------

    def add_research_task(
        self,
        description: str,
        priority: str = "medium",
        branch: str = "general",
    ) -> ResearchTask:
        """Create and store a new research task."""
        task = ResearchTask(
            task_id=uuid.uuid4().hex[:8],
            description=description,
            priority=priority,
            branch=branch,
        )
        self.research_tasks.append(task)

        self.add_event(
            event_type="task_created",
            agent="goal_decomposer",
            content=f"[{priority}] {description}",
            data={"task_id": task.task_id, "branch": branch},
        )
        return task

    def update_task_status(self, task_id: str, status: str) -> bool:
        """Update the status of a research task. Returns True if found."""
        for task in self.research_tasks:
            if task.task_id == task_id:
                task.status = status
                self.add_event(
                    event_type="task_updated",
                    agent="pipeline",
                    content=f"Task {task_id} -> {status}",
                    data={"task_id": task_id, "status": status},
                )
                return True
        return False

    # ------------------------------------------------------------------
    # Summaries
    # ------------------------------------------------------------------

    def get_total_pnl(self) -> float:
        """Calculate total PnL across all open positions."""
        return sum(pos.pnl for pos in self.positions.values())

    def get_portfolio_summary(self) -> dict[str, Any]:
        """Return a comprehensive snapshot of portfolio state."""
        open_positions = {
            ticker: {
                "side": pos.side,
                "entry_price": pos.entry_price,
                "current_price": pos.current_price,
                "quantity": pos.quantity,
                "pnl": round(pos.pnl, 2),
                "score": pos.score,
                "thesis": pos.thesis,
            }
            for ticker, pos in self.positions.items()
        }

        total_pnl = self.get_total_pnl()
        invested = sum(
            pos.entry_price * pos.quantity for pos in self.positions.values()
        )

        tasks_by_status = {"pending": 0, "in_progress": 0, "done": 0}
        for task in self.research_tasks:
            tasks_by_status[task.status] = tasks_by_status.get(task.status, 0) + 1

        return {
            "capital_available": round(self.capital, 2),
            "capital_invested": round(invested, 2),
            "total_value": round(self.capital + invested + total_pnl, 2),
            "total_pnl": round(total_pnl, 2),
            "pnl_pct": round((total_pnl / self.initial_capital) * 100, 4) if self.initial_capital else 0.0,
            "open_positions_count": len(self.positions),
            "open_positions": open_positions,
            "total_trades": len(self.trades),
            "total_findings": sum(len(v) for v in self.findings.values()),
            "research_tasks": tasks_by_status,
            "cycle_count": self.cycle_count,
            "goal": self.goal,
            "risk_tolerance": self.risk_tolerance,
            "sectors": self.sectors,
            "uptime_seconds": (datetime.utcnow() - self.start_time).total_seconds(),
        }

    def __repr__(self) -> str:
        summary = self.get_portfolio_summary()
        return (
            f"Portfolio(capital={summary['capital_available']:.2f}, "
            f"invested={summary['capital_invested']:.2f}, "
            f"pnl={summary['total_pnl']:+.2f}, "
            f"positions={summary['open_positions_count']}, "
            f"trades={summary['total_trades']}, "
            f"cycle={summary['cycle_count']})"
        )
