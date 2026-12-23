# Developed By Ernest Manamela
"""Small outbound ESL client for FreeSWITCH call control."""

from __future__ import annotations

import json
import logging
import re
import socket
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from ..config import ESLConfig, optional_env, require_env
from ..errors import CallControlError, ProviderError

LOGGER = logging.getLogger(__name__)
REDACTED = "<redacted>"
SocketFactory = Callable[[tuple[str, int], float], Any]

# Extension, dialplan, and domain tokens are single shell-free words: the ESL
# command is assembled from them, so anything with whitespace is rejected.
DESTINATION_PATTERN = re.compile(r"[0-9A-Za-z*#+][0-9A-Za-z*#+_.-]{0,63}")
CONTEXT_PATTERN = re.compile(r"[0-9A-Za-z_.-]{1,64}")
DOMAIN_PATTERN = re.compile(r"[0-9A-Za-z](?:[0-9A-Za-z.-]{0,251}[0-9A-Za-z])?")
DTMF_PATTERN = re.compile(r"[0-9A-Da-d*#wW]{1,64}")
TRANSFER_LEGS = {"aleg": None, "bleg": "-bleg", "both": "-both"}


def _require_call_uuid(value: str) -> str:
    try:
        canonical = str(uuid.UUID(value))
    except (ValueError, AttributeError) as exc:
        raise CallControlError("Invalid FreeSWITCH call UUID") from exc
    if value != canonical:
        raise CallControlError("FreeSWITCH call UUID must be canonical lowercase")
    return canonical


def _reject_crlf(value: str, name: str) -> str:
    if "\r" in value or "\n" in value:
        raise CallControlError(f"{name} must not contain CR/LF")
    return value


def _require_pattern(value: object, pattern: re.Pattern[str], name: str) -> str:
    if not isinstance(value, str):
        raise CallControlError(f"{name} must be a single token")
    _reject_crlf(value, name)
    if pattern.fullmatch(value) is None:
        raise CallControlError(f"{name} must be a single token")
    return value


@dataclass(frozen=True)
class ESLCommand:
    command: str
    arguments: str = ""


@dataclass
class ESLEvent:
    """A parsed FreeSWITCH ESL event or command reply."""

    content_type: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    body: str = ""

    @classmethod
    def parse(cls, text: str) -> "ESLEvent | None":
        parsed = parse_event(text.encode("utf-8"))
        return parsed[0] if parsed else None

    @classmethod
    def parse_bytes(cls, data: bytes) -> "ESLEvent | None":
        parsed = parse_event(data)
        return parsed[0] if parsed else None


@dataclass(frozen=True)
class ExtensionStatus:
    """Registration state for one extension as reported by sofia_contact."""

    extension: str
    domain: str
    contact: str
    registered: bool


def _header_end(data: bytes) -> tuple[int, int] | None:
    crlf = data.find(b"\r\n\r\n")
    if crlf >= 0:
        return crlf, 4
    lf = data.find(b"\n\n")
    if lf >= 0:
        return lf, 2
    return None


def parse_event(data: bytes) -> tuple[ESLEvent, int] | None:
    """Parse one event, returning the event and the number of bytes consumed."""
    location = _header_end(data)
    if location is None:
        return None
    header_end, separator_length = location
    header_lines = [
        line.rstrip(b"\r").decode("utf-8", "replace")
        for line in data[:header_end].split(b"\n")
    ]
    headers: dict[str, str] = {}
    for line in header_lines:
        if ":" in line:
            name, value = line.split(":", 1)
            key = name.strip().lower()
            if key:
                headers[key] = value.strip()
            continue
        status = line.strip()
        if status.startswith("+OK") or status.startswith("-ERR"):
            headers.setdefault("reply-text", status)
            headers.setdefault("content-type", "command/reply")
        elif status:
            headers.setdefault("_status", status)

    content_length: int | None = None
    if "content-length" in headers:
        try:
            content_length = int(headers["content-length"])
        except ValueError:
            return None
        if content_length < 0:
            return None

    body_start = header_end + separator_length
    if content_length is None:
        return ESLEvent(headers.get("content-type"), headers, ""), body_start

    body_end = body_start + content_length
    if len(data) < body_end:
        return None
    body = data[body_start:body_end].decode("utf-8", "replace")
    headers["_body"] = body
    return ESLEvent(headers.get("content-type"), headers, body), body_end


def reply_text(event: ESLEvent) -> str:
    return (event.body or event.headers.get("reply-text") or event.headers.get("_status") or "").strip()


def is_ok(event: ESLEvent) -> bool:
    return reply_text(event).startswith("+OK")


class ESLClient:
    """Issue FreeSWITCH API commands over short-lived inbound ESL sockets."""

    def __init__(
        self,
        config: ESLConfig,
        *,
        socket_factory: SocketFactory | None = None,
    ) -> None:
        self.config = config
        self.socket_factory = socket_factory
        self.sock: Any = None
        self._buffer = bytearray()
        self._connected = False

    def connect(self) -> "ESLClient":
        """Authenticate when a password is configured; fail closed on errors."""
        if self._connected:
            return self
        self.sock = self._open_socket(self.config.connect_timeout_sec)
        try:
            password = optional_env(self.config.password_env)
            if password:
                self._authenticate(password)
            else:
                reply = self._read_event()
                if reply.content_type == "auth/request":
                    password = require_env(self.config.password_env)
                    self._authenticate(password)
            self._connected = True
            return self
        except Exception:
            self.close()
            raise

    def api(self, command: str) -> str:
        """Run one API command on a fresh socket and return its response text."""
        _reject_crlf(command, "ESL command")
        sock = self._open_socket(self.config.command_timeout_sec)
        saved_sock, saved_buffer = self.sock, self._buffer
        same_socket = sock is saved_sock
        self.sock = sock
        self._buffer = saved_buffer if same_socket else bytearray()
        try:
            self._authenticate(require_env(self.config.password_env))
            self._send_line(f"api {command}")
            reply = self._read_event()
        finally:
            remaining_buffer = self._buffer if same_socket else saved_buffer
            self.sock, self._buffer = saved_sock, remaining_buffer
            if not same_socket:
                close = getattr(sock, "close", None)
                if close is not None:
                    close()
        text = reply_text(reply)
        if text.startswith("-ERR"):
            raise CallControlError(f"FreeSWITCH API command failed: {command}: {text.strip()}")
        return text

    def answer(self, call_uuid: str) -> None:
        self._require_ok(self.api(f"uuid_answer {_require_call_uuid(call_uuid)}"))

    def playback(self, call_uuid: str, path: str) -> None:
        uuid_value = _require_call_uuid(call_uuid)
        self._require_ok(self.api(f"uuid_broadcast {uuid_value} {_reject_crlf(path, 'Playback path')} both"))

    def hangup(self, call_uuid: str, cause: str = "NORMAL_CLEARING") -> None:
        uuid_value = _require_call_uuid(call_uuid)
        _reject_crlf(cause, "Hangup cause")
        LOGGER.debug("Hanging up call %s with cause %s", uuid_value, cause)
        try:
            self._require_ok(self.api(f"uuid_kill {uuid_value}"))
        except CallControlError as exc:
            message = str(exc).lower()
            if "no such channel" in message or "no reply" in message:
                LOGGER.info("Call %s was already cleared before hangup", uuid_value)
                return
            raise

    def transfer(
        self,
        call_uuid: str,
        destination: str,
        *,
        leg: str = "aleg",
        dialplan: str | None = None,
        context: str | None = None,
    ) -> None:
        """Transfer a call leg to an extension using uuid_transfer."""
        uuid_value = _require_call_uuid(call_uuid)
        destination_value = _require_pattern(
            destination, DESTINATION_PATTERN, "Transfer destination"
        )
        if leg not in TRANSFER_LEGS:
            raise CallControlError("Transfer leg must be aleg, bleg or both")
        if context is not None and dialplan is None:
            raise CallControlError("Transfer context requires a dialplan")
        arguments = [uuid_value]
        flag = TRANSFER_LEGS[leg]
        if flag is not None:
            arguments.append(flag)
        arguments.append(destination_value)
        if dialplan is not None:
            arguments.append(
                _require_pattern(dialplan, CONTEXT_PATTERN, "Transfer dialplan")
            )
        if context is not None:
            arguments.append(
                _require_pattern(context, CONTEXT_PATTERN, "Transfer context")
            )
        self._require_ok(self.api(f"uuid_transfer {' '.join(arguments)}"))

    def extension_status(
        self,
        extension: str,
        domain: str,
        *,
        profile: str | None = None,
    ) -> ExtensionStatus:
        """Look up whether an extension is registered via sofia_contact."""
        user = _require_pattern(extension, DESTINATION_PATTERN, "Extension")
        domain_value = _require_pattern(domain, DOMAIN_PATTERN, "Domain")
        target = f"{user}@{domain_value}"
        if profile is not None:
            profile_value = _require_pattern(profile, CONTEXT_PATTERN, "Profile")
            target = f"{profile_value}/{target}"
        text = self.api(f"sofia_contact {target}").strip()
        if text.startswith("+OK"):
            text = text[3:].strip()
        if not text or text.startswith("error/"):
            return ExtensionStatus(
                extension=user, domain=domain_value, contact="", registered=False
            )
        return ExtensionStatus(
            extension=user, domain=domain_value, contact=text, registered=True
        )

    def send_dtmf(self, call_uuid: str, digits: str) -> None:
        """Send DTMF digits to a call (0-9, A-D, *, #, w, W)."""
        uuid_value = _require_call_uuid(call_uuid)
        if not isinstance(digits, str) or DTMF_PATTERN.fullmatch(digits) is None:
            raise CallControlError(
                "DTMF digits must be 1-64 characters of 0-9, A-D, *, #, w, or W"
            )
        self._require_ok(self.api(f"uuid_send_dtmf {uuid_value} {digits}"))

    def voicemail(
        self,
        call_uuid: str,
        mailbox: str,
        domain: str,
        *,
        profile: str = "default",
    ) -> None:
        """Hand the call to mod_voicemail through the inline dialplan.

        The voicemail application reads its profile, domain, and mailbox from
        channel variables when it has no arguments, which keeps every ESL
        command a single space-free token.
        """
        uuid_value = _require_call_uuid(call_uuid)
        mailbox_value = _require_pattern(mailbox, DESTINATION_PATTERN, "Voicemail mailbox")
        domain_value = _require_pattern(domain, DOMAIN_PATTERN, "Domain")
        profile_value = _require_pattern(profile, CONTEXT_PATTERN, "Voicemail profile")
        for name, value in (
            ("voicemail_profile_name", profile_value),
            ("voicemail_domain_name", domain_value),
            ("voicemail_id", mailbox_value),
        ):
            self._require_ok(self.api(f"uuid_setvar {uuid_value} {name} {value}"))
        self._require_ok(self.api(f"uuid_transfer {uuid_value} voicemail inline"))

    def start_audio_fork(
        self,
        call_uuid: str,
        websocket_url: str,
        *,
        sample_rate: int = 16000,
        mix_type: str = "mixed",
        bug_name: str | None = None,
        metadata: dict[str, Any] | None = None,
        bidirectional_audio: bool = True,
        binary_audio_stream: bool = True,
    ) -> None:
        """Attach mod_audio_fork; runtime configs must explicitly enable it."""
        if self.config.audio_fork_available is False:
            raise CallControlError("mod_audio_fork is not enabled in configuration")
        uuid_value = _require_call_uuid(call_uuid)
        _reject_crlf(websocket_url, "Media WebSocket URL")
        if mix_type == "stereo":
            raise CallControlError("stereo media is not supported without deinterleaving")
        if mix_type not in {"mono", "mixed"}:
            raise CallControlError("mix_type must be mono or mixed")
        selected_bug_name = bug_name or self.config.bug_name
        _reject_crlf(selected_bug_name, "Audio fork bug name")
        if not selected_bug_name or any(character.isspace() for character in selected_bug_name):
            raise CallControlError("Audio fork bug name must be a single token")
        initial_metadata = dict(metadata or {})
        initial_metadata["callUuid"] = uuid_value
        payload = json.dumps(initial_metadata, separators=(",", ":"), sort_keys=True)
        arguments = (
            f"{uuid_value} start {websocket_url} {mix_type} {sample_rate} "
            f"{selected_bug_name} {payload} "
            f"{str(bidirectional_audio).lower()} {str(binary_audio_stream).lower()} {sample_rate}"
        )
        self._require_ok(self.api(f"uuid_audio_fork {arguments}"))

    def stop_audio_fork(self, call_uuid: str) -> None:
        self._require_ok(self.api(f"uuid_audio_fork {_require_call_uuid(call_uuid)} stop"))

    def close(self) -> None:
        if self.sock is None:
            return
        close = getattr(self.sock, "close", None)
        if close is not None:
            close()
        self.sock = None
        self._connected = False
        self._buffer.clear()

    def _authenticate(self, password: str) -> None:
        self._send_auth(password)
        reply = self._read_event()
        if reply.content_type == "auth/request":
            reply = self._read_event()
        if reply_text(reply).startswith("-ERR"):
            raise ProviderError("ESL authentication failed")

    def _open_socket(self, timeout: float) -> Any:
        address = (self.config.host, self.config.port)
        if self.socket_factory is None:
            sock = socket.create_connection(address, timeout=timeout)
        else:
            sock = self.socket_factory(address, timeout)
        settimeout = getattr(sock, "settimeout", None)
        if settimeout is not None:
            settimeout(timeout)
        return sock

    def _send_auth(self, password: str) -> None:
        # Never log the resolved secret; only the redaction marker is safe.
        self._send_line(f"auth {password}", log=f"ESL auth command: auth {REDACTED}")

    def _send_line(self, payload: str, *, log: str | None = None) -> None:
        if self.sock is None:
            raise CallControlError("FreeSWITCH ESL connection is not open")
        LOGGER.debug("%s", log if log is not None else f"ESL command: {payload}")
        self.sock.sendall(payload.encode("utf-8") + b"\n\n")

    def _read_event(self) -> ESLEvent:
        if self.sock is None:
            raise CallControlError("FreeSWITCH ESL connection is not open")
        data = bytearray(self._buffer)
        self._buffer.clear()
        limit = self.config.response_limit_bytes
        while True:
            parsed = parse_event(bytes(data))
            if parsed is not None:
                event, consumed = parsed
                self._buffer = bytearray(data[consumed:])
                return event
            if len(data) >= limit:
                raise CallControlError("FreeSWITCH ESL response exceeded the size limit")
            remaining = max(1, min(4096, limit - len(data)))
            chunk = self.sock.recv(remaining)
            if not chunk:
                raise CallControlError("FreeSWITCH ESL connection closed")
            data.extend(chunk)

    @staticmethod
    def _require_ok(text: str) -> None:
        if not text.startswith("+OK"):
            raise CallControlError(f"FreeSWITCH command failed: {text}")


# Backwards-compatible name for earlier imports.
EventHeaders = ESLEvent

__all__ = [
    "DTMF_PATTERN",
    "ESLClient",
    "ESLCommand",
    "ESLEvent",
    "EventHeaders",
    "ExtensionStatus",
    "is_ok",
    "reply_text",
]
