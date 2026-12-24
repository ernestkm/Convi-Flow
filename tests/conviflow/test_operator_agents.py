# Developed By Ernest Manamela
"""Operator agent store tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from conviflow.operator.agents import Agent, AgentStore
from conviflow.errors import ConfigError


def make_store() -> AgentStore:
    directory = tempfile.mkdtemp(prefix="conviflow-agents-")
    return AgentStore(Path(directory) / "agents.db")


class AgentStoreTests(unittest.TestCase):
    def test_create_get_and_list(self) -> None:
        store = make_store()
        created = store.create(
            slug="reception",
            name="Reception",
            prompt="You are the front desk.",
            greeting="Hello, how can I help?",
            provider="voicestudio",
            voice="alloy",
        )
        self.assertIsInstance(created, Agent)
        fetched = store.get("reception")
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.name, "Reception")
        self.assertTrue(fetched.enabled)
        self.assertEqual([agent.slug for agent in store.list()], ["reception"])

    def test_duplicate_slug_is_rejected(self) -> None:
        store = make_store()
        store.create(slug="sales", name="Sales", prompt="p", greeting="g")
        with self.assertRaisesRegex(ConfigError, "already exists"):
            store.create(slug="sales", name="Sales 2", prompt="p", greeting="g")

    def test_invalid_slug_is_rejected(self) -> None:
        store = make_store()
        for slug in ("", "Upper", "has space", "x" * 65, "-leading"):
            with self.subTest(slug=slug):
                with self.assertRaisesRegex(ConfigError, "slug"):
                    store.create(slug=slug, name="N", prompt="p", greeting="g")

    def test_update_and_delete(self) -> None:
        store = make_store()
        store.create(slug="support", name="Support", prompt="old", greeting="hi")
        updated = store.update("support", prompt="new", enabled=False, voice="nova")
        self.assertEqual(updated.prompt, "new")
        self.assertFalse(updated.enabled)
        self.assertEqual(updated.voice, "nova")
        store.delete("support")
        self.assertIsNone(store.get("support"))
        self.assertEqual(store.list(), [])

    def test_update_rejects_empty_required_fields(self) -> None:
        store = make_store()
        store.create(slug="a", name="A", prompt="p", greeting="g")
        for field_name in ("name", "prompt", "greeting"):
            with self.subTest(field=field_name):
                with self.assertRaisesRegex(ConfigError, "must not be empty"):
                    store.update("a", **{field_name: "  "})

    def test_update_rejects_wrong_types_instead_of_crashing(self) -> None:
        store = make_store()
        store.create(slug="a", name="A", prompt="p", greeting="g")
        for field_name in ("name", "prompt", "greeting"):
            with self.subTest(field=field_name):
                with self.assertRaisesRegex(ConfigError, "must not be empty"):
                    store.update("a", **{field_name: None})
        with self.assertRaisesRegex(ConfigError, "provider"):
            store.update("a", provider="")
        with self.assertRaisesRegex(ConfigError, "enabled"):
            store.update("a", enabled="false")
        self.assertEqual(store.get("a").name, "A")  # type: ignore[union-attr]

    def test_create_rejects_wrong_types_instead_of_crashing(self) -> None:
        store = make_store()
        for field_name in ("name", "prompt", "greeting"):
            with self.subTest(field=field_name):
                fields = {"name": "N", "prompt": "p", "greeting": "g"}
                fields[field_name] = None
                with self.assertRaisesRegex(ConfigError, "must not be empty"):
                    store.create(slug="typed", **fields)
        with self.assertRaisesRegex(ConfigError, "provider"):
            store.create(slug="typed", name="N", prompt="p", greeting="g", provider="")
        with self.assertRaisesRegex(ConfigError, "enabled"):
            store.create(slug="typed", name="N", prompt="p", greeting="g", enabled="false")
        with self.assertRaisesRegex(ConfigError, "voice"):
            store.create(slug="typed", name="N", prompt="p", greeting="g", voice=123)
        self.assertEqual(store.list(), [])

    def test_missing_agent_operations(self) -> None:
        store = make_store()
        with self.assertRaisesRegex(ConfigError, "not found"):
            store.update("ghost", prompt="x")
        with self.assertRaisesRegex(ConfigError, "not found"):
            store.delete("ghost")

    def test_persistence_across_reopen(self) -> None:
        store = make_store()
        store.create(slug="after_hours", name="After Hours", prompt="closed", greeting="bye")
        reopened = AgentStore(store.path)
        self.assertEqual(reopened.get("after_hours").prompt, "closed")

    def test_tools_policy_round_trips(self) -> None:
        store = make_store()
        policy = {"transfer": {"mode": "selected", "destinations": ["1001"]}}
        store.create(
            slug="dispatch", name="Dispatch", prompt="p", greeting="g", tools_policy=policy
        )
        self.assertEqual(store.get("dispatch").tools_policy, policy)

    def test_invalid_tools_policy_is_rejected(self) -> None:
        store = make_store()
        with self.assertRaisesRegex(ConfigError, "Unknown tool"):
            store.create(
                slug="bad", name="Bad", prompt="p", greeting="g", tools_policy={"dial": {}}
            )
        store.create(slug="good", name="Good", prompt="p", greeting="g")
        with self.assertRaisesRegex(ConfigError, "Unknown tool"):
            store.update("good", tools_policy={"dial": {}})
        self.assertEqual(store.get("good").tools_policy, {})

    def test_list_orders_by_name(self) -> None:
        store = make_store()
        store.create(slug="b", name="Bravo", prompt="p", greeting="g")
        store.create(slug="a", name="Alpha", prompt="p", greeting="g")
        self.assertEqual([agent.name for agent in store.list()], ["Alpha", "Bravo"])


if __name__ == "__main__":
    unittest.main()
