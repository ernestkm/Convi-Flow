# Developed By Ernest Manamela
"""Conversation lifecycle regression tests."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from conviflow.config import ConversationConfig, FreeSWITCHConfig
from conviflow.conversation import CallSession

CALL_UUID = "6d5649b7-badf-47da-befd-5c56e1d06fb7"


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
    def transcribe(self, _pcm: bytes, _sample_rate: int) -> SimpleNamespace:
        return SimpleNamespace(text="goodbye")

    def synthesize(self, _text: str, target_rate: int = 16000) -> bytes:
        return b"\x01\x00" * target_rate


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


def make_session(media: FakeMedia) -> CallSession:
    return CallSession(
        config=ConversationConfig(),
        freeswitch=FreeSWITCHConfig(),
        speech=FakeSpeech(),
        llm=object(),
        media=media,
        call_uuid=CALL_UUID,
    )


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

    def test_goodbye_waits_for_playout_marker_before_hangup(self) -> None:
        media = FakeMedia()
        session = make_session(media)
        session._buffer.extend(b"\x01\x00" * 8000)
        esl = FakeESL()
        with patch("conviflow.conversation.ESLClient", return_value=esl):
            session.process_utterance()
            self.assertEqual(media.marks, ["goodbye"])
            self.assertEqual(media.events[2], ("mark", "goodbye"))
            self.assertEqual(media.events[3][0], "play")
            trailing = media.events[3][1]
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
            self.assertEqual(media.marks, [])
            self.assertEqual(len(media.played), 1)
            self.assertEqual(media.disconnects, [])
            session._final_playout_deadline = 0.0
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
            played = len(media.played)
            session._final_playout_deadline = 0.0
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
            self.assertEqual(esl.hangups, [])
            session._final_playout_deadline = 0.0
            session.handle_idle()
        self.assertEqual(media.disconnects, ["goodbye-timeout"])
        self.assertEqual(esl.hangups, [CALL_UUID])


if __name__ == "__main__":
    unittest.main()
