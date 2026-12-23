# Developed By Ernest Manamela
"""Deepgram cloud speech-to-text adapter."""

from __future__ import annotations

from urllib.parse import urlencode

from ..audio import pcm16_to_wav
from ..config import DeepgramConfig, require_env
from ..errors import ProviderError
from ..http import HttpClient, UrllibHttpClient, json_response
from .voicestudio import TranscribedAudio


class DeepgramSpeech:
    """Transcribe mono 16-bit PCM with Deepgram's pre-recorded listen API."""

    def __init__(self, config: DeepgramConfig, client: HttpClient | None = None) -> None:
        self.config = config
        self.client = client or UrllibHttpClient(
            max_response_bytes=config.max_response_bytes
        )

    def transcribe(self, pcm: bytes, sample_rate: int) -> TranscribedAudio:
        if not pcm:
            raise ProviderError("Refusing to transcribe an empty audio buffer")
        if len(pcm) > self.config.max_audio_bytes:
            raise ProviderError("Audio buffer exceeds the configured size limit")
        params = {"model": self.config.model, "smart_format": "true"}
        if self.config.language:
            params["language"] = self.config.language
        url = f"{self.config.base_url.rstrip('/')}/listen?{urlencode(params)}"
        headers = {
            "Authorization": f"Token {require_env(self.config.api_key_env)}",
            "Content-Type": "audio/wav",
            "Accept": "application/json",
        }
        response = self.client.request(
            "POST",
            url,
            headers=headers,
            body=pcm16_to_wav(pcm, sample_rate),
            timeout=self.config.request_timeout_sec,
        )
        payload = json_response(response)
        try:
            channel = payload["results"]["channels"][0]
            alternative = channel["alternatives"][0]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("Deepgram response did not include a transcript") from exc
        text = alternative.get("transcript") if isinstance(alternative, dict) else None
        if not isinstance(text, str):
            raise ProviderError("Deepgram response did not include a transcript")
        language = channel.get("detected_language") if isinstance(channel, dict) else None
        return TranscribedAudio(
            text=text.strip(),
            detected_language=language if isinstance(language, str) else None,
        )


__all__ = ["DeepgramSpeech"]
