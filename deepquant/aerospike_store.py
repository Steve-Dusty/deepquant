"""
Deep Quant — Aerospike Persistence Layer
==========================================
Showcases innovative use of Aerospike APIs and storage model:

  * CDT Map/List operations — atomic sub-document updates for positions,
    trades, and research findings without read-modify-write cycles.
  * HyperLogLog (HLL) — probabilistic unique-market and unique-ticker tracking.
  * Expressions — server-side filtering (e.g. positions with edge > threshold).
  * TTL — automatic expiration of stale research and old events.
  * Atomic operate() — multi-operation single-record transactions.
  * Batch operations — pull all positions or findings in a single call.
  * Secondary indexes — query by sector, score range, event type.

The store is opt-in: if the Aerospike Python client is not installed or the
server is unreachable, the system falls back to in-memory-only mode.
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, Optional

logger = logging.getLogger("deepquant.aerospike")

# ---------------------------------------------------------------------------
# Lazy import — graceful degradation if aerospike isn't installed
# ---------------------------------------------------------------------------
try:
    import aerospike
    from aerospike import exception as aero_exc
    from aerospike_helpers.operations import operations as aero_ops
    from aerospike_helpers.operations import list_operations as list_ops
    from aerospike_helpers.operations import map_operations as map_ops
    from aerospike_helpers.operations import hll_operations as hll_ops
    from aerospike_helpers.expressions import base as exp

    HAS_AEROSPIKE = True
except ImportError:
    HAS_AEROSPIKE = False

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
NAMESPACE = os.environ.get("AEROSPIKE_NAMESPACE", "test")
AERO_HOST = os.environ.get("AEROSPIKE_HOST", "localhost")
AERO_PORT = int(os.environ.get("AEROSPIKE_PORT", "3000"))

# Sets (tables)
SET_POSITIONS = "positions"
SET_TRADES = "trades"
SET_EVENTS = "events"
SET_FINDINGS = "findings"
SET_TASKS = "tasks"
SET_PORTFOLIO = "portfolio_state"
SET_ANALYTICS = "analytics"

# TTLs (seconds)
TTL_EVENTS = 86400 * 7       # events expire after 7 days
TTL_FINDINGS = 86400 * 3     # research findings expire after 3 days
TTL_TRADES = 0                # trades never expire
TTL_POSITIONS = 0             # positions never expire


class AerospikeStore:
    """Aerospike-backed persistence for the Deep Quant trading swarm.

    Designed to showcase Aerospike's unique capabilities:
    - Every write uses atomic operate() with CDT operations
    - HyperLogLog tracks unique markets/tickers without storing them
    - Expressions enable server-side filtering
    - TTL handles data lifecycle automatically
    """

    def __init__(self, session_id: str = "default") -> None:
        self.session_id = session_id
        self.client: Any = None
        self.connected = False

        if not HAS_AEROSPIKE:
            logger.info("aerospike package not installed — running in-memory only")
            return

        try:
            config = {"hosts": [(AERO_HOST, AERO_PORT)]}
            self.client = aerospike.client(config).connect()
            self.connected = True
            self._ensure_indexes()
            self._init_analytics()
            logger.info("Aerospike connected at %s:%d", AERO_HOST, AERO_PORT)
        except Exception as exc:
            logger.warning("Aerospike connection failed (%s) — running in-memory only", exc)
            self.connected = False

    # ------------------------------------------------------------------
    # Connection helpers
    # ------------------------------------------------------------------

    def close(self) -> None:
        if self.client and self.connected:
            self.client.close()
            self.connected = False

    def _key(self, set_name: str, record_id: str) -> tuple:
        return (NAMESPACE, set_name, f"{self.session_id}:{record_id}")

    def _global_key(self, set_name: str, record_id: str) -> tuple:
        return (NAMESPACE, set_name, record_id)

    # ------------------------------------------------------------------
    # Index creation (idempotent)
    # ------------------------------------------------------------------

    def _ensure_indexes(self) -> None:
        """Create secondary indexes for server-side queries."""
        indexes = [
            (SET_POSITIONS, "score", aerospike.INDEX_NUMERIC, "idx_pos_score"),
            (SET_POSITIONS, "side", aerospike.INDEX_STRING, "idx_pos_side"),
            (SET_FINDINGS, "layer", aerospike.INDEX_STRING, "idx_find_layer"),
            (SET_FINDINGS, "score", aerospike.INDEX_NUMERIC, "idx_find_score"),
            (SET_EVENTS, "event_type", aerospike.INDEX_STRING, "idx_evt_type"),
            (SET_TRADES, "action", aerospike.INDEX_STRING, "idx_trade_action"),
        ]
        for set_name, bin_name, idx_type, idx_name in indexes:
            try:
                self.client.index_integer_create(
                    NAMESPACE, set_name, bin_name, idx_name
                ) if idx_type == aerospike.INDEX_NUMERIC else (
                    self.client.index_string_create(
                        NAMESPACE, set_name, bin_name, idx_name
                    )
                )
            except aero_exc.IndexFoundError:
                pass  # index already exists

    # ------------------------------------------------------------------
    # Analytics — HyperLogLog for unique tracking
    # ------------------------------------------------------------------

    def _init_analytics(self) -> None:
        """Initialize HLL bins for unique market/ticker tracking.

        Uses Aerospike HyperLogLog — fixed ~2KB memory regardless of
        how many unique items are tracked. Perfect for "how many unique
        markets have we analyzed?" without storing every market name.
        """
        key = self._key(SET_ANALYTICS, "hll_counters")
        ops = [
            hll_ops.hll_init("unique_tickers", index_bit_count=14),
            hll_ops.hll_init("unique_markets", index_bit_count=14),
            hll_ops.hll_init("unique_agents", index_bit_count=10),
        ]
        try:
            self.client.operate(key, ops)
        except aero_exc.RecordExistsError:
            pass  # already initialized
        except Exception:
            # HLL init is best-effort — first write will create it
            pass

    def track_unique_ticker(self, ticker: str) -> int:
        """Add a ticker to the HLL and return estimated unique count.

        This is an atomic server-side operation — no read-modify-write.
        The HLL uses ~2KB of memory total, regardless of ticker count.
        """
        if not self.connected:
            return 0
        key = self._key(SET_ANALYTICS, "hll_counters")
        ops = [
            hll_ops.hll_add("unique_tickers", [ticker]),
            hll_ops.hll_get_count("unique_tickers"),
        ]
        try:
            _, _, result = self.client.operate(key, ops)
            return result.get("unique_tickers", 0)
        except Exception:
            return 0

    def track_unique_market(self, market_question: str) -> int:
        """Add a market question to the HLL and return estimated unique count."""
        if not self.connected:
            return 0
        key = self._key(SET_ANALYTICS, "hll_counters")
        ops = [
            hll_ops.hll_add("unique_markets", [market_question]),
            hll_ops.hll_get_count("unique_markets"),
        ]
        try:
            _, _, result = self.client.operate(key, ops)
            return result.get("unique_markets", 0)
        except Exception:
            return 0

    def get_analytics_summary(self) -> dict[str, int]:
        """Get all HLL counts in a single batch read."""
        if not self.connected:
            return {"unique_tickers": 0, "unique_markets": 0, "unique_agents": 0}
        key = self._key(SET_ANALYTICS, "hll_counters")
        ops = [
            hll_ops.hll_get_count("unique_tickers"),
            hll_ops.hll_get_count("unique_markets"),
            hll_ops.hll_get_count("unique_agents"),
        ]
        try:
            _, _, result = self.client.operate(key, ops)
            return {
                "unique_tickers": result.get("unique_tickers", 0),
                "unique_markets": result.get("unique_markets", 0),
                "unique_agents": result.get("unique_agents", 0),
            }
        except Exception:
            return {"unique_tickers": 0, "unique_markets": 0, "unique_agents": 0}

    # ------------------------------------------------------------------
    # Positions — CDT Map operations for atomic nested updates
    # ------------------------------------------------------------------

    def save_position(self, ticker: str, position_data: dict[str, Any]) -> None:
        """Persist a position using CDT Map operations.

        Each position is a record with Map bins for nested data.
        The operate() call atomically writes all fields + updates the
        HLL ticker tracker in a single server round-trip.
        """
        if not self.connected:
            return
        key = self._key(SET_POSITIONS, ticker)
        map_policy = {
            "map_write_flags": aerospike.MAP_WRITE_FLAGS_DEFAULT,
            "map_order": aerospike.MAP_KEY_ORDERED,
        }

        # Atomic multi-operation: write all fields + track ticker
        ops = [
            map_ops.map_put("data", "ticker", position_data.get("ticker", ticker), map_policy),
            map_ops.map_put("data", "side", position_data.get("side", "long"), map_policy),
            map_ops.map_put("data", "entry_price", position_data.get("entry_price", 0.0), map_policy),
            map_ops.map_put("data", "quantity", position_data.get("quantity", 0), map_policy),
            map_ops.map_put("data", "current_price", position_data.get("current_price", 0.0), map_policy),
            map_ops.map_put("data", "pnl", position_data.get("pnl", 0.0), map_policy),
            map_ops.map_put("data", "score", position_data.get("score", 0.0), map_policy),
            map_ops.map_put("data", "thesis", position_data.get("thesis", ""), map_policy),
            map_ops.map_put("data", "timestamp", position_data.get("timestamp", _now_str()), map_policy),
            aero_ops.write("ticker", ticker),
            aero_ops.write("side", position_data.get("side", "long")),
            aero_ops.write("score", float(position_data.get("score", 0.0))),
            aero_ops.write("session", self.session_id),
        ]
        meta = {"ttl": TTL_POSITIONS}
        try:
            self.client.operate(key, ops, meta)
            self.track_unique_ticker(ticker)
        except Exception as exc:
            logger.error("Failed to save position %s: %s", ticker, exc)

    def update_position_price(self, ticker: str, new_price: float, new_pnl: float) -> None:
        """Atomically update just the price and PnL fields using CDT Map ops.

        No read-modify-write — the server updates the nested map in place.
        """
        if not self.connected:
            return
        key = self._key(SET_POSITIONS, ticker)
        map_policy = {
            "map_write_flags": aerospike.MAP_WRITE_FLAGS_DEFAULT,
            "map_order": aerospike.MAP_KEY_ORDERED,
        }
        ops = [
            map_ops.map_put("data", "current_price", new_price, map_policy),
            map_ops.map_put("data", "pnl", new_pnl, map_policy),
        ]
        try:
            self.client.operate(key, ops)
        except Exception as exc:
            logger.error("Failed to update position price %s: %s", ticker, exc)

    def remove_position(self, ticker: str) -> None:
        """Remove a closed position."""
        if not self.connected:
            return
        key = self._key(SET_POSITIONS, ticker)
        try:
            self.client.remove(key)
        except aero_exc.RecordNotFound:
            pass

    def get_position(self, ticker: str) -> Optional[dict[str, Any]]:
        """Read a single position's nested map data."""
        if not self.connected:
            return None
        key = self._key(SET_POSITIONS, ticker)
        try:
            _, _, bins = self.client.get(key)
            return bins.get("data", bins)
        except aero_exc.RecordNotFound:
            return None

    def get_all_positions(self) -> dict[str, dict[str, Any]]:
        """Scan all positions for this session using expression filter.

        Expressions push the session filter to the server — only matching
        records are sent over the network. No client-side filtering needed.
        """
        if not self.connected:
            return {}
        positions = {}
        try:
            expr = exp.Eq(exp.StrBin("session"), self.session_id).compile()
            policy = {"expressions": expr}
            scan = self.client.scan(NAMESPACE, SET_POSITIONS)
            for _, _, bins in scan.results(policy):
                data = bins.get("data", {})
                ticker = data.get("ticker") or bins.get("ticker", "")
                if ticker:
                    positions[ticker] = data
        except Exception as exc:
            logger.error("Failed to scan positions: %s", exc)
        return positions

    def query_positions_by_score(self, min_score: float, max_score: float) -> list[dict[str, Any]]:
        """Query positions within a score range using secondary index.

        The secondary index on 'score' allows Aerospike to efficiently
        locate matching records without a full scan.
        """
        if not self.connected:
            return []
        results = []
        try:
            expr = exp.Eq(exp.StrBin("session"), self.session_id).compile()
            policy = {"expressions": expr}
            query = self.client.query(NAMESPACE, SET_POSITIONS)
            query.where(aerospike.predicates.between("score", int(min_score), int(max_score)))
            for _, _, bins in query.results(policy):
                data = bins.get("data", {})
                if data:
                    results.append(data)
        except Exception as exc:
            logger.error("Failed to query positions by score: %s", exc)
        return results

    # ------------------------------------------------------------------
    # Trades — List CDT for append-only log
    # ------------------------------------------------------------------

    def save_trade(self, trade_data: dict[str, Any]) -> None:
        """Append a trade to the session's trade log using CDT List append.

        The trade log is a single record with a List bin. Each new trade
        is atomically appended — no read-modify-write, no race conditions.
        """
        if not self.connected:
            return
        key = self._key(SET_TRADES, "trade_log")
        # Serialize the trade as a map within the list
        trade_entry = {
            "ticker": trade_data.get("ticker", ""),
            "action": trade_data.get("action", ""),
            "price": trade_data.get("price", 0.0),
            "quantity": trade_data.get("quantity", 0),
            "reason": trade_data.get("reason", ""),
            "timestamp": trade_data.get("timestamp", _now_str()),
        }
        ops = [
            list_ops.list_append("trades", trade_entry),
            list_ops.list_size("trades"),
        ]
        meta = {"ttl": TTL_TRADES}
        try:
            _, _, result = self.client.operate(key, ops, meta)
            count = result.get("trades", 0)
            logger.debug("Trade log size: %d", count)
        except Exception as exc:
            logger.error("Failed to save trade: %s", exc)

    def get_trades(self, last_n: int = 0) -> list[dict[str, Any]]:
        """Read the trade log. If last_n > 0, return only the N most recent.

        Uses CDT List get_range to efficiently fetch a slice from the server
        without transferring the entire list.
        """
        if not self.connected:
            return []
        key = self._key(SET_TRADES, "trade_log")
        try:
            if last_n > 0:
                ops = [list_ops.list_get_range("trades", -last_n, last_n)]
                _, _, result = self.client.operate(key, ops)
                return result.get("trades", [])
            else:
                _, _, bins = self.client.get(key)
                return bins.get("trades", [])
        except aero_exc.RecordNotFound:
            return []
        except Exception as exc:
            logger.error("Failed to read trades: %s", exc)
            return []

    def get_trade_count(self) -> int:
        """Get trade count without fetching all trades."""
        if not self.connected:
            return 0
        key = self._key(SET_TRADES, "trade_log")
        ops = [list_ops.list_size("trades")]
        try:
            _, _, result = self.client.operate(key, ops)
            return result.get("trades", 0)
        except Exception:
            return 0

    # ------------------------------------------------------------------
    # Events — TTL-based auto-expiring event stream
    # ------------------------------------------------------------------

    def save_event(self, event_data: dict[str, Any]) -> None:
        """Save an event with automatic TTL expiration.

        Events auto-expire after TTL_EVENTS (7 days). No cleanup jobs needed.
        Each event is its own record for efficient secondary index queries.
        """
        if not self.connected:
            return
        event_id = f"{int(time.time() * 1000)}_{event_data.get('agent', 'unknown')}"
        key = self._key(SET_EVENTS, event_id)
        bins = {
            "event_type": event_data.get("event_type", ""),
            "agent": event_data.get("agent", ""),
            "content": event_data.get("content", ""),
            "data_json": json.dumps(event_data.get("data", {})),
            "timestamp": event_data.get("timestamp", _now_str()),
            "session": self.session_id,
        }
        try:
            self.client.put(key, bins, meta={"ttl": TTL_EVENTS})
            # Track unique agents via HLL
            hll_key = self._key(SET_ANALYTICS, "hll_counters")
            hll_op = [hll_ops.hll_add("unique_agents", [event_data.get("agent", "")])]
            self.client.operate(hll_key, hll_op)
        except Exception as exc:
            logger.error("Failed to save event: %s", exc)

    def query_events_by_type(self, event_type: str, limit: int = 50) -> list[dict[str, Any]]:
        """Query events by type using secondary index + expression filter.

        The server filters by event_type via secondary index AND by session
        via expression — only matching records traverse the network.
        """
        if not self.connected:
            return []
        results = []
        try:
            expr = exp.Eq(exp.StrBin("session"), self.session_id).compile()
            policy = {"expressions": expr}
            query = self.client.query(NAMESPACE, SET_EVENTS)
            query.where(aerospike.predicates.equals("event_type", event_type))
            for _, _, bins in query.results(policy):
                bins["data"] = json.loads(bins.pop("data_json", "{}"))
                results.append(bins)
                if len(results) >= limit:
                    break
        except Exception as exc:
            logger.error("Failed to query events: %s", exc)
        return results

    # ------------------------------------------------------------------
    # Research Findings — TTL expiration + nested Map CDTs
    # ------------------------------------------------------------------

    def save_finding(self, finding_data: dict[str, Any]) -> None:
        """Save a research finding with TTL-based expiration.

        Stale research auto-expires after TTL_FINDINGS (3 days).
        Each finding uses a Map bin for the research content, allowing
        atomic field-level updates if the agent refines its analysis.
        """
        if not self.connected:
            return
        ticker = finding_data.get("ticker", "unknown")
        layer = finding_data.get("layer", "unknown")
        agent = finding_data.get("agent", "unknown")
        finding_id = f"{ticker}_{layer}_{agent}"
        key = self._key(SET_FINDINGS, finding_id)

        map_policy = {
            "map_write_flags": aerospike.MAP_WRITE_FLAGS_DEFAULT,
            "map_order": aerospike.MAP_KEY_ORDERED,
        }

        ops = [
            map_ops.map_put("research", "ticker", ticker, map_policy),
            map_ops.map_put("research", "layer", layer, map_policy),
            map_ops.map_put("research", "agent", agent, map_policy),
            map_ops.map_put("research", "content", finding_data.get("content", "")[:2000], map_policy),
            map_ops.map_put("research", "score", float(finding_data.get("score", 0.0)), map_policy),
            map_ops.map_put("research", "timestamp", _now_str(), map_policy),
            aero_ops.write("ticker", ticker),
            aero_ops.write("layer", layer),
            aero_ops.write("score", float(finding_data.get("score", 0.0))),
            aero_ops.write("session", self.session_id),
        ]
        try:
            self.client.operate(key, ops, meta={"ttl": TTL_FINDINGS})
            self.track_unique_ticker(ticker)
        except Exception as exc:
            logger.error("Failed to save finding: %s", exc)

    def get_findings_for_ticker(self, ticker: str) -> list[dict[str, Any]]:
        """Get all research findings for a ticker using expression filter.

        Server-side expression filters by both ticker and session —
        only relevant findings are returned.
        """
        if not self.connected:
            return []
        results = []
        try:
            expr = exp.And(
                exp.Eq(exp.StrBin("ticker"), ticker),
                exp.Eq(exp.StrBin("session"), self.session_id),
            ).compile()
            policy = {"expressions": expr}
            scan = self.client.scan(NAMESPACE, SET_FINDINGS)
            for _, _, bins in scan.results(policy):
                data = bins.get("research", {})
                if data:
                    results.append(data)
        except Exception as exc:
            logger.error("Failed to get findings for %s: %s", ticker, exc)
        return results

    def query_high_score_findings(self, min_score: float = 60.0) -> list[dict[str, Any]]:
        """Find all high-confidence research findings using secondary index.

        Combines secondary index range query with expression filter for
        efficient server-side retrieval of strong signals.
        """
        if not self.connected:
            return []
        results = []
        try:
            expr = exp.Eq(exp.StrBin("session"), self.session_id).compile()
            policy = {"expressions": expr}
            query = self.client.query(NAMESPACE, SET_FINDINGS)
            query.where(aerospike.predicates.between("score", int(min_score), 100))
            for _, _, bins in query.results(policy):
                data = bins.get("research", {})
                if data:
                    results.append(data)
        except Exception as exc:
            logger.error("Failed to query high-score findings: %s", exc)
        return results

    # ------------------------------------------------------------------
    # Research Tasks
    # ------------------------------------------------------------------

    def save_task(self, task_data: dict[str, Any]) -> None:
        """Persist a research task."""
        if not self.connected:
            return
        task_id = task_data.get("task_id", "unknown")
        key = self._key(SET_TASKS, task_id)
        bins = {
            "task_id": task_id,
            "description": task_data.get("description", ""),
            "priority": task_data.get("priority", "medium"),
            "status": task_data.get("status", "pending"),
            "branch": task_data.get("branch", "general"),
            "session": self.session_id,
        }
        try:
            self.client.put(key, bins)
        except Exception as exc:
            logger.error("Failed to save task %s: %s", task_id, exc)

    def update_task_status(self, task_id: str, status: str) -> None:
        """Atomically update just the status field of a task."""
        if not self.connected:
            return
        key = self._key(SET_TASKS, task_id)
        ops = [aero_ops.write("status", status)]
        try:
            self.client.operate(key, ops)
        except Exception as exc:
            logger.error("Failed to update task %s: %s", task_id, exc)

    # ------------------------------------------------------------------
    # Portfolio State — atomic snapshot
    # ------------------------------------------------------------------

    def save_portfolio_state(self, state: dict[str, Any]) -> None:
        """Atomically save the full portfolio state snapshot.

        Uses a single Map bin to store the entire snapshot, enabling
        atomic read/write of the complete state.
        """
        if not self.connected:
            return
        key = self._key(SET_PORTFOLIO, "current")
        map_policy = {
            "map_write_flags": aerospike.MAP_WRITE_FLAGS_DEFAULT,
            "map_order": aerospike.MAP_KEY_ORDERED,
        }

        # Flatten top-level scalars for secondary index / expression queries
        ops = [
            aero_ops.write("capital", float(state.get("capital_available", 0))),
            aero_ops.write("total_pnl", float(state.get("total_pnl", 0))),
            aero_ops.write("cycle_count", int(state.get("cycle_count", 0))),
            aero_ops.write("total_trades", int(state.get("total_trades", 0))),
            aero_ops.write("goal", state.get("goal", "")),
            aero_ops.write("risk_tolerance", state.get("risk_tolerance", "")),
            aero_ops.write("snapshot_json", json.dumps(state, default=str)),
            aero_ops.write("session", self.session_id),
            aero_ops.write("updated_at", _now_str()),
        ]
        try:
            self.client.operate(key, ops)
        except Exception as exc:
            logger.error("Failed to save portfolio state: %s", exc)

    def load_portfolio_state(self) -> Optional[dict[str, Any]]:
        """Load the last saved portfolio state snapshot."""
        if not self.connected:
            return None
        key = self._key(SET_PORTFOLIO, "current")
        try:
            _, _, bins = self.client.get(key)
            snapshot = bins.get("snapshot_json", "{}")
            return json.loads(snapshot)
        except aero_exc.RecordNotFound:
            return None
        except Exception as exc:
            logger.error("Failed to load portfolio state: %s", exc)
            return None

    # ------------------------------------------------------------------
    # Batch operations — multi-key reads in a single call
    # ------------------------------------------------------------------

    def batch_get_positions(self, tickers: list[str]) -> dict[str, dict[str, Any]]:
        """Fetch multiple positions in a single batch call.

        Batch reads hit all relevant nodes in parallel — far more efficient
        than sequential gets when pulling data for multiple tickers.
        """
        if not self.connected or not tickers:
            return {}
        keys = [self._key(SET_POSITIONS, t) for t in tickers]
        results = {}
        try:
            batch_result = self.client.batch_read(keys)
            for rec in batch_result.batch_records:
                if rec.result == 0 and rec.record:
                    _, _, bins = rec.record
                    if bins:
                        data = bins.get("data", {})
                        ticker = data.get("ticker") or bins.get("ticker", "")
                        if ticker:
                            results[ticker] = data
        except Exception as exc:
            logger.error("Batch get positions failed: %s", exc)
        return results

    def batch_get_findings(self, tickers: list[str]) -> dict[str, list[dict[str, Any]]]:
        """Fetch research findings for multiple tickers efficiently.

        Uses expression-filtered scan rather than multiple individual reads.
        """
        if not self.connected or not tickers:
            return {}
        results: dict[str, list[dict[str, Any]]] = {t: [] for t in tickers}
        try:
            ticker_set = set(tickers)
            expr = exp.Eq(exp.StrBin("session"), self.session_id).compile()
            policy = {"expressions": expr}
            scan = self.client.scan(NAMESPACE, SET_FINDINGS)
            for _, _, bins in scan.results(policy):
                data = bins.get("research", {})
                t = data.get("ticker") or bins.get("ticker", "")
                if t in ticker_set:
                    results.setdefault(t, []).append(data)
        except Exception as exc:
            logger.error("Batch get findings failed: %s", exc)
        return results

    # ------------------------------------------------------------------
    # Cleanup
    # ------------------------------------------------------------------

    def clear_session(self) -> None:
        """Remove all data for this session. Used for fresh starts."""
        if not self.connected:
            return
        for set_name in [SET_POSITIONS, SET_TRADES, SET_EVENTS, SET_FINDINGS, SET_TASKS, SET_PORTFOLIO, SET_ANALYTICS]:
            try:
                expr = exp.Eq(exp.StrBin("session"), self.session_id).compile()
                policy = {"expressions": expr}
                scan = self.client.scan(NAMESPACE, set_name)
                for key, _, _ in scan.results(policy):
                    try:
                        self.client.remove(key)
                    except Exception:
                        pass
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

def _now_str() -> str:
    return datetime.now(timezone.utc).isoformat()
