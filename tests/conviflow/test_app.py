# Developed By Ernest Manamela
"""Service startup and connection-isolation tests."""

from __future__ import annotations

import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from conviflow.app import ConviFlowService
from conviflow.config import FreeSWITCHConfig, OperatorConfig, ServiceConfig, Settings
from conviflow.errors import ConfigError
from conviflow.operator.agents import AgentStore


class FakeServer:
    def __init__(self, connections: list[object] | None = None) -> None:
        self.connections = list(connections or [])
        self.bound = False
        self.closed = False
        self.service: ConviFlowService | None = None

    def bind(self) -> None:
        self.bound = True

    def accept(self, timeout: float) -> object:
        if self.connections:
            return self.connections.pop(0)
        if self.service is not None:
            self.service.request_stop()
        raise socket.timeout

    def close(self) -> None:
        self.closed = True


class ResetConnection:
    def __init__(self) -> None:
        self.closed = False

    def handshake(self, _path: object, _user: object, _password: object) -> None:
        raise ConnectionResetError("peer reset")

    def close(self, _reason: str = "normal") -> None:
        self.closed = True


class IdleServer(FakeServer):
    def accept(self, timeout: float) -> object:
        if self.connections:
            return self.connections.pop(0)
        raise socket.timeout


class IdleConnection:
    def __init__(self) -> None:
        self.closed = False
        self.closed_event = threading.Event()

    def handshake(self, _path: object, _user: object, _password: object) -> None:
        return None

    def close(self, _reason: str = "normal") -> None:
        self.closed = True
        self.closed_event.set()


class QueryConnection(IdleConnection):
    """Idle connection whose handshake reports a media URL with a query."""

    def __init__(self, path: str) -> None:
        super().__init__()
        self.path = path

    def handshake(self, _path: object, _user: object, _password: object) -> str:
        return self.path


class FakeCall:
    def __init__(self, connection: IdleConnection) -> None:
        self.connection = connection
        self.started = threading.Event()

    def serve(self, _media: object) -> None:
        self.started.set()
        self.connection.closed_event.wait()


class ImmediateCall:
    def serve(self, _media: object) -> None:
        return None


class ConviFlowServiceTests(unittest.TestCase):
    def test_service_refuses_to_bind_while_audio_fork_is_disabled(self) -> None:
        service = ConviFlowService(Settings())
        server = FakeServer()
        server.service = service
        service.server = server  # type: ignore[assignment]
        with self.assertRaisesRegex(ConfigError, "audio_fork_available"):
            service.run()
        self.assertFalse(server.bound)

    def test_two_connections_are_handled_concurrently(self) -> None:
        settings = Settings(
            service=ServiceConfig(max_sessions=2),
            freeswitch=FreeSWITCHConfig(audio_fork_available=True),
        )
        service = ConviFlowService(settings)
        connections = [object(), object()]
        server = FakeServer(connections)
        server.service = service
        service.server = server  # type: ignore[assignment]
        barrier = threading.Barrier(2)
        handled: list[object] = []
        errors: list[Exception] = []

        def handle(connection: object) -> None:
            handled.append(connection)
            try:
                barrier.wait(timeout=2.0)
            except Exception as exc:
                errors.append(exc)
                raise

        service._handle_connection = handle  # type: ignore[method-assign]
        service.run()
        self.assertEqual(len(handled), 2)
        self.assertEqual(errors, [])
        self.assertTrue(server.closed)

    def test_request_stop_closes_active_calls_and_returns(self) -> None:
        settings = Settings(freeswitch=FreeSWITCHConfig(audio_fork_available=True))
        service = ConviFlowService(settings)
        connection = IdleConnection()
        server = IdleServer([connection])
        service.server = server  # type: ignore[assignment]
        call = FakeCall(connection)
        with patch("conviflow.app.build_call_session", return_value=call):
            worker = threading.Thread(target=service.run, daemon=True)
            worker.start()
            self.assertTrue(call.started.wait(timeout=1.0))
            service.request_stop()
            worker.join(timeout=2.0)
        self.assertFalse(worker.is_alive())
        self.assertTrue(connection.closed)

    def test_call_tools_follow_the_default_agent_policy(self) -> None:
        directory = tempfile.mkdtemp(prefix="conviflow-app-")
        store = AgentStore(Path(directory) / "agents.db")
        store.create(
            slug="default",
            name="Default",
            prompt="p",
            greeting="g",
            tools_policy={"transfer": {"mode": "selected", "destinations": ["1001"]}},
        )
        settings = Settings(
            freeswitch=FreeSWITCHConfig(audio_fork_available=True),
            operator=OperatorConfig(
                agents_db=str(store.path), default_agent_slug="default"
            ),
        )
        service = ConviFlowService(settings)
        try:
            tools = service._call_tools()
            self.assertIsNotNone(tools)
            assert tools is not None
            self.assertEqual(tools.enabled(), ("transfer",))
        finally:
            service._close_agent_store()
            store.close()

    def test_default_agent_prompt_greeting_and_tools_reach_the_call(self) -> None:
        directory = tempfile.mkdtemp(prefix="conviflow-app-")
        store = AgentStore(Path(directory) / "agents.db")
        store.create(
            slug="default",
            name="Default",
            prompt="Agent prompt.",
            greeting="Agent greeting.",
            voice="nova",
            tools_policy={"extension_status": {}},
        )
        settings = Settings(
            freeswitch=FreeSWITCHConfig(audio_fork_available=True),
            operator=OperatorConfig(
                agents_db=str(store.path), default_agent_slug="default"
            ),
        )
        service = ConviFlowService(settings)
        captured: dict[str, object] = {}

        def fake_build(_settings: object, _media: object, **kwargs: object) -> ImmediateCall:
            captured.update(kwargs)
            return ImmediateCall()

        connection = IdleConnection()
        try:
            with patch("conviflow.app.build_call_session", side_effect=fake_build):
                service._handle_connection(connection)  # type: ignore[arg-type]
        finally:
            service._close_agent_store()
            store.close()

        self.assertEqual(captured["system_prompt"], "Agent prompt.")
        self.assertEqual(captured["greeting"], "Agent greeting.")
        self.assertEqual(captured["voice"], "nova")
        self.assertIsNotNone(captured["tools"])
        self.assertIsNotNone(captured["telephony"])

    def test_recorder_is_attributed_to_the_selected_agent(self) -> None:
        directory = tempfile.mkdtemp(prefix="conviflow-app-")
        store = AgentStore(Path(directory) / "agents.db")
        store.create(slug="default", name="Default", prompt="p", greeting="g")
        store.create(slug="sales", name="Sales", prompt="p", greeting="g")
        settings = Settings(
            operator=OperatorConfig(
                calls_db=str(Path(directory) / "calls.db"),
                agents_db=str(store.path),
                default_agent_slug="default",
            )
        )
        service = ConviFlowService(settings)
        try:
            sales = service._agent_for("sales")
            self.assertEqual(service._recorder_for(sales).agent_slug, "sales")  # type: ignore[union-attr]
            self.assertEqual(service._recorder_for(None).agent_slug, "default")  # type: ignore[union-attr]
        finally:
            service._close_agent_store()
            assert service.call_store is not None
            service.call_store.close()
            store.close()

    def test_requested_agent_slug_is_validated(self) -> None:
        service = ConviFlowService(Settings())
        self.assertIsNone(service._requested_agent_slug(None))
        self.assertIsNone(service._requested_agent_slug("/audio"))
        self.assertEqual(service._requested_agent_slug("/audio?agent=sales"), "sales")
        self.assertEqual(
            service._requested_agent_slug("/audio?agent=sales&agent=other"), "sales"
        )
        self.assertIsNone(service._requested_agent_slug("/audio?agent=Upper"))
        self.assertIsNone(service._requested_agent_slug("/audio?agent="))

    def test_media_url_agent_selector_chooses_the_agent(self) -> None:
        directory = tempfile.mkdtemp(prefix="conviflow-app-")
        store = AgentStore(Path(directory) / "agents.db")
        store.create(slug="default", name="Default", prompt="Default prompt.", greeting="Hi.")
        store.create(slug="sales", name="Sales", prompt="Sales prompt.", greeting="Sales.")
        settings = Settings(
            freeswitch=FreeSWITCHConfig(audio_fork_available=True),
            operator=OperatorConfig(
                agents_db=str(store.path), default_agent_slug="default"
            ),
        )
        service = ConviFlowService(settings)
        captured: dict[str, object] = {}

        def fake_build(_settings: object, _media: object, **kwargs: object) -> ImmediateCall:
            captured.update(kwargs)
            return ImmediateCall()

        try:
            with patch("conviflow.app.build_call_session", side_effect=fake_build):
                service._handle_connection(QueryConnection("/audio?agent=sales"))  # type: ignore[arg-type]
            self.assertEqual(captured["system_prompt"], "Sales prompt.")
            captured.clear()
            with patch("conviflow.app.build_call_session", side_effect=fake_build):
                service._handle_connection(QueryConnection("/audio?agent=Upper"))  # type: ignore[arg-type]
            self.assertEqual(captured["system_prompt"], "Default prompt.")
            captured.clear()
            with patch("conviflow.app.build_call_session", side_effect=fake_build):
                service._handle_connection(QueryConnection("/audio?agent=ghost"))  # type: ignore[arg-type]
            self.assertEqual(captured["system_prompt"], "Default prompt.")
        finally:
            service._close_agent_store()
            store.close()

    def test_disabled_default_agent_is_not_used(self) -> None:
        directory = tempfile.mkdtemp(prefix="conviflow-app-")
        store = AgentStore(Path(directory) / "agents.db")
        store.create(
            slug="default",
            name="Default",
            prompt="p",
            greeting="g",
            enabled=False,
            tools_policy={"transfer": {"mode": "any"}},
        )
        settings = Settings(
            freeswitch=FreeSWITCHConfig(audio_fork_available=True),
            operator=OperatorConfig(
                agents_db=str(store.path), default_agent_slug="default"
            ),
        )
        service = ConviFlowService(settings)
        try:
            self.assertIsNone(service._default_agent())
            self.assertIsNone(service._call_tools())
        finally:
            service._close_agent_store()
            store.close()

    def test_call_tools_are_disabled_without_an_agent(self) -> None:
        directory = tempfile.mkdtemp(prefix="conviflow-app-")
        store = AgentStore(Path(directory) / "agents.db")
        settings = Settings(
            freeswitch=FreeSWITCHConfig(audio_fork_available=True),
            operator=OperatorConfig(agents_db=str(store.path)),
        )
        service = ConviFlowService(settings)
        try:
            self.assertIsNone(service._call_tools())
        finally:
            service._close_agent_store()
            store.close()

    def test_peer_reset_is_contained_and_connection_is_closed(self) -> None:
        service = ConviFlowService(Settings())
        connection = ResetConnection()
        service._handle_connection(connection)  # type: ignore[arg-type]
        self.assertTrue(connection.closed)


if __name__ == "__main__":
    unittest.main()
