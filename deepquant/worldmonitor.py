"""
Deep Quant — WorldMonitor Live Data Bridge
===========================================
Pulls real-time data from the local WorldMonitor instance (localhost:3000)
running inside the project at ./worldmonitor/.

Start WorldMonitor first:  cd worldmonitor && vercel dev

Data sources accessed:
  - Prediction markets (Polymarket + Kalshi)
  - Stock / crypto / commodity quotes
  - Macro regime signals (7-signal composite)
  - News digests (435+ feeds)
  - GDELT article search
  - Cross-source intelligence signals
  - Economic forecasts
  - Conflict events (ACLED/UCDP)
  - Supply chain (shipping, chokepoints)
  - Risk scores
  - Market implications
  - Fear & Greed index
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

import requests

logger = logging.getLogger("deepquant.worldmonitor")

# WorldMonitor runs locally inside this project on port 3000
_BASE = "http://localhost:3000"

_session = requests.Session()
_session.headers.update({"Accept": "application/json", "User-Agent": "DeepQuant/0.1"})

# Simple TTL cache so we don't hammer the local server every layer
_cache: dict[str, tuple[float, Any]] = {}


def _get(path: str, params: dict | None = None, ttl: int = 120) -> Any | None:
    key = f"{path}|{json.dumps(params or {}, sort_keys=True)}"
    hit = _cache.get(key)
    if hit and (time.time() - hit[0]) < ttl:
        return hit[1]
    try:
        r = _session.get(f"{_BASE}{path}", params=params, timeout=15)
        r.raise_for_status()
        data = r.json()
        _cache[key] = (time.time(), data)
        return data
    except Exception as exc:
        logger.warning("worldmonitor %s: %s", path, exc)
        return None


# ── Data fetchers ─────────────────────────────────────────────────────────

def bootstrap(tier: str = "fast") -> dict:
    raw = _get("/api/bootstrap", {"tier": tier}, ttl=60)
    return raw.get("data", raw) if isinstance(raw, dict) else {}


def prediction_markets(category: str | None = None) -> list[dict]:
    p: dict[str, str] = {}
    if category:
        p["category"] = category
    raw = _get("/api/prediction/v1/list-prediction-markets", p, ttl=120)
    return raw.get("markets", []) if isinstance(raw, dict) else []


def market_quotes(symbols: list[str] | None = None) -> list[dict]:
    p = {"symbols": ",".join(symbols)} if symbols else {}
    raw = _get("/api/market/v1/list-market-quotes", p, ttl=300)
    return raw.get("quotes", []) if isinstance(raw, dict) else []


def crypto_quotes() -> list[dict]:
    raw = _get("/api/market/v1/list-crypto-quotes", ttl=300)
    return raw.get("quotes", []) if isinstance(raw, dict) else []


def commodity_quotes() -> list[dict]:
    raw = _get("/api/market/v1/list-commodity-quotes", ttl=300)
    return raw.get("quotes", []) if isinstance(raw, dict) else []


def fear_greed() -> dict:
    raw = _get("/api/market/v1/get-fear-greed-index", ttl=600)
    if not isinstance(raw, dict):
        return {}
    # Normalize field names — WM returns compositeScore/compositeLabel
    if "compositeScore" in raw and "value" not in raw:
        raw["value"] = raw["compositeScore"]
        raw["label"] = raw.get("compositeLabel", "")
    return raw


def macro_signals() -> dict:
    raw = _get("/api/economic/v1/get-macro-signals", ttl=300)
    return raw if isinstance(raw, dict) else {}


def economic_calendar() -> dict:
    raw = _get("/api/economic/v1/get-economic-calendar", ttl=600)
    return raw if isinstance(raw, dict) else {}


def risk_scores() -> dict:
    raw = _get("/api/intelligence/v1/get-risk-scores", ttl=300)
    return raw if isinstance(raw, dict) else {}


def search_news(query: str, max_records: int = 10) -> list[dict]:
    raw = _get(
        "/api/intelligence/v1/search-gdelt-documents",
        {"query": query, "maxRecords": max_records},
        ttl=300,
    )
    if isinstance(raw, dict):
        return raw.get("articles", raw.get("documents", []))
    return []


def cross_source_signals() -> list[dict]:
    raw = _get("/api/intelligence/v1/list-cross-source-signals", ttl=300)
    return raw.get("signals", []) if isinstance(raw, dict) else []


def news_digest(variant: str = "finance") -> dict:
    raw = _get("/api/news/v1/list-feed-digest", {"variant": variant}, ttl=600)
    return raw if isinstance(raw, dict) else {}


def forecasts(domain: str | None = None) -> list[dict]:
    p = {"domain": domain} if domain else {}
    raw = _get("/api/forecast/v1/get-forecasts", p, ttl=300)
    return raw.get("forecasts", []) if isinstance(raw, dict) else []


def conflict_events(country: str | None = None) -> list[dict]:
    p = {"country": country} if country else {}
    raw = _get("/api/conflict/v1/list-acled-events", p, ttl=900)
    return raw.get("events", []) if isinstance(raw, dict) else []


def shipping_rates() -> dict:
    raw = _get("/api/supply-chain/v1/get-shipping-rates", ttl=600)
    return raw if isinstance(raw, dict) else {}


def chokepoint_status() -> dict:
    raw = _get("/api/supply-chain/v1/get-chokepoint-status", ttl=300)
    return raw if isinstance(raw, dict) else {}


def market_implications() -> list[dict]:
    raw = _get("/api/intelligence/v1/list-market-implications", ttl=300)
    return raw.get("cards", []) if isinstance(raw, dict) else []


# ── Context builders — formatted text for agents ─────────────────────────

def _j(data: Any, n: int = 2000) -> str:
    s = json.dumps(data, indent=1, default=str)
    return s[:n] + "\n..." if len(s) > n else s


def context_market_scan(goal: str = "", sectors: list[str] | None = None) -> str:
    parts: list[str] = []

    markets = prediction_markets()
    if markets:
        parts.append("=== LIVE PREDICTION MARKETS (Polymarket / Kalshi) ===")
        for m in markets[:20]:
            yp = m.get("yes_price", m.get("yesPrice", "?"))
            vol = m.get("volume", "?")
            src = m.get("source", "")
            parts.append(f"  {m.get('title','?')}")
            parts.append(f"    YES: {yp}  |  Vol: ${vol}  |  {src}  |  {m.get('category','')}")

    ms = macro_signals()
    if ms:
        parts.append(f"\n=== MACRO REGIME: {ms.get('verdict','?')} ===")
        parts.append(f"Bullish: {ms.get('bullishCount','?')}/{ms.get('totalCount','?')}")
        for k, v in (ms.get("signals") or {}).items():
            parts.append(f"  {k}: {v.get('status', v) if isinstance(v, dict) else v}")

    fg = fear_greed()
    if fg:
        parts.append(f"\nFear & Greed: {fg.get('value','?')} ({fg.get('label', fg.get('status','?'))})")

    return "\n".join(parts) or "(worldmonitor data unavailable — is it running on :3000?)"


def context_technical(tickers: list[str]) -> str:
    parts: list[str] = []
    if tickers:
        q = market_quotes(tickers)
        if q:
            parts.append("=== LIVE QUOTES ===")
            for x in q:
                parts.append(f"  {x.get('symbol','?')}: ${x.get('price','?')}  chg: {x.get('change','?')}%")
    cq = crypto_quotes()
    if cq:
        parts.append("\n=== LIVE CRYPTO ===")
        for c in cq[:12]:
            parts.append(f"  {c.get('symbol','?')}: ${c.get('price','?')}  24h: {c.get('change','?')}%")
    return "\n".join(parts) or "(price data unavailable)"


def context_sentiment(tickers: list[str]) -> str:
    parts: list[str] = []
    nd = news_digest("finance")
    if nd:
        cats = nd.get("categories", {})
        parts.append("=== LIVE NEWS (finance) ===")
        for cat, data in list(cats.items())[:6]:
            items = data.get("items", data.get("bucket", [])) if isinstance(data, dict) else []
            if items:
                parts.append(f"\n[{cat.upper()}]")
                for i in items[:4]:
                    parts.append(f"  * {i.get('title','?')}")
    for tkr in (tickers or [])[:3]:
        articles = search_news(tkr, 5)
        if articles:
            parts.append(f"\n=== NEWS: {tkr} ===")
            for a in articles:
                parts.append(f"  * {a.get('title','?')}  [{a.get('source', a.get('domain',''))}]")
    return "\n".join(parts) or "(news unavailable)"


def context_fundamental(tickers: list[str]) -> str:
    parts: list[str] = []
    cq = commodity_quotes()
    if cq:
        parts.append("=== LIVE COMMODITIES ===")
        for c in cq[:12]:
            parts.append(f"  {c.get('symbol','?')} ({c.get('name','')}): ${c.get('price','?')}  {c.get('change','?')}%")
    if tickers:
        q = market_quotes(tickers)
        if q:
            parts.append("\n=== LIVE EQUITIES ===")
            for x in q:
                parts.append(f"  {x.get('symbol','?')}: ${x.get('price','?')}  {x.get('change','?')}%")
    return "\n".join(parts) or "(fundamental data unavailable)"


def context_macro() -> str:
    parts: list[str] = []
    ms = macro_signals()
    if ms:
        parts.append("=== MACRO REGIME (LIVE) ===")
        parts.append(f"Verdict: {ms.get('verdict','?')}  Bullish: {ms.get('bullishCount','?')}/{ms.get('totalCount','?')}")
        for k, v in (ms.get("signals") or {}).items():
            if isinstance(v, dict):
                extras = {x: y for x, y in v.items() if x not in ("status", "sparkline", "history")}
                parts.append(f"  {k}: {v.get('status','?')}  {extras if extras else ''}")
            else:
                parts.append(f"  {k}: {v}")
    cal = economic_calendar()
    if cal:
        evts = cal.get("events", [])
        if evts:
            parts.append("\n=== ECONOMIC CALENDAR ===")
            for e in evts[:10]:
                parts.append(f"  {e.get('date','')}  {e.get('event','')}  impact: {e.get('impact','?')}")
    fc = forecasts("economic")
    if fc:
        parts.append("\n=== FORECASTS ===")
        for f in fc[:8]:
            parts.append(f"  {f.get('title','')} — prob: {f.get('probability','?')}  conf: {f.get('confidence','?')}")
    impl = market_implications()
    if impl:
        parts.append("\n=== MARKET IMPLICATIONS ===")
        for c in impl[:8]:
            parts.append(f"  {c.get('ticker','?')} {c.get('direction','?')} ({c.get('timeframe','')}) — {c.get('narrative','')[:100]}")
    return "\n".join(parts) or "(macro data unavailable)"


def context_risk() -> str:
    parts: list[str] = []
    rs = risk_scores()
    if rs:
        parts.append("=== GLOBAL RISK SCORES (LIVE) ===")
        parts.append(_j(rs, 1500))
    sigs = cross_source_signals()
    if sigs:
        parts.append(f"\n=== CROSS-SOURCE SIGNALS ({len(sigs)}) ===")
        for s in sigs[:8]:
            parts.append(f"  [{s.get('severity','?')}] {s.get('summary','?')} — {s.get('theater','')}")
    evts = conflict_events()
    if evts:
        parts.append(f"\n=== CONFLICTS ({len(evts)} events) ===")
        for e in evts[:8]:
            parts.append(f"  {e.get('country','?')} | {e.get('event_type','?')} | {e.get('date','')}")
    sr = shipping_rates()
    if sr:
        indices = sr.get("indices", [])
        if indices:
            parts.append("\n=== SHIPPING ===")
            for i in indices[:6]:
                parts.append(f"  {i.get('name','?')}: {i.get('value','?')}")
    cp = chokepoint_status()
    if cp:
        cps = cp.get("chokepoints", [])
        if cps:
            parts.append("\n=== CHOKEPOINTS ===")
            for c in cps:
                parts.append(f"  {c.get('name','?')}: {c.get('status', c.get('threatLevel','?'))}")
    return "\n".join(parts) or "(risk data unavailable)"


def context_execution(tickers: list[str]) -> str:
    parts: list[str] = []
    if tickers:
        q = market_quotes(tickers)
        if q:
            parts.append("=== CURRENT PRICES ===")
            for x in q:
                parts.append(f"  {x.get('symbol','?')}: ${x.get('price','?')}")
    markets = prediction_markets()
    if markets:
        parts.append("\n=== PREDICTION MARKET PRICES ===")
        for m in markets[:15]:
            yp = m.get("yes_price", m.get("yesPrice", "?"))
            parts.append(f"  {m.get('title','?')[:70]}: YES @ {yp}")
    return "\n".join(parts) or "(price data unavailable)"
