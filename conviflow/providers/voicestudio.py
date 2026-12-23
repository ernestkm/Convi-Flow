# Developed By Ernest Manamela
"""VoiceStudio OpenAI-compatible STT/TTS provider.

VoiceStudio exposes OpenAI-compatible speech routes on the same server as
FusionPBX/FreeSWITCH. It does not expose a chat-completions route, so language
understanding is handled by a separate OpenAI-compatible LLM provider.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

from ..audio import pcm16_to_wav, resample_pcm16, wav_to_pcm16
from ..config import VoiceStudioConfig, require_env
from ..errors import ProviderError
from ..http import HttpClient, HttpResponse, UrllibHttpClient, append_query, json_response


@dataclass(frozen=True)
class TranscribedAudio:
    text: str
    detected_language: str | None = None


class VoiceStudioSpeech:
    """Client for VoiceStudio's /v1/audio/transcriptions and /speech routes."""

    def __init__(self, config: VoiceStudioConfig, client: HttpClient | None = None) -> None:
        self.config = config
        self.client = client or UrllibHttpClient(max_response_bytes=config.max_audio_bytes + 1024 * 1024)

    def _url(self, endpoint: str) -> str:
        base = self.config.base_url.rstrip("/")
        url = f"{base}{endpoint}"
        if self.config.auth_mode == "query":
            url = append_query(url, "api_key", require_env(self.config.api_key_env))
        return url

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.config.auth_mode == "bearer":
            headers["Authorization"] = f"Bearer {require_env(self.config.api_key_env)}"
        return headers

    def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        body: bytes | None = None,
        timeout: float | None = None,
        max_retry_hint: float = 60.0,
    ) -> HttpResponse:
        """Issue a request with bounded retries for transient upstream failures."""
        attempts = max(1, self.config.request_attempts)
        for attempt in range(1, attempts + 1):
            try:
                return self.client.request(
                    method,
                    url,
                    headers=headers,
                    body=body,
                    timeout=timeout or self.config.request_timeout_sec,
                )
            except ProviderError as exc:
                if attempt >= attempts or not _retryable(str(exc)):
                    raise
                time.sleep(
                    _retry_delay(
                        str(exc),
                        self.config.retry_delay_sec,
                        attempt,
                        max_hint=max_retry_hint,
                    )
                )
        raise ProviderError("VoiceStudio request failed after all retries")

    def _models(self, max_retry_hint: float = 60.0) -> set[str]:
        response = self._request(
            "GET",
            self._url("/models"),
            headers=self._headers(),
            timeout=30.0,
            max_retry_hint=max_retry_hint,
        )
        payload = json_response(response)
        return {item["id"] for item in payload.get("data", []) if isinstance(item, dict) and "id" in item}

    def transcribe(self, pcm: bytes, sample_rate: int) -> TranscribedAudio:
        """Transcribe mono 16-bit PCM audio using VoiceStudio."""
        if not pcm:
            raise ProviderError("Refusing to transcribe an empty audio buffer")
        if len(pcm) > self.config.max_audio_bytes:
            raise ProviderError("Audio buffer exceeds the configured size limit")
        available = self._models(max_retry_hint=5.0)
        model = self.config.stt_model
        if available and model not in available:
            raise ProviderError(f"VoiceStudio model {model!r} is not available")
        wav = pcm16_to_wav(pcm, sample_rate)
        boundary = "----ConviFlowBoundary7d1c9a"
        fields: list[tuple[str, str | bytes]] = [
            ("model", model),
            ("response_format", "verbose_json"),
        ]
        if self.config.language:
            fields.append(("language", self.config.language))
        body = self._multipart(boundary, fields, wav)
        headers = self._headers()
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        response = self._request(
            "POST",
            self._url("/audio/transcriptions"),
            headers=headers,
            body=body,
            max_retry_hint=5.0,  # runs on the media thread; never stall it for the hint
        )
        payload = json_response(response)
        text = payload.get("text")
        if not isinstance(text, str):
            raise ProviderError("VoiceStudio transcription response did not include text")
        language = payload.get("language")
        return TranscribedAudio(
            text=text.strip(),
            detected_language=language if isinstance(language, str) else None,
        )

    def synthesize(self, text: str, target_rate: int = 16000) -> bytes:
        """Return 16-bit PCM audio at the requested FreeSWITCH sample rate."""
        if not text.strip():
            raise ProviderError("Refusing to synthesize empty text")
        available = self._models()
        model = self.config.tts_model
        if available and model not in available:
            raise ProviderError(f"VoiceStudio model {model!r} is not available")
        headers = self._headers()
        headers["Content-Type"] = "application/json"
        headers["Accept"] = "audio/*"
        payload: dict[str, str] = {
            "model": model,
            "input": text,
            "voice": self.config.tts_voice,
            "response_format": self.config.tts_response_format,
        }
        if self.config.language:
            payload["language"] = self.config.language
        response = self._request(
            "POST",
            self._url("/audio/speech"),
            headers=headers,
            body=json.dumps(payload).encode("utf-8"),
        )
        if self.config.tts_response_format == "wav":
            pcm, source_rate = wav_to_pcm16(response.body)
        else:
            pcm, source_rate = response.body, self.config.tts_source_sample_rate
        if len(pcm) % 2:
            pcm = pcm[:-1]
        return resample_pcm16(pcm, source_rate, target_rate)

    @staticmethod
    def _multipart(boundary: str, fields: list[tuple[str, str | bytes]], file_bytes: bytes) -> bytes:
        chunks: list[bytes] = []
        for name, value in fields:
            rendered = value.encode("utf-8") if isinstance(value, str) else value
            chunks.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n".encode()
                + rendered
                + b"\r\n"
            )
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
            "filename=\"speech.wav\"\r\nContent-Type: audio/wav\r\n\r\n".encode()
            + file_bytes
            + b"\r\n"
        )
        chunks.append(f"--{boundary}--\r\n".encode())
        return b"".join(chunks)


_RETRY_HINT = re.compile(r"retry[^\d]{0,20}(?:in|after)[^\d]{0,10}(\d+)\s*s", re.IGNORECASE)


def _retry_delay(
    message: str, base_delay: float, attempt: int, max_hint: float = 60.0
) -> float:
    """Backoff for one attempt, honoring an upstream 'retry in about Ns' hint."""
    delay = base_delay * attempt
    match = _RETRY_HINT.search(message)
    if match:
        delay = max(delay, min(float(match.group(1)) + 1.0, max_hint))
    return delay


def _retryable(message: str) -> bool:
    lowered = message.lower()
    markers = (
        "timed out",
        "timeout",
        "temporarily unavailable",
        "connection reset",
        "connection aborted",
        "http 429",
        "http 500",
        "http 502",
        "http 503",
        "http 504",
    )
    return any(marker in lowered for marker in markers)


def configured_speech(config: VoiceStudioConfig, client: HttpClient | None = None) -> VoiceStudioSpeech:
    """Build a speech client after checking that its API key environment var is set."""
    require_env(config.api_key_env)
    return VoiceStudioSpeech(config, client)


__all__ = ["TranscribedAudio", "VoiceStudioSpeech", "configured_speech"]
