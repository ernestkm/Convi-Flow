# Developed By Ernest Manamela
"""Deepgram, ElevenLabs, and speech-composition tests using stdlib fakes."""

from __future__ import annotations

import json
import os
import unittest
from unittest.mock import patch

from conviflow.config import (
    DeepgramConfig,
    ElevenLabsConfig,
    Settings,
    SpeechConfig,
)
from conviflow.errors import ProviderError
from conviflow.http import HttpResponse
from conviflow.providers.deepgram import DeepgramSpeech
from conviflow.providers.elevenlabs import ElevenLabsSpeech
from conviflow.providers.speech import CompositeSpeech, configured_speech_service

from .fakes import FakeHttpClient


def deepgram_config(**overrides: object) -> DeepgramConfig:
    values: dict[str, object] = {
        "api_key_env": "UNITTEST_DG_KEY",
        "base_url": "https://deepgram.example/v1",
        "model": "nova-2",
        "language": "en",
        "request_timeout_sec": 5.0,
    }
    values.update(overrides)
    return DeepgramConfig(**values)  # type: ignore[arg-type]


def elevenlabs_config(**overrides: object) -> ElevenLabsConfig:
    values: dict[str, object] = {
        "api_key_env": "UNITTEST_EL_KEY",
        "base_url": "https://eleven.example/v1",
        "voice_id": "voice-1",
        "model": "unit-model",
        "output_format": "pcm_8000",
        "request_timeout_sec": 5.0,
    }
    values.update(overrides)
    return ElevenLabsConfig(**values)  # type: ignore[arg-type]


class DeepgramSpeechTests(unittest.TestCase):
    def test_transcribe_sends_wav_and_parses_transcript(self) -> None:
        client = FakeHttpClient(
            [
                HttpResponse(
                    200,
                    {},
                    b'{"results":{"channels":[{"detected_language":"en",'
                    b'"alternatives":[{"transcript":"  hello there  "}]}]}}',
                )
            ]
        )
        with patch.dict(os.environ, {"UNITTEST_DG_KEY": "unit-test-key"}):
            result = DeepgramSpeech(deepgram_config(), client).transcribe(
                b"\x00\x00" * 160, 16000
            )

        self.assertEqual(result.text, "hello there")
        self.assertEqual(result.detected_language, "en")
        call = client.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertTrue(call["url"].startswith("https://deepgram.example/v1/listen?"))
        self.assertIn("model=nova-2", call["url"])
        self.assertIn("language=en", call["url"])
        self.assertEqual(call["headers"]["Authorization"], "Token unit-test-key")
        self.assertEqual(call["headers"]["Content-Type"], "audio/wav")
        self.assertTrue(call["body"].startswith(b"RIFF"))
        self.assertEqual(call["timeout"], 5.0)

    def test_transcribe_rejects_empty_audio_and_malformed_responses(self) -> None:
        with patch.dict(os.environ, {"UNITTEST_DG_KEY": "unit-test-key"}):
            with self.assertRaisesRegex(ProviderError, "empty audio"):
                DeepgramSpeech(deepgram_config(), FakeHttpClient([])).transcribe(
                    b"", 16000
                )
            for body in (b"{}", b'{"results":{"channels":[]}}', b"not-json"):
                with self.subTest(body=body):
                    client = FakeHttpClient([HttpResponse(200, {}, body)])
                    with self.assertRaises(ProviderError):
                        DeepgramSpeech(deepgram_config(), client).transcribe(
                            b"\x00\x00", 16000
                        )


class ElevenLabsSpeechTests(unittest.TestCase):
    def test_synthesize_posts_text_and_resamples(self) -> None:
        client = FakeHttpClient([HttpResponse(200, {}, b"\x01\x00" * 8)])
        with patch.dict(os.environ, {"UNITTEST_EL_KEY": "unit-test-key"}):
            pcm = ElevenLabsSpeech(elevenlabs_config(), client).synthesize(
                " Hello. ", target_rate=16000
            )

        self.assertGreater(len(pcm), 16)
        call = client.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertEqual(
            call["url"],
            "https://eleven.example/v1/text-to-speech/voice-1?output_format=pcm_8000",
        )
        self.assertEqual(call["headers"]["xi-api-key"], "unit-test-key")
        self.assertEqual(
            json.loads(call["body"]), {"text": "Hello.", "model_id": "unit-model"}
        )

    def test_synthesize_rejects_empty_text_and_missing_voice(self) -> None:
        with patch.dict(os.environ, {"UNITTEST_EL_KEY": "unit-test-key"}):
            with self.assertRaisesRegex(ProviderError, "empty text"):
                ElevenLabsSpeech(elevenlabs_config(), FakeHttpClient([])).synthesize(" ")
            with self.assertRaisesRegex(ProviderError, "voice_id"):
                ElevenLabsSpeech(
                    elevenlabs_config(voice_id=""), FakeHttpClient([])
                ).synthesize("Hello.")
            client = FakeHttpClient([HttpResponse(200, {}, b"")])
            with self.assertRaisesRegex(ProviderError, "empty audio"):
                ElevenLabsSpeech(elevenlabs_config(), client).synthesize("Hello.")


class SpeechCompositionTests(unittest.TestCase):
    def test_composes_cloud_providers_and_applies_agent_voice(self) -> None:
        settings = Settings(
            speech=SpeechConfig(
                stt_provider="deepgram",
                tts_provider="elevenlabs",
                elevenlabs=elevenlabs_config(),
            )
        )
        service = configured_speech_service(
            settings, voice="agent-voice", client=FakeHttpClient([])
        )
        self.assertIsInstance(service, CompositeSpeech)
        self.assertIsInstance(service.stt, DeepgramSpeech)
        self.assertIsInstance(service.tts, ElevenLabsSpeech)
        self.assertEqual(service.tts.config.voice_id, "agent-voice")

    def test_reuses_voicestudio_when_both_sides_use_it(self) -> None:
        sentinel = object()
        with patch(
            "conviflow.providers.voicestudio.configured_speech", return_value=sentinel
        ) as configured:
            service = configured_speech_service(Settings(), voice="nova")
        self.assertIs(service, sentinel)
        self.assertEqual(configured.call_args.args[0].tts_voice, "nova")

    def test_mixes_voicestudio_tts_with_deepgram_stt(self) -> None:
        settings = Settings(speech=SpeechConfig(stt_provider="deepgram"))
        with patch.dict(
            os.environ, {"VOICESTUDIO_API_KEY": "unit-test-key"}, clear=False
        ):
            service = configured_speech_service(settings, client=FakeHttpClient([]))
        self.assertIsInstance(service, CompositeSpeech)
        self.assertIsInstance(service.stt, DeepgramSpeech)
        self.assertEqual(type(service.tts).__name__, "VoiceStudioSpeech")


if __name__ == "__main__":
    unittest.main()
