"""
Deep Quant — Simple JSON persistence
=====================================
Stores user profile, trading sessions, and trades in ~/.deepquant/data.json.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from deepquant.auth import UserProfile

_DATA_DIR = Path.home() / ".deepquant"
_DATA_PATH = _DATA_DIR / "data.json"

_EMPTY: dict[str, Any] = {
    "user": None,
    "sessions": [],
    "trades": [],
}


def load() -> dict[str, Any]:
    """Load data from JSON file."""
    if _DATA_PATH.exists():
        try:
            return json.loads(_DATA_PATH.read_text())
        except (json.JSONDecodeError, OSError):
            pass
    return {**_EMPTY}


def save(data: dict[str, Any]) -> None:
    """Write data to JSON file."""
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    _DATA_PATH.write_text(json.dumps(data, indent=2, default=str))


def upsert_user(profile: UserProfile) -> None:
    """Insert or update the user profile."""
    data = load()
    data["user"] = {
        "user_id": profile.user_id,
        "email": profile.email,
        "name": profile.name,
        "picture": profile.picture,
        "last_login": datetime.now(timezone.utc).isoformat(),
    }
    save(data)


def start_session(goal: str, capital: float, risk: str, sectors: list[str]) -> str:
    """Create a new trading session. Returns session_id."""
    data = load()
    session_id = uuid.uuid4().hex[:12]
    session = {
        "id": session_id,
        "goal": goal,
        "capital": capital,
        "risk_tolerance": risk,
        "sectors": sectors,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "ended_at": None,
        "cycle_count": 0,
        "final_capital": None,
        "final_pnl": None,
        "trade_count": 0,
    }
    data.setdefault("sessions", []).append(session)
    save(data)
    return session_id


def end_session(session_id: str, cycles: int, final_capital: float, final_pnl: float) -> None:
    """Finalize a trading session."""
    data = load()
    for s in data.get("sessions", []):
        if s["id"] == session_id:
            s["ended_at"] = datetime.now(timezone.utc).isoformat()
            s["cycle_count"] = cycles
            s["final_capital"] = round(final_capital, 2)
            s["final_pnl"] = round(final_pnl, 2)
            # Count trades for this session
            s["trade_count"] = sum(
                1 for t in data.get("trades", []) if t.get("session_id") == session_id
            )
            break
    save(data)


def record_trade(
    session_id: str,
    ticker: str,
    action: str,
    price: float,
    quantity: int,
    reason: str = "",
) -> None:
    """Record a trade."""
    data = load()
    data.setdefault("trades", []).append({
        "session_id": session_id,
        "ticker": ticker,
        "action": action,
        "price": round(price, 2),
        "quantity": quantity,
        "reason": reason,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })
    save(data)


def get_my_stats() -> dict[str, Any]:
    """Compute aggregated stats from all sessions."""
    data = load()
    sessions = [s for s in data.get("sessions", []) if s.get("ended_at")]
    trades = data.get("trades", [])

    if not sessions:
        return {
            "total_sessions": 0,
            "total_cycles": 0,
            "total_trades": len(trades),
            "total_pnl": 0.0,
            "best_pnl": 0.0,
            "worst_pnl": 0.0,
            "win_rate": 0.0,
            "avg_pnl": 0.0,
        }

    pnls = [s.get("final_pnl", 0) or 0 for s in sessions]
    wins = sum(1 for p in pnls if p > 0)

    return {
        "total_sessions": len(sessions),
        "total_cycles": sum(s.get("cycle_count", 0) for s in sessions),
        "total_trades": len(trades),
        "total_pnl": round(sum(pnls), 2),
        "best_pnl": round(max(pnls), 2) if pnls else 0.0,
        "worst_pnl": round(min(pnls), 2) if pnls else 0.0,
        "win_rate": round(wins / len(sessions), 2) if sessions else 0.0,
        "avg_pnl": round(sum(pnls) / len(sessions), 2) if sessions else 0.0,
    }


def get_sessions(limit: int = 10) -> list[dict]:
    """Get recent sessions, newest first."""
    data = load()
    sessions = data.get("sessions", [])
    return sorted(sessions, key=lambda s: s.get("started_at", ""), reverse=True)[:limit]
