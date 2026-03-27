"""
Deep Quant — Kalshi Prediction Market Client
=============================================
Direct integration with the Kalshi API for real prediction market data.

Market data endpoints (markets, orderbook, trades) are PUBLIC — no auth needed.
Portfolio/order endpoints require RSA-PSS signing with your API key.

Credentials come from .env:
  KALSHI_API_KEY      — your API key ID
  KALSHI_PRIVATE_KEY  — RSA private key (PEM, newlines escaped as \\n)
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import time
from typing import Any

import requests

logger = logging.getLogger("deepquant.kalshi")

_API = "https://api.elections.kalshi.com/trade-api/v2"

_session = requests.Session()
_session.headers.update({"Accept": "application/json", "Content-Type": "application/json"})

# TTL cache
_cache: dict[str, tuple[float, Any]] = {}


def _cached_get(url: str, params: dict | None = None, ttl: int = 60) -> Any | None:
    key = f"{url}|{json.dumps(params or {}, sort_keys=True)}"
    hit = _cache.get(key)
    if hit and (time.time() - hit[0]) < ttl:
        return hit[1]
    try:
        r = _session.get(url, params=params, timeout=15)
        r.raise_for_status()
        data = r.json()
        _cache[key] = (time.time(), data)
        return data
    except Exception as exc:
        logger.warning("kalshi %s: %s", url, exc)
        return None


# ── Auth (only needed for portfolio/orders) ──────────────────────────────

def _load_private_key():
    """Load RSA private key from .env KALSHI_PRIVATE_KEY."""
    pem = os.environ.get("KALSHI_PRIVATE_KEY", "")
    if not pem:
        return None
    # Handle escaped newlines from .env
    pem = pem.replace("\\n", "\n")
    try:
        from cryptography.hazmat.primitives.serialization import load_pem_private_key
        return load_pem_private_key(pem.encode(), password=None)
    except ImportError:
        logger.warning("cryptography package not installed — Kalshi auth disabled")
        return None
    except Exception as exc:
        logger.warning("Failed to load Kalshi private key: %s", exc)
        return None


def _sign_request(method: str, path: str, timestamp_ms: int) -> str | None:
    """RSA-PSS SHA256 signature for Kalshi auth."""
    key = _load_private_key()
    if not key:
        return None
    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        message = f"{timestamp_ms}{method}{path}".encode()
        signature = key.sign(message, padding.PSS(
            mgf=padding.MGF1(hashes.SHA256()),
            salt_length=padding.PSS.MAX_LENGTH,
        ), hashes.SHA256())
        return base64.b64encode(signature).decode()
    except Exception as exc:
        logger.warning("Kalshi signing failed: %s", exc)
        return None


def _auth_headers(method: str, path: str) -> dict[str, str]:
    """Build auth headers for authenticated endpoints."""
    api_key = os.environ.get("KALSHI_API_KEY", "")
    if not api_key:
        return {}
    ts = int(time.time() * 1000)
    sig = _sign_request(method, path, ts)
    if not sig:
        return {}
    return {
        "KALSHI-ACCESS-KEY": api_key,
        "KALSHI-ACCESS-TIMESTAMP": str(ts),
        "KALSHI-ACCESS-SIGNATURE": sig,
    }


def _auth_get(path: str, params: dict | None = None) -> Any | None:
    """Authenticated GET request."""
    url = f"{_API}{path}"
    headers = _auth_headers("GET", path)
    if not headers:
        logger.warning("Kalshi auth not configured — skipping %s", path)
        return None
    try:
        r = _session.get(url, params=params, headers=headers, timeout=15)
        r.raise_for_status()
        return r.json()
    except Exception as exc:
        logger.warning("kalshi auth %s: %s", path, exc)
        return None


# ── Public endpoints (no auth needed) ────────────────────────────────────

def get_markets(
    status: str = "open",
    limit: int = 100,
    event_ticker: str | None = None,
    cursor: str | None = None,
) -> list[dict]:
    """List Kalshi markets. No auth required."""
    params: dict[str, Any] = {"limit": limit, "status": status}
    if event_ticker:
        params["event_ticker"] = event_ticker
    if cursor:
        params["cursor"] = cursor
    raw = _cached_get(f"{_API}/markets", params, ttl=60)
    if isinstance(raw, dict):
        return raw.get("markets", [])
    return []


def get_market(ticker: str) -> dict | None:
    """Get a single market by ticker. No auth required."""
    raw = _cached_get(f"{_API}/markets/{ticker}", ttl=60)
    if isinstance(raw, dict):
        return raw.get("market", raw)
    return None


def get_orderbook(ticker: str, depth: int = 10) -> dict | None:
    """Get orderbook for a market. No auth required."""
    raw = _cached_get(f"{_API}/markets/{ticker}/orderbook", {"depth": depth}, ttl=30)
    return raw if isinstance(raw, dict) else None


def get_events(
    status: str = "open",
    limit: int = 50,
    cursor: str | None = None,
) -> list[dict]:
    """List Kalshi events. No auth required."""
    params: dict[str, Any] = {"limit": limit, "status": status}
    if cursor:
        params["cursor"] = cursor
    raw = _cached_get(f"{_API}/events", params, ttl=120)
    if isinstance(raw, dict):
        return raw.get("events", [])
    return []


def get_trades(ticker: str | None = None, limit: int = 50) -> list[dict]:
    """Get recent trades. No auth required."""
    params: dict[str, Any] = {"limit": limit}
    if ticker:
        params["ticker"] = ticker
    raw = _cached_get(f"{_API}/trades", params, ttl=30)
    if isinstance(raw, dict):
        return raw.get("trades", [])
    return []


# ── Authenticated endpoints ──────────────────────────────────────────────

def get_balance() -> dict | None:
    """Get account balance. Requires auth."""
    return _auth_get("/portfolio/balance")


def get_positions() -> list[dict]:
    """Get open positions. Requires auth."""
    raw = _auth_get("/portfolio/positions")
    if isinstance(raw, dict):
        return raw.get("market_positions", [])
    return []


def place_order(
    ticker: str,
    side: str,
    action: str = "buy",
    count: int = 1,
    yes_price_cents: int | None = None,
) -> dict | None:
    """
    Place an order on Kalshi. Requires auth.

    Args:
        ticker: Market ticker (e.g. "KXBTC-25MAR28-100000")
        side: "yes" or "no"
        action: "buy" or "sell"
        count: Number of contracts
        yes_price_cents: Limit price in cents (1-99). None = market order.
    """
    api_key = os.environ.get("KALSHI_API_KEY", "")
    if not api_key:
        logger.warning("KALSHI_API_KEY not set — cannot place orders")
        return None

    path = "/portfolio/orders"
    ts = int(time.time() * 1000)
    sig = _sign_request("POST", path, ts)
    if not sig:
        return None

    body: dict[str, Any] = {
        "ticker": ticker,
        "side": side,
        "action": action,
        "count": count,
        "type": "limit" if yes_price_cents else "market",
    }
    if yes_price_cents:
        body["yes_price"] = yes_price_cents

    try:
        r = _session.post(
            f"{_API}{path}",
            json=body,
            headers={
                "KALSHI-ACCESS-KEY": api_key,
                "KALSHI-ACCESS-TIMESTAMP": str(ts),
                "KALSHI-ACCESS-SIGNATURE": sig,
            },
            timeout=15,
        )
        r.raise_for_status()
        return r.json()
    except Exception as exc:
        logger.warning("Kalshi order failed: %s", exc)
        return None


# ── Context builder for agents ───────────────────────────────────────────

def context_kalshi_markets(limit: int = 20) -> str:
    """Build context string of live Kalshi markets for agents."""
    markets = get_markets(limit=limit)
    if not markets:
        return "(Kalshi markets unavailable)"

    parts = ["=== LIVE KALSHI MARKETS ==="]
    for m in markets:
        ticker = m.get("ticker", "?")
        title = m.get("title", m.get("yes_sub_title", "?"))
        yes_bid = m.get("yes_bid_dollars", "?")
        yes_ask = m.get("yes_ask_dollars", "?")
        last = m.get("last_price_dollars", "?")
        vol = m.get("volume_fp", m.get("volume_24h_fp", "?"))
        liq = m.get("liquidity_dollars", "?")
        parts.append(f"  [{ticker}] {title}")
        parts.append(f"    Last: {last}  Bid/Ask: {yes_bid}/{yes_ask}  Vol: {vol}  Liq: ${liq}")

    return "\n".join(parts)
