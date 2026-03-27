"""
Deep Quant — Real Data Feeds powered by Airbyte + Direct APIs
==============================================================
Uses PyAirbyte as the primary data pipeline for market data, prices,
and financial feeds. Direct API calls only for sources without
Airbyte connectors (Kalshi, Polymarket).

PyAirbyte Sources:
    - source-twelve-data:  Stocks, crypto, forex, ETFs, commodities, quotes, technical indicators
    - source-coinmarketcap: Crypto market data (if API key provided)

Direct API (no Airbyte connector exists):
    - Kalshi:      Prediction market listings
    - Polymarket:  Prediction market listings
    - Reddit:      Sentiment via public JSON API
    - RSS:         News feeds

All feeds are optional — if a source fails, agents fall back to LLM knowledge.
"""

import json
import logging
import os
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any

import httpx

logger = logging.getLogger("deepquant.data_feeds")

_TIMEOUT = 15.0

# ═══════════════════════════════════════════════════════════════════════════════
# PyAirbyte Data Pipeline
# ═══════════════════════════════════════════════════════════════════════════════

_airbyte_available = False
_ab = None
_ab_cache = None

try:
    import airbyte as _ab_module
    _ab = _ab_module
    _airbyte_available = True
except ImportError:
    pass


def _airbyte_read(source_name: str, config: dict, streams: list[str]) -> dict[str, list[dict]]:
    """Read from a PyAirbyte source into DuckDB cache. Returns {stream: [records]}."""
    if not _airbyte_available:
        logger.warning("PyAirbyte not installed — pip install airbyte")
        return {}
    global _ab_cache
    try:
        source = _ab.get_source(source_name, install_if_missing=True, config=config)
        source.select_streams(streams)
        if _ab_cache is None:
            _ab_cache = _ab.get_default_cache()
        source.read(cache=_ab_cache)
        output = {}
        for stream in streams:
            try:
                df = _ab_cache[stream].to_pandas()
                output[stream] = df.to_dict("records")
            except Exception:
                pass
        return output
    except Exception as e:
        logger.warning(f"Airbyte {source_name} failed: {e}")
        return {}


def fetch_twelve_data(
    symbols: str = "BTC/USD,ETH/USD,SPY,NVDA,AAPL,TSLA,QQQ",
    api_key: str = "",
    streams: list[str] | None = None,
) -> dict[str, list[dict]]:
    """Fetch market data via Airbyte's Twelve Data connector.

    Available streams: stocks, crypto_currencies, forex_pairs, etfs,
    commodities, quote, price, eod_price, time_series, technical_indicators,
    exchange_rate, market_state, exchanges, countries, funds, bonds,
    cryptocurrency_exchanges, mutual_funds
    """
    key = api_key or os.environ.get("TWELVE_DATA_API_KEY", "demo")
    streams = streams or ["quote", "crypto_currencies", "stocks"]
    return _airbyte_read(
        "source-twelve-data",
        config={
            "api_key": key,
            "symbols": symbols,
            "interval": "1day",
            "country": "United States",
        },
        streams=streams,
    )


def fetch_coinmarketcap(api_key: str = "") -> dict[str, list[dict]]:
    """Fetch crypto data via Airbyte's CoinMarketCap connector."""
    key = api_key or os.environ.get("COINMARKETCAP_API_KEY", "")
    if not key:
        return {}
    return _airbyte_read(
        "source-coinmarketcap",
        config={
            "api_key": key,
            "data_type": "latest",
        },
        streams=["listings"],
    )


# ═══════════════════════════════════════════════════════════════════════════════
# Direct API Fetchers (sources without Airbyte connectors)
# ═══════════════════════════════════════════════════════════════════════════════


def _fetch_kalshi_markets(limit: int = 20) -> list[dict]:
    """Fetch active prediction markets from Kalshi's public API."""
    try:
        resp = httpx.get(
            "https://api.elections.kalshi.com/trade-api/v2/markets",
            params={"limit": limit, "status": "open"},
            headers={"accept": "application/json", "User-Agent": "deepquant/0.1"},
            timeout=_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json().get("markets", [])
    except Exception as e:
        logger.warning(f"Kalshi fetch failed: {e}")
    return []


def _fetch_polymarket_markets(limit: int = 20) -> list[dict]:
    """Fetch active prediction markets from Polymarket's Gamma API."""
    try:
        resp = httpx.get(
            "https://gamma-api.polymarket.com/markets",
            params={"limit": limit, "active": "true", "closed": "false",
                    "order": "volume", "ascending": "false"},
            headers={"accept": "application/json"},
            timeout=_TIMEOUT,
        )
        if resp.status_code == 200:
            return resp.json()
    except Exception as e:
        logger.warning(f"Polymarket fetch failed: {e}")
    return []


def _fetch_reddit_sentiment(subreddits: list[str] | None = None) -> list[dict]:
    """Fetch hot posts from Reddit's public JSON API (no auth needed)."""
    subreddits = subreddits or ["polymarket", "kalshi", "wallstreetbets", "cryptocurrency"]
    posts = []
    for sub in subreddits:
        try:
            resp = httpx.get(
                f"https://www.reddit.com/r/{sub}/hot.json",
                params={"limit": 8},
                headers={"User-Agent": "deepquant:v0.1 (prediction market research)"},
                timeout=_TIMEOUT,
            )
            if resp.status_code == 200:
                for child in resp.json().get("data", {}).get("children", []):
                    post = child.get("data", {})
                    posts.append({
                        "subreddit": sub,
                        "title": post.get("title", ""),
                        "score": post.get("score", 0),
                        "num_comments": post.get("num_comments", 0),
                    })
        except Exception as e:
            logger.warning(f"Reddit r/{sub} fetch failed: {e}")
    return posts


def _fetch_rss_news(feed_urls: list[str] | None = None) -> list[dict]:
    """Fetch news from RSS feeds."""
    feed_urls = feed_urls or [
        "https://feeds.bbci.co.uk/news/business/rss.xml",
        "https://www.cnbc.com/id/100003114/device/rss/rss.html",
    ]
    items = []
    for url in feed_urls:
        try:
            resp = httpx.get(url, timeout=_TIMEOUT, headers={"User-Agent": "deepquant/0.1"})
            if resp.status_code == 200:
                root = ET.fromstring(resp.text)
                for item in root.findall(".//item")[:8]:
                    items.append({
                        "title": (item.find("title").text or "") if item.find("title") is not None else "",
                        "description": (item.find("description").text or "")[:200] if item.find("description") is not None else "",
                        "source": url.split("/")[2],
                    })
        except Exception as e:
            logger.warning(f"RSS fetch failed for {url}: {e}")
    return items


# ═══════════════════════════════════════════════════════════════════════════════
# Context Formatters — raw data -> text for agent prompts
# ═══════════════════════════════════════════════════════════════════════════════


def _fmt_airbyte_quotes(records: list[dict]) -> str:
    if not records:
        return ""
    lines = ["## Live Market Quotes (via Airbyte / Twelve Data)"]
    for q in records[:12]:
        symbol = q.get("symbol", "?")
        name = q.get("name", symbol)
        price = q.get("close", q.get("price", q.get("last_price", 0)))
        change = q.get("percent_change", q.get("change_percent", 0))
        vol = q.get("volume", 0)
        try:
            price_f = float(price)
            change_f = float(change or 0)
            vol_f = int(float(vol or 0))
            d = "+" if change_f >= 0 else ""
            lines.append(f"  {symbol} ({name[:25]}): ${price_f:,.2f} ({d}{change_f:.2f}%) vol:{vol_f:,}")
        except (ValueError, TypeError):
            lines.append(f"  {symbol}: {price}")
    return "\n".join(lines)


def _fmt_airbyte_crypto(records: list[dict]) -> str:
    if not records:
        return ""
    lines = ["## Crypto Assets (via Airbyte / Twelve Data)"]
    for c in records[:10]:
        symbol = c.get("symbol", "?")
        name = c.get("currency_base", c.get("name", symbol))
        exchange = c.get("currency_quote", c.get("exchange", ""))
        lines.append(f"  {symbol} — {name} ({exchange})")
    return "\n".join(lines)


def _fmt_airbyte_stocks(records: list[dict]) -> str:
    if not records:
        return ""
    lines = ["## Stock Listings (via Airbyte / Twelve Data)"]
    for s in records[:10]:
        symbol = s.get("symbol", "?")
        name = s.get("name", symbol)
        exchange = s.get("exchange", "")
        mic = s.get("mic_code", "")
        lines.append(f"  {symbol} — {name} [{exchange}/{mic}]")
    return "\n".join(lines)


def _fmt_kalshi(markets: list[dict]) -> str:
    if not markets:
        return ""
    lines = ["## Live Kalshi Prediction Markets"]
    for m in markets[:10]:
        title = m.get("title", m.get("ticker", "?"))
        yes_price = m.get("yes_bid", m.get("last_price", 0))
        if isinstance(yes_price, (int, float)):
            yes_pct = yes_price if yes_price <= 1 else yes_price / 100
        else:
            yes_pct = 0
        volume = m.get("volume", 0)
        category = m.get("category", m.get("event_ticker", ""))
        lines.append(f"  \"{title}\"\n    YES: {yes_pct:.0%} | Volume: {volume:,} | Category: {category}")
    return "\n".join(lines)


def _fmt_polymarket(markets: list[dict]) -> str:
    if not markets:
        return ""
    lines = ["## Live Polymarket Prediction Markets"]
    for m in markets[:10]:
        question = m.get("question", m.get("title", "?"))
        outcomes = m.get("outcomePrices", "")
        if isinstance(outcomes, str):
            try:
                outcomes = json.loads(outcomes)
            except (json.JSONDecodeError, TypeError):
                outcomes = []
        yes_price = float(outcomes[0]) if isinstance(outcomes, list) and outcomes else 0
        volume = m.get("volume", m.get("volumeNum", 0))
        try:
            vol_str = f"${float(volume):,.0f}"
        except (ValueError, TypeError):
            vol_str = str(volume)
        end_date = m.get("endDate", m.get("end_date_iso", ""))
        lines.append(
            f"  \"{question}\"\n    YES: {yes_price:.0%} | Volume: {vol_str} | Ends: {end_date[:10] if end_date else '?'}"
        )
    return "\n".join(lines)


def _fmt_reddit(posts: list[dict]) -> str:
    if not posts:
        return ""
    lines = ["## Reddit Sentiment (hot posts)"]
    sorted_posts = sorted(posts, key=lambda p: p.get("score", 0), reverse=True)
    for p in sorted_posts[:12]:
        sub = p.get("subreddit", "?")
        title = p.get("title", "?")[:80]
        score = p.get("score", 0)
        comments = p.get("num_comments", 0)
        lines.append(f"  r/{sub} [{score} pts, {comments} comments]: {title}")
    return "\n".join(lines)


def _fmt_rss(items: list[dict]) -> str:
    if not items:
        return ""
    lines = ["## Breaking News (RSS)"]
    for item in items[:10]:
        title = item.get("title", "?")
        source = item.get("source", "")
        lines.append(f"  - [{source}] {title}")
    return "\n".join(lines)


# ═══════════════════════════════════════════════════════════════════════════════
# DataFeed — Main Class
# ═══════════════════════════════════════════════════════════════════════════════


class DataFeed:
    """Manages all data sources for deepquant agents.

    Primary pipeline: PyAirbyte (Twelve Data connector -> DuckDB cache)
    Secondary: Direct API calls for Kalshi, Polymarket, Reddit, RSS

    Usage:
        feed = DataFeed()
        feed.refresh()
        context = feed.get_market_context()
    """

    def __init__(self):
        self.twelve_data_key = os.environ.get("TWELVE_DATA_API_KEY", "demo")
        self.cmc_key = os.environ.get("COINMARKETCAP_API_KEY", "")
        self.reddit_subs = ["polymarket", "kalshi", "wallstreetbets", "cryptocurrency", "economy"]
        self.rss_feeds = [
            "https://feeds.bbci.co.uk/news/business/rss.xml",
            "https://www.cnbc.com/id/100003114/device/rss/rss.html",
        ]

        # Airbyte-sourced data (DuckDB backed)
        self._ab_quotes: list[dict] = []
        self._ab_crypto: list[dict] = []
        self._ab_stocks: list[dict] = []

        # Direct API data
        self._kalshi: list[dict] = []
        self._polymarket: list[dict] = []
        self._reddit: list[dict] = []
        self._rss: list[dict] = []

        self._refresh_count = 0

    def refresh(self, console=None) -> dict[str, int]:
        """Pull fresh data from all sources."""
        start = time.time()
        self._refresh_count += 1
        counts = {}

        if console:
            console.print("[dim]  Refreshing market data...[/dim]")

        # ── Airbyte Pipeline: Twelve Data ──
        if _airbyte_available:
            if console:
                console.print("[dim]  Airbyte: syncing Twelve Data...[/dim]")
            ab_data = fetch_twelve_data(
                symbols="BTC/USD,ETH/USD,SPY,NVDA,AAPL,TSLA,QQQ,MSFT",
                api_key=self.twelve_data_key,
                streams=["quote", "crypto_currencies", "stocks"],
            )
            self._ab_quotes = ab_data.get("quote", [])
            self._ab_crypto = ab_data.get("crypto_currencies", [])
            self._ab_stocks = ab_data.get("stocks", [])
            counts["airbyte_quotes"] = len(self._ab_quotes)
            counts["airbyte_crypto"] = len(self._ab_crypto)
            counts["airbyte_stocks"] = len(self._ab_stocks)

            # CoinMarketCap (if key provided)
            if self.cmc_key:
                cmc_data = fetch_coinmarketcap(api_key=self.cmc_key)
                cmc_listings = cmc_data.get("listings", [])
                counts["airbyte_cmc"] = len(cmc_listings)
        else:
            if console:
                console.print("[yellow]  Airbyte not installed — pip install airbyte[/yellow]")

        # ── Direct APIs: Prediction Markets ──
        self._kalshi = _fetch_kalshi_markets(limit=15)
        counts["kalshi"] = len(self._kalshi)

        self._polymarket = _fetch_polymarket_markets(limit=15)
        counts["polymarket"] = len(self._polymarket)

        # ── Direct APIs: Sentiment & News ──
        self._reddit = _fetch_reddit_sentiment(self.reddit_subs)
        counts["reddit"] = len(self._reddit)

        self._rss = _fetch_rss_news(self.rss_feeds)
        counts["rss"] = len(self._rss)

        elapsed = time.time() - start
        total = sum(counts.values())
        if console:
            ab_count = counts.get("airbyte_quotes", 0) + counts.get("airbyte_crypto", 0) + counts.get("airbyte_stocks", 0)
            api_count = total - ab_count
            console.print(
                f"  [green]Data refreshed[/green] in {elapsed:.1f}s — "
                f"{total} items [Airbyte: {ab_count} | APIs: {api_count}]"
            )
        return counts

    # ── Context for Agent Injection ──────────────────────────────────────

    def get_market_context(self) -> str:
        """Full context for Market Scanner agents."""
        sections = [
            f"=== REAL-TIME MARKET DATA (refreshed {datetime.now().strftime('%H:%M:%S')}) ===\n",
            _fmt_kalshi(self._kalshi),
            _fmt_polymarket(self._polymarket),
            _fmt_airbyte_quotes(self._ab_quotes),
            _fmt_airbyte_crypto(self._ab_crypto),
            _fmt_rss(self._rss),
        ]
        return "\n\n".join(s for s in sections if s)

    def get_debate_context(self, market_question: str) -> str:
        """Context for debate agents on a specific market."""
        sections = [
            f"=== REAL-TIME DATA FOR: \"{market_question}\" ===\n",
            _fmt_airbyte_quotes(self._ab_quotes),
            _fmt_rss(self._rss),
        ]
        return "\n\n".join(s for s in sections if s)

    def get_sentiment_context(self) -> str:
        """Sentiment data for Sentiment Analyst agents."""
        sections = [
            f"=== REAL-TIME SENTIMENT DATA ===\n",
            _fmt_reddit(self._reddit),
            _fmt_rss(self._rss),
        ]
        return "\n\n".join(s for s in sections if s)

    def get_research_context(self) -> str:
        """Research context for Research Analyst / Judge."""
        sections = [
            f"=== REAL-TIME RESEARCH DATA ===\n",
            _fmt_airbyte_quotes(self._ab_quotes),
            _fmt_kalshi(self._kalshi),
            _fmt_polymarket(self._polymarket),
            _fmt_rss(self._rss),
        ]
        return "\n\n".join(s for s in sections if s)

    def get_prediction_markets(self) -> list[dict]:
        """Return parsed prediction markets for the trading loop."""
        markets = []
        for m in self._kalshi[:5]:
            title = m.get("title", m.get("ticker", ""))
            yes_price = m.get("yes_bid", m.get("last_price", 50))
            price_cents = int(yes_price * 100) if isinstance(yes_price, (int, float)) and yes_price <= 1 else int(yes_price) if isinstance(yes_price, (int, float)) else 50
            if title:
                markets.append({"question": title, "market_yes_price": max(1, min(99, price_cents)),
                                "category": m.get("category", "politics"), "source": "kalshi"})
        for m in self._polymarket[:5]:
            question = m.get("question", m.get("title", ""))
            outcomes = m.get("outcomePrices", "")
            if isinstance(outcomes, str):
                try:
                    outcomes = json.loads(outcomes)
                except (json.JSONDecodeError, TypeError):
                    outcomes = []
            price_cents = int(float(outcomes[0]) * 100) if isinstance(outcomes, list) and outcomes else 50
            if question:
                markets.append({"question": question, "market_yes_price": max(1, min(99, price_cents)),
                                "category": m.get("category", "general"), "source": "polymarket"})
        return markets[:6]

    def summary_str(self) -> str:
        parts = []
        if self._ab_quotes:
            parts.append(f"airbyte:{len(self._ab_quotes)} quotes")
        if self._kalshi:
            parts.append(f"kalshi:{len(self._kalshi)}")
        if self._polymarket:
            parts.append(f"poly:{len(self._polymarket)}")
        if self._reddit:
            parts.append(f"reddit:{len(self._reddit)}")
        if self._rss:
            parts.append(f"news:{len(self._rss)}")
        return " | ".join(parts) if parts else "no data"
