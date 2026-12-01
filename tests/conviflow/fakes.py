# Developed By Ernest Manamela
"""Small stdlib fakes shared by the Convi-Flow test modules."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from conviflow.http import HttpResponse


class FakeSocket:
    """In-memory socket that records sends and serves queued bytes."""

    def __init__(self, incoming: bytes | Iterable[bytes] = b"") -> None:
        chunks = [incoming] if isinstance(incoming, bytes) else list(incoming)
        self.buffer = bytearray(b"".join(chunks))
        self.sent: list[bytes] = []
        self.timeout: float | None = None
        self.closed = False
        self.shutdown_called = False

    def settimeout(self, timeout: float | None) -> None:
        self.timeout = timeout

    def recv(self, count: int) -> bytes:
        data = bytes(self.buffer[:count])
        del self.buffer[:count]
        return data

    def sendall(self, payload: bytes) -> None:
        self.sent.append(bytes(payload))

    def shutdown(self, _how: int) -> None:
        self.shutdown_called = True

    def close(self) -> None:
        self.closed = True


class FakeHttpClient:
    """HTTP client that returns queued responses and records every call."""

    def __init__(self, responses: Iterable[HttpResponse | Exception]) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: Any = None,
        body: bytes | None = None,
        timeout: float = 30.0,
    ) -> HttpResponse:
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": dict(headers or {}),
                "body": body,
                "timeout": timeout,
            }
        )
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


@dataclass
class FakeTranscript:
    text: str
    detected_language: str | None = None


class FakeSpeech:
    """Deterministic STT/TTS provider that records requested text."""

    def __init__(
        self,
        transcript: str = "hello there",
        synthesized_pcm: bytes = b"\x01\x00\x02\x00",
        transcribe_error: Exception | None = None,
        synthesize_error: Exception | None = None,
    ) -> None:
        self.transcript = transcript
        self.synthesized_pcm = synthesized_pcm
        self.transcribe_error = transcribe_error
        self.synthesize_error = synthesize_error
        self.transcriptions: list[tuple[bytes, int]] = []
        self.synthesized: list[str] = []

    def transcribe(self, pcm: bytes, sample_rate: int) -> FakeTranscript:
        self.transcriptions.append((bytes(pcm), sample_rate))
        if self.transcribe_error is not None:
            raise self.transcribe_error
        return FakeTranscript(self.transcript)

    def synthesize(self, text: str, target_rate: int = 16000) -> bytes:
        self.synthesized.append(text)
        if self.synthesize_error is not None:
            raise self.synthesize_error
        return self.synthesized_pcm


class FakeLLM:
    """Small LLM provider with a fixed reply or an injected failure."""

    def __init__(self, reply: str = "How can I help?", error: Exception | None = None) -> None:
        self.reply = reply
        self.error = error
        self.calls: list[list[Any]] = []

    def complete(self, messages: list[Any]) -> str:
        self.calls.append(messages)
        if self.error is not None:
            raise self.error
        return self.reply


@dataclass
class FakeMedia:
    """Media transport recorder."""

    played: list[bytes] = field(default_factory=list)
    killed: int = 0
    disconnects: list[str] = field(default_factory=list)

    def play_pcm(self, pcm: bytes) -> None:
        self.played.append(bytes(pcm))

    def kill_audio(self) -> None:
        self.killed += 1

    def disconnect(self, reason: str = "complete") -> None:
        self.disconnects.append(reason)


class FakeESLClient:
    """ESL client double for call teardown assertions."""

    def __init__(self, connect_error: Exception | None = None) -> None:
        self.connect_error = connect_error
        self.hung_up: list[str] = []
        self.closed = False

    def hangup(self, call_uuid: str) -> None:
        self.hung_up.append(call_uuid)

    def close(self) -> None:
        self.closed = True
