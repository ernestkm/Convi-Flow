# Developed By Ernest Manamela
"""Per-call conversational orchestration for Convi-Flow.

The media connection is half-duplex: Convi-Flow buffers caller PCM, transcribes
after a short silence, asks the configured LLM for a reply, synthesizes it with
VoiceStudio, and streams it back through mod_audio_fork.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from .audio import rms_pcm16
from .config import ConversationConfig, ESLConfig, FreeSWITCHConfig, Settings
from .errors import ConviFlowError, ProviderError
from .freeswitch import ESLClient
from .media.session import MediaSession
from .providers.llm import ChatMessage, ToolCall
from .tools import TelephonyTools, ToolContext, ToolRegistry

LOGGER = logging.getLogger(__name__)
MAX_TOOL_ROUNDS = 4
TOOL_LIMIT_REPLY = "I'm sorry, I couldn't complete that request."


class SpeechProvider(Protocol):
    def transcribe(self, pcm: bytes, sample_rate: int) -> Any: ...

    def synthesize(self, text: str, target_rate: int = 16000) -> bytes: ...


class LLMProvider(Protocol):
    def complete(self, messages: list[ChatMessage]) -> str: ...


class ToolRecorder(Protocol):
    def tool_called(
        self, call_uuid: str, tool: str, status: str, detail: str = ""
    ) -> None: ...


class TurnRecorder(Protocol):
    def turn_recorded(self, call_uuid: str, role: str, text: str) -> None: ...


class MediaTransport(Protocol):
    def play_pcm(self, pcm: bytes) -> None: ...

    def kill_audio(self) -> None: ...

    def mark(self, name: str) -> None: ...

    def disconnect(self, reason: str = "complete") -> None: ...


class CallRecorder(Protocol):
    """Optional operator-side call record sink."""

    def started(self, call_uuid: str) -> None: ...

    def finished(
        self, call_uuid: str, outcome: str = "completed", hangup_cause: str | None = None
    ) -> None: ...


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
    _barge_buffer: bytearray = field(default_factory=bytearray)
    _last_audio_at: float = field(default_factory=time.monotonic)
    _playback_until: float = 0.0
    _no_input_count: int = 0
    _input_deadline: float | None = None
    _greeted: bool = False
    _closed: bool = False
    _finished: bool = False
    _finalizing: bool = False
    _final_marker: str | None = None
    _final_playout_deadline: float | None = None
    _speech_inbox: queue.Queue = field(default_factory=lambda: queue.Queue(maxsize=1), repr=False)
    _speech_outbox: deque = field(default_factory=deque, repr=False)
    _speech_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _speech_thread: threading.Thread | None = field(default=None, repr=False)
    _failure_spoken: bool = False
    _speech_generation: int = 0
    _transferred: bool = False
    _hangup_requested: bool = False
    call_recorder: CallRecorder | None = None
    tool_recorder: ToolRecorder | None = None
    turn_recorder: TurnRecorder | None = None
    tools: ToolRegistry | None = None
    telephony: TelephonyTools | None = None
    tool_domain: str = ""

    @property
    def max_utterance_bytes(self) -> int:
        return self.sample_rate * 2 * self.config.max_utterance_ms // 1000

    @property
    def min_speech_bytes(self) -> int:
        return self.sample_rate * 2 * self.config.min_speech_ms // 1000

    def start(self) -> None:
        """Begin the greeting once the media socket is established."""
        if self._greeted:
            return
        self._greeted = True
        self._speak(self.config.greeting)

    def _ensure_speech_thread(self) -> None:
        if self._speech_thread is not None:
            return
        thread = threading.Thread(
            target=self._speech_worker, name="conviflow-speech", daemon=True
        )
        self._speech_thread = thread
        thread.start()

    def _speech_worker(self) -> None:
        """Synthesize speech off the media thread; the media loop plays it."""
        while True:
            item = self._speech_inbox.get()
            if item is None or self._closed:
                return
            text, marker, generation = item
            with self._speech_lock:
                if generation != self._speech_generation:
                    continue
            try:
                pcm = self.speech.synthesize(text, target_rate=self.sample_rate)
            except Exception:
                LOGGER.exception(
                    "Speech synthesis failed for call %s", self.call_uuid or "unknown"
                )
                with self._speech_lock:
                    if generation == self._speech_generation:
                        self._speech_outbox.append((b"", marker, True))
                continue
            if self._closed:
                return
            with self._speech_lock:
                if generation == self._speech_generation:
                    self._speech_outbox.append((pcm or b"", marker, False))

    def _play_ready_audio(self) -> None:
        """Play queued synthesis on the media thread, keeping writes single-threaded."""
        while not self._closed:
            with self._speech_lock:
                if not self._speech_outbox:
                    return
                pcm, marker, failed = self._speech_outbox.popleft()
            if failed:
                if not self._failure_spoken:
                    self._failure_spoken = True
                    self._speak(self.config.provider_failure_message)
                if self._finalizing:
                    self.finish(reason="goodbye-error")
                elif self._input_deadline is not None:
                    # Synthesis failed; re-arm so the watchdog retries instead
                    # of spinning on an already-expired deadline.
                    self._input_deadline = (
                        time.monotonic() + self.config.no_input_timeout_sec
                    )
                continue
            if not pcm:
                if self._finalizing:
                    self.finish(reason="goodbye-error")
                continue
            if time.monotonic() < self._playback_until:
                # Only flush when something is actually playing: killAudio can
                # break the bridged leg's playback and clear the call.
                self.media.kill_audio()
            self.media.play_pcm(pcm)
            duration = len(pcm) / 2 / self.sample_rate
            played_at = time.monotonic()
            self._playback_until = played_at + duration
            # Every successful playout re-arms the expectation of caller input:
            # the caller must speak within no_input_timeout_sec of the audio ending.
            self._input_deadline = (
                played_at + duration + self.config.no_input_timeout_sec
            )
            if marker:
                self.media.mark(marker)
                # The pinned module moves queued marks into its binary stream only
                # when another binary frame arrives. Flush with 100 ms of silence.
                self.media.play_pcm(b"\x00\x00" * (self.sample_rate // 10))
            if self._finalizing:
                self._final_playout_deadline = time.monotonic() + duration + 2.0

    def handle_audio(self, pcm: bytes) -> None:
        """Buffer caller audio; optionally let the caller barge in over playback."""
        if self._closed:
            return
        now = time.monotonic()
        if self._finalizing:
            if (
                self._final_playout_deadline is not None
                and now >= self._final_playout_deadline
            ):
                self.finish(reason="goodbye-timeout" if self._final_marker else "goodbye")
            return
        if now < self._playback_until:
            if not self.config.barge_in_enabled:
                return
            if rms_pcm16(pcm) < self.config.energy_threshold:
                self._barge_buffer.clear()
                return
            self._barge_buffer.extend(pcm)
            needed = self.sample_rate * 2 * self.config.barge_in_min_speech_ms // 1000
            if len(self._barge_buffer) < needed:
                return
            # Sustained caller speech: stop the agent, drop queued speech and
            # keep the caller's audio for normal utterance processing.
            self.media.kill_audio()
            self._playback_until = 0.0
            with self._speech_lock:
                self._speech_generation += 1
                self._speech_outbox.clear()
            # Drop any utterance still waiting for synthesis so barge-in does
            # not burn TTS time on speech the caller already talked over.
            while True:
                try:
                    self._speech_inbox.get_nowait()
                except queue.Empty:
                    break
            pcm = bytes(self._barge_buffer)
            self._barge_buffer.clear()
            now = time.monotonic()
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
        self._play_ready_audio()
        if self._closed:
            return
        if self._finalizing:
            if (
                self._final_playout_deadline is not None
                and time.monotonic() >= self._final_playout_deadline
            ):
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
        # Re-arm immediately so idle ticks during synthesis do not trigger a
        # second reprompt; actual playout re-arms after the audio finishes.
        self._input_deadline = now + self.config.no_input_timeout_sec
        self._speak(self.config.no_input_reprompt)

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
                        if self.call_recorder is not None:
                            self.call_recorder.started(canonical)
        elif kind == "mark" and self._finalizing and self._final_marker:
            data = event.get("data")
            if isinstance(data, dict) and data.get("event") == "playout":
                if data.get("name") == self._final_marker:
                    self.finish(reason="goodbye")
        elif kind == "disconnect":
            self.finish(reason="disconnect")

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
            LOGGER.info("Empty transcript for call %s", self.call_uuid or "unknown")
            return
        self._no_input_count = 0
        LOGGER.info(
            "Transcript ready for call %s (%d chars)",
            self.call_uuid or "unknown",
            len(transcript),
        )
        self._record_turn("caller", transcript)

        lowered = transcript.lower()
        should_hangup = any(marker in lowered for marker in self.config.hangup_markers)
        if should_hangup:
            reply = self.config.goodbye
        else:
            messages = [ChatMessage("system", self.config.system_prompt)]
            messages.extend(self.history)
            messages.append(ChatMessage("user", transcript))
            try:
                reply = self._respond(messages)
            except ProviderError:
                LOGGER.exception("LLM request failed for call %s", self.call_uuid or "unknown")
                self._speak(self.config.provider_failure_message)
                return
            if self._transferred:
                # The transfer owns the channel now: end this media session
                # without hanging up the call we just handed off.
                self.finish(reason="transferred")
                return
            if self._hangup_requested:
                self.history.extend(
                    [ChatMessage("user", transcript), ChatMessage("assistant", reply)]
                )
                self._finalizing = True
                self._final_marker = (
                    "goodbye" if getattr(self.media, "binary_playback", False) else None
                )
                self._record_turn("assistant", reply or self.config.goodbye)
                self._speak(reply or self.config.goodbye, marker=self._final_marker)
                return
            self.history.extend([ChatMessage("user", transcript), ChatMessage("assistant", reply)])

        if should_hangup:
            self._finalizing = True
            self._final_marker = "goodbye" if getattr(self.media, "binary_playback", False) else None
            self._record_turn("assistant", reply)
            self._speak(reply, marker=self._final_marker)
        else:
            self._record_turn("assistant", reply)
            self._speak(reply)

    def _respond(self, messages: list[ChatMessage]) -> str:
        """Ask the LLM for a reply, running any allowed tool calls in between."""
        complete_with_tools = getattr(self.llm, "complete_with_tools", None)
        if self.tools is None or not self.tools.enabled() or complete_with_tools is None:
            return self.llm.complete(messages)
        definitions = [
            {
                "type": "function",
                "function": {
                    "name": definition.name,
                    "description": definition.description,
                    "parameters": definition.parameters,
                },
            }
            for definition in self.tools.definitions()
        ]
        working = list(messages)
        for _ in range(MAX_TOOL_ROUNDS):
            result = complete_with_tools(working, definitions)
            if not result.tool_calls:
                return result.content or TOOL_LIMIT_REPLY
            working.append(
                ChatMessage("assistant", result.content, tool_calls=result.tool_calls)
            )
            for call in result.tool_calls:
                output = self._execute_tool(call)
                working.append(
                    ChatMessage(
                        "tool", json.dumps(output, sort_keys=True), tool_call_id=call.id
                    )
                )
            if self._transferred:
                return ""
            if self._hangup_requested:
                return result.content
        LOGGER.warning("Tool round limit reached for call %s", self.call_uuid or "unknown")
        return TOOL_LIMIT_REPLY

    def _execute_tool(self, call: ToolCall) -> dict[str, Any]:
        if self.tools is None or self.telephony is None:
            return {"error": "tool execution is not configured"}
        if self.call_uuid is None:
            return {"error": "call is not established"}
        try:
            result = self.tools.execute(
                call.name,
                call.arguments,
                ToolContext(
                    esl=self.telephony,
                    call_uuid=self.call_uuid,
                    domain=self.tool_domain,
                ),
            )
        except ConviFlowError as exc:
            LOGGER.warning(
                "Tool %s failed for call %s: %s", call.name, self.call_uuid, exc
            )
            self._record_tool(call, "error", {"error": str(exc)})
            return {"error": str(exc)}
        if result.get("handoff"):
            self._transferred = True
        if result.get("finalize"):
            self._hangup_requested = True
        self._record_tool(call, "ok", result)
        return result

    def _record_tool(
        self, call: ToolCall, status: str, result: dict[str, Any]
    ) -> None:
        if self.tool_recorder is None or self.call_uuid is None:
            return
        detail = json.dumps(
            {"arguments": call.arguments, "result": result}, sort_keys=True
        )
        try:
            self.tool_recorder.tool_called(self.call_uuid, call.name, status, detail)
        except Exception:
            LOGGER.exception("Could not record tool call for call %s", self.call_uuid)

    def _record_turn(self, role: str, text: str) -> None:
        if self.turn_recorder is None or self.call_uuid is None or not text:
            return
        try:
            self.turn_recorder.turn_recorded(self.call_uuid, role, text)
        except Exception:
            LOGGER.exception("Could not record %s turn for call %s", role, self.call_uuid)

    def _speak(self, text: str, marker: str | None = None) -> None:
        """Queue speech for the synthesis worker; never blocks the media loop."""
        if self._closed:
            return
        self._ensure_speech_thread()
        while True:
            try:
                self._speech_inbox.put_nowait((text, marker, self._speech_generation))
                return
            except queue.Full:
                try:
                    self._speech_inbox.get_nowait()
                except queue.Empty:
                    pass

    def finish(self, reason: str = "complete") -> None:
        """Detach media and, when possible, hang up the FreeSWITCH channel."""
        if self._finished:
            return
        self._finished = True
        self._closed = True
        self._finalizing = False
        self._final_marker = None
        try:
            self._speech_inbox.put_nowait(None)
        except queue.Full:
            try:
                self._speech_inbox.get_nowait()
            except queue.Empty:
                pass
            try:
                self._speech_inbox.put_nowait(None)
            except queue.Full:
                pass
        if reason == "transferred":
            # Remove the media bug before closing our socket so the PBX can
            # play ringback and voicemail prompts on the handed-off channel.
            self._stop_audio_fork()
        self.media.disconnect(reason)
        if self.call_recorder is not None and self.call_uuid:
            outcome = (
                "failed"
                if reason in {"goodbye-error", "goodbye-timeout", "provider-error"}
                else "transferred"
                if reason == "transferred"
                else "completed"
            )
            self.call_recorder.finished(self.call_uuid, outcome)
        if not self.call_uuid or reason == "transferred":
            return
        try:
            client = ESLClient(ESLConfig.from_freeswitch(self.freeswitch)).connect()
            try:
                client.hangup(self.call_uuid)
            finally:
                client.close()
        except ConviFlowError:
            LOGGER.exception("Could not hang up call %s", self.call_uuid)

    def _stop_audio_fork(self) -> None:
        if not self.call_uuid:
            return
        try:
            client = ESLClient(ESLConfig.from_freeswitch(self.freeswitch)).connect()
            try:
                client.stop_audio_fork(self.call_uuid)
            finally:
                client.close()
        except ConviFlowError:
            LOGGER.exception(
                "Could not stop the audio fork for handed-off call %s", self.call_uuid
            )

    def serve(self, media_session: MediaSession) -> None:
        """Run a media session through this conversation."""
        self.start()
        try:
            media_session.run(
                on_audio=self.handle_audio,
                on_event=self.handle_event,
                on_idle=self.handle_idle,
            )
        finally:
            self.finish(reason="peer-closed")


def build_call_session(
    settings: Settings,
    media: MediaTransport,
    *,
    call_uuid: str | None = None,
    call_recorder: CallRecorder | None = None,
    tool_recorder: ToolRecorder | None = None,
    turn_recorder: TurnRecorder | None = None,
    tools: ToolRegistry | None = None,
    telephony: TelephonyTools | None = None,
    tool_domain: str = "",
    system_prompt: str | None = None,
    greeting: str | None = None,
    voice: str | None = None,
) -> CallSession:
    """Create a session with real providers after validating required secrets.

    ``system_prompt``, ``greeting``, and ``voice`` override the configured
    defaults when an Agent supplies non-empty values. Imports are local so
    config inspection and tests can run without secrets.
    """
    from .providers.llm import OpenAICompatibleLLM
    from .providers.speech import configured_speech_service

    conversation = settings.conversation
    if system_prompt or greeting:
        conversation = replace(
            conversation,
            system_prompt=system_prompt or conversation.system_prompt,
            greeting=greeting or conversation.greeting,
        )
    return CallSession(
        config=conversation,
        freeswitch=settings.freeswitch,
        speech=configured_speech_service(settings, voice=voice),
        llm=OpenAICompatibleLLM(settings.llm),
        media=media,
        call_uuid=call_uuid,
        sample_rate=settings.freeswitch.sample_rate,
        call_recorder=call_recorder,
        tool_recorder=tool_recorder,
        turn_recorder=turn_recorder,
        tools=tools,
        telephony=telephony,
        tool_domain=tool_domain,
    )


__all__ = ["CallSession", "LLMProvider", "MediaTransport", "SpeechProvider", "build_call_session"]
