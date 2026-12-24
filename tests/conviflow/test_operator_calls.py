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

    def test_recorder_records_turns(self) -> None:
        from conviflow.operator.calls import CallStoreRecorder

        store = make_store()
        recorder = CallStoreRecorder(store, agent_slug="reception")
        recorder.turn_recorded(CALL_A, role="caller", text="Hi there")
        recorder.turn_recorded(CALL_A, role="assistant", text="Hello!")
        recorder.turn_recorded("not-a-uuid", role="caller", text="ignored")
        self.assertEqual(
            [turn.text for turn in store.list_turns(CALL_A)], ["Hi there", "Hello!"]
        )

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

    def test_tool_calls_are_recorded_listed_and_summarized(self) -> None:
        store = make_store()
        first = store.record_tool_call(
            CALL_A, agent_slug="reception", tool="transfer", status="ok", detail='{"destination":"1001"}'
        )
        second = store.record_tool_call(
            CALL_B, agent_slug="sales", tool="extension_status", status="error"
        )
        self.assertGreater(second.id, first.id)
        records = store.list_tool_calls()
        self.assertEqual([record.id for record in records], [second.id, first.id])
        self.assertEqual(records[1].detail, '{"destination":"1001"}')
        self.assertEqual([record.id for record in store.list_tool_calls(limit=1)], [second.id])
        self.assertEqual(
            [record.id for record in store.list_tool_calls(call_uuid=CALL_A)], [first.id]
        )
        self.assertEqual(
            [record.id for record in store.list_tool_calls(tool="extension_status")],
            [second.id],
        )
        self.assertEqual(store.tool_call_summary(), {"error": 1, "ok": 1})

    def test_summary_can_be_scoped_to_one_agent(self) -> None:
        store = make_store()
        store.start(CALL_A, agent_slug="reception")
        store.start(CALL_B, agent_slug="sales")
        store.finish(CALL_A, outcome="completed")
        store.finish(CALL_B, outcome="transferred")
        self.assertEqual(store.summary(), {"completed": 1, "transferred": 1})
        self.assertEqual(store.summary(agent_slug="reception"), {"completed": 1})
        self.assertEqual(store.summary(agent_slug="ghost"), {})

    def test_summary_by_agent_groups_outcomes(self) -> None:
        store = make_store()
        store.start(CALL_A, agent_slug="reception")
        store.start(CALL_B, agent_slug="sales")
        store.finish(CALL_A, outcome="completed")
        store.finish(CALL_B, outcome="transferred")
        self.assertEqual(
            store.summary_by_agent(),
            {"reception": {"completed": 1}, "sales": {"transferred": 1}},
        )

    def test_turns_are_recorded_listed_and_bounded(self) -> None:
        store = make_store()
        caller = store.record_turn(CALL_A, role="caller", text="What are your hours?")
        reply = store.record_turn(CALL_A, role="assistant", text="We open at nine.")
        store.record_turn(CALL_B, role="caller", text="Other call")
        self.assertGreater(reply.id, caller.id)
        turns = store.list_turns(CALL_A)
        self.assertEqual([turn.role for turn in turns], ["caller", "assistant"])
        self.assertEqual(turns[0].text, "What are your hours?")
        self.assertEqual([turn.id for turn in store.list_turns(CALL_A, limit=1)], [caller.id])
        self.assertEqual(store.list_turns(CALL_B)[0].text, "Other call")
        long = store.record_turn(CALL_A, role="assistant", text="x" * 5000)
        self.assertEqual(len(long.text), 2000)
        for bad in (
            lambda: store.record_turn("not-a-uuid", role="caller", text="hi"),
            lambda: store.record_turn(CALL_A, role="robot", text="hi"),
            lambda: store.record_turn(CALL_A, role="caller", text="  "),
        ):
            with self.assertRaises(ConfigError):
                bad()

    def test_tool_call_validation_and_bounded_detail(self) -> None:
        store = make_store()
        with self.assertRaisesRegex(ConfigError, "UUID"):
            store.record_tool_call("not-a-uuid", agent_slug="a", tool="transfer", status="ok")
        with self.assertRaisesRegex(ConfigError, "agent_slug"):
            store.record_tool_call(CALL_A, agent_slug=" ", tool="transfer", status="ok")
        with self.assertRaisesRegex(ConfigError, "tool"):
            store.record_tool_call(CALL_A, agent_slug="a", tool="bad tool", status="ok")
        with self.assertRaisesRegex(ConfigError, "status"):
            store.record_tool_call(CALL_A, agent_slug="a", tool="transfer", status="maybe")
        record = store.record_tool_call(
            CALL_A, agent_slug="a", tool="transfer", status="ok", detail="x" * 1000
        )
        self.assertEqual(len(record.detail), 500)

    def test_recorder_persists_tool_calls(self) -> None:
        from conviflow.operator.calls import CallStoreRecorder

        store = make_store()
        recorder = CallStoreRecorder(store, agent_slug="reception")
        recorder.tool_called(CALL_A, "transfer", "ok", '{"destination":"1001"}')
        recorder.tool_called(CALL_A, "transfer", "error", '{"error":"not allowed"}')
        records = store.list_tool_calls()
        self.assertEqual([record.status for record in records], ["error", "ok"])
        self.assertTrue(all(record.agent_slug == "reception" for record in records))

    def test_call_records_include_per_call_tool_totals(self) -> None:
        store = make_store()
        store.start(CALL_A, agent_slug="reception")
        store.start(CALL_B, agent_slug="sales")
        store.record_tool_call(CALL_A, agent_slug="reception", tool="transfer", status="ok")
        store.record_tool_call(CALL_A, agent_slug="reception", tool="voicemail", status="error")
        store.record_tool_call(CALL_B, agent_slug="sales", tool="lookup", status="ok")
        record_a = store.get(CALL_A)
        record_b = store.get(CALL_B)
        assert record_a is not None and record_b is not None
        self.assertEqual((record_a.tool_calls, record_a.tool_errors), (2, 1))
        self.assertEqual((record_b.tool_calls, record_b.tool_errors), (1, 0))
        listed = {call.call_uuid: (call.tool_calls, call.tool_errors) for call in store.list()}
        self.assertEqual(listed, {CALL_A: (2, 1), CALL_B: (1, 0)})
        self.assertEqual(
            [(call.tool_calls, call.tool_errors) for call in store.list(agent_slug="sales")],
            [(1, 0)],
        )
        finished = store.finish(CALL_A, outcome="completed")
        self.assertEqual((finished.tool_calls, finished.tool_errors), (2, 1))

    def test_persistence_across_reopen(self) -> None:
        store = make_store()
        store.start(CALL_A, agent_slug="reception", metadata={"caller": "1001"})
        reopened = CallStore(store.path)
        self.assertEqual(reopened.get(CALL_A).metadata, {"caller": "1001"})


if __name__ == "__main__":
    unittest.main()
