"""
Deep Quant — Auth0 Client Credentials Flow
============================================
M2M authentication via Auth0. No browser needed.
POST client_id + client_secret → get access_token.
Token cached at ~/.deepquant/auth.json.

Auth0 endpoints configured:
  Token:      POST https://{domain}/oauth/token
  JWKS:       GET  https://{domain}/.well-known/jwks.json
  Management: GET  https://{domain}/api/v2/  (admin only)
  Account:    GET  https://{domain}/me/
  Custom API: https://api.tradin.com/  (audience)
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, asdict
from pathlib import Path

import requests

from rich.console import Console
from rich.panel import Panel
from rich import box

# ── Auth0 config (read from env, with defaults from tenant) ──────────────

def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


def _domain() -> str:
    return _env("AUTH0_DOMAIN", "dev-7ycj1wch5vjx01fa.us.auth0.com")


def _m2m_client_id() -> str:
    return _env("AUTH0_M2M_CLIENT_ID", "lFbeRyxv36V3dUbcChXBLwOC9kUbF7go")


def _audience() -> str:
    return _env("AUTH0_AUDIENCE", "https://api.tradin.com")


def _jwks_url() -> str:
    return _env("AUTH0_JWKS_URL", f"https://{_domain()}/.well-known/jwks.json")


def _management_api() -> str:
    return _env("AUTH0_MANAGEMENT_API", f"https://{_domain()}/api/v2/")


def _account_api() -> str:
    return _env("AUTH0_ACCOUNT_API", f"https://{_domain()}/me/")


_TOKEN_DIR = Path.home() / ".deepquant"
_TOKEN_PATH = _TOKEN_DIR / "auth.json"

console = Console()


@dataclass
class UserProfile:
    user_id: str
    email: str
    name: str
    picture: str = ""


# ── Token cache ──────────────────────────────────────────────────────────

def _save_cache(data: dict) -> None:
    _TOKEN_DIR.mkdir(parents=True, exist_ok=True)
    _TOKEN_PATH.write_text(json.dumps(data, indent=2))


def _load_cache() -> dict | None:
    if _TOKEN_PATH.exists():
        try:
            return json.loads(_TOKEN_PATH.read_text())
        except (json.JSONDecodeError, OSError):
            return None
    return None


# ── Client Credentials Flow ──────────────────────────────────────────────

def _get_client_secret() -> str:
    """Read AUTH0_CLIENT_SECRET from environment."""
    secret = _env("AUTH0_CLIENT_SECRET")
    if not secret:
        console.print(
            "[bold red]ERROR:[/bold red] AUTH0_CLIENT_SECRET not set.\n"
            "Add it to your .env file (get it from Auth0 Dashboard > Applications > M2M App > Settings)."
        )
        raise SystemExit(1)
    return secret


def login() -> UserProfile:
    """Authenticate via Auth0 Client Credentials (M2M). No browser needed."""
    console.print()
    console.print("[bold cyan]Authenticating with Auth0...[/bold cyan]")

    secret = _get_client_secret()
    domain = _domain()
    client_id = _m2m_client_id()
    audience = _audience()

    resp = requests.post(
        f"https://{domain}/oauth/token",
        json={
            "client_id": client_id,
            "client_secret": secret,
            "audience": audience,
            "grant_type": "client_credentials",
        },
        headers={"Content-Type": "application/json"},
        timeout=15,
    )

    if resp.status_code != 200:
        error = resp.json().get("error_description", resp.text)
        console.print(f"[bold red]Auth failed:[/bold red] {error}")
        raise SystemExit(1)

    body = resp.json()
    access_token = body["access_token"]
    expires_in = body.get("expires_in", 86400)

    # M2M tokens don't carry user identity — set from local config
    profile = _load_or_create_profile()

    _save_cache({
        "access_token": access_token,
        "expires_at": time.time() + expires_in,
        "profile": asdict(profile),
        "auth0": {
            "domain": domain,
            "audience": audience,
            "jwks_url": _jwks_url(),
            "management_api": _management_api(),
            "account_api": _account_api(),
        },
    })

    console.print(Panel(
        f"[bold green]Authenticated[/bold green]\n\n"
        f"  Trader:  [bold bright_white]{profile.name}[/bold bright_white]\n"
        f"  Email:   [dim]{profile.email}[/dim]\n"
        f"  API:     [dim]{audience}[/dim]\n"
        f"  Token:   [dim]valid for {expires_in // 3600}h {(expires_in % 3600) // 60}m[/dim]",
        title="[bold] Auth0 [/]",
        border_style="green",
        box=box.ROUNDED,
        padding=(1, 2),
    ))
    return profile


def _load_or_create_profile() -> UserProfile:
    """Load user profile from cache, or prompt for name/email on first run."""
    cache = _load_cache()
    if cache and cache.get("profile", {}).get("user_id", "").startswith("m2m|"):
        return UserProfile(**cache["profile"])

    # First run — ask for trader identity
    console.print()
    console.print("[bold cyan]First time setup — tell us who you are:[/bold cyan]")
    name = console.input("  [bold cyan]Your trader name>[/bold cyan] ").strip()
    email = console.input("  [bold cyan]Your email>[/bold cyan] ").strip()

    if not name:
        name = "Trader"
    if not email:
        email = "trader@deepquant.local"

    return UserProfile(
        user_id=f"m2m|{_m2m_client_id()[:8]}",
        email=email,
        name=name,
    )


def get_current_user() -> UserProfile | None:
    """Get current user from cached token. Returns None if expired or missing."""
    cache = _load_cache()
    if not cache:
        return None

    expires_at = cache.get("expires_at", 0)
    profile_data = cache.get("profile", {})

    if time.time() < expires_at and profile_data.get("user_id"):
        return UserProfile(**profile_data)

    return None


def get_access_token() -> str | None:
    """Get the cached access token for API calls. Returns None if expired."""
    cache = _load_cache()
    if not cache:
        return None
    if time.time() >= cache.get("expires_at", 0):
        return None
    return cache.get("access_token")


def get_auth0_endpoints() -> dict:
    """Return all Auth0 endpoint URLs."""
    return {
        "token": f"https://{_domain()}/oauth/token",
        "jwks": _jwks_url(),
        "management_api": _management_api(),
        "account_api": _account_api(),
        "audience": _audience(),
    }


def ensure_authenticated() -> UserProfile:
    """Get current user or trigger login flow."""
    user = get_current_user()
    if user:
        console.print(f"[dim]Authenticated as {user.name}[/dim]")
        return user
    return login()


def logout() -> None:
    """Clear cached tokens and profile."""
    if _TOKEN_PATH.exists():
        _TOKEN_PATH.unlink()
    console.print("[dim]Logged out. Token and profile cleared.[/dim]")


def demo_user() -> UserProfile:
    """Return a fake profile for --no-auth mode."""
    return UserProfile(
        user_id="demo|local",
        email="demo@deepquant.local",
        name="Demo Trader",
    )
