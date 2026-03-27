"""
Deep Quant Engine - The Brain
=============================
Runs a continuous, never-stopping 12-layer research cycle:
  1. Goal Decomposition
  2. Market Scanning
  3. Technical Analysis
  4. Sentiment Analysis
  5. Fundamental Analysis
  6. Macro Analysis
  7. Cross-Correlation
  8. Risk Assessment
  9. Devil's Advocate
 10. Strategy Synthesis
 11. Execution Planning
 12. Execute Trades (Paper)

The loop never crashes. Every agent call is wrapped in try/except.
If a layer fails the engine emits an error event and advances to the next layer.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import traceback
from typing import Any

from deepquant.portfolio import (
    Portfolio,
    Event,
    Position,
    Trade,
    ResearchFinding,
    ResearchTask,
)
from deepquant.agents import (
    AgentPool,
    run_goal_decomposition,
    run_market_scan,
    run_technical_analysis,
    run_fundamental_analysis,
    run_sentiment_analysis,
    run_macro_analysis,
    run_risk_assessment,
    run_strategy_synthesis,
    run_devils_advocate,
    run_execution_planning,
    run_monitor_positions,
)
import deepquant.worldmonitor as wm
import deepquant.kalshi as kalshi
from deepquant.state_writer import write_state

logger = logging.getLogger("deepquant.engine")

# Words that look like tickers but are not
_COMMON_WORDS = frozenset({
    "A", "I", "AM", "AN", "AS", "AT", "BE", "BY", "DO", "GO", "HE", "IF",
    "IN", "IS", "IT", "ME", "MY", "NO", "OF", "OK", "ON", "OR", "OUR", "SO",
    "TO", "UP", "US", "WE", "ALL", "AND", "ARE", "BIG", "BUT", "CAN", "CEO",
    "CFO", "COO", "CTO", "DAY", "DID", "EPS", "ETF", "FOR", "GDP", "GET",
    "GOT", "HAS", "HAD", "HER", "HIM", "HIS", "HOW", "ITS", "IPO", "LET",
    "LOW", "MAY", "NEW", "NOT", "NOW", "OLD", "ONE", "OUR", "OUT", "OWN",
    "PCT", "PER", "PUT", "RUN", "SAY", "SET", "SHE", "THE", "TOP", "TRY",
    "TWO", "USE", "VIA", "WAS", "WAY", "WHO", "WHY", "WIN", "WON", "YET",
    "YOU", "YOUR", "ALSO", "BEEN", "BULL", "BEAR", "CALL", "CASH", "CORE",
    "DATA", "DOWN", "EACH", "EVEN", "FROM", "GOOD", "GROW", "HALF", "HAVE",
    "HIGH", "HOLD", "INTO", "JUST", "KEEP", "KNOW", "LAST", "LIKE", "LONG",
    "LOSS", "MADE", "MAKE", "MANY", "MORE", "MOST", "MUCH", "MUST", "NEAR",
    "NEED", "NEXT", "ONLY", "OPEN", "OVER", "PAST", "PLAN", "RISK", "ROSE",
    "SAID", "SAME", "SELL", "SHOW", "SIDE", "SIGN", "SOME", "STOP", "SUCH",
    "TAKE", "THAN", "THAT", "THEM", "THEN", "THEY", "THIS", "TIME", "VERY",
    "WANT", "WEEK", "WELL", "WENT", "WERE", "WHAT", "WHEN", "WILL", "WITH",
    "YEAR", "ZERO", "ABOVE", "AFTER", "BELOW", "COULD", "EVERY", "FIRST",
    "GIVEN", "GOING", "GREAT", "HEDGE", "INDEX", "LARGE", "LOWER", "MACRO",
    "MAJOR", "MIGHT", "MONEY", "NEVER", "OTHER", "POINT", "PRICE", "RIGHT",
    "SHALL", "SHARE", "SHORT", "SINCE", "SMALL", "STILL", "STOCK", "THEIR",
    "THERE", "THESE", "THINK", "THOSE", "THREE", "TOTAL", "TRADE", "TREND",
    "UNDER", "UNTIL", "UPPER", "VALUE", "WATCH", "WHERE", "WHICH", "WHILE",
    "WORLD", "WOULD", "BEING", "ABOUT", "BASED", "USING", "LEVEL", "ORDER",
    "RATES", "MIXED", "CLEAR", "ASSET", "CYCLE", "ENTRY", "GAINS", "FOCUS",
    "RANGE", "SHARP", "SCORE", "SHIFT", "SOLID", "SURGE", "NOTED", "TERMS",
    "PHASE", "STRONG", "MARKET", "SECTOR", "GROWTH", "RETURN", "SIGNAL",
    "TARGET", "VOLUME", "CHANGE", "EXPECT", "GLOBAL", "INCOME",
    "RECENT", "REMAIN", "RESULT", "SHOULD", "SUPPLY", "UPDATE",
    "WITHIN", "AROUND", "HIGHER", "LONGER", "RISING", "YIELDS",
    "DEMAND", "IMPACT", "LIKELY", "SIMPLE", "RATIOS", "ACTION",
    "OUTPUT", "BUYING", "NOTING", "PROFIT",
    "BUY", "USD", "EUR", "GBP", "JPY", "YOY", "QOQ", "ATR", "RSI", "OBV",
    "EPS", "ROE", "FCF", "NAV", "APR", "JAN", "FEB", "MAR", "JUN", "JUL",
    "AUG", "SEP", "OCT", "NOV", "DEC", "MON", "TUE", "WED", "THU", "FRI",
    "SAT", "SUN", "EST", "PST", "UTC", "MAX", "MIN", "AVG", "STD", "VAR",
    "ETF", "ADR", "OTC", "SEC", "FED", "CPI", "PCE", "PMI", "ISM",
    "JSON", "ONLY", "NONE", "TRUE", "NULL", "VERY", "BEST", "BOTH",
})


class DeepQuantEngine:
    """
    The brain of Deep Quant. Runs a continuous 12-layer research loop
    that never stops until explicitly shut down.
    """

    def __init__(
        self,
        portfolio: Portfolio,
        model_name: str = "gpt-4.1-nano",
    ) -> None:
        self.portfolio = portfolio
        self.pool = AgentPool(model_name)
        self.running = True
        self.goal_changed = threading.Event()
        self.current_layer = 0
        self.total_layers = 12
        self.layer_names = [
            "Goal Decomposition",       # 1
            "Market Scanning",           # 2
            "Technical Analysis",        # 3
            "Sentiment Analysis",        # 4
            "Fundamental Analysis",      # 5
            "Macro Analysis",            # 6
            "Cross-Correlation",         # 7
            "Risk Assessment",           # 8
            "Devil's Advocate",          # 9
            "Strategy Synthesis",        # 10
            "Execution Planning",        # 11
            "Execute Trades (Paper)",    # 12
        ]
        self.current_tickers: list[str] = []
        self.paused = False

    # ------------------------------------------------------------------
    # Event helper
    # ------------------------------------------------------------------

    def emit(
        self,
        event_type: str,
        agent: str,
        content: str,
        data: dict[str, Any] | None = None,
    ) -> None:
        """Push an event into the portfolio's event stream."""
        self.portfolio.add_event(event_type, agent, content, data or {})

    # ------------------------------------------------------------------
    # Main loop - NEVER stops
    # ------------------------------------------------------------------

    def run_forever(self) -> None:
        """The NEVER-STOPPING loop."""
        while self.running:
            # Pause gate
            if self.paused:
                time.sleep(0.5)
                continue

            self.portfolio.cycle_count += 1
            cycle = self.portfolio.cycle_count

            self.emit(
                "cycle_start",
                "Engine",
                f"Starting research cycle {cycle}",
            )

            try:
                self.research_cycle()
            except Exception:
                tb = traceback.format_exc()
                logger.exception("Cycle %d crashed (will continue)", cycle)
                self.emit(
                    "cycle_error",
                    "Engine",
                    f"Cycle {cycle} encountered a fatal error — continuing to next cycle",
                    {"traceback": tb},
                )

            # Check if the user changed the goal mid-cycle
            if self.goal_changed.is_set():
                self.goal_changed.clear()
                self.emit(
                    "goal_acknowledged",
                    "Engine",
                    f"Acknowledged goal change — next cycle will use: {self.portfolio.goal}",
                )

            # Brief cooldown between cycles
            time.sleep(2)

    # ------------------------------------------------------------------
    # One full 12-layer research cycle
    # ------------------------------------------------------------------

    def research_cycle(self) -> None:  # noqa: C901  (long but sequential)
        """Execute one complete 12-layer research cycle."""

        # Accumulator for cross-layer context
        all_findings_text: list[str] = []
        strategy_result: str = ""
        execution_result: str = ""

        # Write state for WorldMonitor dashboard at start of cycle
        write_state(self.portfolio, 0, self.current_tickers)

        # ---- Layer 1: Goal Decomposition --------------------------------
        self.current_layer = 1
        write_state(self.portfolio, self.current_layer, self.current_tickers)
        self.emit("agent_start", "GoalDecomposer", "Decomposing trading goal into research tasks")
        try:
            goal_ctx = (
                f"Goal: {self.portfolio.goal}\n"
                f"Capital: ${self.portfolio.capital:,.2f}\n"
                f"Risk tolerance: {self.portfolio.risk_tolerance}\n"
                f"Sectors: {', '.join(self.portfolio.sectors) if self.portfolio.sectors else 'any'}"
            )
            raw = run_goal_decomposition(
                self.pool,
                self.portfolio.goal,
                self.portfolio.capital,
                self.portfolio.risk_tolerance,
            )
            tasks = self._safe_json_parse(raw, expect_list=True)

            if isinstance(tasks, list):
                for t in tasks:
                    desc = t.get("description", str(t))
                    prio = t.get("priority", "medium")
                    branch = t.get("branch", "general")
                    self.portfolio.add_research_task(desc, prio, branch)
                summary = f"Created {len(tasks)} research tasks"
            else:
                self.portfolio.add_research_task(str(raw)[:200], "medium", "general")
                summary = "Created 1 research task (fallback)"

            all_findings_text.append(f"[Goal Decomposition]\n{raw}")
            self.emit("agent_done", "GoalDecomposer", summary)
        except Exception:
            self._emit_layer_error("GoalDecomposer", 1)

        # ---- Layer 2: Market Scanning -----------------------------------
        self.current_layer = 2
        self.emit("agent_start", "MarketScanner", "Scanning markets (WorldMonitor + Kalshi)")
        try:
            # Inject REAL data from WorldMonitor + Kalshi
            live_markets = wm.context_market_scan(self.portfolio.goal, self.portfolio.sectors)
            kalshi_ctx = kalshi.context_kalshi_markets(20)
            scan_ctx = (
                f"Goal: {self.portfolio.goal}\n"
                f"Sectors: {', '.join(self.portfolio.sectors) if self.portfolio.sectors else 'any'}\n"
                f"Risk tolerance: {self.portfolio.risk_tolerance}\n\n"
                f"--- LIVE DATA FROM WORLDMONITOR ---\n{live_markets}\n\n"
                f"--- LIVE DATA FROM KALSHI ---\n{kalshi_ctx}"
            )
            sectors_str = ", ".join(self.portfolio.sectors) if self.portfolio.sectors else "broad market"
            raw = run_market_scan(self.pool, scan_ctx, sectors_str)
            tickers = self._parse_tickers(raw)
            self.current_tickers = tickers[:5]

            for tkr in self.current_tickers:
                self.portfolio.add_finding(tkr, "market_scan", "MarketScanner", f"Identified {tkr} as opportunity", 50)
                self.emit("finding", "MarketScanner", f"Found ticker: {tkr}", {"ticker": tkr})

            all_findings_text.append(f"[Market Scan]\n{raw}")
            self.emit(
                "agent_done",
                "MarketScanner",
                f"Identified {len(self.current_tickers)} tickers: {', '.join(self.current_tickers)}",
            )
        except Exception:
            self._emit_layer_error("MarketScanner", 2)

        if not self.current_tickers:
            self.emit("warning", "Engine", "No tickers found — skipping per-ticker analysis layers")

        # ---- Layer 3: Technical Analysis (per ticker) -------------------
        self.current_layer = 3
        live_prices = wm.context_technical(self.current_tickers)
        for tkr in self.current_tickers:
            self.emit("agent_start", "TechnicalAnalyst", f"Technical analysis on {tkr} (live prices)")
            try:
                prior = self._collect_findings_summary(tkr)
                prior = f"{prior}\n\n--- LIVE PRICE DATA ---\n{live_prices}"
                raw = run_technical_analysis(self.pool, tkr, prior)
                parsed = self._safe_json_parse(raw)
                score = parsed.get("technical_score", 0) if isinstance(parsed, dict) else 0
                self.portfolio.add_finding(tkr, "technical", "TechnicalAnalyst", raw[:500], score)
                all_findings_text.append(f"[Technical - {tkr}]\n{raw}")
                self.emit("agent_done", "TechnicalAnalyst", f"{tkr} technical score: {score}")
            except Exception:
                self._emit_layer_error("TechnicalAnalyst", 3, ticker=tkr)

        # ---- Layer 4: Sentiment Analysis (per ticker) -------------------
        self.current_layer = 4
        live_sentiment = wm.context_sentiment(self.current_tickers)
        for tkr in self.current_tickers:
            self.emit("agent_start", "SentimentAnalyst", f"Sentiment for {tkr} (live news)")
            try:
                prior = self._collect_findings_summary(tkr)
                prior = f"{prior}\n\n--- LIVE NEWS & SENTIMENT ---\n{live_sentiment}"
                raw = run_sentiment_analysis(self.pool, tkr, prior)
                parsed = self._safe_json_parse(raw)
                score = parsed.get("sentiment_score", 0) if isinstance(parsed, dict) else 0
                self.portfolio.add_finding(tkr, "sentiment", "SentimentAnalyst", raw[:500], score)
                all_findings_text.append(f"[Sentiment - {tkr}]\n{raw}")
                self.emit("agent_done", "SentimentAnalyst", f"{tkr} sentiment score: {score}")
            except Exception:
                self._emit_layer_error("SentimentAnalyst", 4, ticker=tkr)

        # ---- Layer 5: Fundamental Analysis (per ticker) -----------------
        self.current_layer = 5
        live_fundamentals = wm.context_fundamental(self.current_tickers)
        for tkr in self.current_tickers:
            self.emit("agent_start", "FundamentalAnalyst", f"Fundamentals for {tkr} (live data)")
            try:
                prior = self._collect_findings_summary(tkr)
                prior = f"{prior}\n\n--- LIVE FUNDAMENTAL DATA ---\n{live_fundamentals}"
                raw = run_fundamental_analysis(self.pool, tkr, prior)
                parsed = self._safe_json_parse(raw)
                score = parsed.get("fundamental_score", 0) if isinstance(parsed, dict) else 0
                self.portfolio.add_finding(tkr, "fundamental", "FundamentalAnalyst", raw[:500], score)
                all_findings_text.append(f"[Fundamental - {tkr}]\n{raw}")
                self.emit("agent_done", "FundamentalAnalyst", f"{tkr} fundamental score: {score}")
            except Exception:
                self._emit_layer_error("FundamentalAnalyst", 5, ticker=tkr)

        # ---- Layer 6: Macro Analysis (global, not per ticker) -----------
        self.current_layer = 6
        self.emit("agent_start", "MacroAnalyst", "Macro analysis (live signals)")
        try:
            live_macro = wm.context_macro()
            sectors_str = ", ".join(self.portfolio.sectors) if self.portfolio.sectors else "broad market"
            macro_ctx = (
                f"Sectors: {sectors_str}\n"
                f"Goal: {self.portfolio.goal}\n"
                f"Risk tolerance: {self.portfolio.risk_tolerance}\n"
                f"Current tickers: {', '.join(self.current_tickers)}\n\n"
                f"--- LIVE MACRO DATA FROM WORLDMONITOR ---\n{live_macro}"
            )
            raw = run_macro_analysis(self.pool, macro_ctx)
            parsed = self._safe_json_parse(raw)
            score = parsed.get("macro_score", 0) if isinstance(parsed, dict) else 0
            self.portfolio.add_finding("MACRO", "macro", "MacroAnalyst", raw[:500], score)
            all_findings_text.append(f"[Macro]\n{raw}")
            self.emit("agent_done", "MacroAnalyst", f"Macro score: {score}")
        except Exception:
            self._emit_layer_error("MacroAnalyst", 6)

        # ---- Layer 7: Cross-Correlation ---------------------------------
        self.current_layer = 7
        self.emit("agent_start", "CrossCorrelation", "Cross-correlating all research findings")
        try:
            combined = "\n\n".join(all_findings_text)
            cross_ctx = (
                f"Cross-correlate the following multi-layer research and identify "
                f"convergent/divergent signals across tickers and analysis types.\n\n{combined}"
            )
            raw = run_strategy_synthesis(
                self.pool, cross_ctx, self.portfolio.goal, self.portfolio.capital,
            )
            self.portfolio.add_finding(
                "CROSS", "cross_correlation", "CrossCorrelation", raw[:500], 0,
            )
            all_findings_text.append(f"[Cross-Correlation]\n{raw}")
            self.emit("agent_done", "CrossCorrelation", "Cross-correlation complete")
        except Exception:
            self._emit_layer_error("CrossCorrelation", 7)

        # ---- Layer 8: Risk Assessment -----------------------------------
        self.current_layer = 8
        self.emit("agent_start", "RiskManager", "Risk assessment (live risk data)")
        try:
            live_risk = wm.context_risk()
            port_summary = json.dumps(self.portfolio.get_portfolio_summary(), default=str)
            analysis_ctx = chr(10).join(all_findings_text[-4:])
            analysis_ctx = f"{analysis_ctx}\n\n--- LIVE RISK DATA FROM WORLDMONITOR ---\n{live_risk}"
            raw = run_risk_assessment(self.pool, port_summary, analysis_ctx)
            all_findings_text.append(f"[Risk Assessment]\n{raw}")
            self.emit("agent_done", "RiskManager", "Risk assessment complete")
        except Exception:
            self._emit_layer_error("RiskManager", 8)

        # ---- Layer 9: Devil's Advocate ----------------------------------
        self.current_layer = 9
        self.emit("agent_start", "DevilsAdvocate", "Challenging the thesis")
        try:
            thesis = "\n\n".join(all_findings_text[-5:])
            raw = run_devils_advocate(self.pool, thesis, strategy_result or "No strategy yet")
            all_findings_text.append(f"[Devil's Advocate]\n{raw}")
            self.emit("agent_done", "DevilsAdvocate", "Devil's advocacy complete")
        except Exception:
            self._emit_layer_error("DevilsAdvocate", 9)

        # ---- Layer 10: Strategy Synthesis --------------------------------
        self.current_layer = 10
        self.emit("agent_start", "StrategySynthesizer", "Synthesizing final strategy")
        try:
            full_research = "\n\n".join(all_findings_text)
            synth_ctx = (
                f"Capital: ${self.portfolio.capital:,.2f}\n"
                f"Risk tolerance: {self.portfolio.risk_tolerance}\n"
                f"Current positions: {list(self.portfolio.positions.keys())}\n\n"
                f"Full research:\n{full_research}"
            )
            raw = run_strategy_synthesis(
                self.pool, full_research, self.portfolio.goal, self.portfolio.capital,
            )
            strategy_result = raw
            all_findings_text.append(f"[Strategy Synthesis]\n{raw}")
            self.emit("agent_done", "StrategySynthesizer", "Strategy synthesized")
        except Exception:
            self._emit_layer_error("StrategySynthesizer", 10)

        # ---- Layer 11: Execution Planning --------------------------------
        self.current_layer = 11
        self.emit("agent_start", "ExecutionPlanner", "Execution planning (live prices)")
        try:
            live_exec = wm.context_execution(self.current_tickers)
            exec_ctx = (
                f"Strategy:\n{strategy_result}\n\n"
                f"Available capital: ${self.portfolio.capital:,.2f}\n"
                f"Risk tolerance: {self.portfolio.risk_tolerance}\n"
                f"Existing positions: {list(self.portfolio.positions.keys())}\n\n"
                f"--- LIVE PRICES FOR EXECUTION ---\n{live_exec}"
            )
            raw = run_execution_planning(self.pool, strategy_result or exec_ctx, self.portfolio.capital)
            execution_result = raw
            all_findings_text.append(f"[Execution Plan]\n{raw}")
            self.emit("agent_done", "ExecutionPlanner", "Execution plan ready")
        except Exception:
            self._emit_layer_error("ExecutionPlanner", 11)

        # ---- Layer 12: Execute Trades (Paper) ----------------------------
        self.current_layer = 12
        self.emit("agent_start", "TradeExecutor", "Executing paper trades")
        try:
            trades = self._parse_trades(execution_result)
            if not trades:
                self.emit("agent_done", "TradeExecutor", "No actionable trades parsed from execution plan")
            else:
                for t in trades:
                    ticker = t["ticker"]
                    action = t["action"]
                    price = t["price"]
                    quantity = t["quantity"]
                    side = "long" if action.lower() in ("buy", "long") else "short"

                    # Determine thesis from accumulated research
                    thesis = f"Auto-generated from cycle {self.portfolio.cycle_count}"
                    for f_text in all_findings_text:
                        if ticker in f_text and "Strategy" in f_text:
                            # Pull first meaningful sentence from strategy that mentions ticker
                            for line in f_text.split("\n"):
                                if ticker in line and len(line) > 20:
                                    thesis = line.strip()[:200]
                                    break
                            break

                    # Compute a composite score from findings
                    score = self._compute_ticker_score(ticker)

                    self.portfolio.add_position(ticker, side, price, quantity, score, thesis)
                    self.portfolio.add_trade(ticker, action, price, quantity, thesis)
                    self.emit(
                        "trade_executed",
                        "TradeExecutor",
                        f"{action.upper()} {quantity} x {ticker} @ ${price:,.2f}",
                        {"ticker": ticker, "action": action, "price": price, "quantity": quantity},
                    )

                self.emit("agent_done", "TradeExecutor", f"Executed {len(trades)} paper trade(s)")
        except Exception:
            self._emit_layer_error("TradeExecutor", 12)

        # ---- Cycle complete ---------------------------------------------
        self.current_layer = 0
        write_state(self.portfolio, 0, self.current_tickers)
        self.emit(
            "cycle_complete",
            "Engine",
            f"Research cycle {self.portfolio.cycle_count} complete",
            {"tickers_analyzed": self.current_tickers},
        )

    # ------------------------------------------------------------------
    # Goal / pause control
    # ------------------------------------------------------------------

    def change_goal(self, new_goal: str) -> None:
        """Called when the user interrupts and changes the research goal."""
        self.portfolio.goal = new_goal
        self.emit("goal_change", "User", f"Goal changed to: {new_goal}")
        self.goal_changed.set()

    def pause(self) -> None:
        """Pause the research loop (resumes with resume())."""
        self.paused = True
        self.emit("paused", "Engine", "Engine paused by user")

    def resume(self) -> None:
        """Resume the research loop after a pause."""
        self.paused = False
        self.emit("resumed", "Engine", "Engine resumed by user")

    def stop(self) -> None:
        """Gracefully stop the engine after the current cycle."""
        self.running = False
        self.emit("stopped", "Engine", "Engine stopped by user")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _collect_findings_summary(self, ticker: str | None = None) -> str:
        """
        Collect portfolio findings into a text summary for feeding to later agents.
        If *ticker* is provided, only findings for that ticker are included.
        """
        findings: list[ResearchFinding] = self.portfolio.findings if hasattr(self.portfolio, "findings") else []
        lines: list[str] = []
        for f in findings:
            if ticker and getattr(f, "ticker", None) != ticker:
                continue
            agent = getattr(f, "agent", "unknown")
            layer = getattr(f, "layer", "unknown")
            content = getattr(f, "content", str(f))
            score = getattr(f, "score", "?")
            lines.append(f"[{layer}/{agent}] (score {score}) {content}")
        return "\n".join(lines) if lines else "(no prior findings)"

    def _parse_tickers(self, text: str) -> list[str]:
        """
        Extract ticker symbols from agent output.
        Tries structured JSON first, falls back to regex.
        """
        # Attempt 1: JSON list of dicts with "ticker" key
        parsed = self._safe_json_parse(text, expect_list=True)
        if isinstance(parsed, list):
            tickers: list[str] = []
            for item in parsed:
                if isinstance(item, dict) and "ticker" in item:
                    sym = str(item["ticker"]).upper().strip().lstrip("$")
                    if 1 <= len(sym) <= 5 and sym.isalpha() and sym not in _COMMON_WORDS:
                        tickers.append(sym)
            if tickers:
                return list(dict.fromkeys(tickers))[:5]  # unique, top 5

        # Attempt 2: $TICKER pattern (e.g. $NVDA)
        dollar_matches = re.findall(r'\$([A-Z]{1,5})\b', text)
        if dollar_matches:
            unique = list(dict.fromkeys(
                t for t in dollar_matches if t not in _COMMON_WORDS
            ))
            if unique:
                return unique[:5]

        # Attempt 3: bare uppercase words that look like tickers
        words = re.findall(r'\b([A-Z]{1,5})\b', text)
        candidates = list(dict.fromkeys(
            w for w in words if w not in _COMMON_WORDS and len(w) >= 2
        ))
        return candidates[:5]

    def _parse_trades(self, text: str) -> list[dict[str, Any]]:
        """
        Parse trade recommendations from execution planner output.
        Returns list of dicts with keys: ticker, action, price, quantity.
        """
        trades: list[dict[str, Any]] = []

        # Attempt 1: structured JSON
        parsed = self._safe_json_parse(text)
        if isinstance(parsed, dict):
            plan = parsed.get("execution_plan", [])
            if isinstance(plan, list):
                for order in plan:
                    if not isinstance(order, dict):
                        continue
                    ticker = str(order.get("ticker", "")).upper().strip()
                    action = str(order.get("action", "buy")).lower()
                    price = self._to_float(order.get("limit_price") or order.get("price"), 100.0)
                    quantity = self._to_int(order.get("quantity"), 10)
                    if ticker and ticker not in _COMMON_WORDS:
                        trades.append({
                            "ticker": ticker,
                            "action": action,
                            "price": price,
                            "quantity": quantity,
                        })
            if trades:
                return trades

        if isinstance(parsed, list):
            for order in parsed:
                if not isinstance(order, dict):
                    continue
                ticker = str(order.get("ticker", "")).upper().strip()
                action = str(order.get("action", "buy")).lower()
                price = self._to_float(order.get("limit_price") or order.get("price"), 100.0)
                quantity = self._to_int(order.get("quantity"), 10)
                if ticker and ticker not in _COMMON_WORDS:
                    trades.append({
                        "ticker": ticker,
                        "action": action,
                        "price": price,
                        "quantity": quantity,
                    })
            if trades:
                return trades

        # Attempt 2: regex patterns like "BUY 50 NVDA at $120.00" or "LONG AAPL"
        patterns = [
            # BUY/SELL/LONG/SHORT QTY TICKER at $PRICE
            r'(?P<action>BUY|SELL|LONG|SHORT)\s+(?P<qty>\d+)\s+(?P<ticker>[A-Z]{1,5})\s+(?:at|@)\s*\$?(?P<price>[\d,.]+)',
            # BUY/SELL/LONG/SHORT TICKER QTY shares at $PRICE
            r'(?P<action>BUY|SELL|LONG|SHORT)\s+(?P<ticker>[A-Z]{1,5})\s+(?P<qty>\d+)\s+shares?\s+(?:at|@)\s*\$?(?P<price>[\d,.]+)',
            # BUY/SELL TICKER at $PRICE
            r'(?P<action>BUY|SELL|LONG|SHORT)\s+(?P<ticker>[A-Z]{1,5})\s+(?:at|@)\s*\$?(?P<price>[\d,.]+)',
            # BUY/SELL TICKER (no price)
            r'(?P<action>BUY|SELL|LONG|SHORT)\s+(?P<ticker>[A-Z]{1,5})\b',
        ]

        for pattern in patterns:
            for m in re.finditer(pattern, text, re.IGNORECASE):
                gd = m.groupdict()
                ticker = gd["ticker"].upper()
                if ticker in _COMMON_WORDS:
                    continue
                action = gd["action"].lower()
                price = self._to_float(gd.get("price"), 100.0)
                quantity = self._to_int(gd.get("qty"), 10)
                # Avoid duplicates
                if not any(t["ticker"] == ticker for t in trades):
                    trades.append({
                        "ticker": ticker,
                        "action": action,
                        "price": price,
                        "quantity": quantity,
                    })

        return trades

    def _compute_ticker_score(self, ticker: str) -> float:
        """Compute a simple composite score for a ticker from all findings."""
        findings = self.portfolio.findings if hasattr(self.portfolio, "findings") else []
        scores: list[float] = []
        for f in findings:
            if getattr(f, "ticker", None) == ticker:
                s = getattr(f, "score", None)
                if s is not None:
                    try:
                        scores.append(float(s))
                    except (ValueError, TypeError):
                        pass
        return sum(scores) / len(scores) if scores else 0.0

    def _safe_json_parse(
        self, text: str, expect_list: bool = False,
    ) -> dict | list | None:
        """
        Try to extract and parse JSON from agent output.
        Handles markdown code fences and leading/trailing text.
        """
        if not text:
            return [] if expect_list else None

        # Strip markdown code fences
        cleaned = text
        fence_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', text)
        if fence_match:
            cleaned = fence_match.group(1).strip()

        # Try direct parse
        try:
            result = json.loads(cleaned)
            if expect_list and isinstance(result, list):
                return result
            if not expect_list and isinstance(result, dict):
                return result
            # Got something, return it anyway
            return result
        except (json.JSONDecodeError, ValueError):
            pass

        # Try to find the first JSON array or object in the text
        bracket = "[" if expect_list else "{"
        close_bracket = "]" if expect_list else "}"
        start = cleaned.find(bracket)
        if start == -1:
            start = text.find(bracket)
            cleaned = text

        if start != -1:
            depth = 0
            for i in range(start, len(cleaned)):
                if cleaned[i] == bracket:
                    depth += 1
                elif cleaned[i] == close_bracket:
                    depth -= 1
                if depth == 0:
                    try:
                        return json.loads(cleaned[start : i + 1])
                    except (json.JSONDecodeError, ValueError):
                        break

        return [] if expect_list else None

    def _emit_layer_error(self, agent: str, layer: int, ticker: str | None = None) -> None:
        """Log and emit an error event for a failed layer."""
        tb = traceback.format_exc()
        layer_name = self.layer_names[layer - 1] if 1 <= layer <= 12 else f"Layer {layer}"
        ctx = f" ({ticker})" if ticker else ""
        logger.error("Layer %d [%s]%s failed:\n%s", layer, agent, ctx, tb)
        self.emit(
            "agent_error",
            agent,
            f"{layer_name}{ctx} failed — continuing to next step",
            {"layer": layer, "ticker": ticker, "traceback": tb},
        )

    @staticmethod
    def _to_float(val: Any, default: float = 0.0) -> float:
        """Safely convert a value to float."""
        if val is None:
            return default
        try:
            return float(str(val).replace(",", "").replace("$", ""))
        except (ValueError, TypeError):
            return default

    @staticmethod
    def _to_int(val: Any, default: int = 0) -> int:
        """Safely convert a value to int."""
        if val is None:
            return default
        try:
            return int(float(str(val).replace(",", "")))
        except (ValueError, TypeError):
            return default
