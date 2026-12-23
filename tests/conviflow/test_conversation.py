# Developed By Ernest Manamela
"""Conversation lifecycle regression tests."""

from __future__ import annotations

import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from conviflow.config import ConversationConfig, FreeSWITCHConfig
from conviflow.conversation import CallSession

CALL_UUID = "6d5649b7-badf-47da-befd-5c56e1d06fb7"
LOUD_AUDIO = b"\x00\x7f" * 8000  # well above the energy threshold
LOUD = b"\x88\x13"  # 16-bit sample 5000, above the default energy threshold


class FakeMedia:
    def __init__(self, binary_playback: bool = True) -> None:
        self.binary_playback = binary_playback
        self.played: list[bytes] = []
        self.kills = 0
        self.marks: list[str] = []
        self.disconnects: list[str] = []
        self.events: list[tuple[str, object]] = []

    def play_pcm(self, pcm: bytes) -> None:
        self.played.append(pcm)
        self.events.append(("play", pcm))

    def kill_audio(self) -> None:
        self.kills += 1
        self.events.append(("kill", None))

    def mark(self, name: str) -> None:
        self.marks.append(name)
        self.events.append(("mark", name))

    def disconnect(self, reason: str = "complete") -> None:
        self.disconnects.append(reason)
        self.events.append(("disconnect", reason))


class FakeSpeech:
    def __init__(self, transcript: str = "goodbye") -> None:
        self.transcript = transcript
        self.synthesized: list[str] = []

    def transcribe(self, _pcm: bytes, _sample_rate: int) -> SimpleNamespace:
        return SimpleNamespace(text=self.transcript)

    def synthesize(self, text: str, target_rate: int = 16000) -> bytes:
        self.synthesized.append(text)
        return b"\x01\x00" * target_rate


class FakeLLM:
    def __init__(self, reply: str = "Here is some help.") -> None:
        self.reply = reply

    def complete(self, _messages: list) -> str:
        return self.reply


class FakeESL:
    def __init__(self) -> None:
        self.hangups: list[str] = []
        self.closed = False

    def connect(self) -> "FakeESL":
        return self

    def hangup(self, call_uuid: str) -> None:
        self.hangups.append(call_uuid)

    def close(self) -> None:
        self.closed = True


def make_session(
    media: FakeMedia,
    speech: object | None = None,
    config: ConversationConfig | None = None,
) -> CallSession:
    return CallSession(
        config=config or ConversationConfig(),
        freeswitch=FreeSWITCHConfig(),
        speech=speech if speech is not None else FakeSpeech(),
        llm=object(),
        media=media,
        call_uuid=CALL_UUID,
    )


def pump(session: CallSession, predicate, timeout: float = 2.0) -> None:
    """Run the media loop's idle work until a predicate holds."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        session.handle_idle()
        if predicate():
            return
        time.sleep(0.005)
    raise AssertionError("condition was not reached before the timeout")


class FakeRecorder:
    def __init__(self) -> None:
        self.started_calls: list[str] = []
        self.finished_calls: list[tuple[str, str]] = []

    def started(self, call_uuid: str) -> None:
        self.started_calls.append(call_uuid)

    def finished(self, call_uuid: str, outcome: str = "completed", hangup_cause: str | None = None) -> None:
        self.finished_calls.append((call_uuid, outcome))


class CallSessionTests(unittest.TestCase):
    maxDiff = 1000

    def test_mod_audio_fork_call_uuid_is_retained_for_cleanup(self) -> None:
        session = make_session(FakeMedia())
        session.call_uuid = None
        session.handle_event(
            {
                "type": "metadata",
                "data": {"event": "connect", "callUuid": CALL_UUID, "sampleRate": 16000},
            }
        )
        self.assertEqual(session.call_uuid, CALL_UUID)

    def test_malicious_call_uuid_is_not_used_for_call_control(self) -> None:
        media = FakeMedia()
        session = make_session(media)
        session.call_uuid = None
        esl = FakeESL()
        with patch("conviflow.conversation.ESLClient", return_value=esl):
            session.handle_event(
                {"type": "metadata", "data": {"callUuid": f"{CALL_UUID}\r\napi status"}}
            )
            session.finish()
        self.assertIsNone(session.call_uuid)
        self.assertEqual(esl.hangups, [])
        self.assertEqual(media.disconnects, ["complete"])

    def test_slow_synthesis_does_not_block_media_loop(self) -> None:
        gate = threading.Event()

        class SlowSpeech(FakeSpeech):
            def synthesize(self, text: str, target_rate: int = 16000) -> bytes:
                gate.wait(2.0)
                return super().synthesize(text, target_rate)

        media = FakeMedia()
        session = make_session(media, speech=SlowSpeech())
        started = time.monotonic()
        session.start()
        self.assertLess(time.monotonic() - started, 0.5)
        session.handle_idle()
        self.assertEqual(media.played, [])
        gate.set()
        pump(session, lambda: bool(media.played))
        self.assertTrue(media.played)

    def test_call_recorder_records_start_and_finish(self) -> None:
        recorder = FakeRecorder()
        media = FakeMedia()
        session = CallSession(
            config=ConversationConfig(),
            freeswitch=FreeSWITCHConfig(),
            speech=FakeSpeech(),
            llm=object(),
            media=media,
            call_uuid=None,
            call_recorder=recorder,
        )
        session.handle_event({"type": "metadata", "data": {"callUuid": CALL_UUID}})
        esl = FakeESL()
        with patch("conviflow.conversation.ESLClient", return_value=esl):
            session.finish()
        self.assertEqual(recorder.started_calls, [CALL_UUID])
        self.assertEqual(recorder.finished_calls, [(CALL_UUID, "completed")])

    def test_recorder_maps_error_finishes_to_failed_outcome(self) -> None:
        cases = {
            "complete": "completed",
            "goodbye": "completed",
            "disconnect": "completed",
            "peer-closed": "completed",
            "goodbye-error": "failed",
            "goodbye-timeout": "failed",
            "provider-error": "failed",
        }
        for reason, expected in cases.items():
            with self.subTest(reason=reason):
                recorder = FakeRecorder()
                media = FakeMedia()
                session = CallSession(
                    config=ConversationConfig(),
                    freeswitch=FreeSWITCHConfig(),
                    speech=FakeSpeech(),
                    llm=object(),
                    media=media,
                    call_uuid=CALL_UUID,
                    call_recorder=recorder,
                )
                esl = FakeESL()
                with patch("conviflow.conversation.ESLClient", return_value=esl):
                    session.finish(reason=reason)
                self.assertEqual(recorder.finished_calls, [(CALL_UUID, expected)])

    def test_disconnect_event_still_finishes_and_records(self) -> None:
        recorder = FakeRecorder()
        media = FakeMedia()
        session = CallSession(
            config=ConversationConfig(),
            freeswitch=FreeSWITCHConfig(),
            speech=FakeSpeech(),
            llm=object(),
            media=media,
            call_uuid=CALL_UUID,
            call_recorder=recorder,
        )
        esl = FakeESL()
        with patch("conviflow.conversation.ESLClient", return_value=esl):
            session.handle_event({"type": "disconnect", "data": {}})
        self.assertEqual(media.disconnects, ["disconnect"])
        self.assertEqual(recorder.finished_calls, [(CALL_UUID, "completed")])
        self.assertEqual(esl.hangups, [CALL_UUID])

    def test_barge_in_is_off_by_default(self) -> None:
        media = FakeMedia()
        session = make_session(media)
        session._playback_until = time.monotonic() + 5
        session.handle_audio(LOUD * 1600)
        self.assertEqual(media.kills, 0)
        self.assertEqual(bytes(session._buffer), b"")

    def test_barge_in_interrupts_playback_after_sustained_speech(self) -> None:
        media = FakeMedia()
        session = make_session(
            media,
            config=ConversationConfig(barge_in_enabled=True, barge_in_min_speech_ms=100),
        )
        session._playback_until = time.monotonic() + 5
        session.handle_audio(LOUD * 1600)  # 100 ms at 16 kHz
        self.assertEqual(media.kills, 1)
        self.assertGreater(len(session._buffer), 0)
        self.assertLessEqual(session._playback_until, time.monotonic())

    def test_barge_in_needs_sustained_speech(self) -> None:
        media = FakeMedia()
        session = make_session(
            media,
            config=ConversationConfig(barge_in_enabled=True, barge_in_min_speech_ms=200),
        )
        session._playback_until = time.monotonic() + 5
        session.handle_audio(LOUD * 1600)  # 100 ms, not enough
        session.handle_audio(b"\x00\x00" * 1600)  # silence resets the burst
        session.handle_audio(LOUD * 1600)  # 100 ms again
        self.assertEqual(media.kills, 0)

    def test_barge_in_drops_in_flight_synthesis(self) -> None:
        gate = threading.Event()

        class GatedSpeech(FakeSpeech):
            def synthesize(self, text: str, target_rate: int = 16000) -> bytes:
                gate.wait(2.0)
                return super().synthesize(text, target_rate)

        media = FakeMedia()
        session = make_session(
            media,
            speech=GatedSpeech(),
            config=ConversationConfig(barge_in_enabled=True, barge_in_min_speech_ms=100),
        )
        session.start()  # enqueues the greeting; the worker blocks on the gate
        session._playback_until = time.monotonic() + 5
        session.handle_audio(LOUD * 1600)  # barge-in bumps the generation
        gate.set()
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            session.handle_idle()
            time.sleep(0.005)
        self.assertEqual(media.played, [])

    def test_barge_in_drains_queued_speech_waiting_for_synthesis(self) -> None:
        media = FakeMedia()
        session = make_session(
            media,
            config=ConversationConfig(barge_in_enabled=True, barge_in_min_speech_ms=100),
        )
        session._speech_inbox.put_nowait(("stale reply", None, session._speech_generation))
        session._playback_until = time.monotonic() + 5
        session.handle_audio(LOUD * 1600)  # 100 ms at 16 kHz
        self.assertEqual(media.kills, 1)
        self.assertTrue(session._speech_inbox.empty())
        self.assertEqual(session._speech_generation, 1)

    def test_speech_worker_skips_item_from_stale_generation(self) -> None:
        speech = FakeSpeech()
        media = FakeMedia()
        session = make_session(media, speech=speech)
        session._speech_generation = 1
        session._ensure_speech_thread()
        session._speech_inbox.put(("stale reply", None, 0))
        deadline = time.monotonic() + 2.0
        while not session._speech_inbox.empty() and time.monotonic() < deadline:
            time.sleep(0.005)
        session._speak("current reply")
        pump(session, lambda: bool(media.played))
        self.assertEqual(speech.synthesized, ["current reply"])
        self.assertNotIn("stale reply", speech.synthesized)

    def test_goodbye_waits_for_playout_marker_before_hangup(self) -> None:
        media = FakeMedia()
        session = make_session(media)
        session._buffer.extend(b"\x01\x00" * 8000)
        esl = FakeESL()
        with patch("conviflow.conversation.ESLClient", return_value=esl):
            session.process_utterance()
            pump(session, lambda: bool(media.marks))
            self.assertEqual(media.marks, ["goodbye"])
            self.assertEqual(media.events[1], ("mark", "goodbye"))
            self.assertEqual(media.events[2][0], "play")
            trailing = media.events[2][1]
            self.assertIsInstance(trailing, bytes)
            self.assertTrue(trailing)
            self.assertFalse(any(trailing))
            self.assertEqual(media.disconnects, [])
            self.assertEqual(esl.hangups, [])
            session.handle_event({"type": "mark", "data": {"name": "goodbye", "event": "playout"}})
        self.assertEqual(media.disconnects, ["goodbye"])
        self.assertEqual(esl.hangups, [CALL_UUID])
        self.assertTrue(esl.closed)

    def test_json_goodbye_uses_local_deadline_without_binary_marker(self) -> None:
        media = FakeMedia(binary_playback=False)
        session = make_session(media)
        session._buffer.extend(b"\x01\x00" * 8000)
        esl = FakeESL()
        with patch("conviflow.conversation.ESLClient", return_value=esl):
            session.process_utterance()
            pump(session, lambda: bool(media.played))
            self.assertEqual(media.marks, [])
            self.assertEqual(len(media.played), 1)
            self.assertEqual(media.disconnects, [])
            session._final_playout_deadline = time.monotonic() - 1.0
            session.handle_idle()
        self.assertEqual(media.disconnects, ["goodbye"])
        self.assertEqual(esl.hangups, [CALL_UUID])

    def test_continuous_audio_cannot_delay_or_extend_finalization(self) -> None:
        media = FakeMedia()
        session = make_session(media)
        session._buffer.extend(b"\x01\x00" * 8000)
        esl = FakeESL()
        with patch("conviflow.conversation.ESLClient", return_value=esl):
            session.process_utterance()
            pump(session, lambda: bool(media.played))
            played = len(media.played)
            session._final_playout_deadline = time.monotonic() - 1.0
            session.handle_audio(b"\x01\x00" * 8000)
            self.assertEqual(media.disconnects, ["goodbye-timeout"])
            self.assertEqual(esl.hangups, [CALL_UUID])
            session.process_utterance()
            self.assertEqual(len(media.played), played)

    def test_goodbye_playout_timeout_is_bounded(self) -> None:
        media = FakeMedia()
        session = make_session(media)
        session._buffer.extend(b"\x01\x00" * 8000)
        esl = FakeESL()
        with patch("conviflow.conversation.ESLClient", return_value=esl):
            session.process_utterance()
            pump(session, lambda: bool(media.played))
            self.assertEqual(esl.hangups, [])
            session._final_playout_deadline = time.monotonic() - 1.0
            session.handle_idle()
        self.assertEqual(media.disconnects, ["goodbye-timeout"])
        self.assertEqual(esl.hangups, [CALL_UUID])


class NoInputWatchdogTests(unittest.TestCase):
    """The watchdog reprompts silent callers and ends truly stuck calls."""

    def _expired(self, session: CallSession) -> None:
        session._input_deadline = time.monotonic() - 0.1

    def _start_greeted(self, session: CallSession, media: FakeMedia) -> None:
        session.start()
        pump(session, lambda: len(media.played) == 1)

    def test_no_input_within_window_does_not_reprompt(self) -> None:
        media = FakeMedia()
        session = make_session(media)
        self._start_greeted(session, media)
        played = len(media.played)
        session.handle_idle()
        self.assertEqual(len(media.played), played)
        self.assertEqual(session._no_input_count, 0)

    def test_no_input_timeout_triggers_reprompt(self) -> None:
        media = FakeMedia()
        session = make_session(media)
        self._start_greeted(session, media)
        played = len(media.played)
        self._expired(session)
        session.handle_idle()
        self.assertEqual(session._no_input_count, 1)
        pump(session, lambda: len(media.played) == played + 1)
        self.assertEqual(len(media.played), played + 1)
        self.assertIsNotNone(session._input_deadline)
        self.assertGreater(session._input_deadline, time.monotonic())
        self.assertEqual(media.disconnects, [])

    def test_no_input_reprompts_are_bounded_then_call_ends(self) -> None:
        media = FakeMedia()
        session = make_session(media)
        self._start_greeted(session, media)
        esl = FakeESL()
        with patch("conviflow.conversation.ESLClient", return_value=esl):
            for expected_count in (1, 2):
                self._expired(session)
                session.handle_idle()
                self.assertEqual(session._no_input_count, expected_count)
                pump(session, lambda: len(media.played) == expected_count + 1)
                self.assertEqual(media.disconnects, [])
            self._expired(session)
            session.handle_idle()
        self.assertEqual(media.disconnects, ["no-input"])
        self.assertEqual(esl.hangups, [CALL_UUID])
        self.assertTrue(esl.closed)

    def test_caller_speech_resets_no_input_window(self) -> None:
        media = FakeMedia()
        session = make_session(media)
        self._start_greeted(session, media)
        session._playback_until = 0.0  # greeting playout has finished
        self._expired(session)
        session.handle_audio(b"\x00\x7f" * 320)
        self.assertGreater(session._input_deadline, time.monotonic())
        session.handle_idle()
        self.assertEqual(session._no_input_count, 0)
        self.assertEqual(media.disconnects, [])

    def test_completed_utterance_resets_no_input_count(self) -> None:
        media = FakeMedia()
        session = make_session(media)
        self._start_greeted(session, media)
        session._no_input_count = 2
        session.speech = FakeSpeech(transcript="what can you do")
        session.llm = FakeLLM()
        session._buffer.extend(LOUD_AUDIO)
        session._last_audio_at = time.monotonic() - 1.0
        session.handle_idle()
        self.assertEqual(session._no_input_count, 0)
        self.assertEqual(media.disconnects, [])

    def test_no_input_watchdog_can_be_disabled(self) -> None:
        media = FakeMedia()
        session = CallSession(
            config=ConversationConfig(no_input_max_prompts=0),
            freeswitch=FreeSWITCHConfig(),
            speech=FakeSpeech(),
            llm=object(),
            media=media,
            call_uuid=CALL_UUID,
        )
        self._start_greeted(session, media)
        played = len(media.played)
        self._expired(session)
        session.handle_idle()
        self.assertEqual(len(media.played), played)
        self.assertEqual(session._no_input_count, 0)
        self.assertEqual(media.disconnects, [])

    def test_no_input_reprompt_clears_partial_buffer(self) -> None:
        media = FakeMedia()
        session = make_session(media)
        self._start_greeted(session, media)
        session._buffer.extend(b"\x00\x7f" * 100)  # below min_speech_bytes
        self._expired(session)
        session.handle_idle()
        self.assertEqual(len(session._buffer), 0)
        self.assertEqual(session._no_input_count, 1)

    def test_no_input_watchdog_is_silent_during_finalization(self) -> None:
        media = FakeMedia()
        session = make_session(media)
        self._start_greeted(session, media)
        session._finalizing = True
        session._final_playout_deadline = time.monotonic() + 60.0
        self._expired(session)
        session.handle_idle()
        self.assertEqual(session._no_input_count, 0)
        self.assertEqual(media.disconnects, [])


if __name__ == "__main__":
    unittest.main()
