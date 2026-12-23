# Developed By Ernest Manamela
"""VoiceStudio and OpenAI-compatible provider tests using stdlib fakes."""

from __future__ import annotations

import json
import os
import struct
import unittest
from unittest.mock import patch

from conviflow.config import LLMConfig, VoiceStudioConfig
from conviflow.errors import ConfigError, ProviderError
from conviflow.http import HttpResponse
from conviflow.providers.llm import ChatMessage, LLMReply, OpenAICompatibleLLM, ToolCall
from conviflow.providers.voicestudio import VoiceStudioSpeech, configured_speech

from .fakes import FakeHttpClient


def voice_config(**overrides: object) -> VoiceStudioConfig:
    values: dict[str, object] = {
        "api_key_env": "UNITTEST_VOICESTUDIO_KEY",
        "base_url": "http://127.0.0.1:3900/v1",
        "auth_mode": "query",
        "stt_model": "whisper-1",
        "tts_model": "tts-1",
        "tts_voice": "alloy",
        "tts_response_format": "pcm",
        "tts_source_sample_rate": 24000,
        "language": "en",
        "request_timeout_sec": 5.0,
        "request_attempts": 1,
        "retry_delay_sec": 0.0,
    }
    values.update(overrides)
    return VoiceStudioConfig(**values)  # type: ignore[arg-type]


class VoiceStudioSpeechTests(unittest.TestCase):
    def test_transcribe_uses_query_auth_and_multipart_wav(self) -> None:
        config = voice_config()
        client = FakeHttpClient(
            [
                HttpResponse(200, {}, b'{"data":[{"id":"whisper-1"},{"id":"tts-1"}]}'),
                HttpResponse(200, {}, b'{"text":"  hello there  ","language":"en"}'),
            ]
        )
        with patch.dict(os.environ, {"UNITTEST_VOICESTUDIO_KEY": "unit-test-key"}):
            result = VoiceStudioSpeech(config, client).transcribe(
                struct.pack("<4h", 1, 2, 3, 4), 16000
            )

        self.assertEqual(result.text, "hello there")
        self.assertEqual(result.detected_language, "en")
        self.assertIn("api_key=unit-test-key", client.calls[0]["url"])
        self.assertEqual(client.calls[0]["method"], "GET")
        self.assertEqual(client.calls[1]["method"], "POST")
        self.assertTrue(client.calls[1]["headers"]["Content-Type"].startswith("multipart/form-data"))
        self.assertIn(b'name="model"', client.calls[1]["body"])
        self.assertIn(b'name="language"', client.calls[1]["body"])
        self.assertIn(b'filename="speech.wav"', client.calls[1]["body"])

    def test_synthesize_uses_bearer_auth_and_resamples_pcm(self) -> None:
        config = voice_config(auth_mode="bearer")
        client = FakeHttpClient(
            [
                HttpResponse(200, {}, b'{"data":[{"id":"tts-1"}]}'),
                HttpResponse(200, {}, struct.pack("<24h", *range(24))),
            ]
        )
        with patch.dict(os.environ, {"UNITTEST_VOICESTUDIO_KEY": "unit-test-key"}):
            pcm = VoiceStudioSpeech(config, client).synthesize("Hello.", target_rate=16000)

        self.assertEqual(len(pcm), 32)
        self.assertNotIn("api_key", client.calls[0]["url"])
        self.assertEqual(client.calls[0]["headers"]["Authorization"], "Bearer unit-test-key")
        self.assertEqual(client.calls[1]["headers"]["Authorization"], "Bearer unit-test-key")
        payload = json.loads(client.calls[1]["body"])
        self.assertEqual(payload["model"], "tts-1")
        self.assertEqual(payload["voice"], "alloy")
        self.assertEqual(payload["response_format"], "pcm")

    def test_synthesize_rejects_unavailable_model(self) -> None:
        config = voice_config(tts_model="missing-model")
        client = FakeHttpClient([HttpResponse(200, {}, b'{"data":[{"id":"tts-1"}]}')])
        with patch.dict(os.environ, {"UNITTEST_VOICESTUDIO_KEY": "unit-test-key"}):
            with self.assertRaisesRegex(ProviderError, "not available"):
                VoiceStudioSpeech(config, client).synthesize("Hello.")

    def test_transcribe_retries_transient_failure(self) -> None:
        config = voice_config(request_attempts=2, retry_delay_sec=0.5)
        client = FakeHttpClient(
            [
                ProviderError("Upstream request timed out"),
                HttpResponse(200, {}, b'{"data":[{"id":"whisper-1"}]}'),
                HttpResponse(200, {}, b'{"text":"retry worked"}'),
            ]
        )
        with patch.dict(os.environ, {"UNITTEST_VOICESTUDIO_KEY": "unit-test-key"}):
            with patch("conviflow.providers.voicestudio.time.sleep") as sleep:
                result = VoiceStudioSpeech(config, client).transcribe(b"\x00\x00", 16000)

        self.assertEqual(result.text, "retry worked")
        self.assertEqual(len(client.calls), 3)
        sleep.assert_called_once_with(0.5)

    def test_rate_limited_stt_retry_hint_is_capped_for_the_media_thread(self) -> None:
        config = voice_config(request_attempts=2, retry_delay_sec=0.5)
        client = FakeHttpClient(
            [
                ProviderError(
                    'Upstream HTTP 429 from http://127.0.0.1:3900/v1/audio/speech: '
                    '{"error":{"message":"worker pool is saturated ... safe to retry '
                    'as-is in about 40s"}}'
                ),
                HttpResponse(200, {}, b'{"data":[{"id":"whisper-1"}]}'),
                HttpResponse(200, {}, b'{"text":"retry worked"}'),
            ]
        )
        with patch.dict(os.environ, {"UNITTEST_VOICESTUDIO_KEY": "unit-test-key"}):
            with patch("conviflow.providers.voicestudio.time.sleep") as sleep:
                result = VoiceStudioSpeech(config, client).transcribe(b"\x00\x00", 16000)

        self.assertEqual(result.text, "retry worked")
        sleep.assert_called_once_with(5.0)

    def test_retry_delay_honors_hint_with_cap(self) -> None:
        from conviflow.providers.voicestudio import _retry_delay

        self.assertEqual(_retry_delay("safe to retry as-is in about 40s", 0.5, 1), 41.0)
        self.assertEqual(
            _retry_delay("safe to retry as-is in about 40s", 0.5, 1, max_hint=5.0), 5.0
        )
        self.assertEqual(_retry_delay("plain failure", 0.5, 2), 1.0)

    def test_configured_speech_checks_environment(self) -> None:
        config = voice_config()
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ConfigError):
                configured_speech(config)
        with patch.dict(os.environ, {"UNITTEST_VOICESTUDIO_KEY": "unit-test-key"}):
            self.assertIsInstance(configured_speech(config, FakeHttpClient([])), VoiceStudioSpeech)


class OpenAICompatibleLLMTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = LLMConfig(
            base_url="https://llm.example.invalid/v1",
            api_key_env="UNITTEST_LLM_KEY",
            model="unit-model",
            temperature=0.25,
            max_tokens=120,
            request_timeout_sec=7.0,
        )

    def test_complete_sends_messages_and_returns_assistant_text(self) -> None:
        client = FakeHttpClient(
            [
                HttpResponse(
                    200,
                    {},
                    b'{"choices":[{"message":{"role":"assistant","content":"  I can help.  "}}]}',
                )
            ]
        )
        with patch.dict(os.environ, {"UNITTEST_LLM_KEY": "unit-test-key"}):
            reply = OpenAICompatibleLLM(self.config, client).complete(
                [ChatMessage("system", "Be brief."), ChatMessage("user", "Hi")]
            )

        self.assertEqual(reply, "I can help.")
        call = client.calls[0]
        self.assertEqual(call["url"], "https://llm.example.invalid/v1/chat/completions")
        self.assertEqual(call["timeout"], 7.0)
        self.assertEqual(call["headers"]["Authorization"], "Bearer unit-test-key")
        self.assertEqual(
            json.loads(call["body"]),
            {
                "model": "unit-model",
                "messages": [
                    {"role": "system", "content": "Be brief."},
                    {"role": "user", "content": "Hi"},
                ],
                "temperature": 0.25,
                "max_tokens": 120,
            },
        )

    def test_complete_rejects_empty_and_malformed_responses(self) -> None:
        with patch.dict(os.environ, {"UNITTEST_LLM_KEY": "unit-test-key"}):
            llm = OpenAICompatibleLLM(self.config, FakeHttpClient([]))
            with self.assertRaisesRegex(ProviderError, "At least one"):
                llm.complete([])

            llm = OpenAICompatibleLLM(
                self.config,
                FakeHttpClient([HttpResponse(200, {}, b'{"choices":[]}')]),
            )
            with self.assertRaisesRegex(ProviderError, "choices"):
                llm.complete([ChatMessage("user", "Hi")])

            llm = OpenAICompatibleLLM(
                self.config,
                FakeHttpClient([HttpResponse(200, {}, b'{"choices":[{"message":{"content":""}}]}')]),
            )
            with self.assertRaisesRegex(ProviderError, "assistant text"):
                llm.complete([ChatMessage("user", "Hi")])

    def test_complete_with_tools_sends_definitions_and_parses_calls(self) -> None:
        client = FakeHttpClient(
            [
                HttpResponse(
                    200,
                    {},
                    b'{"choices":[{"message":{"role":"assistant","content":null,'
                    b'"tool_calls":[{"id":"call_1","type":"function","function":'
                    b'{"name":"transfer","arguments":"{\\"destination\\": \\"1001\\"}"}}]}}]}',
                )
            ]
        )
        tools = [
            {
                "type": "function",
                "function": {
                    "name": "transfer",
                    "description": "Transfer the call.",
                    "parameters": {"type": "object"},
                },
            }
        ]
        with patch.dict(os.environ, {"UNITTEST_LLM_KEY": "unit-test-key"}):
            reply = OpenAICompatibleLLM(self.config, client).complete_with_tools(
                [ChatMessage("user", "transfer me")], tools
            )

        self.assertEqual(
            reply,
            LLMReply(
                content="",
                tool_calls=(ToolCall("call_1", "transfer", {"destination": "1001"}),),
            ),
        )
        payload = json.loads(client.calls[0]["body"])
        self.assertEqual(payload["tools"], tools)

    def test_tool_messages_are_serialized_for_the_provider(self) -> None:
        client = FakeHttpClient(
            [
                HttpResponse(
                    200, {}, b'{"choices":[{"message":{"role":"assistant","content":"Done."}}]}'
                )
            ]
        )
        call = ToolCall("call_1", "transfer", {"destination": "1001"})
        messages = [
            ChatMessage("assistant", "", tool_calls=(call,)),
            ChatMessage("tool", '{"status": "ok"}', tool_call_id="call_1"),
        ]
        with patch.dict(os.environ, {"UNITTEST_LLM_KEY": "unit-test-key"}):
            reply = OpenAICompatibleLLM(self.config, client).complete(messages)

        self.assertEqual(reply, "Done.")
        payload = json.loads(client.calls[0]["body"])
        self.assertEqual(
            payload["messages"],
            [
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {
                                "name": "transfer",
                                "arguments": '{"destination": "1001"}',
                            },
                        }
                    ],
                },
                {
                    "role": "tool",
                    "content": '{"status": "ok"}',
                    "tool_call_id": "call_1",
                },
            ],
        )

    def test_malformed_tool_calls_are_rejected(self) -> None:
        cases = [
            b'{"choices":[{"message":{"tool_calls":"nope"}}]}',
            b'{"choices":[{"message":{"tool_calls":[{"id":"","function":{"name":"x","arguments":"{}"}}]}}]}',
            b'{"choices":[{"message":{"tool_calls":[{"id":"c1","function":{"name":"x","arguments":"not-json"}}]}}]}',
            b'{"choices":[{"message":{"tool_calls":[{"id":"c1","function":{"name":"x","arguments":"[1]"}}]}}]}',
            b'{"choices":[{"message":{"content":null}}]}',
        ]
        with patch.dict(os.environ, {"UNITTEST_LLM_KEY": "unit-test-key"}):
            for body in cases:
                with self.subTest(body=body):
                    llm = OpenAICompatibleLLM(
                        self.config, FakeHttpClient([HttpResponse(200, {}, body)])
                    )
                    with self.assertRaises(ProviderError):
                        llm.complete_with_tools(
                            [ChatMessage("user", "Hi")], [{"type": "function"}]
                        )

    def test_complete_with_tools_requires_definitions(self) -> None:
        with patch.dict(os.environ, {"UNITTEST_LLM_KEY": "unit-test-key"}):
            llm = OpenAICompatibleLLM(self.config, FakeHttpClient([]))
            with self.assertRaisesRegex(ProviderError, "tool definition"):
                llm.complete_with_tools([ChatMessage("user", "Hi")], [])

    def test_constructor_requires_api_key(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ConfigError):
                OpenAICompatibleLLM(self.config, FakeHttpClient([]))


if __name__ == "__main__":
    unittest.main()
