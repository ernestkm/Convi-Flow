# Developed By Ernest Manamela
"""Operator provider store tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from conviflow.errors import ConfigError
from conviflow.operator.providers import ProviderStore


def make_store() -> ProviderStore:
    directory = tempfile.mkdtemp(prefix="conviflow-providers-")
    return ProviderStore(Path(directory) / "providers.db")


class ProviderStoreTests(unittest.TestCase):
    def test_create_and_get(self) -> None:
        store = make_store()
        store.create(
            key="voicestudio",
            name="VoiceStudio",
            kind="stt_tts",
            base_url="http://127.0.0.1:3900/v1",
            api_key_env="VOICESTUDIO_API_KEY",
        )
        provider = store.get("voicestudio")
        self.assertEqual(provider.kind, "stt_tts")
        self.assertEqual(provider.api_key_env, "VOICESTUDIO_API_KEY")
        self.assertTrue(provider.enabled)

    def test_secret_values_are_rejected(self) -> None:
        store = make_store()
        with self.assertRaisesRegex(ConfigError, "environment variable name"):
            store.create(
                key="bad",
                name="Bad",
                kind="llm",
                base_url="http://127.0.0.1:11434/v1",
                api_key_env="sk-live-abc123",  # a secret value, not a name
            )

    def test_duplicate_and_invalid_key(self) -> None:
        store = make_store()
        store.create(key="ollama", name="Ollama", kind="llm", base_url="http://127.0.0.1:11434/v1")
        with self.assertRaisesRegex(ConfigError, "already exists"):
            store.create(key="ollama", name="Again", kind="llm", base_url="http://x")
        with self.assertRaisesRegex(ConfigError, "key"):
            store.create(key="Bad Key", name="N", kind="llm", base_url="http://x")

    def test_update_disable_and_delete(self) -> None:
        store = make_store()
        store.create(key="esl", name="ESL", kind="telephony", base_url="127.0.0.1:8021")
        updated = store.update("esl", enabled=False, base_url="127.0.0.1:8022")
        self.assertFalse(updated.enabled)
        self.assertEqual(updated.base_url, "127.0.0.1:8022")
        store.delete("esl")
        self.assertIsNone(store.get("esl"))

    def test_update_rejects_wrong_types_instead_of_crashing(self) -> None:
        store = make_store()
        store.create(key="llm", name="LLM", kind="llm", base_url="http://x")
        for field_name in ("name", "kind", "base_url"):
            with self.subTest(field=field_name):
                with self.assertRaisesRegex(ConfigError, "must not be empty"):
                    store.update("llm", **{field_name: None})
                with self.assertRaisesRegex(ConfigError, "must not be empty"):
                    store.update("llm", **{field_name: "  "})
        with self.assertRaisesRegex(ConfigError, "enabled"):
            store.update("llm", enabled="no")
        with self.assertRaisesRegex(ConfigError, "settings"):
            store.update("llm", settings=["not", "a", "dict"])
        with self.assertRaisesRegex(ConfigError, "api_key_env"):
            store.update("llm", api_key_env=123)
        self.assertEqual(store.get("llm").name, "LLM")  # type: ignore[union-attr]

    def test_create_rejects_wrong_types_instead_of_crashing(self) -> None:
        store = make_store()
        for field_name in ("name", "kind", "base_url"):
            with self.subTest(field=field_name):
                fields = {"name": "N", "kind": "llm", "base_url": "http://x"}
                fields[field_name] = None
                with self.assertRaisesRegex(ConfigError, "must not be empty"):
                    store.create(key="typed", **fields)
        with self.assertRaisesRegex(ConfigError, "enabled"):
            store.create(key="typed", name="N", kind="llm", base_url="http://x", enabled="no")
        with self.assertRaisesRegex(ConfigError, "settings"):
            store.create(key="typed", name="N", kind="llm", base_url="http://x", settings=["x"])
        self.assertEqual(store.list(), [])

    def test_settings_round_trip_and_persistence(self) -> None:
        store = make_store()
        store.create(
            key="llm",
            name="Local LLM",
            kind="llm",
            base_url="http://127.0.0.1:11434/v1",
            settings={"model": "qwen2.5:1.5b-instruct", "temperature": 0.2},
        )
        reopened = ProviderStore(store.path)
        self.assertEqual(
            reopened.get("llm").settings,
            {"model": "qwen2.5:1.5b-instruct", "temperature": 0.2},
        )


if __name__ == "__main__":
    unittest.main()
