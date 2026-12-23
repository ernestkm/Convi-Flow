# Developed By Ernest Manamela
"""ElevenLabs cloud text-to-speech adapter."""

from __future__ import annotations

import json
import re
from urllib.parse import quote

from ..audio import resample_pcm16
from ..config import ElevenLabsConfig, require_env
from ..errors import ProviderError
from ..http import HttpClient, UrllibHttpClient

_PCM_FORMAT = re.compile(r"pcm_(\d{4,5})")


class ElevenLabsSpeech:
    """Synthesize speech with ElevenLabs and return raw 16-bit PCM."""

    def __init__(self, config: ElevenLabsConfig, client: HttpClient | None = None) -> None:
        self.config = config
        self.client = client or UrllibHttpClient(
            max_response_bytes=config.max_response_bytes
        )

    def synthesize(self, text: str, target_rate: int = 16000) -> bytes:
        value = text.strip() if isinstance(text, str) else ""
        if not value:
            raise ProviderError("Refusing to synthesize empty text")
        if not self.config.voice_id:
            raise ProviderError("ElevenLabs voice_id is not configured")
        match = _PCM_FORMAT.fullmatch(self.config.output_format)
        if match is None:
            raise ProviderError("ElevenLabs output_format must be pcm_<sample_rate>")
        source_rate = int(match.group(1))
        url = (
            f"{self.config.base_url.rstrip('/')}/text-to-speech/"
            f"{quote(self.config.voice_id, safe='')}"
            f"?output_format={quote(self.config.output_format, safe='')}"
        )
        headers = {
            "xi-api-key": require_env(self.config.api_key_env),
            "Content-Type": "application/json",
            "Accept": "audio/pcm",
        }
        body = json.dumps({"text": value, "model_id": self.config.model}).encode("utf-8")
        response = self.client.request(
            "POST",
            url,
            headers=headers,
            body=body,
            timeout=self.config.request_timeout_sec,
        )
        pcm = response.body
        if not pcm:
            raise ProviderError("ElevenLabs returned empty audio")
        if source_rate != target_rate:
            pcm = resample_pcm16(pcm, source_rate, target_rate)
        return pcm


__all__ = ["ElevenLabsSpeech"]
