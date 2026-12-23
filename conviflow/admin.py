# Developed By Ernest Manamela
"""Authenticated operator admin API for the Convi-Flow service.

The admin API is an optional, loopback-bound JSON surface for the operator
console. It is fail-closed: it never starts unless ``service.admin_enabled``
is true and both admin Basic Auth environment variables are configured, and
every endpoint requires valid credentials. Responses never contain secret
values — configuration is reported with environment variable names only, and
log lines pass through the same redaction used for provider URLs.
"""

from __future__ import annotations

import base64
import binascii
import hmac
import json
import logging
import os
import re
import sys
import tempfile
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from .config import Settings
from .errors import ConfigError, ConviFlowError
from .operator.agents import AgentStore
from .operator.calls import MAX_PAGE_SIZE, MAX_TOOL_NAME_LENGTH, CallRecord, CallStore
from .tools import TOOL_DEFINITIONS

LOGGER = logging.getLogger(__name__)

MAX_BODY_BYTES = 256 * 1024
MAX_LOG_LINES = 1000
DEFAULT_LOG_LINES = 200
DEFAULT_CALL_LIMIT = 50
MAX_AGENT_SLUG_LENGTH = 128
PROVIDER_CHECK_TIMEOUT_SEC = 2.0

_SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(api[_-]?key|token|password|secret)\s*([=:]\s*)[^\s,;&\"']+", re.IGNORECASE
)
_BEARER_RE = re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._-]+")
_OPENAI_KEY_RE = re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")


def redact_text(text: str) -> str:
    """Remove credential material from a line before it is stored or returned."""
    result = _OPENAI_KEY_RE.sub("<redacted>", text)
    result = _BEARER_RE.sub(r"\1 <redacted>", result)
    result = _SECRET_ASSIGNMENT_RE.sub(lambda match: f"{match.group(1)}{match.group(2)}<redacted>", result)
    return result


class RingBufferLogHandler(logging.Handler):
    """Keep the most recent formatted log lines with credential redaction."""

    def __init__(self, capacity: int = MAX_LOG_LINES, *, formatter: logging.Formatter | None = None) -> None:
        super().__init__(level=logging.NOTSET)
        self._lines: deque[str] = deque(maxlen=max(1, min(capacity, MAX_LOG_LINES)))
        self._lock = threading.Lock()
        self.setFormatter(formatter or logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            line = redact_text(self.format(record))
        except Exception:  # pragma: no cover - defensive, logging must not raise
            return
        with self._lock:
            self._lines.append(line)

    def snapshot(self, lines: int) -> list[str]:
        count = max(0, min(lines, MAX_LOG_LINES))
        with self._lock:
            return list(self._lines)[-count:] if count else []


def check_basic_auth(header: str | None, expected_user: str, expected_password: str) -> bool:
    """Validate an HTTP Basic authorization header without timing leaks."""
    if not header or not header.lower().startswith("basic "):
        return False
    try:
        raw = base64.b64decode(header.split(None, 1)[1], validate=True).decode("utf-8")
        supplied_user, supplied_password = raw.split(":", 1)
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return False
    return hmac.compare_digest(supplied_user, expected_user) and hmac.compare_digest(
        supplied_password, expected_password
    )


class CallRegistry:
    """Thread-safe record of active media connections for the status view."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._calls: dict[int, dict[str, Any]] = {}
        self._next_token = 0

    def add(self, media: Any) -> int:
        remote = None
        try:
            remote = media.connection.sock.getpeername()
        except Exception:
            remote = None
        with self._lock:
            token = self._next_token
            self._next_token += 1
            self._calls[token] = {
                "media": media,
                "remote": f"{remote[0]}:{remote[1]}" if isinstance(remote, tuple) and len(remote) == 2 else None,
                "started_at": time.time(),
            }
        return token

    def remove(self, token: int) -> None:
        with self._lock:
            self._calls.pop(token, None)

    def snapshot(self) -> list[dict[str, Any]]:
        now = time.time()
        with self._lock:
            calls = list(self._calls.values())
        result = []
        for call in calls:
            # Read the live call UUID: metadata usually arrives after connect.
            call_uuid = getattr(call.get("media"), "call_uuid", None)
            agent_slug = getattr(call.get("media"), "agent_slug", None)
            started_at = call.get("started_at") or now
            result.append(
                {
                    "call_uuid": call_uuid if isinstance(call_uuid, str) else None,
                    "agent_slug": agent_slug if isinstance(agent_slug, str) else None,
                    "remote": call.get("remote"),
                    "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started_at)),
                    "age_sec": round(max(0.0, now - started_at), 1),
                }
            )
        return result


@dataclass
class AdminContext:
    """Everything the admin handlers need, injected for testability."""

    settings: Settings
    config_path: str
    started_at: float = field(default_factory=time.time)
    log_buffer: RingBufferLogHandler | None = None
    call_registry: CallRegistry | None = None
    call_store: CallStore | None = None
    agent_store: AgentStore | None = None
    agent_lock: threading.Lock = field(default_factory=threading.Lock)
    provider_checks: dict[str, Callable[[], dict[str, Any]]] = field(default_factory=dict)
    restart_callback: Callable[[], None] | None = None
    auth_user: str = ""
    auth_password: str = ""

    def uptime_sec(self) -> float:
        return max(0.0, time.time() - self.started_at)

    def config_writable(self) -> bool:
        path = self.config_path
        if not path or not os.path.isfile(path):
            return False
        return os.access(path, os.W_OK)


def voicestudio_health(settings: Settings) -> dict[str, Any]:
    """Bounded reachability probe of the configured speech service."""
    from .http import ProviderError, UrllibHttpClient

    base_url = settings.voicestudio.base_url.rstrip("/")
    origin = base_url.split("/v1", 1)[0] if base_url.endswith("/v1") else base_url.rsplit("/", 1)[0]
    client = UrllibHttpClient(max_response_bytes=64 * 1024)
    try:
        response = client.request("GET", f"{origin}/health", timeout=PROVIDER_CHECK_TIMEOUT_SEC)
    except ProviderError as exc:
        return {"reachable": False, "detail": redact_text(str(exc))[:200]}
    except Exception as exc:  # pragma: no cover - defensive
        return {"reachable": False, "detail": type(exc).__name__}
    return {"reachable": True, "status": response.status}


def esl_health(settings: Settings) -> dict[str, Any]:
    """Bounded reachability probe of the configured FreeSWITCH ESL interface."""
    from .config import ESLConfig
    from .errors import CallControlError, ConfigError
    from .freeswitch.esl import ESLClient

    config = ESLConfig.from_freeswitch(settings.freeswitch)
    bounded = ESLConfig(
        host=config.host,
        port=config.port,
        password_env=config.password_env,
        connect_timeout_sec=PROVIDER_CHECK_TIMEOUT_SEC,
        command_timeout_sec=PROVIDER_CHECK_TIMEOUT_SEC,
    )
    client = ESLClient(bounded)
    try:
        client.connect()
        client.api("status")
    except ConfigError:
        return {"reachable": False, "detail": "ESL credentials are not provisioned"}
    except (CallControlError, ConviFlowError) as exc:
        return {"reachable": False, "detail": redact_text(str(exc))[:200]}
    except Exception as exc:  # pragma: no cover - defensive
        return {"reachable": False, "detail": type(exc).__name__}
    finally:
        client.close()
    return {"reachable": True}


def default_provider_checks(settings: Settings) -> dict[str, Callable[[], dict[str, Any]]]:
    return {
        "voicestudio": lambda: voicestudio_health(settings),
        "freeswitch_esl": lambda: esl_health(settings),
    }


def build_status(context: AdminContext) -> dict[str, Any]:
    calls = context.call_registry.snapshot() if context.call_registry else []
    providers = {name: check() for name, check in context.provider_checks.items()}
    return {
        "service": {
            "name": "convi-flow",
            "version": _service_version(),
            "pid": os.getpid(),
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(context.started_at)),
            "uptime_sec": round(context.uptime_sec(), 1),
        },
        "calls": {"active": calls, "count": len(calls)},
        "providers": providers,
        "config": context.settings.redacted(),
    }


def _service_version() -> str:
    from . import __version__

    return __version__


def _call_payload(record: CallRecord) -> dict[str, Any]:
    """Expose lifecycle fields for the operator view without stored metadata."""
    return {
        "call_uuid": record.call_uuid,
        "agent_slug": record.agent_slug,
        "direction": record.direction,
        "started_at": record.started_at,
        "ended_at": record.ended_at,
        "duration_sec": record.duration_sec,
        "outcome": record.outcome,
        "hangup_cause": record.hangup_cause,
    }


def validate_yaml_text(context: AdminContext, yaml_text: str) -> dict[str, Any]:
    """Validate configuration text with the production loader, applying nothing."""
    from .config import load_settings

    directory = os.path.dirname(os.path.abspath(context.config_path)) or "."
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        suffix=".yaml",
        prefix=".convi-flow-validate-",
        dir=directory,
        delete=False,
    )
    temporary_path = handle.name
    try:
        with handle:
            handle.write(yaml_text)
        load_settings(temporary_path)
    except ConviFlowError as exc:
        return {"valid": False, "errors": [str(exc)]}
    except Exception as exc:  # pragma: no cover - defensive
        return {"valid": False, "errors": [f"{type(exc).__name__}: {exc}"]}
    finally:
        try:
            os.unlink(temporary_path)
        except OSError:
            pass
    return {"valid": True, "errors": []}


class AdminHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], context: AdminContext) -> None:
        super().__init__(address, AdminRequestHandler)
        self.context = context

    def handle_error(self, request: Any, client_address: Any) -> None:
        exception = sys.exc_info()[1]
        if isinstance(exception, (ConnectionResetError, BrokenPipeError, TimeoutError)):
            LOGGER.debug("admin api: client %s disconnected", client_address)
            return
        LOGGER.exception("admin api: request from %s failed", client_address)


class AdminRequestHandler(BaseHTTPRequestHandler):
    server: AdminHTTPServer
    protocol_version = "HTTP/1.1"

    # -- routing ---------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._dispatch("GET")

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._dispatch("POST")

    def do_PATCH(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._dispatch("PATCH")

    def do_DELETE(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        context = self.server.context
        try:
            if not check_basic_auth(self.headers.get("Authorization"), context.auth_user, context.auth_password):
                self._send_json(401, {"error": "Unauthorized"}, authenticate=True)
                return
            path = urlparse(self.path).path
            query = parse_qs(urlparse(self.path).query)
            if path == "/admin/health" and method == "GET":
                self._send_json(200, {"status": "ok"})
            elif path == "/admin/status" and method == "GET":
                self._send_json(200, build_status(context))
            elif path == "/admin/logs" and method == "GET":
                self._handle_logs(query)
            elif path == "/admin/calls" and method == "GET":
                self._handle_calls(query)
            elif path == "/admin/calls/summary" and method == "GET":
                self._handle_calls_summary()
            elif path.startswith("/admin/calls/") and method == "GET":
                suffix = path[len("/admin/calls/") :]
                if not suffix or "/" in suffix:
                    self._send_json(404, {"error": "Not found"})
                else:
                    self._handle_call_detail(suffix)
            elif path == "/admin/config" and method == "GET":
                self._send_json(
                    200,
                    {
                        "config_path": context.config_path,
                        "writable": context.config_writable(),
                        "config": context.settings.redacted(),
                    },
                )
            elif path == "/admin/tool-calls" and method == "GET":
                self._handle_tool_calls(query)
            elif path == "/admin/tool-calls/summary" and method == "GET":
                self._handle_tool_calls_summary()
            elif path == "/admin/tools" and method == "GET":
                self._handle_tools()
            elif path == "/admin/agents":
                self._handle_agents(method, "")
            elif path.startswith("/admin/agents/"):
                self._handle_agents(method, path[len("/admin/agents/") :])
            elif path == "/admin/config/validate" and method == "POST":
                self._handle_validate(context)
            elif path == "/admin/restart" and method == "POST":
                self._handle_restart(context)
            elif path.startswith("/admin/") or path == "/admin":
                self._send_json(404, {"error": "Not found"})
            else:
                self._send_json(404, {"error": "Not found"})
        except Exception:
            LOGGER.exception("Admin API handler failed for %s %s", method, self.path)
            self._send_json(500, {"error": "Internal admin API error"})

    # -- endpoint bodies -------------------------------------------------

    def _handle_logs(self, query: dict[str, list[str]]) -> None:
        context = self.server.context
        requested = DEFAULT_LOG_LINES
        raw = (query.get("lines") or [""])[0]
        if raw:
            try:
                requested = int(raw)
            except ValueError:
                self._send_json(400, {"error": "lines must be an integer"})
                return
        if requested < 0:
            self._send_json(400, {"error": "lines must not be negative"})
            return
        lines = context.log_buffer.snapshot(requested) if context.log_buffer else []
        self._send_json(200, {"lines": lines, "count": len(lines)})

    def _handle_calls(self, query: dict[str, list[str]]) -> None:
        store = self.server.context.call_store
        if store is None:
            self._send_json(503, {"error": "Call history is not configured"})
            return
        limit, error = self._query_int(
            query, "limit", default=DEFAULT_CALL_LIMIT, minimum=1, maximum=MAX_PAGE_SIZE
        )
        if error:
            self._send_json(400, {"error": error})
            return
        offset, error = self._query_int(query, "offset", default=0, minimum=0, maximum=None)
        if error:
            self._send_json(400, {"error": error})
            return
        agent = ((query.get("agent") or [""])[0]).strip()
        if len(agent) > MAX_AGENT_SLUG_LENGTH:
            self._send_json(400, {"error": f"agent must be at most {MAX_AGENT_SLUG_LENGTH} characters"})
            return
        records = store.list(limit=limit, offset=offset, agent_slug=agent or None)
        self._send_json(
            200,
            {
                "calls": [_call_payload(record) for record in records],
                "count": len(records),
                "limit": limit,
                "offset": offset,
            },
        )

    def _handle_calls_summary(self) -> None:
        store = self.server.context.call_store
        if store is None:
            self._send_json(503, {"error": "Call history is not configured"})
            return
        outcomes = store.summary()
        self._send_json(200, {"total": sum(outcomes.values()), "outcomes": outcomes})

    def _handle_call_detail(self, call_uuid: str) -> None:
        store = self.server.context.call_store
        if store is None:
            self._send_json(503, {"error": "Call history is not configured"})
            return
        try:
            record = store.get(call_uuid)
        except ConfigError as exc:
            self._send_json(400, {"error": str(exc)})
            return
        if record is None:
            self._send_json(404, {"error": "Call not found"})
            return
        self._send_json(200, _call_payload(record))

    def _handle_tool_calls(self, query: dict[str, list[str]]) -> None:
        store = self.server.context.call_store
        if store is None:
            self._send_json(503, {"error": "Tool call history is not configured"})
            return
        limit, error = self._query_int(
            query, "limit", default=DEFAULT_CALL_LIMIT, minimum=1, maximum=MAX_PAGE_SIZE
        )
        if error:
            self._send_json(400, {"error": error})
            return
        offset, error = self._query_int(query, "offset", default=0, minimum=0, maximum=None)
        if error:
            self._send_json(400, {"error": error})
            return
        call_uuid = ((query.get("call_uuid") or [""])[0]).strip() or None
        tool = ((query.get("tool") or [""])[0]).strip() or None
        if tool is not None and len(tool) > MAX_TOOL_NAME_LENGTH:
            self._send_json(
                400,
                {"error": f"tool must be at most {MAX_TOOL_NAME_LENGTH} characters"},
            )
            return
        try:
            records = store.list_tool_calls(
                limit=limit, offset=offset, call_uuid=call_uuid, tool=tool
            )
        except ConfigError as exc:
            self._send_json(400, {"error": str(exc)})
            return
        self._send_json(
            200,
            {
                "tool_calls": [asdict(record) for record in records],
                "count": len(records),
                "limit": limit,
                "offset": offset,
            },
        )

    def _handle_tool_calls_summary(self) -> None:
        store = self.server.context.call_store
        if store is None:
            self._send_json(503, {"error": "Tool call history is not configured"})
            return
        statuses = store.tool_call_summary()
        self._send_json(
            200, {"total": sum(statuses.values()), "statuses": statuses}
        )

    def _handle_tools(self) -> None:
        self._send_json(
            200, {"tools": [asdict(definition) for definition in TOOL_DEFINITIONS.values()]}
        )

    def _handle_agents(self, method: str, suffix: str) -> None:
        context = self.server.context
        store = context.agent_store
        if store is None:
            self._send_json(503, {"error": "Agent management is not configured"})
            return
        if not suffix:
            if method == "GET":
                with context.agent_lock:
                    agents = store.list()
                self._send_json(200, {"agents": [asdict(agent) for agent in agents]})
                return
            if method == "POST":
                payload = self._read_json_body()
                if payload is None:
                    return
                fields, error = self._agent_payload(payload, creating=True)
                if error:
                    self._send_json(400, {"error": error})
                    return
                try:
                    with context.agent_lock:
                        agent = store.create(**fields)
                except ConfigError as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
                self._send_json(201, asdict(agent))
                return
            self._send_json(404, {"error": "Not found"})
            return
        if "/" in suffix or len(suffix) > MAX_AGENT_SLUG_LENGTH:
            self._send_json(404, {"error": "Not found"})
            return
        slug = suffix
        if method == "GET":
            with context.agent_lock:
                agent = store.get(slug)
            if agent is None:
                self._send_json(404, {"error": "Agent not found"})
                return
            self._send_json(200, asdict(agent))
            return
        if method == "PATCH":
            payload = self._read_json_body()
            if payload is None:
                return
            fields, error = self._agent_payload(payload, creating=False)
            if error:
                self._send_json(400, {"error": error})
                return
            with context.agent_lock:
                exists = store.get(slug) is not None
                if not exists:
                    agent = None
                else:
                    try:
                        agent = store.update(slug, **fields)
                    except ConfigError as exc:
                        self._send_json(400, {"error": str(exc)})
                        return
            if agent is None:
                self._send_json(404, {"error": "Agent not found"})
                return
            self._send_json(200, asdict(agent))
            return
        if method == "DELETE":
            with context.agent_lock:
                exists = store.get(slug) is not None
                if exists:
                    store.delete(slug)
            if not exists:
                self._send_json(404, {"error": "Agent not found"})
                return
            self._send_json(200, {"status": "deleted"})
            return
        self._send_json(404, {"error": "Not found"})

    @staticmethod
    def _agent_payload(
        payload: dict[str, Any], *, creating: bool
    ) -> tuple[dict[str, Any], str | None]:
        allowed = {
            "name",
            "prompt",
            "greeting",
            "provider",
            "voice",
            "enabled",
            "tools_policy",
        }
        if creating:
            allowed.add("slug")
        unknown = sorted(set(payload) - allowed)
        if unknown:
            return {}, f"Unknown Agent field: {unknown[0]}"
        if creating:
            for required in ("slug", "name", "prompt", "greeting"):
                if required not in payload:
                    return {}, f"missing field {required}"
        fields: dict[str, Any] = {}
        for key, value in payload.items():
            if key in {"slug", "name", "prompt", "greeting", "provider"}:
                if not isinstance(value, str):
                    return {}, f"{key} must be a string"
            elif key == "voice":
                if value is not None and not isinstance(value, str):
                    return {}, "voice must be a string or null"
            elif key == "enabled":
                if not isinstance(value, bool):
                    return {}, "enabled must be a boolean"
            elif key == "tools_policy":
                if not isinstance(value, dict):
                    return {}, "tools_policy must be an object"
            fields[key] = value
        return fields, None

    @staticmethod
    def _query_int(
        query: dict[str, list[str]],
        name: str,
        *,
        default: int,
        minimum: int,
        maximum: int | None,
    ) -> tuple[int, str | None]:
        raw = (query.get(name) or [""])[0]
        if raw == "":
            return default, None
        try:
            value = int(raw)
        except ValueError:
            return 0, f"{name} must be an integer"
        if value < minimum or (maximum is not None and value > maximum):
            if maximum is None:
                return 0, f"{name} must be at least {minimum}"
            return 0, f"{name} must be between {minimum} and {maximum}"
        return value, None

    def _handle_validate(self, context: AdminContext) -> None:
        payload = self._read_json_body()
        if payload is None:
            return
        yaml_text = payload.get("yaml")
        if not isinstance(yaml_text, str) or not yaml_text.strip():
            self._send_json(400, {"error": "Body must include a non-empty 'yaml' string"})
            return
        result = validate_yaml_text(context, yaml_text)
        self._send_json(200, result)

    def _handle_restart(self, context: AdminContext) -> None:
        if context.restart_callback is None:
            self._send_json(409, {"error": "Restart is not available in this deployment"})
            return
        LOGGER.warning("Admin API restart requested; stopping the service gracefully")
        try:
            context.restart_callback()
        except Exception:
            LOGGER.exception("Admin restart callback failed")
            self._send_json(500, {"error": "Restart callback failed"})
            return
        self._send_json(200, {"status": "restarting"})

    # -- helpers ---------------------------------------------------------

    def _read_json_body(self) -> dict[str, Any] | None:
        length_header = self.headers.get("Content-Length")
        try:
            length = int(length_header or "0")
        except ValueError:
            self._send_json(400, {"error": "Invalid Content-Length"})
            return None
        if length <= 0:
            self._send_json(400, {"error": "Request body is required"})
            return None
        if length > MAX_BODY_BYTES:
            self._send_json(413, {"error": "Request body is too large"})
            return None
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "Request body must be valid JSON"})
            return None
        if not isinstance(payload, dict):
            self._send_json(400, {"error": "Request body must be a JSON object"})
            return None
        return payload

    def _send_json(self, status: int, payload: dict[str, Any], *, authenticate: bool = False) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if authenticate:
            self.send_header("WWW-Authenticate", 'Basic realm="convi-flow-admin"')
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
        LOGGER.debug("admin api: %s", redact_text(format % args))


class AdminServer:
    """Lifecycle wrapper around the admin HTTP server."""

    def __init__(self, host: str, port: int, context: AdminContext) -> None:
        self.host = host
        self.port = port
        self.context = context
        self._http: AdminHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def bind(self) -> None:
        self._http = AdminHTTPServer((self.host, self.port), self.context)
        self.port = self._http.server_address[1]  # resolves port 0 in tests

    def start(self) -> None:
        if self._http is None:
            raise RuntimeError("Admin server is not bound")
        self._thread = threading.Thread(target=self._http.serve_forever, name="convi-flow-admin", daemon=True)
        self._thread.start()

    def close(self) -> None:
        if self._http is not None:
            self._http.shutdown()
            self._http.server_close()
            self._http = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def __enter__(self) -> "AdminServer":
        self.bind()
        self.start()
        return self

    def __exit__(self, _exc_type: object, _exc: object, _traceback: object) -> None:
        self.close()


def build_admin_context(
    settings: Settings,
    config_path: str,
    *,
    log_buffer: RingBufferLogHandler,
    call_registry: CallRegistry,
    restart_callback: Callable[[], None] | None,
    resolve_env: Callable[[str], str | None] | None = None,
    call_store: CallStore | None = None,
    agent_store: AgentStore | None = None,
) -> AdminContext:
    """Build the admin context, resolving credentials fail-closed."""
    from .config import require_env

    def resolve(name: str) -> str | None:
        return require_env(name) if resolve_env is None else resolve_env(name)

    user_env = settings.service.admin_basic_auth_user_env
    password_env = settings.service.admin_basic_auth_password_env
    if not user_env or not password_env:
        raise ConviFlowError("Admin API requires configured credential environment names")
    user = resolve(user_env)
    password = resolve(password_env)
    if not user or not password:
        raise ConviFlowError(
            "Admin API credentials are not provisioned; refusing to start an unauthenticated admin API"
        )
    return AdminContext(
        settings=settings,
        config_path=config_path,
        log_buffer=log_buffer,
        call_registry=call_registry,
        call_store=call_store,
        agent_store=agent_store,
        provider_checks=default_provider_checks(settings) if settings.service.admin_enabled else {},
        restart_callback=restart_callback,
        auth_user=user,
        auth_password=password,
    )


__all__ = [
    "AdminContext",
    "AdminRequestHandler",
    "AdminServer",
    "CallRegistry",
    "RingBufferLogHandler",
    "build_admin_context",
    "build_status",
    "check_basic_auth",
    "redact_text",
    "validate_yaml_text",
]
