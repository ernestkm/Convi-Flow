# Developed By Ernest Manamela
"""Minimal RFC 6455 WebSocket server support for mod_audio_fork.

This intentionally avoids third-party WebSocket packages so the Convi-Flow
slice can run with only PyYAML installed. It implements what the FreeSWITCH
media fork needs: handshake, text/binary frames, ping/pong, and close.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import os
import socket
import ssl
import struct
from dataclasses import dataclass
from typing import Mapping

from ..config import optional_env
from ..errors import MediaProtocolError

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
AUDIO_SUBPROTOCOL = "audio.drachtio.org"
MAX_HEADER_BYTES = 8192
MAX_CONTROL_FRAME_BYTES = 8192
MAX_FRAME_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class WebSocketFrame:
    opcode: int
    payload: bytes
    fin: bool = True


def parse_handshake(data: bytes) -> tuple[str, str, dict[str, str]]:
    """Parse an HTTP Upgrade request into method, path, and headers."""
    if len(data) > MAX_HEADER_BYTES:
        raise MediaProtocolError("WebSocket handshake headers are too large")
    text = data.decode("iso-8859-1")
    lines = text.split("\r\n")
    if not lines or not lines[0]:
        raise MediaProtocolError("Empty WebSocket handshake")
    parts = lines[0].split()
    if len(parts) != 3:
        raise MediaProtocolError("Malformed WebSocket request line")
    method, path, _version = parts
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if not line:
            break
        if ":" not in line:
            raise MediaProtocolError("Malformed WebSocket header")
        key, value = line.split(":", 1)
        headers[key.strip().lower()] = value.strip()
    return method.upper(), path, headers


def build_handshake_response(key: str, requested_protocol: str | None = None) -> bytes:
    """Build the 101 Switching Protocols response."""
    accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode("ascii")).digest()).decode("ascii")
    lines = [
        "HTTP/1.1 101 Switching Protocols",
        "Upgrade: websocket",
        "Connection: Upgrade",
        f"Sec-WebSocket-Accept: {accept}",
    ]
    protocols = [item.strip() for item in (requested_protocol or "").split(",") if item.strip()]
    if AUDIO_SUBPROTOCOL in protocols:
        lines.append(f"Sec-WebSocket-Protocol: {AUDIO_SUBPROTOCOL}")
    lines.extend(["", ""])
    return "\r\n".join(lines).encode("ascii")


def _header_for_expected_error(status: int, reason: str) -> bytes:
    body = reason.encode("utf-8")
    return (
        f"HTTP/1.1 {status} {reason}\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Connection: close\r\n\r\n"
    ).encode("ascii") + body


def validate_handshake(
    method: str,
    path: str,
    headers: Mapping[str, str],
    expected_path: str,
    expected_user: str | None = None,
    expected_password: str | None = None,
) -> str:
    """Validate handshake requirements and return the websocket key."""
    if method != "GET":
        raise MediaProtocolError("WebSocket handshake must use GET")
    if path.split("?", 1)[0] != expected_path:
        raise MediaProtocolError("WebSocket handshake path is not allowed")
    if headers.get("upgrade", "").lower() != "websocket":
        raise MediaProtocolError("Missing websocket Upgrade header")
    if "upgrade" not in headers.get("connection", "").lower():
        raise MediaProtocolError("Missing Upgrade connection header")
    key = headers.get("sec-websocket-key")
    if not key:
        raise MediaProtocolError("Missing Sec-WebSocket-Key header")
    try:
        decoded = base64.b64decode(key, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise MediaProtocolError("Invalid Sec-WebSocket-Key header") from exc
    if len(decoded) != 16:
        raise MediaProtocolError("Invalid Sec-WebSocket-Key length")

    if bool(expected_user) != bool(expected_password):
        raise MediaProtocolError("Media basic auth is incompletely configured")
    if expected_user and expected_password:
        authorization = headers.get("authorization", "")
        if not authorization.lower().startswith("basic "):
            raise MediaProtocolError("Unauthorized: missing media Basic Auth credentials")
        try:
            raw = base64.b64decode(authorization.split(None, 1)[1], validate=True).decode("utf-8")
            supplied_user, supplied_password = raw.split(":", 1)
        except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
            raise MediaProtocolError("Unauthorized: invalid media Basic Auth credentials") from exc
        if not hmac.compare_digest(supplied_user, expected_user) or not hmac.compare_digest(
            supplied_password, expected_password
        ):
            raise MediaProtocolError("Unauthorized: media Basic Auth credentials are not valid")
    return key


def encode_frame(payload: bytes, opcode: int = 0x2) -> bytes:
    """Encode an unmasked server-to-client WebSocket frame."""
    if opcode not in {0x1, 0x2, 0x8, 0x9, 0xA}:
        raise MediaProtocolError(f"Unsupported WebSocket opcode {opcode}")
    length = len(payload)
    header = bytearray([0x80 | opcode])
    if length < 126:
        header.append(length)
    elif length < 65536:
        header.append(126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", length))
    return bytes(header) + payload


def encode_text_frame(payload: str) -> bytes:
    """Encode a UTF-8 text frame."""
    return encode_frame(payload.encode("utf-8"), opcode=0x1)


def encode_binary_frame(payload: bytes) -> bytes:
    """Encode a binary frame."""
    return encode_frame(payload, opcode=0x2)


def decode_frames(buffer: bytes, *, require_mask: bool = False) -> tuple[list[WebSocketFrame], bytes]:
    """Decode complete frames from a byte buffer, returning the remainder."""
    frames: list[WebSocketFrame] = []
    offset = 0
    while len(buffer) - offset >= 2:
        first, second = buffer[offset], buffer[offset + 1]
        fin = bool(first & 0x80)
        opcode = first & 0x0F
        masked = bool(second & 0x80)
        length = second & 0x7F
        if first & 0x70:
            raise MediaProtocolError("WebSocket RSV bits are not supported")
        if opcode not in {0x0, 0x1, 0x2, 0x8, 0x9, 0xA}:
            raise MediaProtocolError(f"Unsupported WebSocket opcode {opcode}")
        if opcode >= 0x8:
            if not fin:
                raise MediaProtocolError("Fragmented WebSocket control frames are not allowed")
            if length > 125:
                raise MediaProtocolError("WebSocket control frame exceeds the 125-byte limit")
        if require_mask and not masked:
            raise MediaProtocolError("Client WebSocket frames must be masked")
        cursor = offset + 2
        if length == 126:
            if len(buffer) - cursor < 2:
                break
            length = struct.unpack_from("!H", buffer, cursor)[0]
            cursor += 2
        elif length == 127:
            if len(buffer) - cursor < 8:
                break
            length = struct.unpack_from("!Q", buffer, cursor)[0]
            cursor += 8
        if length > MAX_FRAME_BYTES:
            raise MediaProtocolError("WebSocket frame is too large")
        mask_key = b""
        if masked:
            if len(buffer) - cursor < 4:
                break
            mask_key = buffer[cursor : cursor + 4]
            cursor += 4
        total = cursor + length
        if len(buffer) < total:
            break
        payload = buffer[cursor:total]
        if masked:
            payload = bytes(byte ^ mask_key[index % 4] for index, byte in enumerate(payload))
        frames.append(WebSocketFrame(opcode=opcode, payload=payload, fin=fin))
        offset = total
    return frames, buffer[offset:]


def decode_frame(buffer: bytes) -> tuple[int, bytes, bool]:
    """Decode exactly one complete frame into ``(opcode, payload, fin)``."""
    frames, remainder = decode_frames(buffer)
    if not frames:
        raise MediaProtocolError("incomplete WebSocket frame")
    if remainder or len(frames) != 1:
        raise MediaProtocolError("Expected exactly one complete WebSocket frame")
    frame = frames[0]
    return frame.opcode, frame.payload, frame.fin


class WebSocketConnection:
    """A single accepted WebSocket connection."""

    def __init__(
        self,
        sock: socket.socket,
        timeout: float = 30.0,
        *,
        expected_path: str = "/media",
        basic_auth_user_env: str | None = None,
        basic_auth_password_env: str | None = None,
    ) -> None:
        self.sock = sock
        self.sock.settimeout(timeout)
        self.expected_path = expected_path
        self.basic_auth_user_env = basic_auth_user_env
        self.basic_auth_password_env = basic_auth_password_env
        self._buffer = b""
        self._pending: list[WebSocketFrame] = []
        self._fragments = bytearray()
        self._fragment_opcode: int | None = None
        self._closed = False

    def __enter__(self) -> "WebSocketConnection":
        return self

    def __exit__(self, _exc_type: object, _exc: object, _traceback: object) -> None:
        self.close()

    def recv_exact(self, count: int) -> bytes:
        chunks: list[bytes] = []
        remaining = count
        while remaining > 0:
            chunk = self.sock.recv(remaining)
            if not chunk:
                raise MediaProtocolError("WebSocket peer closed during handshake")
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def handshake(
        self,
        expected_path: str | None = None,
        expected_user: str | None = None,
        expected_password: str | None = None,
    ) -> str:
        path = expected_path or self.expected_path
        user = expected_user
        password = expected_password
        if user is None and password is None and (self.basic_auth_user_env or self.basic_auth_password_env):
            user = optional_env(self.basic_auth_user_env)
            password = optional_env(self.basic_auth_password_env)
            if not user or not password:
                raise MediaProtocolError("Media basic auth credentials are unavailable")
        raw = b""
        while b"\r\n\r\n" not in raw:
            if len(raw) >= MAX_HEADER_BYTES:
                self.sock.sendall(_header_for_expected_error(431, "Request Header Fields Too Large"))
                raise MediaProtocolError("WebSocket handshake headers are too large")
            chunk = self.sock.recv(4096)
            if not chunk:
                raise MediaProtocolError("WebSocket peer closed before completing handshake")
            raw += chunk
            if len(raw) >= 4 and not raw.startswith(b"GET ") and b"\r\n\r\n" not in raw:
                raise MediaProtocolError("WebSocket handshake must use GET")
        header_blob, _, trailing = raw.partition(b"\r\n\r\n")
        method, request_path, headers = parse_handshake(header_blob + b"\r\n\r\n")
        try:
            key = validate_handshake(method, request_path, headers, path, user, password)
        except MediaProtocolError:
            self.sock.sendall(_header_for_expected_error(401, "Unauthorized"))
            raise
        self.sock.sendall(build_handshake_response(key, headers.get("sec-websocket-protocol")))
        self._buffer = trailing
        return request_path

    def recv_frame(self) -> WebSocketFrame | None:
        while True:
            if self._pending:
                frame = self._pending.pop(0)
                message = self._assemble(frame)
                if message is not None:
                    return message
                continue
            frames, self._buffer = decode_frames(self._buffer, require_mask=True)
            if frames:
                self._pending.extend(frames)
                continue
            chunk = self.sock.recv(65536)
            if not chunk:
                return None
            self._buffer += chunk

    def _assemble(self, frame: WebSocketFrame) -> WebSocketFrame | None:
        """Reassemble fragmented data messages; control frames pass through."""
        if frame.opcode >= 0x8:
            return frame
        if frame.opcode == 0x0:
            if self._fragment_opcode is None:
                raise MediaProtocolError(
                    "WebSocket continuation frame without a started message"
                )
            self._fragments.extend(frame.payload)
            if len(self._fragments) > MAX_FRAME_BYTES:
                raise MediaProtocolError("WebSocket message is too large")
            if not frame.fin:
                return None
            message = WebSocketFrame(
                opcode=self._fragment_opcode, payload=bytes(self._fragments), fin=True
            )
            self._fragments.clear()
            self._fragment_opcode = None
            return message
        if self._fragment_opcode is not None:
            raise MediaProtocolError(
                "WebSocket data frame received while a fragmented message is open"
            )
        if frame.fin:
            return frame
        self._fragment_opcode = frame.opcode
        self._fragments.extend(frame.payload)
        if len(self._fragments) > MAX_FRAME_BYTES:
            raise MediaProtocolError("WebSocket message is too large")
        return None

    def _receive_typed_frame(self, opcode: int) -> WebSocketFrame:
        while True:
            frame = self.recv_frame()
            if frame is None:
                raise MediaProtocolError("WebSocket peer closed")
            if frame.opcode == 0x9:
                self.send_frame(frame.payload, opcode=0xA)
                continue
            if frame.opcode == 0xA:
                continue
            if frame.opcode == 0x8:
                raise MediaProtocolError("WebSocket peer sent a close frame")
            if frame.opcode != opcode:
                raise MediaProtocolError(f"Expected WebSocket opcode {opcode}, got {frame.opcode}")
            if len(frame.payload) > MAX_CONTROL_FRAME_BYTES:
                raise MediaProtocolError("WebSocket control frame exceeds size limit")
            return frame

    def receive_text(self) -> str:
        frame = self._receive_typed_frame(0x1)
        try:
            return frame.payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise MediaProtocolError("WebSocket text frame is not valid UTF-8") from exc

    def receive_binary(self) -> bytes:
        return self._receive_typed_frame(0x2).payload

    def send_frame(self, payload: bytes, opcode: int = 0x2) -> None:
        if opcode >= 0x8 and len(payload) > 125:
            raise MediaProtocolError("WebSocket control frame exceeds the 125-byte limit")
        self.sock.sendall(encode_frame(payload, opcode))

    def send_text(self, value: str) -> None:
        self.sock.sendall(encode_text_frame(value))

    def send_binary(self, payload: bytes) -> None:
        self.sock.sendall(encode_binary_frame(payload))

    def send_json(self, value: dict) -> None:
        import json

        self.send_text(json.dumps(value, separators=(",", ":")))

    def close(self, reason: str = "normal") -> None:
        if self._closed:
            return
        self._closed = True
        payload = struct.pack("!H", 1000) + reason.encode("utf-8")[:123]
        try:
            self.sock.sendall(encode_frame(payload, opcode=0x8))
        except OSError:
            pass
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


class WebSocketServer:
    """Single-interface TCP/WebSocket listener."""

    def __init__(
        self,
        host: str,
        port: int,
        *,
        expected_path: str = "/media",
        basic_auth_user_env: str | None = None,
        basic_auth_password_env: str | None = None,
        tls_certfile: str | None = None,
        tls_keyfile: str | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.expected_path = expected_path
        self.basic_auth_user_env = basic_auth_user_env
        self.basic_auth_password_env = basic_auth_password_env
        self.tls_certfile = tls_certfile
        self.tls_keyfile = tls_keyfile
        self._sock: socket.socket | None = None

    def bind(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.listen(8)
        self._sock = sock

    def accept(self, timeout: float | None = None) -> WebSocketConnection:
        if self._sock is None:
            raise MediaProtocolError("WebSocket server is not bound")
        self._sock.settimeout(timeout)
        raw, _address = self._sock.accept()
        if self.tls_certfile and self.tls_keyfile:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(certfile=self.tls_certfile, keyfile=self.tls_keyfile)
            raw = context.wrap_socket(raw, server_side=True)
        return WebSocketConnection(
            raw,
            timeout=30.0,
            expected_path=self.expected_path,
            basic_auth_user_env=self.basic_auth_user_env,
            basic_auth_password_env=self.basic_auth_password_env,
        )

    def close(self) -> None:
        if self._sock is not None:
            self._sock.close()
            self._sock = None


def websocket_url(host: str, port: int, path: str) -> str:
    scheme = "wss" if os.environ.get("CONVIFLOW_MEDIA_TLS") == "1" else "ws"
    return f"{scheme}://{host}:{port}{path}"
