"""
Deep Quant - Agent Pool & Pipeline Functions
Creates all 12 swarms Agent objects and provides pipeline functions
that the engine calls to run each stage of the research loop.
"""

import datetime
import logging
import threading
from typing import Optional

from loguru import logger as loguru_logger
from swarms import Agent

from deepquant.prompts import (
    ONBOARDING_PROMPT,
    GOAL_DECOMPOSER_PROMPT,
    MARKET_SCANNER_PROMPT,
    TECHNICAL_ANALYST_PROMPT,
    FUNDAMENTAL_ANALYST_PROMPT,
    SENTIMENT_ANALYST_PROMPT,
    MACRO_ANALYST_PROMPT,
    RISK_MANAGER_PROMPT,
    STRATEGY_SYNTHESIZER_PROMPT,
    DEVILS_ADVOCATE_PROMPT,
    EXECUTION_PLANNER_PROMPT,
    MONITOR_PROMPT,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
DEFAULT_MODEL = "gpt-4.1-nano"


# ---------------------------------------------------------------------------
# Logging suppression
# ---------------------------------------------------------------------------
def suppress_logging() -> None:
    """Silence the verbose logging that swarms emits by default.

    - Disables loguru output for the 'swarms' module.
    - Sets all swarms-related stdlib loggers to CRITICAL so only
      genuine errors surface.
    """
    # Loguru: remove all sinks that might have been added by swarms
    loguru_logger.disable("swarms")

    # Standard-library loggers used by swarms internals
    for name in [
        "swarms",
        "swarms.structs",
        "swarms.structs.agent",
        "swarms.telemetry",
        "swarms.utils",
        "swarms.tools",
        "litellm",
        "LiteLLM",
        "httpx",
        "httpcore",
        "openai",
    ]:
        lg = logging.getLogger(name)
        lg.setLevel(logging.CRITICAL)
        lg.propagate = False


# ---------------------------------------------------------------------------
# Agent factory
# ---------------------------------------------------------------------------
def create_agent(
    name: str,
    prompt: str,
    model: Optional[str] = None,
) -> Agent:
    """Create a single swarms Agent with Deep Quant defaults.

    Args:
        name:   Human-readable agent name (e.g. "Technical Analyst").
        prompt: The full system prompt for this agent.
        model:  LiteLLM model identifier. Falls back to DEFAULT_MODEL.

    Returns:
        A fully-configured ``swarms.Agent`` ready to ``.run()``.
    """
    model = model or DEFAULT_MODEL

    # Append a fresh datetime stamp so the agent always knows "now"
    dt_stamp = datetime.datetime.now().strftime(
        "\n\n[System clock: %Y-%m-%d %H:%M:%S UTC]"
    )
    full_prompt = prompt + dt_stamp

    return Agent(
        agent_name=name,
        system_prompt=full_prompt,
        model_name=model,
        max_loops=1,
        streaming_on=False,
        print_on=False,
        verbose=False,
        dynamic_temperature_enabled=False,
        return_history=False,
        output_type="str-all-except-first",
    )


# ---------------------------------------------------------------------------
# AgentPool — holds all 12 agents
# ---------------------------------------------------------------------------
class AgentPool:
    """Lazily instantiates and holds references to every Deep Quant agent.

    Usage::

        pool = AgentPool()                  # uses default model
        pool = AgentPool("gpt-4.1-mini")    # override model

    Each agent is accessible as an attribute (``pool.technical_analyst``)
    and also via the ``all_agents`` list.
    """

    def __init__(self, model_name: str = DEFAULT_MODEL) -> None:
        self.model_name = model_name

        # Thread-safe set of agent names currently executing
        self._active_lock = threading.Lock()
        self._active_agents: set[str] = set()

        # ----- Layer 1: Onboarding -----
        self.onboarder = create_agent(
            name="Onboarder",
            prompt=ONBOARDING_PROMPT,
            model=model_name,
        )

        # ----- Layer 2: Goal Decomposition -----
        self.goal_decomposer = create_agent(
            name="Goal Decomposer",
            prompt=GOAL_DECOMPOSER_PROMPT,
            model=model_name,
        )

        # ----- Layer 3: Market Scanner -----
        self.market_scanner = create_agent(
            name="Market Scanner",
            prompt=MARKET_SCANNER_PROMPT,
            model=model_name,
        )

        # ----- Layer 4: Technical Analyst -----
        self.technical_analyst = create_agent(
            name="Technical Analyst",
            prompt=TECHNICAL_ANALYST_PROMPT,
            model=model_name,
        )

        # ----- Layer 5: Fundamental Analyst -----
        self.fundamental_analyst = create_agent(
            name="Fundamental Analyst",
            prompt=FUNDAMENTAL_ANALYST_PROMPT,
            model=model_name,
        )

        # ----- Layer 6: Sentiment Analyst -----
        self.sentiment_analyst = create_agent(
            name="Sentiment Analyst",
            prompt=SENTIMENT_ANALYST_PROMPT,
            model=model_name,
        )

        # ----- Layer 7: Macro Analyst -----
        self.macro_analyst = create_agent(
            name="Macro Analyst",
            prompt=MACRO_ANALYST_PROMPT,
            model=model_name,
        )

        # ----- Layer 8: Risk Manager -----
        self.risk_manager = create_agent(
            name="Risk Manager",
            prompt=RISK_MANAGER_PROMPT,
            model=model_name,
        )

        # ----- Layer 9: Strategy Synthesizer -----
        self.strategy_synthesizer = create_agent(
            name="Strategy Synthesizer",
            prompt=STRATEGY_SYNTHESIZER_PROMPT,
            model=model_name,
        )

        # ----- Layer 10: Devil's Advocate -----
        self.devils_advocate = create_agent(
            name="Devil's Advocate",
            prompt=DEVILS_ADVOCATE_PROMPT,
            model=model_name,
        )

        # ----- Layer 11: Execution Planner -----
        self.execution_planner = create_agent(
            name="Execution Planner",
            prompt=EXECUTION_PLANNER_PROMPT,
            model=model_name,
        )

        # ----- Layer 12: Position Monitor -----
        self.monitor = create_agent(
            name="Position Monitor",
            prompt=MONITOR_PROMPT,
            model=model_name,
        )

    # ------------------------------------------------------------------
    # Convenience accessors
    # ------------------------------------------------------------------
    @property
    def all_agents(self) -> list[Agent]:
        """Return an ordered list of every agent in the pool."""
        return [
            self.onboarder,
            self.goal_decomposer,
            self.market_scanner,
            self.technical_analyst,
            self.fundamental_analyst,
            self.sentiment_analyst,
            self.macro_analyst,
            self.risk_manager,
            self.strategy_synthesizer,
            self.devils_advocate,
            self.execution_planner,
            self.monitor,
        ]

    @property
    def active_agents(self) -> set[str]:
        """Return a snapshot of currently-running agent names (thread-safe)."""
        with self._active_lock:
            return set(self._active_agents)

    # ------------------------------------------------------------------
    # Internal helpers for marking agents active / inactive
    # ------------------------------------------------------------------
    def _mark_active(self, name: str) -> None:
        with self._active_lock:
            self._active_agents.add(name)

    def _mark_inactive(self, name: str) -> None:
        with self._active_lock:
            self._active_agents.discard(name)


# ---------------------------------------------------------------------------
# Pipeline functions — called by the engine
# ---------------------------------------------------------------------------


def run_goal_decomposition(
    pool: AgentPool,
    goal: str,
    capital: float,
    risk: str,
) -> str:
    """Decompose a high-level trading goal into concrete research tasks.

    Returns a JSON string of research tasks.
    """
    agent = pool.goal_decomposer
    task = (
        f"Decompose the following trading goal into research tasks.\n\n"
        f"Goal: {goal}\n"
        f"Starting capital: ${capital:,.2f}\n"
        f"Risk tolerance: {risk}\n\n"
        f"Output a JSON array of research tasks as specified in your instructions."
    )
    pool._mark_active("Goal Decomposer")
    try:
        response = agent.run(task)
        return response
    except Exception as exc:
        return f'{{"error": "Goal decomposition failed: {exc}"}}'
    finally:
        pool._mark_inactive("Goal Decomposer")


def run_market_scan(
    pool: AgentPool,
    task_description: str,
    sector: str,
) -> str:
    """Scan a sector for promising tickers.

    Returns a JSON string of tickers with scores.
    """
    agent = pool.market_scanner
    task = (
        f"Scan the following sector for trading opportunities.\n\n"
        f"Sector/Theme: {sector}\n"
        f"Research task: {task_description}\n\n"
        f"Return a ranked JSON list of tickers as specified in your instructions."
    )
    pool._mark_active("Market Scanner")
    try:
        response = agent.run(task)
        return response
    except Exception as exc:
        return f'{{"error": "Market scan failed: {exc}"}}'
    finally:
        pool._mark_inactive("Market Scanner")


def run_technical_analysis(
    pool: AgentPool,
    ticker: str,
    context: str,
) -> str:
    """Run technical analysis on a single ticker.

    Returns a JSON string with technical scores and signals.
    """
    agent = pool.technical_analyst
    task = (
        f"Perform technical analysis on the following ticker.\n\n"
        f"Ticker: {ticker}\n"
        f"Context:\n{context}\n\n"
        f"Output your analysis as JSON per your instructions."
    )
    pool._mark_active("Technical Analyst")
    try:
        response = agent.run(task)
        return response
    except Exception as exc:
        return f'{{"error": "Technical analysis failed for {ticker}: {exc}"}}'
    finally:
        pool._mark_inactive("Technical Analyst")


def run_fundamental_analysis(
    pool: AgentPool,
    ticker: str,
    context: str,
) -> str:
    """Run fundamental analysis on a single ticker.

    Returns a JSON string with valuation metrics and scores.
    """
    agent = pool.fundamental_analyst
    task = (
        f"Perform fundamental analysis on the following ticker.\n\n"
        f"Ticker: {ticker}\n"
        f"Context:\n{context}\n\n"
        f"Output your analysis as JSON per your instructions."
    )
    pool._mark_active("Fundamental Analyst")
    try:
        response = agent.run(task)
        return response
    except Exception as exc:
        return f'{{"error": "Fundamental analysis failed for {ticker}: {exc}"}}'
    finally:
        pool._mark_inactive("Fundamental Analyst")


def run_sentiment_analysis(
    pool: AgentPool,
    ticker: str,
    context: str,
) -> str:
    """Run sentiment analysis on a single ticker.

    Returns a JSON string with sentiment scores and themes.
    """
    agent = pool.sentiment_analyst
    task = (
        f"Analyze market sentiment for the following ticker.\n\n"
        f"Ticker: {ticker}\n"
        f"Context:\n{context}\n\n"
        f"Output your analysis as JSON per your instructions."
    )
    pool._mark_active("Sentiment Analyst")
    try:
        response = agent.run(task)
        return response
    except Exception as exc:
        return f'{{"error": "Sentiment analysis failed for {ticker}: {exc}"}}'
    finally:
        pool._mark_inactive("Sentiment Analyst")


def run_macro_analysis(
    pool: AgentPool,
    context: str,
) -> str:
    """Analyze the macroeconomic environment.

    Returns a JSON string with macro scores and regime assessment.
    """
    agent = pool.macro_analyst
    task = (
        f"Analyze the macroeconomic environment and its impact on the "
        f"portfolio and sectors described below.\n\n"
        f"Context:\n{context}\n\n"
        f"Output your analysis as JSON per your instructions."
    )
    pool._mark_active("Macro Analyst")
    try:
        response = agent.run(task)
        return response
    except Exception as exc:
        return f'{{"error": "Macro analysis failed: {exc}"}}'
    finally:
        pool._mark_inactive("Macro Analyst")


def run_risk_assessment(
    pool: AgentPool,
    portfolio_summary: str,
    analysis: str,
) -> str:
    """Assess portfolio risk and recommend position limits.

    Returns a JSON string with risk metrics and position limits.
    """
    agent = pool.risk_manager
    task = (
        f"Assess risk for the following portfolio and proposed trades.\n\n"
        f"Portfolio summary:\n{portfolio_summary}\n\n"
        f"Analysis from other agents:\n{analysis}\n\n"
        f"Output your risk assessment as JSON per your instructions."
    )
    pool._mark_active("Risk Manager")
    try:
        response = agent.run(task)
        return response
    except Exception as exc:
        return f'{{"error": "Risk assessment failed: {exc}"}}'
    finally:
        pool._mark_inactive("Risk Manager")


def run_strategy_synthesis(
    pool: AgentPool,
    all_analysis: str,
    goal: str,
    capital: float,
) -> str:
    """Synthesize all research into a unified portfolio strategy.

    Returns a JSON string with allocations and rationale.
    """
    agent = pool.strategy_synthesizer
    task = (
        f"Synthesize the following research into a portfolio strategy.\n\n"
        f"Trading goal: {goal}\n"
        f"Capital: ${capital:,.2f}\n\n"
        f"Research from all agents:\n{all_analysis}\n\n"
        f"Output your strategy as JSON per your instructions."
    )
    pool._mark_active("Strategy Synthesizer")
    try:
        response = agent.run(task)
        return response
    except Exception as exc:
        return f'{{"error": "Strategy synthesis failed: {exc}"}}'
    finally:
        pool._mark_inactive("Strategy Synthesizer")


def run_devils_advocate(
    pool: AgentPool,
    thesis: str,
    strategy: str,
) -> str:
    """Challenge the proposed strategy and stress-test assumptions.

    Returns a JSON string with critiques and adjusted convictions.
    """
    agent = pool.devils_advocate
    task = (
        f"Challenge and stress-test the following proposed strategy.\n\n"
        f"Investment thesis:\n{thesis}\n\n"
        f"Proposed strategy:\n{strategy}\n\n"
        f"Be ruthless. Output your critique as JSON per your instructions."
    )
    pool._mark_active("Devil's Advocate")
    try:
        response = agent.run(task)
        return response
    except Exception as exc:
        return f'{{"error": "Devil\'s advocate review failed: {exc}"}}'
    finally:
        pool._mark_inactive("Devil's Advocate")


def run_execution_planning(
    pool: AgentPool,
    strategy: str,
    capital: float,
) -> str:
    """Convert approved strategy into executable trade orders.

    Returns a JSON string with a detailed execution plan.
    """
    agent = pool.execution_planner
    task = (
        f"Create an execution plan for the following approved strategy.\n\n"
        f"Available capital: ${capital:,.2f}\n\n"
        f"Approved strategy:\n{strategy}\n\n"
        f"Output precise trade orders as JSON per your instructions."
    )
    pool._mark_active("Execution Planner")
    try:
        response = agent.run(task)
        return response
    except Exception as exc:
        return f'{{"error": "Execution planning failed: {exc}"}}'
    finally:
        pool._mark_inactive("Execution Planner")


def run_monitor_positions(
    pool: AgentPool,
    positions_summary: str,
    market_context: str,
) -> str:
    """Monitor open positions and recommend actions.

    Returns a JSON string with position statuses and recommendations.
    """
    agent = pool.monitor
    task = (
        f"Review the following open positions and recommend actions.\n\n"
        f"Current positions:\n{positions_summary}\n\n"
        f"Market context:\n{market_context}\n\n"
        f"Output your monitoring report as JSON per your instructions."
    )
    pool._mark_active("Position Monitor")
    try:
        response = agent.run(task)
        return response
    except Exception as exc:
        return f'{{"error": "Position monitoring failed: {exc}"}}'
    finally:
        pool._mark_inactive("Position Monitor")
