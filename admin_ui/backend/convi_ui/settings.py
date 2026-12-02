# Developed By Ernest Manamela
"""Environment-driven settings for the Convi-Flow Admin UI backend.

The backend is fail-closed: it refuses to start without the operator admin
credentials, and it only binds a non-loopback address when remote exposure is
explicitly enabled. Secrets stay in environment variables; nothing here is
written to disk.
"""

from __future__ import annotations

import ipaddress
import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 3003
DEFAULT_ADMIN_API_URL = "http://127.0.0.1:8090"
DEFAULT_SESSION_MAX_AGE_SEC = 12 * 60 * 60
MIN_SESSION_MAX_AGE_SEC = 5 * 60
MAX_SESSION_MAX_AGE_SEC = 7 * 24 * 60 * 60
DEFAULT_REQUEST_TIMEOUT_SEC = 5.0

_REPO_ROOT = Path(__file__).resolve().parents[3]


class UiConfigError(RuntimeError):
    """The Admin UI backend cannot start safely with the supplied settings."""


def is_loopback(host: str) -> bool:
    """Return True when *host* is a loopback name or address."""
    value = (host or "").strip().lower()
    if value in {"", "localhost"}:
        return True
    if value.startswith("[") and value.endswith("]"):
        value = value[1:-1]
    try:
        return ipaddress.ip_address(value).is_loopback
    except ValueError:
        return False


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _bounded_int(value: str | None, default: int, low: int, high: int) -> int:
    if value is None or value.strip() == "":
        return default
    try:
        parsed = int(value)
    except ValueError as exc:
        raise UiConfigError("Expected an integer setting") from exc
    if parsed < low or parsed > high:
        raise UiConfigError(f"Setting must be between {low} and {high}")
    return parsed


def _float(value: str | None, default: float, low: float, high: float) -> float:
    if value is None or value.strip() == "":
        return default
    try:
        parsed = float(value)
    except ValueError as exc:
        raise UiConfigError("Expected a numeric setting") from exc
    if parsed < low or parsed > high:
        raise UiConfigError(f"Setting must be between {low} and {high}")
    return parsed


@dataclass(frozen=True)
class UiSettings:
    """Validated runtime settings for the Admin UI backend."""

    admin_user: str
    admin_password: str
    admin_api_url: str
    config_path: Path
    frontend_dist: Path
    session_secret: str
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    secure_cookie: bool = False
    allow_remote: bool = False
    session_max_age_sec: int = DEFAULT_SESSION_MAX_AGE_SEC
    request_timeout_sec: float = DEFAULT_REQUEST_TIMEOUT_SEC

    @property
    def loopback_only(self) -> bool:
        return is_loopback(self.host)

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "UiSettings":
        source = os.environ if env is None else env

        admin_user = (source.get("CONVIFLOW_ADMIN_USER") or "").strip()
        admin_password = source.get("CONVIFLOW_ADMIN_PASSWORD") or ""
        if not admin_user or not admin_password:
            raise UiConfigError(
                "CONVIFLOW_ADMIN_USER and CONVIFLOW_ADMIN_PASSWORD must both be "
                "provisioned before the Admin UI backend can start"
            )

        host = (source.get("CONVIFLOW_UI_HOST") or DEFAULT_HOST).strip() or DEFAULT_HOST
        port = _bounded_int(source.get("CONVIFLOW_UI_PORT"), DEFAULT_PORT, 1, 65535)
        allow_remote = _bool(source.get("CONVIFLOW_UI_ALLOW_REMOTE"))
        if not is_loopback(host) and not allow_remote:
            raise UiConfigError(
                "Refusing to bind a non-loopback Admin UI address without "
                "CONVIFLOW_UI_ALLOW_REMOTE=1 and a reviewed authenticated proxy"
            )

        admin_api_url = (
            source.get("CONVIFLOW_ADMIN_API_URL") or DEFAULT_ADMIN_API_URL
        ).strip().rstrip("/")
        parsed = urlparse(admin_api_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise UiConfigError("CONVIFLOW_ADMIN_API_URL must be an http(s) URL")

        config_path = Path(
            source.get("CONVIFLOW_CONFIG_PATH")
            or (_REPO_ROOT / "config" / "convi-flow.local.yaml")
        ).expanduser()
        frontend_dist = Path(
            source.get("CONVIFLOW_UI_FRONTEND_DIST")
            or (_REPO_ROOT / "admin_ui" / "frontend" / "dist")
        ).expanduser()

        session_secret = (source.get("CONVIFLOW_UI_SESSION_SECRET") or "").strip()
        if not session_secret:
            session_secret = secrets.token_urlsafe(48)

        session_max_age_sec = _bounded_int(
            source.get("CONVIFLOW_UI_SESSION_MAX_AGE_SEC"),
            DEFAULT_SESSION_MAX_AGE_SEC,
            MIN_SESSION_MAX_AGE_SEC,
            MAX_SESSION_MAX_AGE_SEC,
        )
        request_timeout_sec = _float(
            source.get("CONVIFLOW_UI_REQUEST_TIMEOUT_SEC"),
            DEFAULT_REQUEST_TIMEOUT_SEC,
            0.5,
            30.0,
        )

        return cls(
            admin_user=admin_user,
            admin_password=admin_password,
            admin_api_url=admin_api_url,
            config_path=config_path,
            frontend_dist=frontend_dist,
            session_secret=session_secret,
            host=host,
            port=port,
            secure_cookie=_bool(source.get("CONVIFLOW_UI_SECURE_COOKIE")),
            allow_remote=allow_remote,
            session_max_age_sec=session_max_age_sec,
            request_timeout_sec=request_timeout_sec,
        )
