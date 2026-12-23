# Developed By Ernest Manamela
"""WebSocket framing, media session, and ESL parsing tests."""

from __future__ import annotations

import base64
import json
import logging
import os
import socket
import struct
import unittest
from dataclasses import dataclass, replace
from pathlib import Path
from unittest.mock import patch

from conviflow.config import ESLConfig
from conviflow.errors import CallControlError, ConfigError, MediaProtocolError, ProviderError
from conviflow.freeswitch.esl import ESLClient, ESLEvent, ExtensionStatus
from conviflow.media.session import MediaSession
from conviflow.media.websocket import (
    MAX_CONTROL_FRAME_BYTES,
    WebSocketConnection,
    WebSocketFrame,
    decode_frame,
    encode_binary_frame,
    encode_text_frame,
)

from .fakes import FakeSocket

CALL_UUID = "6d5649b7-badf-47da-befd-5c56e1d06fb7"
MODULE_MESSAGES = json.loads(
    (Path(__file__).parent / "fixtures" / "mod_audio_fork_messages.json").read_text(encoding="utf-8")
)


def encode_client_frame(payload: str | bytes, opcode: int = 0x1, fin: bool = True) -> bytes:
    data = payload.encode("utf-8") if isinstance(payload, str) else payload
    mask = b"\x01\x02\x03\x04"
    header = bytearray([(0x80 if fin else 0x00) | opcode])
    if len(data) < 126:
        header.append(0x80 | len(data))
    elif len(data) < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", len(data)))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", len(data)))
    masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(data))
    return bytes(header) + mask + masked


def handshake_request(key: str = "dGhlIHNhbXBsZSBub25jZQ==") -> bytes:
    return (
        b"GET /media HTTP/1.1\r\n"
        b"Host: 127.0.0.1:8091\r\n"
        b"Upgrade: websocket\r\n"
        b"Connection: Upgrade\r\n"
        b"Sec-WebSocket-Key: " + key.encode() + b"\r\n"
        b"Sec-WebSocket-Version: 13\r\n\r\n"
    )


@dataclass
class DummyConnection:
    texts: list[str]
    binary: list[bytes] = None  # type: ignore[assignment]
    closes: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.binary is None:
            self.binary = []
        if self.closes is None:
            self.closes = []

    def send_text(self, payload: str) -> None:
        self.texts.append(payload)

    def send_binary(self, payload: bytes) -> None:
        self.binary.append(payload)

    def close(self, reason: str = "normal") -> None:
        self.closes.append(reason)


class BrokenConnection(DummyConnection):
    """Connection whose peer has gone away: every send raises."""

    def __init__(self) -> None:
        super().__init__([])
        self.attempts = 0

    def send_text(self, payload: str) -> None:
        self.attempts += 1
        raise BrokenPipeError(32, "Broken pipe")

    def send_binary(self, payload: bytes) -> None:
        self.attempts += 1
        raise BrokenPipeError(32, "Broken pipe")


class StubSocket:
    def settimeout(self, _timeout: float) -> None:
        return None


class ResetOnRecvConnection:
    def __init__(self) -> None:
        self.sock = StubSocket()

    def recv_frame(self) -> None:
        raise ConnectionResetError(104, "Connection reset by peer")

    def close(self, reason: str = "normal") -> None:
        return None


class PingSendFailureConnection:
    def __init__(self) -> None:
        self.sock = StubSocket()
        self.sent_pongs = 0

    def recv_frame(self) -> WebSocketFrame:
        return WebSocketFrame(opcode=0x9, payload=b"ping")

    def send_frame(self, payload: bytes, opcode: int = 0x2) -> None:
        self.sent_pongs += 1
        raise BrokenPipeError(32, "Broken pipe")

    def close(self, reason: str = "normal") -> None:
        return None


class WebSocketTests(unittest.TestCase):
    def test_text_and_binary_frames_round_trip(self) -> None:
        payload = "héllo 👋"
        frame = encode_text_frame(payload)
        opcode, decoded, fin = decode_frame(frame)
        self.assertEqual((opcode, decoded, fin), (0x1, payload.encode(), True))

        binary = bytes(range(256))
        opcode, decoded, fin = decode_frame(encode_binary_frame(binary))
        self.assertEqual((opcode, decoded, fin), (0x2, binary, True))

    def test_decode_requires_complete_frames(self) -> None:
        frame = encode_text_frame("hello")
        with self.assertRaisesRegex(MediaProtocolError, "incomplete"):
            decode_frame(frame[:-1])

    def test_connection_handshake_and_echo(self) -> None:
        incoming = handshake_request() + encode_client_frame("ping") + encode_client_frame(b"\x01\x00", 0x2)
        fake = FakeSocket(incoming)
        connection = WebSocketConnection(fake)
        with connection:
            self.assertEqual(connection.handshake(), "/media")
            self.assertEqual(connection.receive_text(), "ping")
            self.assertEqual(connection.receive_binary(), b"\x01\x00")
            connection.send_text("pong")
            connection.send_binary(b"\x02\x00")

        response = b"".join(fake.sent)
        self.assertIn(b"101 Switching Protocols", response)
        self.assertIn(b"Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=", response)
        self.assertIn(encode_text_frame("pong"), response)
        self.assertIn(encode_binary_frame(b"\x02\x00"), response)
        self.assertTrue(fake.closed)

    def test_close_frame_includes_normal_closure_status(self) -> None:
        fake = FakeSocket()
        connection = WebSocketConnection(fake)
        connection.close("normal")
        opcode, payload, fin = decode_frame(fake.sent[0])
        self.assertEqual((opcode, fin), (0x8, True))
        self.assertEqual(payload[:2], struct.pack("!H", 1000))
        self.assertEqual(payload[2:], b"normal")

    def test_connection_rejects_bad_handshake(self) -> None:
        fake = FakeSocket(b"GET /media HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        connection = WebSocketConnection(fake)
        with self.assertRaisesRegex(MediaProtocolError, "Upgrade"):
            connection.handshake()

    def test_connection_optional_basic_auth(self) -> None:
        with patch.dict(
            os.environ,
            {"UNITTEST_MEDIA_USER": "agent", "UNITTEST_MEDIA_PASSWORD": "unit-test-key"},
        ):
            connection = WebSocketConnection(
                FakeSocket(handshake_request()),
                basic_auth_user_env="UNITTEST_MEDIA_USER",
                basic_auth_password_env="UNITTEST_MEDIA_PASSWORD",
            )
            with self.assertRaisesRegex(MediaProtocolError, "Unauthorized"):
                connection.handshake()

        request = (
            b"GET /media HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            b"Upgrade: websocket\r\nConnection: Upgrade\r\n"
            b"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
            b"Sec-WebSocket-Version: 13\r\n"
            b"Authorization: Basic YWdlbnQ6dW5pdC10ZXN0LWtleQ==\r\n\r\n"
        )
        with patch.dict(
            os.environ,
            {"UNITTEST_MEDIA_USER": "agent", "UNITTEST_MEDIA_PASSWORD": "unit-test-key"},
        ):
            connection = WebSocketConnection(
                FakeSocket(request),
                basic_auth_user_env="UNITTEST_MEDIA_USER",
                basic_auth_password_env="UNITTEST_MEDIA_PASSWORD",
            )
            self.assertEqual(connection.handshake(), "/media")

    def test_control_frames_are_bounded(self) -> None:
        oversized = encode_client_frame("x" * (MAX_CONTROL_FRAME_BYTES + 1))
        connection = WebSocketConnection(FakeSocket(handshake_request() + oversized))
        connection.handshake()
        with self.assertRaisesRegex(MediaProtocolError, "size limit"):
            connection.receive_text()

    def test_ping_is_answered_with_pong(self) -> None:
        mask = b"\x01\x02\x03\x04"
        payload = b"data"
        masked_payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        ping = struct.pack("!BB", 0x89, 0x84) + mask + masked_payload
        fake = FakeSocket(handshake_request() + ping + encode_client_frame("after ping"))
        connection = WebSocketConnection(fake)
        connection.handshake()
        self.assertEqual(connection.receive_text(), "after ping")
        self.assertIn(struct.pack("!BB", 0x8A, 4) + b"data", b"".join(fake.sent))


class MediaSessionTests(unittest.TestCase):
    def test_metadata_utf8_text_and_disconnect(self) -> None:
        connection = DummyConnection([])
        session = MediaSession(connection, binary_playback=False)
        session.handle_text(json.dumps({"event": "connect", "callUuid": CALL_UUID, "sampleRate": 16000}))
        self.assertEqual(session.call_uuid, CALL_UUID)
        self.assertEqual(session.metadata["event"], "connect")
        session.handle_text("plain status")
        self.assertEqual(session.metadata["text"], "plain status")
        session.disconnect("finished")
        self.assertEqual(connection.closes, ["finished"])
        self.assertEqual(json.loads(connection.texts[-1])["type"], "disconnect")

    def test_binary_playback_and_json_fallback(self) -> None:
        binary_connection = DummyConnection([])
        binary_session = MediaSession(binary_connection, binary_playback=True)
        binary_session.play_pcm(b"\x01\x00\x02\x00")
        self.assertEqual(binary_connection.binary, [b"\x01\x00\x02\x00"])
        self.assertEqual(binary_connection.texts, [])

        json_connection = DummyConnection([])
        json_session = MediaSession(json_connection, binary_playback=False)
        json_session.play_pcm(b"\x03\x00")
        self.assertEqual(json_connection.binary, [])
        message = json.loads(json_connection.texts[0])
        self.assertEqual(message["type"], MODULE_MESSAGES["playAudio"]["type"])
        self.assertEqual(message["data"]["audioContent"], base64.b64encode(b"\x03\x00").decode())

    def test_playback_uses_configured_sample_rate(self) -> None:
        connection = DummyConnection([])
        session = MediaSession(connection, binary_playback=True, sample_rate=8000)
        session.play_pcm(b"\x01\x00" * 2000)
        self.assertEqual([len(chunk) for chunk in connection.binary], [1600, 1600, 800])

        json_connection = DummyConnection([])
        json_session = MediaSession(json_connection, binary_playback=False, sample_rate=8000)
        json_session.play_pcm(b"\x03\x00")
        message = json.loads(json_connection.texts[0])
        self.assertEqual(message["data"]["sampleRate"], 8000)

    def test_control_messages_and_kill(self) -> None:
        connection = DummyConnection([])
        session = MediaSession(connection, binary_playback=True, call_uuid=CALL_UUID)
        session.kill_audio()
        session.mark("greeting")
        session.clear_marks()
        payloads = [json.loads(item) for item in connection.texts]
        self.assertEqual(payloads[0]["type"], MODULE_MESSAGES["killAudio"]["type"])
        self.assertEqual(payloads[1]["type"], MODULE_MESSAGES["mark"]["type"])
        self.assertEqual(payloads[2]["type"], MODULE_MESSAGES["clearMarks"]["type"])
        self.assertEqual(payloads[0]["callUuid"], CALL_UUID)

    def test_play_pcm_tolerates_closed_peer(self) -> None:
        connection = BrokenConnection()
        session = MediaSession(connection, binary_playback=True)
        session.play_pcm(b"\x01\x00" * 4000)
        self.assertTrue(session.closed)
        session.play_pcm(b"\x02\x00")
        self.assertEqual(connection.attempts, 1)

    def test_control_messages_tolerate_closed_peer(self) -> None:
        connection = BrokenConnection()
        session = MediaSession(connection, binary_playback=False)
        session.kill_audio()
        self.assertTrue(session.closed)
        session.kill_audio()
        session.mark("greeting")
        self.assertEqual(connection.attempts, 1)

    def test_fragmented_client_message_is_reassembled(self) -> None:
        connection = WebSocketConnection(
            FakeSocket(
                handshake_request()
                + encode_client_frame("hel", opcode=0x1, fin=False)
                + encode_client_frame("lo", opcode=0x0)
            )
        )
        connection.handshake("/media")
        frame = connection.recv_frame()
        self.assertEqual((frame.opcode, frame.payload, frame.fin), (0x1, b"hello", True))

    def test_fragmented_binary_message_is_reassembled(self) -> None:
        connection = WebSocketConnection(
            FakeSocket(
                handshake_request()
                + encode_client_frame(b"\x01\x02", opcode=0x2, fin=False)
                + encode_client_frame(b"\x03", opcode=0x0, fin=False)
                + encode_client_frame(b"\x04", opcode=0x0)
            )
        )
        connection.handshake("/media")
        frame = connection.recv_frame()
        self.assertEqual((frame.opcode, frame.payload), (0x2, b"\x01\x02\x03\x04"))

    def test_fragmented_message_size_is_capped(self) -> None:
        connection = WebSocketConnection(
            FakeSocket(
                handshake_request()
                + encode_client_frame(b"x" * 6, opcode=0x1, fin=False)
                + encode_client_frame(b"y" * 6, opcode=0x0)
            )
        )
        connection.handshake("/media")
        with patch("conviflow.media.websocket.MAX_FRAME_BYTES", 10):
            with self.assertRaisesRegex(MediaProtocolError, "too large"):
                connection.recv_frame()

    def test_continuation_without_started_message_is_rejected(self) -> None:
        connection = WebSocketConnection(
            FakeSocket(handshake_request() + encode_client_frame("x", opcode=0x0))
        )
        connection.handshake("/media")
        with self.assertRaisesRegex(MediaProtocolError, "continuation"):
            connection.recv_frame()

    def test_live_loop_treats_connection_reset_as_peer_close(self) -> None:
        connection = ResetOnRecvConnection()
        session = MediaSession(connection)  # type: ignore[arg-type]
        with self.assertLogs("conviflow.media.session", level="INFO") as captured:
            session.run(on_audio=lambda _pcm: None, on_event=lambda _event: None)
        self.assertTrue(session.closed)
        self.assertIn("Media peer closed", "\n".join(captured.output))

    def test_live_loop_treats_pong_send_failure_as_peer_close(self) -> None:
        connection = PingSendFailureConnection()
        session = MediaSession(connection)  # type: ignore[arg-type]
        with self.assertLogs("conviflow.media.session", level="INFO"):
            session.run(on_audio=lambda _pcm: None, on_event=lambda _event: None)
        self.assertTrue(session.closed)
        self.assertEqual(connection.sent_pongs, 1)

    def test_live_loop_rejects_unmasked_client_frames(self) -> None:
        connection = WebSocketConnection(FakeSocket(handshake_request() + encode_text_frame("status")))
        session = MediaSession(connection)
        session.handshake("/media")
        with self.assertRaisesRegex(MediaProtocolError, "masked"):
            session.run(on_audio=lambda _pcm: None, on_event=lambda _event: None)

    def test_live_loop_rejects_rsv_bits(self) -> None:
        frame = bytearray(encode_client_frame("status"))
        frame[0] |= 0x40
        connection = WebSocketConnection(FakeSocket(handshake_request() + bytes(frame)))
        session = MediaSession(connection)
        session.handshake("/media")
        with self.assertRaisesRegex(MediaProtocolError, "RSV"):
            session.run(on_audio=lambda _pcm: None, on_event=lambda _event: None)

    def test_live_loop_rejects_oversized_control_frames(self) -> None:
        payload = b"x" * 126
        mask = b"\x01\x02\x03\x04"
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        ping = struct.pack("!BBH", 0x89, 0xFE, len(payload)) + mask + masked
        connection = WebSocketConnection(FakeSocket(handshake_request() + ping))
        session = MediaSession(connection)
        session.handshake("/media")
        with self.assertRaisesRegex(MediaProtocolError, "125"):
            session.run(on_audio=lambda _pcm: None, on_event=lambda _event: None)

    def test_invalid_json_is_rejected(self) -> None:
        session = MediaSession(DummyConnection([]))
        with self.assertRaisesRegex(MediaProtocolError, "invalid JSON"):
            session.handle_text("{not json")

    def test_idle_timeout(self) -> None:
        connection = DummyConnection([])
        session = MediaSession(connection, idle_timeout_sec=1.0)
        with patch("conviflow.media.session.time.monotonic", side_effect=[0.0, 2.0]):
            with self.assertRaises(TimeoutError):
                session.wait_for_audio(timeout=0.1, poll_interval=0.01)


class ESLEventTests(unittest.TestCase):
    def test_command_reply_parsing(self) -> None:
        event = ESLEvent.parse(
            "Content-Type: command/reply\r\n"
            "Reply-Text: +OK accepted\r\n"
            "Socket-Mode: async\r\n\r\n"
        )
        self.assertIsNotNone(event)
        assert event is not None
        self.assertEqual(event.content_type, "command/reply")
        self.assertEqual(event.headers["reply-text"], "+OK accepted")

    def test_plain_event_parsing(self) -> None:
        event = ESLEvent.parse(
            "Event-Name: CHANNEL_HANGUP_COMPLETE\r\n"
            "Unique-ID: 6d5649b7-badf-47da-befd-5c56e1d06fb7\r\n\r\n"
        )
        self.assertIsNotNone(event)
        assert event is not None
        self.assertEqual(event.headers["unique-id"], "6d5649b7-badf-47da-befd-5c56e1d06fb7")

    def test_incomplete_event_returns_none(self) -> None:
        self.assertIsNone(ESLEvent.parse("Content-Type: command/reply\r\n\r"))


class ESLConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = ESLConfig(
            host="127.0.0.1",
            port=8021,
            password_env="UNITTEST_ESL_PASSWORD",
            connect_timeout_sec=2.0,
            command_timeout_sec=3.0,
            response_limit_bytes=4096,
            audio_fork_available=True,
        )

    def test_esl_password_is_not_logged(self) -> None:
        stream = _capture_logs()
        with self.assertLogs("conviflow.freeswitch.esl", level="DEBUG") as captured:
            with patch.dict(os.environ, {"UNITTEST_ESL_PASSWORD": "super-secret-esl-password"}):
                client = ESLClient(
                    self.config,
                    socket_factory=lambda _address, _timeout: FakeSocket(b"+OK\r\n\r\n"),
                )
                client.connect()
        output = "\n".join(captured.output) + stream.getvalue()
        self.assertNotIn("super-secret-esl-password", output)
        self.assertIn("<redacted>", output)
        stream.close()

    def test_auth_failure_raises_provider_error(self) -> None:
        fake = FakeSocket(b"-ERR bad password\r\n\r\n")
        with patch.dict(os.environ, {"UNITTEST_ESL_PASSWORD": "unit-test-key"}):
            client = ESLClient(
                self.config,
                socket_factory=lambda _address, _timeout: fake,
            )
            with self.assertRaisesRegex(ProviderError, "ESL authentication failed"):
                client.connect()
        self.assertTrue(fake.closed)

    def test_missing_password_closes_setup_socket(self) -> None:
        fake = FakeSocket(b"Content-Type: auth/request\r\n\r\n")
        with patch.dict(os.environ, {}, clear=True):
            client = ESLClient(self.config, socket_factory=lambda _address, _timeout: fake)
            with self.assertRaisesRegex(ConfigError, "UNITTEST_ESL_PASSWORD"):
                client.connect()
        self.assertTrue(fake.closed)

    def test_api_does_not_reuse_one_shot_outbound_api_socket(self) -> None:
        sockets: list[FakeSocket] = []

        def factory(_address: object, _timeout: float) -> FakeSocket:
            incoming = (
                b"+OK accepted\r\n\r\n+OK done\r\n\r\n"
                if len(sockets) == 1
                else b"+OK done\r\n\r\n"
            )
            sock = FakeSocket(incoming)
            sockets.append(sock)
            return sock

        with patch.dict(os.environ, {"UNITTEST_ESL_PASSWORD": "unit-test-key"}):
            client = ESLClient(self.config, socket_factory=factory)
            client.connect()
            self.assertEqual(client.api("status"), "+OK done")
            self.assertEqual(len(sockets), 2)
            self.assertEqual(sockets[0].sent[-1], b"auth unit-test-key\n\n")
            self.assertEqual(sockets[1].sent[0], b"auth unit-test-key\n\n")
            self.assertEqual(sockets[1].sent[-1], b"api status\n\n")
            client.close()
            client.connect()
            self.assertEqual(len(sockets), 3)

    def test_answer_playback_hangup_and_audio_fork_commands(self) -> None:
        fake = FakeSocket(b"+OK\r\n\r\n" * 11)
        with patch.dict(os.environ, {"UNITTEST_ESL_PASSWORD": "unit-test-key"}):
            client = ESLClient(self.config, socket_factory=lambda _address, _timeout: fake)
            client.connect()
            client.answer(CALL_UUID)
            client.playback(CALL_UUID, "silence_stream://100")
            client.hangup(CALL_UUID)
            client.start_audio_fork(
                CALL_UUID,
                "ws://127.0.0.1:8091/media",
                sample_rate=16000,
                mix_type="mixed",
                binary_audio_stream=True,
            )
            client.stop_audio_fork(CALL_UUID)

        commands = b"".join(fake.sent).decode()
        self.assertIn(f"uuid_answer {CALL_UUID}", commands)
        self.assertIn(f"uuid_broadcast {CALL_UUID} silence_stream://100 both", commands)
        self.assertIn(f"uuid_kill {CALL_UUID}", commands)
        self.assertIn(
            f'uuid_audio_fork {CALL_UUID} start ws://127.0.0.1:8091/media mixed 16000 '
            f'conviflow {{"callUuid":"{CALL_UUID}"}} true true 16000',
            commands,
        )
        self.assertIn(f"uuid_audio_fork {CALL_UUID} stop", commands)

    def test_hangup_tolerates_already_cleared_channel(self) -> None:
        replies = [
            b"auth/request\r\n\r\n+OK accepted\r\n\r\n",
            b"auth/request\r\n\r\n-ERR No Such Channel\r\n\r\n",
        ]
        sockets: list[FakeSocket] = []

        def factory(_address: tuple[str, int], _timeout: float) -> FakeSocket:
            sock = FakeSocket(replies[len(sockets)])
            sockets.append(sock)
            return sock

        with patch.dict(os.environ, {"UNITTEST_ESL_PASSWORD": "unit-test-key"}):
            client = ESLClient(self.config, socket_factory=factory)
            client.connect()
            client.hangup(CALL_UUID)
        self.assertEqual(sockets[1].sent[-1], f"api uuid_kill {CALL_UUID}\n\n".encode())

    def test_hangup_still_raises_for_other_api_errors(self) -> None:
        replies = [
            b"auth/request\r\n\r\n+OK accepted\r\n\r\n",
            b"auth/request\r\n\r\n-ERR Invalid command\r\n\r\n",
        ]
        sockets: list[FakeSocket] = []

        def factory(_address: tuple[str, int], _timeout: float) -> FakeSocket:
            sock = FakeSocket(replies[len(sockets)])
            sockets.append(sock)
            return sock

        with patch.dict(os.environ, {"UNITTEST_ESL_PASSWORD": "unit-test-key"}):
            client = ESLClient(self.config, socket_factory=factory)
            client.connect()
            with self.assertRaisesRegex(CallControlError, "Invalid command"):
                client.hangup(CALL_UUID)

    def test_audio_fork_is_fail_closed_when_unavailable(self) -> None:
        client = ESLClient(
            replace(self.config, audio_fork_available=False),
            socket_factory=lambda _address, _timeout: FakeSocket(b"+OK\r\n\r\n"),
        )
        with self.assertRaisesRegex(CallControlError, "not enabled"):
            client.start_audio_fork(CALL_UUID, "ws://127.0.0.1:8091/media")

    def test_esl_rejects_invalid_uuid_and_crlf_arguments(self) -> None:
        client = ESLClient(self.config, socket_factory=lambda _address, _timeout: FakeSocket())
        with self.assertRaisesRegex(CallControlError, "UUID"):
            client.hangup(f"{CALL_UUID}\r\napi status")
        with self.assertRaisesRegex(CallControlError, "UUID"):
            client.answer("call-1")
        with self.assertRaisesRegex(CallControlError, "CR/LF"):
            client.playback(CALL_UUID, "silence_stream://100\r\napi status")
        with self.assertRaisesRegex(CallControlError, "CR/LF"):
            client.api("status\r\napi status")
        with self.assertRaisesRegex(CallControlError, "stereo"):
            client.start_audio_fork(CALL_UUID, "ws://127.0.0.1:8091/media", mix_type="stereo")

    def test_transfer_and_extension_status_commands(self) -> None:
        replies = [
            b"+OK accepted\r\n\r\n",
            b"+OK accepted\r\n\r\n+OK Transferring\r\n\r\n",
            b"+OK accepted\r\n\r\nReply-Text: +OK sip:1001@10.0.0.5\r\n\r\n",
            b"+OK accepted\r\n\r\nReply-Text: +OK error/user_not_registered\r\n\r\n",
        ]
        sockets: list[FakeSocket] = []

        def factory(_address: tuple[str, int], _timeout: float) -> FakeSocket:
            sock = FakeSocket(replies[len(sockets)])
            sockets.append(sock)
            return sock

        with patch.dict(os.environ, {"UNITTEST_ESL_PASSWORD": "unit-test-key"}):
            client = ESLClient(self.config, socket_factory=factory)
            client.connect()
            client.transfer(CALL_UUID, "1001")
            status = client.extension_status("1001", "pbx.example.test")
            missing = client.extension_status("1002", "pbx.example.test")

        self.assertEqual(
            sockets[1].sent[-1], f"api uuid_transfer {CALL_UUID} 1001\n\n".encode()
        )
        self.assertEqual(
            sockets[2].sent[-1], b"api sofia_contact 1001@pbx.example.test\n\n"
        )
        self.assertEqual(
            status,
            ExtensionStatus(
                extension="1001",
                domain="pbx.example.test",
                contact="sip:1001@10.0.0.5",
                registered=True,
            ),
        )
        self.assertFalse(missing.registered)
        self.assertEqual(missing.contact, "")

    def test_transfer_options_and_argument_validation(self) -> None:
        fake = FakeSocket(b"+OK accepted\r\n\r\n+OK Transferring\r\n\r\n" * 2)
        with patch.dict(os.environ, {"UNITTEST_ESL_PASSWORD": "unit-test-key"}):
            client = ESLClient(self.config, socket_factory=lambda _address, _timeout: fake)
            client.connect()
            client.transfer(
                CALL_UUID,
                "1001",
                leg="both",
                dialplan="XML",
                context="pbx.example.test",
            )
            with self.assertRaisesRegex(CallControlError, "leg"):
                client.transfer(CALL_UUID, "1001", leg="side")
            with self.assertRaisesRegex(CallControlError, "dialplan"):
                client.transfer(CALL_UUID, "1001", context="pbx.example.test")
            with self.assertRaisesRegex(CallControlError, "destination"):
                client.transfer(CALL_UUID, "1001\r\napi status")
            with self.assertRaisesRegex(CallControlError, "UUID"):
                client.transfer("call-1", "1001")

        commands = b"".join(fake.sent).decode()
        self.assertIn(
            f"uuid_transfer {CALL_UUID} -both 1001 XML pbx.example.test", commands
        )
        self.assertNotIn("leg=side", commands)

    def test_send_dtmf_command_and_validation(self) -> None:
        fake = FakeSocket(b"+OK accepted\r\n\r\n+OK\r\n\r\n" * 2)
        with patch.dict(os.environ, {"UNITTEST_ESL_PASSWORD": "unit-test-key"}):
            client = ESLClient(self.config, socket_factory=lambda _address, _timeout: fake)
            client.connect()
            client.send_dtmf(CALL_UUID, "12#w")
            for digits in ("", "12\r\napi status", "x", "1" * 65):
                with self.subTest(digits=digits):
                    with self.assertRaisesRegex(CallControlError, "DTMF"):
                        client.send_dtmf(CALL_UUID, digits)
        self.assertIn(f"api uuid_send_dtmf {CALL_UUID} 12#w", b"".join(fake.sent).decode())

    def test_voicemail_sets_channel_variables_and_transfers_inline(self) -> None:
        replies = [b"+OK accepted\r\n\r\n"] + [
            b"+OK accepted\r\n\r\n+OK\r\n\r\n"
        ] * 4
        sockets: list[FakeSocket] = []

        def factory(_address: tuple[str, int], _timeout: float) -> FakeSocket:
            sock = FakeSocket(replies[len(sockets)])
            sockets.append(sock)
            return sock

        with patch.dict(os.environ, {"UNITTEST_ESL_PASSWORD": "unit-test-key"}):
            client = ESLClient(self.config, socket_factory=factory)
            client.connect()
            client.voicemail(CALL_UUID, "1001", "pbx.example.test")

        commands = [sock.sent[-1].decode() for sock in sockets[1:]]
        self.assertEqual(
            commands,
            [
                f"api uuid_setvar {CALL_UUID} voicemail_profile_name default\n\n",
                f"api uuid_setvar {CALL_UUID} voicemail_domain_name pbx.example.test\n\n",
                f"api uuid_setvar {CALL_UUID} voicemail_id 1001\n\n",
                f"api uuid_transfer {CALL_UUID} voicemail inline\n\n",
            ],
        )

    def test_voicemail_validates_arguments_before_sending(self) -> None:
        fake = FakeSocket()
        client = ESLClient(self.config, socket_factory=lambda _address, _timeout: fake)
        with self.assertRaisesRegex(CallControlError, "mailbox"):
            client.voicemail(CALL_UUID, "1001\r\napi status", "pbx.example.test")
        with self.assertRaisesRegex(CallControlError, "Domain"):
            client.voicemail(CALL_UUID, "1001", "bad domain")
        with self.assertRaisesRegex(CallControlError, "profile"):
            client.voicemail(CALL_UUID, "1001", "pbx.example.test", profile="bad profile")
        with self.assertRaisesRegex(CallControlError, "UUID"):
            client.voicemail("call-1", "1001", "pbx.example.test")
        self.assertEqual(fake.sent, [])

    def test_extension_status_propagates_api_errors(self) -> None:
        replies = [
            b"+OK accepted\r\n\r\n",
            b"+OK accepted\r\n\r\n-ERR no reply\r\n\r\n",
        ]
        sockets: list[FakeSocket] = []

        def factory(_address: tuple[str, int], _timeout: float) -> FakeSocket:
            sock = FakeSocket(replies[len(sockets)])
            sockets.append(sock)
            return sock

        with patch.dict(os.environ, {"UNITTEST_ESL_PASSWORD": "unit-test-key"}):
            client = ESLClient(self.config, socket_factory=factory)
            client.connect()
            with self.assertRaisesRegex(CallControlError, "no reply"):
                client.extension_status("1001", "pbx.example.test")


def _capture_logs() -> object:
    import io

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logger = logging.getLogger("conviflow.freeswitch.esl")
    logger.addHandler(handler)

    def close() -> None:
        logger.removeHandler(handler)
        handler.close()

    stream.close = close  # type: ignore[method-assign]
    return stream


if __name__ == "__main__":
    unittest.main()
