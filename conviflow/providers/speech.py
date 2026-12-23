# Developed By Ernest Manamela
"""Compose the configured STT and TTS providers into one speech service."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Protocol

from ..config import Settings
from ..http import HttpClient

DEFAULT_SAMPLE_RATE = 16000


class Transcriber(Protocol):
    def transcribe(self, pcm: bytes, sample_rate: int) -> Any: ...


class Synthesizer(Protocol):
    def synthesize(self, text: str, target_rate: int = DEFAULT_SAMPLE_RATE) -> bytes: ...


class CompositeSpeech:
    """Route transcription and synthesis to independently configured providers."""

    def __init__(self, *, stt: Transcriber, tts: Synthesizer) -> None:
        self.stt = stt
        self.tts = tts

    def transcribe(self, pcm: bytes, sample_rate: int) -> Any:
        return self.stt.transcribe(pcm, sample_rate)

    def synthesize(self, text: str, target_rate: int = DEFAULT_SAMPLE_RATE) -> bytes:
        return self.tts.synthesize(text, target_rate=target_rate)


def configured_speech_service(
    settings: Settings,
    *,
    voice: str | None = None,
    client: HttpClient | None = None,
) -> Any:
    """Build the selected STT/TTS pair, reusing VoiceStudio when both need it."""
    from .deepgram import DeepgramSpeech
    from .elevenlabs import ElevenLabsSpeech
    from .voicestudio import configured_speech

    stt_provider = settings.speech.stt_provider
    tts_provider = settings.speech.tts_provider
    if stt_provider == "voicestudio" and tts_provider == "voicestudio":
        config = settings.voicestudio
        if voice:
            config = replace(config, tts_voice=voice)
        return configured_speech(config, client)

    voicestudio = None
    if "voicestudio" in {stt_provider, tts_provider}:
        config = settings.voicestudio
        if tts_provider == "voicestudio" and voice:
            config = replace(config, tts_voice=voice)
        voicestudio = configured_speech(config, client)

    if stt_provider == "voicestudio":
        assert voicestudio is not None
        stt: Transcriber = voicestudio
    else:
        stt = DeepgramSpeech(settings.speech.deepgram, client)
    if tts_provider == "elevenlabs":
        tts_config = settings.speech.elevenlabs
        if voice:
            tts_config = replace(tts_config, voice_id=voice)
        tts: Synthesizer = ElevenLabsSpeech(tts_config, client)
    else:
        assert voicestudio is not None
        tts = voicestudio
    return CompositeSpeech(stt=stt, tts=tts)


__all__ = ["CompositeSpeech", "configured_speech_service"]
