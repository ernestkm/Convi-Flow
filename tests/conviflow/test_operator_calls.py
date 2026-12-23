# Developed By Ernest Manamela
"""Operator call-history store tests."""

from __future__ import annotations

import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from conviflow.errors import ConfigError
from conviflow.operator.calls import CallStore

CALL_A = "6d5649b7-badf-47da-befd-5c56e1d06fb7"
CALL_B = "0f4b8c1e-2d3a-4b5c-8d9e-0a1b2c3d4e5f"


def make_store() -> CallStore:
    directory = tempfile.mkdtemp(prefix="conviflow-calls-")
    return CallStore(Path(directory) / "calls.db")


class CallStoreTests(unittest.TestCase):
    def test_start_and_finish(self) -> None:
        store = make_store()
        record = store.start(CALL_A, agent_slug="reception", direction="inbound")
        self.assertEqual(record.outcome, "active")
        finished = store.finish(CALL_A, outcome="completed", hangup_cause="NORMAL_CLEARING")
        self.assertEqual(finished.outcome, "completed")
        self.assertEqual(finished.hangup_cause, "NORMAL_CLEARING")
        self.assertGreaterEqual(finished.duration_sec, 0.0)
        self.assertIsNotNone(finished.ended_at)

    def test_duplicate_start_is_rejected(self) -> None:
        store = make_store()
        store.start(CALL_A, agent_slug="reception")
        with self.assertRaisesRegex(ConfigError, "already exists"):
            store.start(CALL_A, agent_slug="reception")

    def test_finish_unknown_call_is_rejected(self) -> None:
        store = make_store()
        with self.assertRaisesRegex(ConfigError, "not found"):
            store.finish(CALL_A, outcome="completed")

    def test_invalid_uuid_and_outcome_are_rejected(self) -> None:
        store = make_store()
        with self.assertRaisesRegex(ConfigError, "UUID"):
            store.start("not-a-uuid", agent_slug="reception")
        store.start(CALL_A, agent_slug="reception")
        with self.assertRaisesRegex(ConfigError, "outcome"):
            store.finish(CALL_A, outcome="exploded")

    def test_list_filters_orders_and_pages(self) -> None:
        store = make_store()
        store.start(CALL_A, agent_slug="reception", started_at="2026-12-22T10:00:00+00:00")
        store.start(CALL_B, agent_slug="sales", started_at="2026-12-22T11:00:00+00:00")
        all_calls = store.list()
        self.assertEqual([call.call_uuid for call in all_calls], [CALL_B, CALL_A])
        self.assertEqual(len(store.list(limit=1)), 1)
        self.assertEqual([call.call_uuid for call in store.list(offset=1)], [CALL_A])
        self.assertEqual([call.call_uuid for call in store.list(agent_slug="reception")], [CALL_A])

    def test_summary_counts_by_outcome(self) -> None:
        store = make_store()
        store.start(CALL_A, agent_slug="reception")
        store.start(CALL_B, agent_slug="sales")
        store.finish(CALL_A, outcome="completed")
        store.finish(CALL_B, outcome="transferred")
        self.assertEqual(store.summary(), {"completed": 1, "transferred": 1})

    def test_recorder_starts_and_finishes(self) -> None:
        from conviflow.operator.calls import CallStoreRecorder

        store = make_store()
        recorder = CallStoreRecorder(store, agent_slug="reception")
        recorder.started(CALL_A)
        recorder.started(CALL_A)  # duplicate is tolerated, not fatal
        recorder.finished(CALL_A, outcome="completed", hangup_cause="NORMAL_CLEARING")
        record = store.get(CALL_A)
        self.assertEqual(record.outcome, "completed")
        self.assertEqual(record.hangup_cause, "NORMAL_CLEARING")
        recorder.finished(CALL_A)  # already finished is tolerated

    def test_recorder_is_safe_across_threads(self) -> None:
        from concurrent.futures import ThreadPoolExecutor

        from conviflow.operator.calls import CallStoreRecorder

        store = make_store()
        recorder = CallStoreRecorder(store, agent_slug="reception")
        uuids = [f"00000000-0000-4000-8000-{index:012d}" for index in range(16)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(recorder.started, uuids))
        self.assertEqual(len(store.list(limit=100)), 16)

    def test_store_is_safe_for_concurrent_reads_and_writes(self) -> None:
        store = make_store()
        uuids = [str(uuid.UUID(int=index + 1)) for index in range(32)]

        def exercise(call_uuid: str) -> None:
            store.start(call_uuid, agent_slug="reception")
            store.list(limit=5)
            store.summary()
            store.finish(call_uuid, outcome="completed")

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(exercise, uuids))
        self.assertEqual(store.summary(), {"completed": 32})

    def test_persistence_across_reopen(self) -> None:
        store = make_store()
        store.start(CALL_A, agent_slug="reception", metadata={"caller": "1001"})
        reopened = CallStore(store.path)
        self.assertEqual(reopened.get(CALL_A).metadata, {"caller": "1001"})


if __name__ == "__main__":
    unittest.main()
