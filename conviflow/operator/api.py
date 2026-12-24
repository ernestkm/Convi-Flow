# Developed By Ernest Manamela
"""Dependency-free JSON API for the Convi-Flow operator surface.

The routing core (`OperatorApp.dispatch`) is pure and unit-testable; `serve`
wraps it in a threaded stdlib HTTP server for the Admin UI.
"""

from __future__ import annotations

import base64
import hmac
import json
import logging
import threading
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from .. import __version__
from ..errors import ConfigError
from .agents import AgentStore
from .calls import CallStore
from .providers import ProviderStore
from .ui import ADMIN_HTML

LOGGER = logging.getLogger(__name__)

ADMIN_USER_ENV = "CONVIFLOW_ADMIN_USER"
ADMIN_PASSWORD_ENV = "CONVIFLOW_ADMIN_PASSWORD"

Response = tuple[int, dict[str, Any]]

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
MAX_BODY_BYTES = 1024 * 1024


def _host_allowed(host: str) -> bool:
    return urlparse("//" + host).hostname in LOOPBACK_HOSTS


def _origin_allowed(origin: str) -> bool:
    return urlparse(origin).hostname in LOOPBACK_HOSTS


class OperatorApp:
    """Route operator API requests to the SQLite stores."""

    def __init__(self, *, agents: AgentStore, providers: ProviderStore, calls: CallStore) -> None:
        self.agents = agents
        self.providers = providers
        self.calls = calls
        self._lock = threading.Lock()

    # -- auth ---------------------------------------------------------------
    @staticmethod
    def _auth_env() -> tuple[str | None, str | None]:
        import os

        return os.environ.get(ADMIN_USER_ENV), os.environ.get(ADMIN_PASSWORD_ENV)

    @classmethod
    def _authorized(cls, headers: dict[str, str]) -> bool:
        expected_user, expected_password = cls._auth_env()
        if not expected_user and not expected_password:
            return True
        if not expected_user or not expected_password:
            # Half-configured auth is a misconfiguration: fail closed.
            return False
        header = headers.get("authorization", "")
        if not header.startswith("Basic "):
            return False
        try:
            decoded = base64.b64decode(header[6:]).decode("utf-8")
            user, _, password = decoded.partition(":")
        except (ValueError, UnicodeDecodeError):
            return False
        return hmac.compare_digest(user, expected_user or "") and hmac.compare_digest(
            password, expected_password or ""
        )

    # -- dispatch -----------------------------------------------------------
    def dispatch(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, str] | None = None,
        body: bytes = b"",
        headers: dict[str, str] | None = None,
    ) -> Response:
        headers = {key.lower(): value for key, value in (headers or {}).items()}
        host = headers.get("host")
        if host and not _host_allowed(host):
            return 403, {"error": "host not allowed"}
        origin = headers.get("origin")
        if origin and not _origin_allowed(origin):
            return 403, {"error": "origin not allowed"}
        if not self._authorized(headers) and not (
            method.upper() == "GET" and path.split("?")[0] in ("/", "/ui")
        ):
            return 401, {"error": "unauthorized"}
        if body and method.upper() in {"POST", "PATCH", "DELETE"}:
            content_type = headers.get("content-type", "").split(";")[0].strip().lower()
            if content_type != "application/json":
                return 415, {"error": "content-type must be application/json"}
        try:
            payload = json.loads(body) if body else {}
        except json.JSONDecodeError:
            return 400, {"error": "invalid JSON body"}
        if not isinstance(payload, dict):
            return 400, {"error": "JSON body must be an object"}
        segments = [segment for segment in path.split("?")[0].strip("/").split("/") if segment]
        try:
            with self._lock:
                return self._route(method.upper(), segments, payload, query or {})
        except (ConfigError, ValueError, TypeError, AttributeError) as exc:
            return 400, {"error": str(exc)}
        except KeyError as exc:
            return 400, {"error": f"missing field {exc}"}

    def close(self) -> None:
        """Release all SQLite connections owned by this app."""
        self.agents.close()
        self.providers.close()
        self.calls.close()

    def _route(
        self,
        method: str,
        segments: list[str],
        payload: dict[str, Any],
        query: dict[str, str],
    ) -> Response:
        if segments in ([], ["health"]) and method == "GET":
            return 200, {"status": "ok"}
        if segments == ["api", "settings"] and method == "GET":
            user, password = self._auth_env()
            return 200, {
                "version": __version__,
                "auth_enabled": bool(user or password),
                "auth_configured": bool(user and password),
                "data": {
                    "agents": str(self.agents.path),
                    "providers": str(self.providers.path),
                    "calls": str(self.calls.path),
                },
            }
        if segments[:2] == ["api", "agents"]:
            return self._agents(method, segments[2:], payload)
        if segments[:2] == ["api", "providers"]:
            return self._providers(method, segments[2:], payload)
        if segments[:2] == ["api", "calls"]:
            return self._calls(method, segments[2:], payload, query)
        return 404, {"error": "not found"}

    def _agents(self, method: str, rest: list[str], payload: dict[str, Any]) -> Response:
        if not rest:
            if method == "GET":
                return 200, {"agents": [asdict(agent) for agent in self.agents.list()]}
            if method == "POST":
                return 201, asdict(
                    self.agents.create(
                        slug=payload["slug"],
                        name=payload["name"],
                        prompt=payload["prompt"],
                        greeting=payload["greeting"],
                        provider=payload.get("provider", "voicestudio"),
                        voice=payload.get("voice"),
                        enabled=payload.get("enabled", True),
                        tools_policy=payload.get("tools_policy"),
                    )
                )
            return 405, {"error": "method not allowed"}
        slug = rest[0]
        agent = self.agents.get(slug)
        if agent is None:
            return 404, {"error": f"Agent {slug!r} not found"}
        if method == "GET":
            return 200, asdict(agent)
        if method == "PATCH":
            return 200, asdict(self.agents.update(slug, **payload))
        if method == "DELETE":
            self.agents.delete(slug)
            return 204, {}
        return 405, {"error": "method not allowed"}

    def _providers(self, method: str, rest: list[str], payload: dict[str, Any]) -> Response:
        if not rest:
            if method == "GET":
                return 200, {"providers": [asdict(p) for p in self.providers.list()]}
            if method == "POST":
                return 201, asdict(
                    self.providers.create(
                        key=payload["key"],
                        name=payload["name"],
                        kind=payload["kind"],
                        base_url=payload["base_url"],
                        api_key_env=payload.get("api_key_env"),
                        enabled=payload.get("enabled", True),
                        settings=payload.get("settings"),
                    )
                )
            return 405, {"error": "method not allowed"}
        key = rest[0]
        provider = self.providers.get(key)
        if provider is None:
            return 404, {"error": f"Provider {key!r} not found"}
        if method == "GET":
            return 200, asdict(provider)
        if method == "PATCH":
            return 200, asdict(self.providers.update(key, **payload))
        if method == "DELETE":
            self.providers.delete(key)
            return 204, {}
        return 405, {"error": "method not allowed"}

    def _calls(
        self,
        method: str,
        rest: list[str],
        payload: dict[str, Any],
        query: dict[str, str],
    ) -> Response:
        if rest == ["summary"] and method == "GET":
            return 200, self.calls.summary(agent_slug=query.get("agent") or None)
        if rest == ["summary", "by-agent"] and method == "GET":
            grouped = self.calls.summary_by_agent()
            return 200, {
                "agents": [
                    {
                        "agent_slug": slug,
                        "outcomes": outcomes,
                        "total": sum(outcomes.values()),
                    }
                    for slug, outcomes in grouped.items()
                ]
            }
        if not rest:
            if method == "GET":
                records = self.calls.list(
                    limit=int(query.get("limit", 50) or 50),
                    offset=int(query.get("offset", 0) or 0),
                    agent_slug=query.get("agent") or None,
                )
                return 200, {"calls": [asdict(record) for record in records]}
            if method == "POST":
                return 201, asdict(
                    self.calls.start(
                        payload["call_uuid"],
                        agent_slug=payload["agent_slug"],
                        direction=payload.get("direction", "inbound"),
                        metadata=payload.get("metadata"),
                    )
                )
            return 405, {"error": "method not allowed"}
        call_uuid = rest[0]
        if len(rest) == 2 and rest[1] == "tool-calls" and method == "GET":
            records = self.calls.list_tool_calls(
                limit=int(query.get("limit", 50) or 50),
                offset=int(query.get("offset", 0) or 0),
                call_uuid=call_uuid,
                tool=query.get("tool") or None,
            )
            return 200, {"tool_calls": [asdict(record) for record in records]}
        if len(rest) == 2 and rest[1] == "turns" and method == "GET":
            turns = self.calls.list_turns(
                call_uuid,
                limit=int(query.get("limit", 100) or 100),
                offset=int(query.get("offset", 0) or 0),
            )
            return 200, {"turns": [asdict(turn) for turn in turns]}
        if len(rest) == 2 and rest[1] == "finish" and method == "POST":
            return 200, asdict(
                self.calls.finish(
                    call_uuid,
                    outcome=payload["outcome"],
                    hangup_cause=payload.get("hangup_cause"),
                )
            )
        record = self.calls.get(call_uuid)
        if record is None:
            return 404, {"error": f"Call {call_uuid!r} not found"}
        if method == "GET":
            return 200, asdict(record)
        return 405, {"error": "method not allowed"}


def make_handler(app: OperatorApp) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "ConviFlowOperator/1.0"

        def _handle(self) -> None:
            parsed = urlparse(self.path)
            if self.command in ("GET", "HEAD") and parsed.path in ("/", "/ui"):
                data = ADMIN_HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if self.command == "GET":
                    self.wfile.write(data)
                return
            try:
                length = int(self.headers.get("content-length") or 0)
            except ValueError:
                length = -1
            if length < 0 or length > MAX_BODY_BYTES:
                self.send_error(413, "Request body too large or invalid Content-Length")
                return
            body = self.rfile.read(length) if length else b""
            query = {key: values[-1] for key, values in parse_qs(parsed.query).items()}
            status, payload = app.dispatch(
                self.command,
                parsed.path,
                query=query,
                body=body,
                headers={key: value for key, value in self.headers.items()},
            )
            if status == 204:
                self.send_response(204)
                self.end_headers()
                return
            data = json.dumps(payload, separators=(",", ":")).encode()
            self.send_response(status)
            if (
                status == 401
                and parsed.path.startswith("/api")
                and self.headers.get("X-Requested-With") != "ConviFlowUI"
            ):
                # Challenge direct API clients, but not the console's own XHRs:
                # a challenge on a fetch triggers the browser's native dialog
                # over the in-page sign-in form.
                self.send_header("WWW-Authenticate", 'Basic realm="Convi-Flow"')
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = _handle
        do_HEAD = _handle
        do_POST = _handle
        do_PATCH = _handle
        do_DELETE = _handle

        def log_message(self, fmt: str, *args: Any) -> None:
            LOGGER.info("%s - %s", self.address_string(), fmt % args)

    return Handler


def serve(app: OperatorApp, host: str = "127.0.0.1", port: int = 8088) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), make_handler(app))
    LOGGER.info("Convi-Flow operator API on http://%s:%d", host, port)
    return server


__all__ = ["OperatorApp", "make_handler", "serve"]
