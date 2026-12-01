# Developed By Ernest Manamela
"""Convi-Flow service entry point for the FreeSWITCH media WebSocket."""

from __future__ import annotations

import json
import logging
import signal
import socket
import threading
from concurrent.futures import ThreadPoolExecutor, wait
from types import FrameType

from .config import Settings, load_settings
from .conversation import build_call_session
from .errors import ConfigError
from .media.session import MediaSession
from .media.websocket import WebSocketServer

LOGGER = logging.getLogger(__name__)


class ConviFlowService:
    """Accept mod_audio_fork connections and run a conversation per call."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._running = True
        self._slots = threading.BoundedSemaphore(settings.service.max_sessions)
        self._active_media: set[MediaSession] = set()
        self._active_lock = threading.Lock()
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

    def _run_connection(self, connection) -> None:
        try:
            self._handle_connection(connection)
        finally:
            self._slots.release()

    def _handle_connection(self, connection) -> None:
        media = MediaSession(
            connection,
            binary_playback=self.settings.freeswitch.binary_audio_stream,
        )
        with self._active_lock:
            self._active_media.add(media)
        try:
            media.handshake()
            call = build_call_session(self.settings, media)
            call.serve(media)
        except Exception:
            LOGGER.exception("Media session failed")
        finally:
            with self._active_lock:
                self._active_media.discard(media)
            media.close()


def run_service(config_path: str) -> None:
    settings = load_settings(config_path)
    logging.basicConfig(
        level=getattr(logging, settings.service.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    service = ConviFlowService(settings)
    signal.signal(signal.SIGTERM, service.request_stop)
    signal.signal(signal.SIGINT, service.request_stop)
    service.run()


def check_config(config_path: str) -> str:
    """Render a safe config summary without resolving any secret values."""
    return json.dumps(load_settings(config_path).redacted(), indent=2, sort_keys=True)


__all__ = ["ConviFlowService", "check_config", "run_service"]
