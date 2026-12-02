# Developed By Ernest Manamela
"""Per-call conversational orchestration for Convi-Flow.

The media connection is half-duplex: Convi-Flow buffers caller PCM, transcribes
after a short silence, asks the configured LLM for a reply, synthesizes it with
VoiceStudio, and streams it back through mod_audio_fork.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from .audio import rms_pcm16
from .config import ConversationConfig, ESLConfig, FreeSWITCHConfig, Settings
from .errors import ConviFlowError, ProviderError
from .freeswitch import ESLClient
from .media.session import MediaSession
from .providers.llm import ChatMessage

LOGGER = logging.getLogger(__name__)


class SpeechProvider(Protocol):
    def transcribe(self, pcm: bytes, sample_rate: int) -> Any: ...

    def synthesize(self, text: str, target_rate: int = 16000) -> bytes: ...


class LLMProvider(Protocol):
    def complete(self, messages: list[ChatMessage]) -> str: ...


class MediaTransport(Protocol):
    def play_pcm(self, pcm: bytes) -> None: ...

    def kill_audio(self) -> None: ...

    def mark(self, name: str) -> None: ...

    def disconnect(self, reason: str = "complete") -> None: ...


@dataclass
class CallSession:
    """State for a single active call."""

    config: ConversationConfig
    freeswitch: FreeSWITCHConfig
    speech: SpeechProvider
    llm: LLMProvider
    media: MediaTransport
    call_uuid: str | None = None
    sample_rate: int = 16000
    history: list[ChatMessage] = field(default_factory=list)
    _buffer: bytearray = field(default_factory=bytearray)
    _last_audio_at: float = field(default_factory=time.monotonic)
    _playback_until: float = 0.0
    _no_input_count: int = 0
    _input_deadline: float | None = None
    _greeted: bool = False
    _closed: bool = False
    _finalizing: bool = False
    _final_marker: str | None = None
    _final_playout_deadline: float = 0.0

    @property
    def max_utterance_bytes(self) -> int:
        return self.sample_rate * 2 * self.config.max_utterance_ms // 1000

    @property
    def min_speech_bytes(self) -> int:
        return self.sample_rate * 2 * self.config.min_speech_ms // 1000

    def start(self) -> None:
        """Play the configured greeting once the media socket is established."""
        if self._greeted:
            return
        self._greeted = True
        self._speak(self.config.greeting)

    def handle_audio(self, pcm: bytes) -> None:
        """Buffer caller audio, discarding audio while Convi-Flow is speaking."""
        if self._closed:
            return
        now = time.monotonic()
        if self._finalizing:
            if now >= self._final_playout_deadline:
                self.finish(reason="goodbye-timeout" if self._final_marker else "goodbye")
            return
        if now < self._playback_until:
            return
        if rms_pcm16(pcm) < self.config.energy_threshold:
            return
        self._buffer.extend(pcm)
        self._last_audio_at = now
        self._input_deadline = now + self.config.no_input_timeout_sec
        if len(self._buffer) >= self.max_utterance_bytes:
            self.process_utterance()

    def handle_idle(self) -> None:
        """Handle bounded final playout and transcribe completed utterances."""
        if self._closed:
            return
        if self._finalizing:
            if time.monotonic() >= self._final_playout_deadline:
                self.finish(reason="goodbye-timeout" if self._final_marker else "goodbye")
            return
        self._check_no_input()
        if self._closed:
            return
        if not self._buffer:
            return
        silent_for_ms = (time.monotonic() - self._last_audio_at) * 1000
        if silent_for_ms >= self.config.silence_ms and len(self._buffer) >= self.min_speech_bytes:
            self.process_utterance()

    def _check_no_input(self) -> None:
        """Reprompt or end the call when the caller stays silent too long."""
        if self._closed or self._finalizing:
            return
        max_prompts = self.config.no_input_max_prompts
        if max_prompts <= 0 or self._input_deadline is None:
            return
        now = time.monotonic()
        if now < self._input_deadline:
            return
        if self._no_input_count >= max_prompts:
            LOGGER.info(
                "No caller input after %d reprompt(s); ending call %s",
                self._no_input_count,
                self.call_uuid or "unknown",
            )
            self.finish(reason="no-input")
            return
        self._no_input_count += 1
        LOGGER.info(
            "No caller input; reprompting call %s (%d/%d)",
            self.call_uuid or "unknown",
            self._no_input_count,
            max_prompts,
        )
        # A partial utterance below the transcription minimum would otherwise
        # blend into whatever the caller says after the reprompt.
        self._buffer.clear()
        if self._speak(self.config.no_input_reprompt) is None:
            # Synthesis failed; re-arm so the watchdog retries instead of spinning.
            self._input_deadline = now + self.config.no_input_timeout_sec

    def handle_event(self, event: dict[str, Any]) -> None:
        """Consume metadata and disconnect events from mod_audio_fork."""
        kind = event.get("type")
        if kind == "metadata" and self.call_uuid is None:
            data = event.get("data")
            if isinstance(data, dict):
                call_uuid = data.get("callUuid") or data.get("uuid")
                if isinstance(call_uuid, str):
                    try:
                        canonical = str(uuid.UUID(call_uuid))
                    except ValueError:
                        canonical = ""
                    if call_uuid == canonical:
                        self.call_uuid = canonical
        elif kind == "mark" and self._finalizing and self._final_marker:
            data = event.get("data")
            if isinstance(data, dict) and data.get("event") == "playout":
                if data.get("name") == self._final_marker:
                    self.finish(reason="goodbye")
        elif kind == "disconnect":
            self._closed = True

    def process_utterance(self) -> None:
        """STT -> LLM -> TTS for one caller utterance."""
        if self._closed or self._finalizing:
            return
        pcm = bytes(self._buffer)
        self._buffer.clear()
        if len(pcm) < self.min_speech_bytes:
            return
        try:
            transcript = self.speech.transcribe(pcm, self.sample_rate).text.strip()
        except ProviderError:
            LOGGER.exception("Speech transcription failed for call %s", self.call_uuid or "unknown")
            self._speak(self.config.provider_failure_message)
            return
        if not transcript:
            return
        self._no_input_count = 0

        lowered = transcript.lower()
        should_hangup = any(marker in lowered for marker in self.config.hangup_markers)
        if should_hangup:
            reply = self.config.goodbye
        else:
            messages = [ChatMessage("system", self.config.system_prompt)]
            messages.extend(self.history)
            messages.append(ChatMessage("user", transcript))
            try:
                reply = self.llm.complete(messages)
            except ProviderError:
                LOGGER.exception("LLM request failed for call %s", self.call_uuid or "unknown")
                self._speak(self.config.provider_failure_message)
                return
            self.history.extend([ChatMessage("user", transcript), ChatMessage("assistant", reply)])

        if should_hangup:
            self._finalizing = True
            self._final_marker = "goodbye" if getattr(self.media, "binary_playback", False) else None
            duration = self._speak(reply, marker=self._final_marker)
            if duration is None:
                self._finalizing = False
                self._final_marker = None
                self.finish(reason="goodbye")
            else:
                self._final_playout_deadline = time.monotonic() + duration + 2.0
        else:
            self._speak(reply)

    def _speak(self, text: str, marker: str | None = None) -> float | None:
        try:
            pcm = self.speech.synthesize(text, target_rate=self.sample_rate)
        except ProviderError:
            LOGGER.exception("Speech synthesis failed for call %s", self.call_uuid or "unknown")
            return None
        if not pcm:
            return None
        self.media.kill_audio()
        self.media.play_pcm(pcm)
        duration = len(pcm) / 2 / self.sample_rate
        self._playback_until = time.monotonic() + duration
        # Every successful playout re-arms the expectation of caller input: the
        # caller must speak within no_input_timeout_sec of the audio ending.
        self._input_deadline = time.monotonic() + duration + self.config.no_input_timeout_sec
        if marker:
            self.media.mark(marker)
            # The pinned module moves queued marks into its binary stream only
            # when another binary frame arrives. Flush with 100 ms of silence.
            self.media.play_pcm(b"\x00\x00" * (self.sample_rate // 10))
        return duration

    def finish(self, reason: str = "complete") -> None:
        """Detach media and, when possible, hang up the FreeSWITCH channel."""
        if self._closed:
            return
        self._closed = True
        self._finalizing = False
        self._final_marker = None
        self.media.disconnect(reason)
        if not self.call_uuid:
            return
        try:
            client = ESLClient(ESLConfig.from_freeswitch(self.freeswitch)).connect()
            try:
                client.hangup(self.call_uuid)
            finally:
                client.close()
        except ConviFlowError:
            LOGGER.exception("Could not hang up call %s", self.call_uuid)

    def serve(self, media_session: MediaSession) -> None:
        """Run a media session through this conversation."""
        self.start()
        media_session.run(
            on_audio=self.handle_audio,
            on_event=self.handle_event,
            on_idle=self.handle_idle,
        )
        self.finish(reason="peer-closed")


def build_call_session(
    settings: Settings,
    media: MediaTransport,
    *,
    call_uuid: str | None = None,
) -> CallSession:
    """Create a session with real providers after validating required secrets.

    Imports are local so config inspection and tests can run without secrets.
    """
    from .providers.llm import OpenAICompatibleLLM
    from .providers.voicestudio import configured_speech

    return CallSession(
        config=settings.conversation,
        freeswitch=settings.freeswitch,
        speech=configured_speech(settings.voicestudio),
        llm=OpenAICompatibleLLM(settings.llm),
        media=media,
        call_uuid=call_uuid,
        sample_rate=settings.freeswitch.sample_rate,
    )


__all__ = ["CallSession", "LLMProvider", "MediaTransport", "SpeechProvider", "build_call_session"]
