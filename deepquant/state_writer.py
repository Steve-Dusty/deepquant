"""
Deep Quant — State Writer
Writes engine state to a JSON file that WorldMonitor's dashboard reads.
File: agent_workspace/deepquant_state.json
"""

from __future__ import annotations

import json
import os
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from deepquant.portfolio import Portfolio

_STATE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "agent_workspace", "deepquant_state.json"
)

# Agent topology — defines the 12-layer pipeline connections
AGENT_NODES = [
    {"id": "GoalDecomposer", "group": "plan", "layer": 1},
    {"id": "MarketScanner", "group": "scan", "layer": 2},
    {"id": "TechnicalAnalyst", "group": "analysis", "layer": 3},
    {"id": "SentimentAnalyst", "group": "analysis", "layer": 4},
    {"id": "FundamentalAnalyst", "group": "analysis", "layer": 5},
    {"id": "MacroAnalyst", "group": "analysis", "layer": 6},
    {"id": "CrossCorrelation", "group": "synthesis", "layer": 7},
    {"id": "RiskManager", "group": "risk", "layer": 8},
    {"id": "DevilsAdvocate", "group": "risk", "layer": 9},
    {"id": "StrategySynthesizer", "group": "synthesis", "layer": 10},
    {"id": "ExecutionPlanner", "group": "execution", "layer": 11},
    {"id": "TradeExecutor", "group": "execution", "layer": 12},
]

# Edges: sequential pipeline + cross-layer connections
AGENT_EDGES = [
    {"source": "GoalDecomposer", "target": "MarketScanner"},
    {"source": "MarketScanner", "target": "TechnicalAnalyst"},
    {"source": "MarketScanner", "target": "SentimentAnalyst"},
    {"source": "MarketScanner", "target": "FundamentalAnalyst"},
    {"source": "TechnicalAnalyst", "target": "CrossCorrelation"},
    {"source": "SentimentAnalyst", "target": "CrossCorrelation"},
    {"source": "FundamentalAnalyst", "target": "CrossCorrelation"},
    {"source": "MacroAnalyst", "target": "CrossCorrelation"},
    {"source": "CrossCorrelation", "target": "RiskManager"},
    {"source": "RiskManager", "target": "DevilsAdvocate"},
    {"source": "DevilsAdvocate", "target": "StrategySynthesizer"},
    {"source": "StrategySynthesizer", "target": "ExecutionPlanner"},
    {"source": "ExecutionPlanner", "target": "TradeExecutor"},
    {"source": "MacroAnalyst", "target": "RiskManager"},
]


def write_state(
    portfolio: Portfolio,
    current_layer: int = 0,
    current_tickers: list[str] | None = None,
    active_agents: set[str] | None = None,
) -> None:
    """Write current engine state to JSON for WorldMonitor dashboard."""
    os.makedirs(os.path.dirname(_STATE_PATH), exist_ok=True)

    events_data = []
    recent = portfolio.get_recent_events(50) if hasattr(portfolio, "get_recent_events") else []
    for ev in recent:
        events_data.append({
            "timestamp": getattr(ev, "timestamp", "").isoformat() if hasattr(getattr(ev, "timestamp", ""), "isoformat") else str(getattr(ev, "timestamp", "")),
            "type": getattr(ev, "event_type", ""),
            "agent": getattr(ev, "agent", ""),
            "content": getattr(ev, "content", ""),
        })

    positions_data = []
    for ticker, pos in (portfolio.positions if hasattr(portfolio, "positions") else {}).items():
        positions_data.append({
            "ticker": ticker,
            "side": getattr(pos, "side", ""),
            "entryPrice": getattr(pos, "entry_price", 0),
            "currentPrice": getattr(pos, "current_price", 0),
            "quantity": getattr(pos, "quantity", 0),
            "pnl": getattr(pos, "pnl", 0),
            "score": getattr(pos, "score", 0),
            "thesis": getattr(pos, "thesis", ""),
        })

    trades_data = []
    for tr in (portfolio.trades if hasattr(portfolio, "trades") else [])[-20:]:
        trades_data.append({
            "timestamp": getattr(tr, "timestamp", "").isoformat() if hasattr(getattr(tr, "timestamp", ""), "isoformat") else "",
            "ticker": getattr(tr, "ticker", ""),
            "action": getattr(tr, "action", ""),
            "price": getattr(tr, "price", 0),
            "quantity": getattr(tr, "quantity", 0),
        })

    # Mark active nodes in the graph
    nodes = []
    for n in AGENT_NODES:
        is_active = n["layer"] == current_layer
        is_done = n["layer"] < current_layer if current_layer > 0 else False
        nodes.append({
            **n,
            "active": is_active,
            "done": is_done,
        })

    # Mark active edges
    active_set = active_agents or set()
    edges = []
    for e in AGENT_EDGES:
        src_active = any(n["id"] == e["source"] and n["layer"] <= current_layer for n in AGENT_NODES)
        edges.append({
            **e,
            "active": src_active,
        })

    state = {
        "timestamp": time.time(),
        "cycle": getattr(portfolio, "cycle_count", 0),
        "currentLayer": current_layer,
        "layerName": [
            "", "Goal Decomposition", "Market Scanning", "Technical Analysis",
            "Sentiment Analysis", "Fundamental Analysis", "Macro Analysis",
            "Cross-Correlation", "Risk Assessment", "Devil's Advocate",
            "Strategy Synthesis", "Execution Planning", "Execute Trades",
        ][current_layer] if 0 <= current_layer <= 12 else "",
        "capital": getattr(portfolio, "capital", 0),
        "initialCapital": getattr(portfolio, "initial_capital", 0),
        "totalPnl": portfolio.get_total_pnl() if hasattr(portfolio, "get_total_pnl") else 0,
        "goal": getattr(portfolio, "goal", ""),
        "riskTolerance": getattr(portfolio, "risk_tolerance", ""),
        "tickers": current_tickers or [],
        "positions": positions_data,
        "trades": trades_data,
        "events": events_data,
        "graph": {"nodes": nodes, "edges": edges},
        "activeAgents": list(active_set),
    }

    try:
        with open(_STATE_PATH, "w") as f:
            json.dump(state, f, default=str)
    except Exception:
        pass  # Never crash the engine over state writing
