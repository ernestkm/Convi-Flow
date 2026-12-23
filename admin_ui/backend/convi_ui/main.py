# Developed By Ernest Manamela
"""FastAPI application factory for the Convi-Flow Admin UI backend.

Responsibilities:

* serve the built operator console with an SPA fallback;
* authenticate the operator with a signed session cookie backed by the same
  admin credentials as the engine admin API;
* proxy the allowlisted admin API routes, injecting server-side credentials;
* own the read-write configuration file, validating through the engine before
  an atomic write and an explicit restart.
"""

from __future__ import annotations

import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from .auth import LoginThrottle, SessionManager, SESSION_COOKIE, credentials_match
from .config_store import ConfigStore, ConfigStoreError, MAX_CONFIG_BYTES
from .engine import AdminApiClient, EngineUnavailable
from .settings import UiSettings

LOGGER = logging.getLogger("convi_ui")

# Match the engine's bounded request body so the proxy cannot amplify.
MAX_REQUEST_BODY_BYTES = MAX_CONFIG_BYTES

PROXY_GET_PATHS = frozenset(
    {
        "/admin/health",
        "/admin/status",
        "/admin/logs",
        "/admin/config",
        "/admin/calls",
        "/admin/tool-calls",
        "/admin/tool-calls/summary",
        "/admin/tools",
        "/admin/agents",
    }
)
PROXY_POST_PATHS = frozenset({"/admin/config/validate", "/admin/restart", "/admin/agents"})
CALL_HISTORY_PATH_RE = re.compile(
    r"^/admin/calls/(?:summary|"
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})$"
)
AGENT_PATH_RE = re.compile(r"^/admin/agents/[a-z0-9](?:[a-z0-9_-]{0,62}[a-z0-9])?$")


def _proxy_allowed(method: str, target: str) -> bool:
    """Allowlist exact admin routes plus bounded per-resource lookups."""
    if method == "GET":
        return (
            target in PROXY_GET_PATHS
            or bool(CALL_HISTORY_PATH_RE.fullmatch(target))
            or bool(AGENT_PATH_RE.fullmatch(target))
        )
    if method == "POST":
        return target in PROXY_POST_PATHS
    if method in {"PATCH", "DELETE"}:
        return bool(AGENT_PATH_RE.fullmatch(target))
    return False

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    # The console is a self-contained SPA: no external origins are loaded, so
    # the policy is strict. Styles allow 'unsafe-inline' because React writes
    # style attributes at runtime.
    "Content-Security-Policy": (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "font-src 'self'; "
        "connect-src 'self'; "
        "object-src 'none'; "
        "base-uri 'none'; "
        "frame-ancestors 'none'; "
        "form-action 'self'"
    ),
}

MISSING_FRONTEND_HTML = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Convi-Flow Admin</title></head>
<body>
<h1>Convi-Flow Admin</h1>
<p>The operator console has not been built. Run the frontend build, then
reload this page.</p>
</body>
</html>
"""


class LoginPayload(BaseModel):
    username: str = Field(default="", max_length=512)
    password: str = Field(default="", max_length=512)


class ConfigApplyPayload(BaseModel):
    # Bounded before the payload is forwarded to the engine, which enforces the
    # same cap on its side.
    yaml: str = Field(min_length=1, max_length=MAX_CONFIG_BYTES)


def _client_key(request: Request) -> str:
    client = request.client
    return client.host if client and client.host else "unknown"


def _session_user(request: Request) -> str | None:
    sessions: SessionManager = request.app.state.sessions
    return sessions.verify(request.cookies.get(SESSION_COOKIE))


def _require_user(request: Request) -> str:
    user = _session_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user


def _engine(request: Request) -> AdminApiClient:
    return request.app.state.engine


def _config_store(request: Request) -> ConfigStore:
    return request.app.state.config_store


def _resolve_static(dist: Path, relative: str) -> Path | None:
    """Resolve a static candidate without escaping the distribution root."""
    root = dist.resolve()
    try:
        candidate = (root / relative).resolve()
    except (OSError, RuntimeError):
        return None
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def create_app(
    settings: UiSettings | None = None,
    *,
    engine: AdminApiClient | None = None,
    config_store: ConfigStore | None = None,
    sessions: SessionManager | None = None,
    throttle: LoginThrottle | None = None,
) -> FastAPI:
    """Build the application. Settings come from the environment when omitted."""
    resolved = settings if settings is not None else UiSettings.from_env()
    frontend_dist = Path(resolved.frontend_dist)
    store = config_store or ConfigStore(resolved.config_path)
    session_manager = sessions or SessionManager(
        resolved.session_secret,
        resolved.session_max_age_sec,
        secure=resolved.secure_cookie,
    )
    login_throttle = throttle or LoginThrottle()

    owns_engine = engine is None
    if engine is None:
        engine = AdminApiClient(
            resolved.admin_api_url,
            resolved.admin_user,
            resolved.admin_password,
            timeout=resolved.request_timeout_sec,
        )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if owns_engine:
                await engine.aclose()

    app = FastAPI(
        title="Convi-Flow Admin UI",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.settings = resolved
    app.state.engine = engine
    app.state.config_store = store
    app.state.sessions = session_manager
    app.state.throttle = login_throttle
    app.state.frontend_dist = frontend_dist

    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if request.url.path.startswith(("/admin", "/auth")):
            response.headers["Cache-Control"] = "no-store"
        return response

    # -- authentication ---------------------------------------------------

    @app.post("/auth/login")
    async def login(payload: LoginPayload, request: Request) -> Response:
        key = _client_key(request)
        retry_after = login_throttle.retry_after(key)
        if retry_after:
            return JSONResponse(
                {"error": "Too many failed sign-in attempts. Try again later."},
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )
        if not credentials_match(
            payload.username,
            payload.password,
            resolved.admin_user,
            resolved.admin_password,
        ):
            login_throttle.record_failure(key)
            LOGGER.warning("Admin UI sign-in failed for client %s", key)
            raise HTTPException(status_code=401, detail="Invalid username or password")
        login_throttle.record_success(key)
        token = session_manager.issue(payload.username)
        response = JSONResponse({"user": payload.username})
        response.set_cookie(value=token, **session_manager.cookie_settings())
        LOGGER.info("Admin UI sign-in succeeded for client %s", key)
        return response

    @app.post("/auth/logout")
    async def logout(request: Request) -> Response:
        response = JSONResponse({"status": "ok"})
        response.delete_cookie(
            session_manager.cookie_name,
            path="/",
            secure=session_manager.secure,
            httponly=True,
            samesite="lax",
        )
        if _session_user(request) is not None:
            LOGGER.info("Admin UI sign-out for client %s", _client_key(request))
        return response

    @app.get("/auth/session")
    async def session(request: Request) -> Response:
        user = _session_user(request)
        if user is None:
            return JSONResponse({"authenticated": False}, status_code=401)
        return JSONResponse({"authenticated": True, "user": user})

    # -- configuration file (owned by this backend, not the engine) --------

    @app.get("/admin/config/file")
    async def read_config_file(request: Request) -> Response:
        _require_user(request)
        try:
            content = store.read()
        except ConfigStoreError as exc:
            message = str(exc)
            status = 404 if not store.exists else 500
            raise HTTPException(status_code=status, detail=message) from exc
        return JSONResponse(
            {
                "path": str(store.path),
                "writable": store.writable(),
                "content": content,
            }
        )

    @app.post("/admin/config/apply")
    async def apply_config(payload: ConfigApplyPayload, request: Request) -> Response:
        _require_user(request)
        try:
            validation = await engine.request(
                "POST", "/admin/config/validate", json={"yaml": payload.yaml}
            )
        except EngineUnavailable as exc:
            raise HTTPException(
                status_code=503, detail="The engine admin API is unreachable"
            ) from exc
        if validation.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail="The engine rejected the validation request",
            )
        result = _json_or_error(validation)
        if not result.get("valid", False):
            return JSONResponse({"valid": False, "errors": result.get("errors", [])})

        try:
            store.write_atomic(payload.yaml)
        except ConfigStoreError as exc:
            LOGGER.error("Admin UI configuration write failed: %s", exc)
            raise HTTPException(status_code=500, detail="Configuration could not be written") from exc

        restart_error = None
        restarted = False
        try:
            restart = await engine.request("POST", "/admin/restart")
            restarted = restart.status_code == 200
            if not restarted:
                restart_error = "The engine refused the restart request"
        except EngineUnavailable:
            # The engine closes the connection as it restarts, so an
            # unreachable response is expected during a successful restart.
            restarted = True
        if not restarted:
            LOGGER.error("Admin UI configuration written but restart failed")
        else:
            LOGGER.warning("Admin UI configuration applied; engine restart requested")
        body: dict[str, Any] = {
            "valid": True,
            "written": True,
            "restarted": restarted,
            "errors": [],
        }
        if restart_error:
            body["error"] = restart_error
        return JSONResponse(body)

    # -- allowlisted admin API proxy --------------------------------------

    @app.api_route("/admin/{path:path}", methods=["GET", "POST", "PATCH", "DELETE"])
    async def proxy(path: str, request: Request) -> Response:
        _require_user(request)
        target = f"/admin/{path}"
        method = request.method
        if not _proxy_allowed(method, target):
            raise HTTPException(status_code=404, detail="Not found")

        body = await request.body()
        if len(body) > MAX_REQUEST_BODY_BYTES:
            raise HTTPException(status_code=413, detail="Request body is too large")
        try:
            upstream = await engine.request(
                method,
                target,
                params=list(request.query_params.multi_items()),
                content=body or None,
            )
        except EngineUnavailable as exc:
            raise HTTPException(
                status_code=503, detail="The engine admin API is unreachable"
            ) from exc

        media_type = upstream.headers.get("content-type", "application/json")
        return Response(
            content=upstream.content,
            status_code=upstream.status_code,
            media_type=media_type,
        )

    # -- static frontend ---------------------------------------------------

    @app.get("/")
    async def index() -> Response:
        return _frontend_response(frontend_dist, "")

    @app.get("/{path:path}")
    async def static_files(path: str) -> Response:
        if path in {"admin", "auth"} or path.startswith(("admin/", "auth/")):
            raise HTTPException(status_code=404, detail="Not found")
        return _frontend_response(frontend_dist, path)

    return app


def _frontend_response(dist: Path, relative: str) -> Response:
    if relative:
        candidate = _resolve_static(dist, relative)
        if candidate is not None:
            return FileResponse(candidate)
    index = _resolve_static(dist, "index.html")
    if index is not None:
        return FileResponse(index, media_type="text/html")
    return HTMLResponse(MISSING_FRONTEND_HTML, status_code=503)


def _json_or_error(response: Any) -> dict[str, Any]:
    try:
        payload = response.json()
    except ValueError:
        return {"valid": False, "errors": ["The engine returned an invalid response"]}
    return payload if isinstance(payload, dict) else {"valid": False, "errors": []}
