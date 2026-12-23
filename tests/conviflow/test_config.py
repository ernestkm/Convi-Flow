# Developed By Ernest Manamela
"""Configuration loading and secret-handling tests."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from conviflow.config import Settings, load_settings, optional_env, require_env
from conviflow.errors import ConfigError


def load_yaml(text: str) -> Settings:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "convi-flow.yaml"
        path.write_text(text, encoding="utf-8")
        return load_settings(path)


class RequireEnvTests(unittest.TestCase):
    def test_require_env_reads_and_trims_value(self) -> None:
        with patch.dict(os.environ, {"TEST_SECRET": "  unit-test-value  "}):
            self.assertEqual(require_env("TEST_SECRET"), "unit-test-value")

    def test_require_env_rejects_missing_or_blank_value(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ConfigError, "TEST_SECRET"):
                require_env("TEST_SECRET")
        with patch.dict(os.environ, {"TEST_SECRET": "   "}):
            with self.assertRaisesRegex(ConfigError, "TEST_SECRET"):
                require_env("TEST_SECRET")

    def test_optional_env_returns_none_when_unset(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(optional_env("TEST_OPTIONAL"))
            self.assertIsNone(optional_env(None))


class LoadSettingsTests(unittest.TestCase):
    def test_empty_config_uses_safe_defaults(self) -> None:
        settings = load_yaml("")
        self.assertEqual(settings.freeswitch.audio_fork_available, False)
        self.assertEqual(settings.freeswitch.esl_password_env, "FREESWITCH_ESL_PASSWORD")
        self.assertEqual(settings.voicestudio.auth_mode, "query")
        self.assertEqual(settings.voicestudio.api_key_env, "VOICESTUDIO_API_KEY")
        self.assertEqual(settings.llm.api_key_env, "CONVIFLOW_LLM_API_KEY")
        self.assertTrue(settings.conversation.system_prompt)
        self.assertTrue(settings.conversation.greeting)

    def test_valid_config_parses_all_sections(self) -> None:
        settings = load_yaml(
            """
service:
  host: 127.0.0.1
  port: 8090
  log_level: debug
  max_sessions: 12
freeswitch:
  esl_host: 127.0.0.1
  esl_port: 8021
  esl_password_env: ESL_TEST_PASSWORD
  media_host: 127.0.0.1
  media_port: 8091
  media_path: /media
  sample_rate: 16000
  mix_type: mixed
  audio_fork_available: true
  binary_audio_stream: false
  media_basic_auth_user_env: MEDIA_TEST_USER
  media_basic_auth_password_env: MEDIA_TEST_PASSWORD
voicestudio:
  base_url: http://127.0.0.1:3900/v1/
  api_key_env: VOICESTUDIO_TEST_KEY
  auth_mode: bearer
  stt_model: whisper-1
  tts_model: tts-1
  tts_response_format: wav
  tts_source_sample_rate: 24000
  request_attempts: 2
llm:
  base_url: https://llm.example.invalid/v1
  api_key_env: LLM_TEST_KEY
  model: test-model
  temperature: 0.2
  max_tokens: 120
conversation:
  greeting: Hi from Convi-Flow.
  hangup_markers:
    - goodbye
    - that's all
  chunk_ms: 320
  silence_ms: 700
  no_input_timeout_sec: 15
  no_input_max_prompts: 1
  no_input_reprompt: Hello? Are you still there?
"""
        )
        self.assertEqual(settings.service.log_level, "DEBUG")
        self.assertEqual(settings.service.max_sessions, 12)
        self.assertTrue(settings.freeswitch.audio_fork_available)
        self.assertEqual(settings.freeswitch.media_path, "/media")
        self.assertEqual(settings.freeswitch.mix_type, "mixed")
        self.assertFalse(settings.freeswitch.binary_audio_stream)
        self.assertEqual(settings.freeswitch.media_basic_auth_user_env, "MEDIA_TEST_USER")
        self.assertEqual(settings.voicestudio.base_url, "http://127.0.0.1:3900/v1")
        self.assertEqual(settings.voicestudio.auth_mode, "bearer")
        self.assertEqual(settings.voicestudio.tts_response_format, "wav")
        self.assertEqual(settings.llm.model, "test-model")
        self.assertEqual(settings.conversation.hangup_markers, ("goodbye", "that's all"))
        self.assertEqual(settings.conversation.no_input_timeout_sec, 15.0)
        self.assertEqual(settings.conversation.no_input_max_prompts, 1)
        self.assertEqual(settings.conversation.no_input_reprompt, "Hello? Are you still there?")

    def test_no_input_watchdog_defaults(self) -> None:
        settings = load_yaml("conversation:\n  greeting: Hi from Convi-Flow.\n")
        self.assertEqual(settings.conversation.no_input_timeout_sec, 20.0)
        self.assertEqual(settings.conversation.no_input_max_prompts, 2)
        self.assertEqual(settings.conversation.no_input_reprompt, "Are you still there?")

    def test_redacted_output_contains_env_names_not_secret_values(self) -> None:
        settings = load_yaml(
            """
voicestudio:
  api_key_env: VOICESTUDIO_TEST_KEY
  api_key: do-not-put-this-in-yaml
llm:
  api_key_env: LLM_TEST_KEY
  api_key: another-secret
"""
        )
        rendered = settings.redacted()
        text = str(rendered)
        self.assertIn("VOICESTUDIO_TEST_KEY", text)
        self.assertIn("LLM_TEST_KEY", text)
        self.assertNotIn("do-not-put-this-in-yaml", text)
        self.assertNotIn("another-secret", text)

    def test_operator_section_is_parsed(self) -> None:
        settings = load_yaml(
            "operator:\n  calls_db: /var/lib/convi-flow/calls.db\n  default_agent_slug: reception\n"
        )
        self.assertEqual(settings.operator.calls_db, "/var/lib/convi-flow/calls.db")
        self.assertEqual(settings.operator.default_agent_slug, "reception")
        self.assertIsNone(load_yaml("").operator.calls_db)

    def test_domain_and_agents_db_are_parsed(self) -> None:
        settings = load_yaml(
            "freeswitch:\n  domain: pbx.example.test\n"
            "operator:\n  agents_db: /var/lib/convi-flow/agents.db\n"
        )
        self.assertEqual(settings.freeswitch.domain, "pbx.example.test")
        self.assertEqual(settings.operator.agents_db, "/var/lib/convi-flow/agents.db")
        self.assertEqual(load_yaml("").freeswitch.domain, "")
        self.assertIsNone(load_yaml("").operator.agents_db)

    def test_speech_provider_section_is_parsed(self) -> None:
        settings = load_yaml(
            "speech:\n"
            "  stt_provider: deepgram\n"
            "  tts_provider: elevenlabs\n"
            "  deepgram:\n"
            "    model: nova-3\n"
            "  elevenlabs:\n"
            "    voice_id: voice-1\n"
            "    output_format: pcm_24000\n"
        )
        self.assertEqual(settings.speech.stt_provider, "deepgram")
        self.assertEqual(settings.speech.tts_provider, "elevenlabs")
        self.assertEqual(settings.speech.deepgram.model, "nova-3")
        self.assertEqual(settings.speech.deepgram.api_key_env, "DEEPGRAM_API_KEY")
        self.assertEqual(settings.speech.elevenlabs.voice_id, "voice-1")
        self.assertEqual(settings.speech.elevenlabs.output_format, "pcm_24000")
        defaults = load_yaml("").speech
        self.assertEqual(defaults.stt_provider, "voicestudio")
        self.assertEqual(defaults.tts_provider, "voicestudio")

    def test_invalid_speech_values_are_rejected(self) -> None:
        cases = {
            "unknown stt": ("speech:\n  stt_provider: whisper\n", "stt_provider"),
            "unknown tts": ("speech:\n  tts_provider: polly\n", "tts_provider"),
            "missing voice": (
                "speech:\n  tts_provider: elevenlabs\n",
                "voice_id",
            ),
            "bad output format": (
                "speech:\n  elevenlabs:\n    output_format: mp3\n",
                "output_format",
            ),
            "bad deepgram url": (
                "speech:\n  deepgram:\n    base_url: ftp://example.invalid\n",
                "base_url",
            ),
        }
        for label, (text, message) in cases.items():
            with self.subTest(label=label):
                with self.assertRaisesRegex(ConfigError, message):
                    load_yaml(text)

    def test_invalid_values_are_rejected(self) -> None:
        cases = {
            "bad env name": "voicestudio:\n  api_key_env: not-an-env-name\n",
            "tls pair": "freeswitch:\n  tls_certfile: /tmp/cert.pem\n",
            "basic auth pair": "freeswitch:\n  media_basic_auth_user_env: MEDIA_USER\n",
            "mix type": "freeswitch:\n  mix_type: surround\n",
            "stereo requires deinterleaving": "freeswitch:\n  mix_type: stereo\n",
            "media path": "freeswitch:\n  media_path: audio\n",
            "sample rate": "freeswitch:\n  sample_rate: 11025\n",
            "tts format": "voicestudio:\n  tts_response_format: mp3\n",
            "auth mode": "voicestudio:\n  auth_mode: oauth\n",
            "http url": "llm:\n  base_url: ftp://example.invalid/v1\n",
            "empty greeting": "conversation:\n  greeting: ''\n",
            "utterance bounds": (
                "conversation:\n  min_speech_ms: 5000\n  max_utterance_ms: 1000\n"
            ),
            "no input timeout too long": "conversation:\n  no_input_timeout_sec: 301\n",
            "no input prompts too many": "conversation:\n  no_input_max_prompts: 11\n",
            "reprompt required when prompts enabled": (
                "conversation:\n  no_input_max_prompts: 2\n  no_input_reprompt: ''\n"
            ),
            "non mapping section": "freeswitch: definitely-not-a-map\n",
            "root list": "- one\n- two\n",
        }
        for name, text in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(ConfigError):
                    load_yaml(text)

    def test_missing_config_file_raises_config_error(self) -> None:
        with self.assertRaisesRegex(ConfigError, "Cannot read config file"):
            load_settings("/definitely/missing/convi-flow.yaml")


if __name__ == "__main__":
    unittest.main()
