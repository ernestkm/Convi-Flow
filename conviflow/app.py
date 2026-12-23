# Developed By Ernest Manamela
"""Convi-Flow service entry point for the FreeSWITCH media WebSocket."""

from __future__ import annotations

import json
import logging
import os
import signal
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from types import FrameType
from urllib.parse import parse_qs, urlparse

from .admin import AdminServer, CallRegistry, RingBufferLogHandler, build_admin_context
from .config import ESLConfig, Settings, load_settings
from .conversation import build_call_session
from .errors import ConfigError
from .freeswitch import ESLClient
from .media.session import MediaSession
from .media.websocket import WebSocketServer
from .operator.agents import Agent, AgentStore, validate_slug
from .operator.calls import CallStore, CallStoreRecorder
from .tools import ToolRegistry

LOGGER = logging.getLogger(__name__)


class ConviFlowService:
    """Accept mod_audio_fork connections and run a conversation per call."""

    def __init__(self, settings: Settings, config_path: str = "") -> None:
        self.settings = settings
        self.config_path = config_path
        self.started_at = time.time()
        self._running = True
        self._slots = threading.BoundedSemaphore(settings.service.max_sessions)
        self._active_media: set[MediaSession] = set()
        self._active_lock = threading.Lock()
        self.call_registry = CallRegistry()
        self.admin_server: AdminServer | None = None
        self.log_buffer: RingBufferLogHandler = RingBufferLogHandler()
        self.call_store = None
        if settings.operator.calls_db:
            self.call_store = CallStore(settings.operator.calls_db)
        self.agent_store: AgentStore | None = None
        if settings.operator.agents_db:
            self.agent_store = AgentStore(settings.operator.agents_db)
        self.server = WebSocketServer(
            settings.freeswitch.media_host,
            settings.freeswitch.media_port,
            expected_path=settings.freeswitch.media_path,
            basic_auth_user_env=settings.freeswitch.media_basic_auth_user_env,
            basic_auth_password_env=settings.freeswitch.media_basic_auth_password_env,
            tls_certfile=settings.freeswitch.tls_certfile,
            tls_keyfile=settings.freeswitch.tls_keyfile,
        )

    def request_stop(self, _signum: int | None = None, _frame: FrameType | None = None) -> None:
        self._running = False
        self.server.close()
        with self._active_lock:
            active = list(self._active_media)
        for media in active:
            try:
                media.close()
            except Exception:
                LOGGER.exception("Failed to close media session during shutdown")

    def run(self) -> None:
        if not self.settings.freeswitch.audio_fork_available:
            raise ConfigError("audio_fork_available must be explicitly enabled before starting Convi-Flow")
        self.server.bind()
        LOGGER.info(
            "Convi-Flow media listener on %s:%s%s",
            self.settings.freeswitch.media_host,
            self.settings.freeswitch.media_port,
            " (TLS)" if self.settings.freeswitch.tls_certfile else "",
        )
        self._start_admin_api()
        executor = ThreadPoolExecutor(max_workers=self.settings.service.max_sessions)
        futures = set()
        try:
            while self._running:
                try:
                    connection = self.server.accept(timeout=1.0)
                except socket.timeout:
                    continue
                except OSError:
                    if self._running:
                        LOGGER.exception("Failed to accept media connection")
                    continue
                if not self._slots.acquire(blocking=False):
                    LOGGER.warning("Rejecting media connection: max_sessions reached")
                    connection.sock.close()
                    continue
                try:
                    future = executor.submit(self._run_connection, connection)
                except Exception:
                    self._slots.release()
                    connection.sock.close()
                    raise
                futures.add(future)
                future.add_done_callback(futures.discard)
        finally:
            self.request_stop()
            if futures:
                wait(set(futures), timeout=5.0)
            executor.shutdown(wait=False, cancel_futures=True)
            self.server.close()
            self._stop_admin_api()
            self._close_agent_store()

    def _start_admin_api(self) -> None:
        if not self.settings.service.admin_enabled:
            return
        context = build_admin_context(
            self.settings,
            self.config_path,
            log_buffer=self.log_buffer,
            call_registry=self.call_registry,
            call_store=self.call_store,
            agent_store=self.agent_store,
            restart_callback=self._request_restart,
        )
        admin = AdminServer(self.settings.service.host, self.settings.service.port, context)
        admin.bind()
        admin.start()
        self.admin_server = admin
        LOGGER.info(
            "Convi-Flow admin API on %s:%s (authenticated)",
            self.settings.service.host,
            admin.port,
        )

    def _close_agent_store(self) -> None:
        if self.agent_store is not None:
            self.agent_store.close()
            self.agent_store = None

    def _requested_agent_slug(self, request_path: str | None) -> str | None:
        """Read an optional ?agent=<slug> selector from the media URL."""
        if not request_path:
            return None
        raw = (parse_qs(urlparse(request_path).query).get("agent") or [""])[0].strip()
        if not raw:
            return None
        try:
            return validate_slug(raw)
        except ConfigError:
            LOGGER.warning("Ignoring invalid Agent slug in media URL: %s", raw[:64])
            return None

    def _agent_for(self, slug: str | None = None) -> Agent | None:
        """Return the selected Agent, or None when unavailable or disabled."""
        if self.agent_store is None:
            return None
        default_slug = self.settings.operator.default_agent_slug
        agent = self.agent_store.get(slug or default_slug)
        if agent is None and slug is not None:
            LOGGER.warning("Agent %s not found; using the default Agent", slug)
            agent = self.agent_store.get(default_slug)
        if agent is None:
            return None
        if not agent.enabled:
            LOGGER.info("Default Agent %s is disabled; using conversation defaults", agent.slug)
            return None
        if agent.provider != "voicestudio":
            LOGGER.warning(
                "Agent %s requests unsupported provider %s; using VoiceStudio",
                agent.slug,
                agent.provider,
            )
        return agent

    def _default_agent(self) -> Agent | None:
        return self._agent_for()

    def _recorder_for(self, agent: Agent | None) -> CallStoreRecorder | None:
        """Attribute a call to the Agent that actually served it."""
        if self.call_store is None:
            return None
        slug = (
            agent.slug
            if agent is not None
            else self.settings.operator.default_agent_slug
        )
        return CallStoreRecorder(self.call_store, slug)

    def _tools_for(self, agent: Agent | None) -> ToolRegistry | None:
        """Build an Agent's tool registry, or None when it has no valid policy."""
        if agent is None:
            return None
        try:
            return ToolRegistry(agent.tools_policy)
        except ConfigError:
            LOGGER.exception("Ignoring invalid tools_policy for Agent %s", agent.slug)
            return None

    def _call_tools(self) -> ToolRegistry | None:
        return self._tools_for(self._default_agent())

    def _stop_admin_api(self) -> None:
        if self.admin_server is not None:
            try:
                self.admin_server.close()
            except Exception:
                LOGGER.exception("Failed to close admin API cleanly")
            self.admin_server = None

    def _request_restart(self) -> None:
        """Stop gracefully, then exit so the compose policy restarts the container."""
        threading.Thread(target=self.request_stop, daemon=True).start()
        timer = threading.Timer(1.0, lambda: os._exit(0))
        timer.daemon = True
        timer.start()

    def _run_connection(self, connection) -> None:
        try:
            self._handle_connection(connection)
        finally:
            self._slots.release()

    def _handle_connection(self, connection) -> None:
        media = MediaSession(
            connection,
            binary_playback=self.settings.freeswitch.binary_audio_stream,
            sample_rate=self.settings.freeswitch.sample_rate,
        )
        with self._active_lock:
            self._active_media.add(media)
        registry_token = self.call_registry.add(media)
        try:
            try:
                media.handshake()
            except OSError:
                LOGGER.info("Media peer closed before handshake completed")
                return
            agent = self._agent_for(self._requested_agent_slug(media.request_path))
            media.agent_slug = agent.slug if agent is not None else None
            tools = self._tools_for(agent)
            recorder = self._recorder_for(agent)
            telephony = (
                ESLClient(ESLConfig.from_freeswitch(self.settings.freeswitch))
                if tools is not None
                else None
            )
            call = build_call_session(
                self.settings,
                media,
                call_recorder=recorder,
                tool_recorder=recorder,
                turn_recorder=recorder,
                tools=tools,
                telephony=telephony,
                tool_domain=self.settings.freeswitch.domain,
                system_prompt=agent.prompt if agent is not None else None,
                greeting=agent.greeting if agent is not None else None,
                voice=agent.voice if agent is not None else None,
            )
            call.serve(media)
        except Exception:
            LOGGER.exception("Media session failed")
        finally:
            self.call_registry.remove(registry_token)
            with self._active_lock:
                self._active_media.discard(media)
            media.close()


def run_service(config_path: str) -> None:
    settings = load_settings(config_path)
    logging.basicConfig(
        level=getattr(logging, settings.service.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    service = ConviFlowService(settings, config_path)
    logging.getLogger().addHandler(service.log_buffer)
    signal.signal(signal.SIGTERM, service.request_stop)
    signal.signal(signal.SIGINT, service.request_stop)
    service.run()


def check_config(config_path: str) -> str:
    """Render a safe config summary without resolving any secret values."""
    return json.dumps(load_settings(config_path).redacted(), indent=2, sort_keys=True)


__all__ = ["ConviFlowService", "check_config", "run_service"]
