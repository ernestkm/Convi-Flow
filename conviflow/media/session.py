# Developed By Ernest Manamela
"""mod_audio_fork WebSocket media session.

The FreeSWITCH module sends L16 audio in binary frames and control/metadata as
text frames. Convi-Flow replies with binary L16 frames when bidirectional binary
streaming is enabled, or with ``playAudio`` JSON when it is not.
"""

from __future__ import annotations

import base64
import json
import logging
import socket
import time
from collections.abc import Callable
from typing import Any

from ..errors import MediaProtocolError
from .websocket import WebSocketConnection

LOGGER = logging.getLogger(__name__)

AudioHandler = Callable[[bytes], None]
EventHandler = Callable[[dict[str, Any]], None]


class MediaSession:
    """One call's media connection to mod_audio_fork."""

    def __init__(
        self,
        connection: WebSocketConnection,
        *,
        binary_playback: bool = True,
        call_uuid: str | None = None,
        idle_timeout_sec: float = 30.0,
        sample_rate: int = 16000,
    ) -> None:
        self.connection = connection
        self.binary_playback = binary_playback
        self.call_uuid = call_uuid
        self.agent_slug: str | None = None
        self.request_path: str | None = None
        self.idle_timeout_sec = idle_timeout_sec
        self.sample_rate = sample_rate
        self.metadata: dict[str, Any] = {}
        self._closed = False
        self._audio_received = False

    @property
    def closed(self) -> bool:
        """True once the peer is gone or the session was closed."""
        return self._closed

    def _peer_closed(self) -> None:
        if not self._closed:
            LOGGER.info("Media peer closed for call %s", self.call_uuid or "unknown")
        self._closed = True

    def _send_binary(self, payload: bytes) -> bool:
        if self._closed:
            return False
        try:
            self.connection.send_binary(payload)
            return True
        except OSError:
            self._peer_closed()
            return False

    def _send_text(self, payload: str) -> bool:
        if self._closed:
            return False
        try:
            self.connection.send_text(payload)
            return True
        except OSError:
            self._peer_closed()
            return False

    def handshake(
        self,
        path: str | None = None,
        user: str | None = None,
        password: str | None = None,
    ) -> None:
        """Validate and complete the WebSocket handshake."""
        self.request_path = self.connection.handshake(path, user, password)
        LOGGER.info("Accepted media WebSocket for call %s", self.call_uuid or "unknown")

    @staticmethod
    def _parse_text(text: str) -> dict[str, Any] | None:
        stripped = text.strip()
        if not stripped.startswith(("{", "[")):
            return None
        try:
            value = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise MediaProtocolError("Media peer sent invalid JSON text frame") from exc
        if not isinstance(value, dict):
            raise MediaProtocolError("Media peer sent a JSON value that was not an object")
        return value

    @staticmethod
    def _decode_text(payload: bytes) -> dict[str, Any]:
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise MediaProtocolError("Media peer sent invalid UTF-8 text") from exc
        message = MediaSession._parse_text(text)
        if message is None:
            raise MediaProtocolError("Media peer sent invalid JSON text frame")
        return message

    def handle_text(self, text: str) -> None:
        """Consume a JSON metadata/control message or a plain status string."""
        message = self._parse_text(text)
        if message is None:
            self.metadata["text"] = text
            return
        self.metadata.update(message)
        call_uuid = message.get("callUuid") or message.get("uuid")
        if isinstance(call_uuid, str) and call_uuid:
            self.call_uuid = call_uuid

    def handle_binary(self, payload: bytes) -> None:
        """Mark caller audio as received for idle-wait consumers."""
        if payload:
            self._audio_received = True

    def wait_for_audio(self, timeout: float | None = None, poll_interval: float = 0.2) -> None:
        """Wait until audio arrives, or raise ``TimeoutError`` at the deadline."""
        if self._audio_received:
            self._audio_received = False
            return
        wait_seconds = self.idle_timeout_sec if timeout is None else timeout
        deadline = time.monotonic() + wait_seconds
        while not self._audio_received:
            if time.monotonic() >= deadline:
                raise TimeoutError("Timed out waiting for caller audio")
            time.sleep(poll_interval)
        self._audio_received = False

    def run(
        self,
        on_audio: AudioHandler,
        on_event: EventHandler,
        on_idle: Callable[[], None] | None = None,
        poll_interval: float = 0.2,
    ) -> None:
        """Process frames until the peer closes or sends a disconnect."""
        first_text = True
        self.connection.sock.settimeout(poll_interval)
        while not self._closed:
            if on_idle is not None:
                on_idle()
            if self._closed:
                break
            try:
                frame = self.connection.recv_frame()
            except socket.timeout:
                continue
            except OSError:
                self._peer_closed()
                break
            if frame is None:
                self._peer_closed()
                break
            if frame.opcode == 0x8:
                self._peer_closed()
                break
            if frame.opcode == 0x9:
                try:
                    self.connection.send_frame(frame.payload, opcode=0xA)
                except OSError:
                    self._peer_closed()
                    break
                continue
            if frame.opcode == 0xA:
                continue
            if frame.opcode == 0x2:
                if frame.payload:
                    self.handle_binary(frame.payload)
                    on_audio(frame.payload)
                continue
            if frame.opcode != 0x1:
                raise MediaProtocolError(f"Unsupported WebSocket opcode {frame.opcode}")
            try:
                text = frame.payload.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise MediaProtocolError("Media peer sent invalid UTF-8 text") from exc
            message = self._parse_text(text)
            self.handle_text(text)
            if message is None:
                on_event({"type": "text", "data": {"text": text}})
                continue
            if first_text and ("uuid" in message or "callUuid" in message) and "type" not in message:
                first_text = False
                on_event({"type": "metadata", "data": message})
                continue
            first_text = False
            event_type = str(message.get("type") or message.get("event") or "json")
            if event_type == "disconnect":
                self._closed = True
            on_event({"type": event_type, "data": message.get("data", message)})

    def play_pcm(self, pcm: bytes) -> None:
        """Send 16-bit PCM to FreeSWITCH for playback."""
        if not pcm:
            return
        if len(pcm) % 2:
            pcm = pcm[:-1]
        if self.binary_playback:
            # 100 ms of 16-bit mono audio at the negotiated rate.
            chunk = max(2, self.sample_rate * 2 // 10)
            for offset in range(0, len(pcm), chunk):
                if not self._send_binary(pcm[offset : offset + chunk]):
                    return
            return
        payload = {
            "type": "playAudio",
            "data": {
                "audioContentType": "raw",
                "sampleRate": self.sample_rate,
                "audioContent": base64.b64encode(pcm).decode("ascii"),
            },
        }
        self._send_event(payload)

    def _send_event(self, payload: dict[str, Any]) -> None:
        if self.call_uuid and "callUuid" not in payload:
            payload = {**payload, "callUuid": self.call_uuid}
        self._send_text(json.dumps(payload, separators=(",", ":")))

    def kill_audio(self) -> None:
        """Clear audio currently queued for playback."""
        self._send_event({"type": "killAudio"})

    def mark(self, name: str) -> None:
        """Queue a playback marker for synchronization."""
        self._send_event({"type": "mark", "data": {"name": name}})

    def clear_marks(self) -> None:
        self._send_event({"type": "clearMarks"})

    def disconnect(self, reason: str = "complete") -> None:
        """Notify mod_audio_fork, then close its WebSocket and media bug."""
        if not self._closed:
            self._send_event({"type": "disconnect", "data": {"reason": reason}})
        self._closed = True
        self.connection.close(reason)

    def close(self) -> None:
        self._closed = True
        self.connection.close("normal")


__all__ = ["MediaSession"]
