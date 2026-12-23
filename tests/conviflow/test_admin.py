# Developed By Ernest Manamela
"""Operator admin API tests: auth, redaction, endpoints, and the call registry."""

from __future__ import annotations

import http.client
import json
import logging
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from conviflow.admin import (
    AdminServer,
    CallRegistry,
    RingBufferLogHandler,
    build_admin_context,
    check_basic_auth,
    redact_text,
    validate_yaml_text,
)
from conviflow.config import FreeSWITCHConfig, ServiceConfig, Settings
from conviflow.errors import ConviFlowError
from conviflow.operator.agents import AgentStore
from conviflow.operator.calls import CallStore

CALL_A = "6d5649b7-badf-47da-befd-5c56e1d06fb7"
CALL_B = "0f4b8c1e-2d3a-4b5c-8d9e-0a1b2c3d4e5f"
CALL_C = "2b0d1f7e-3c4a-4d5b-8e9f-0a1b2c3d4e5f"


def basic_header(user: str, password: str) -> str:
    import base64

    return "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()


def admin_settings(**service_overrides: object) -> Settings:
    service = ServiceConfig(
        host="127.0.0.1",
        port=0,
        admin_enabled=True,
        admin_basic_auth_user_env="TEST_ADMIN_USER",
        admin_basic_auth_password_env="TEST_ADMIN_PASSWORD",
        **service_overrides,  # type: ignore[arg-type]
    )
    return Settings(service=service, freeswitch=FreeSWITCHConfig(audio_fork_available=True))


def build_context(settings: Settings | None = None, config_path: str = "", **overrides: object):
    merged: dict[str, object] = {
        "log_buffer": RingBufferLogHandler(),
        "call_registry": CallRegistry(),
        "restart_callback": None,
    }
    merged.update(overrides)
    return build_admin_context(
        settings or admin_settings(),
        config_path or "config/convi-flow.example.yaml",
        resolve_env=lambda name: "admin-user" if name.endswith("USER") else "admin-pass",
        **merged,  # type: ignore[arg-type]
    )


class FakeMedia:
    def __init__(self, call_uuid: str | None = None) -> None:
        self.call_uuid = call_uuid

        class _Sock:
            @staticmethod
            def getpeername() -> tuple[str, int]:
                return ("127.0.0.1", 5060)

        class _Conn:
            sock = _Sock()

        self.connection = _Conn()


class RedactionTests(unittest.TestCase):
    # Split literals keep this test file clear of the committed-key scanner.
    _LOOKALIKE_KEY = "sk-" + "abcdefghijklmnopqrstuvwx"

    def test_redact_text_removes_query_credentials_and_keys(self) -> None:
        line = f"POST /v1/audio/speech?api_key=abc123&x=1 with {self._LOOKALIKE_KEY} failing"
        result = redact_text(line)
        self.assertNotIn("abc123", result)
        self.assertIn("api_key=<redacted>", result)
        self.assertNotIn(self._LOOKALIKE_KEY, result)

    def test_redact_text_removes_bearer_tokens_and_password_assignments(self) -> None:
        result = redact_text("Authorization: Bearer tok12345 password=hunter2")
        self.assertNotIn("tok12345", result)
        self.assertNotIn("hunter2", result)
        self.assertIn("Bearer <redacted>", result)
        self.assertIn("password=<redacted>", result)

    def test_plain_lines_are_unchanged(self) -> None:
        line = "Convi-Flow media listener on 127.0.0.1:8091"
        self.assertEqual(redact_text(line), line)


class RingBufferTests(unittest.TestCase):
    def test_keeps_most_recent_lines_and_redacts(self) -> None:
        handler = RingBufferLogHandler(capacity=3)
        logger = logging.getLogger("ring-buffer-test")
        logger.setLevel(logging.INFO)
        logger.propagate = False
        logger.handlers = [handler]
        for index in range(5):
            logger.info("event %d api_key=secret%d", index, index)
        lines = handler.snapshot(10)
        self.assertEqual(len(lines), 3)
        self.assertIn("event 4", lines[-1])
        self.assertNotIn("secret4", "\n".join(lines))
        self.assertIn("api_key=<redacted>", lines[-1])
        logger.handlers = []

    def test_snapshot_bounds_the_requested_count(self) -> None:
        handler = RingBufferLogHandler()
        logger = logging.getLogger("ring-buffer-bound-test")
        logger.setLevel(logging.INFO)
        logger.propagate = False
        logger.handlers = [handler]
        logger.info("only line")
        self.assertEqual(len(handler.snapshot(5000)), 1)
        self.assertEqual(handler.snapshot(0), [])
        logger.handlers = []


class BasicAuthTests(unittest.TestCase):
    def test_accepts_valid_credentials(self) -> None:
        header = basic_header("admin-user", "admin-pass")
        self.assertTrue(check_basic_auth(header, "admin-user", "admin-pass"))

    def test_rejects_missing_wrong_and_malformed_headers(self) -> None:
        for header in (None, "", "Basic !!!!", "Bearer abc", basic_header("nope", "admin-pass"), basic_header("admin-user", "nope")):
            self.assertFalse(check_basic_auth(header, "admin-user", "admin-pass"))


class CallRegistryTests(unittest.TestCase):
    def test_add_snapshot_and_remove_track_live_call_uuid(self) -> None:
        registry = CallRegistry()
        media = FakeMedia()
        token = registry.add(media)
        self.assertEqual(len(registry.snapshot()), 1)
        self.assertIsNone(registry.snapshot()[0]["call_uuid"])
        self.assertIsNone(registry.snapshot()[0]["agent_slug"])
        media.call_uuid = "e46e5e1e-6a1a-4f3e-9d3a-2f8f6d1e4b77"
        media.agent_slug = "reception"
        snapshot = registry.snapshot()
        self.assertEqual(snapshot[0]["call_uuid"], "e46e5e1e-6a1a-4f3e-9d3a-2f8f6d1e4b77")
        self.assertEqual(snapshot[0]["agent_slug"], "reception")
        self.assertEqual(snapshot[0]["remote"], "127.0.0.1:5060")
        registry.remove(token)
        self.assertEqual(registry.snapshot(), [])


class AdminContextTests(unittest.TestCase):
    def test_build_admin_context_refuses_missing_credential_values(self) -> None:
        with self.assertRaisesRegex(ConviFlowError, "credentials are not provisioned"):
            build_admin_context(
                admin_settings(),
                "config/convi-flow.example.yaml",
                log_buffer=RingBufferLogHandler(),
                call_registry=CallRegistry(),
                restart_callback=None,
                resolve_env=lambda _name: None,
            )

    def test_provider_checks_are_empty_only_when_admin_disabled(self) -> None:
        disabled = Settings(service=ServiceConfig(host="127.0.0.1", port=0))
        with self.assertRaisesRegex(ConviFlowError, "credential environment names"):
            build_admin_context(
                disabled,
                "",
                log_buffer=RingBufferLogHandler(),
                call_registry=CallRegistry(),
                restart_callback=None,
                resolve_env=lambda _name: "x",
            )


class ValidateYamlTextTests(unittest.TestCase):
    def test_valid_yaml_reports_valid(self) -> None:
        context = build_context(config_path="config/convi-flow.example.yaml")
        result = validate_yaml_text(context, "service:\n  max_sessions: 4\n")
        self.assertTrue(result["valid"])
        self.assertEqual(result["errors"], [])

    def test_invalid_yaml_reports_loader_errors(self) -> None:
        context = build_context(config_path="config/convi-flow.example.yaml")
        result = validate_yaml_text(context, "service:\n  max_sessions: not-a-number\n")
        self.assertFalse(result["valid"])
        self.assertTrue(result["errors"])
        self.assertNotIn("secret", " ".join(result["errors"]).lower())

    def test_validation_refuses_unpaired_admin_auth(self) -> None:
        context = build_context(config_path="config/convi-flow.example.yaml")
        result = validate_yaml_text(
            context,
            "service:\n  admin_enabled: true\n  admin_basic_auth_user_env: ONLY_USER\n",
        )
        self.assertFalse(result["valid"])
        self.assertIn("together", result["errors"][0])


class AdminServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.restart_calls: list[int] = []
        self.context = build_context(
            config_path="config/convi-flow.example.yaml",
            restart_callback=lambda: self.restart_calls.append(1),
        )
        self.context.provider_checks = {
            "voicestudio": lambda: {"reachable": True, "status": 200},
            "freeswitch_esl": lambda: {"reachable": False, "detail": "connection refused"},
        }
        self.server = AdminServer("127.0.0.1", 0, self.context)
        self.server.bind()
        self.server.start()
        self.port = self.server.port

    def tearDown(self) -> None:
        self.server.close()

    def request(
        self,
        method: str,
        path: str,
        *,
        auth: str | None = "admin",
        body: bytes | None = None,
    ) -> tuple[int, dict[str, object]]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5.0)
        headers = {}
        if auth == "admin":
            headers["Authorization"] = basic_header("admin-user", "admin-pass")
        elif auth is not None:
            headers["Authorization"] = auth
        if body is not None:
            headers["Content-Type"] = "application/json"
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        payload = json.loads(response.read().decode("utf-8"))
        connection.close()
        return response.status, payload

    def test_health_requires_valid_credentials(self) -> None:
        status, payload = self.request("GET", "/admin/health", auth=None)
        self.assertEqual(status, 401)
        status, _payload = self.request("GET", "/admin/health", auth=basic_header("bad", "bad"))
        self.assertEqual(status, 401)
        status, payload = self.request("GET", "/admin/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "ok")

    def test_status_reports_calls_providers_and_redacted_config(self) -> None:
        self.context.call_registry.add(FakeMedia("e46e5e1e-6a1a-4f3e-9d3a-2f8f6d1e4b77"))
        status, payload = self.request("GET", "/admin/status")
        self.assertEqual(status, 200)
        self.assertEqual(payload["service"]["name"], "convi-flow")
        self.assertEqual(payload["calls"]["count"], 1)
        self.assertEqual(payload["calls"]["active"][0]["remote"], "127.0.0.1:5060")
        self.assertTrue(payload["providers"]["voicestudio"]["reachable"])
        self.assertFalse(payload["providers"]["freeswitch_esl"]["reachable"])
        rendered = json.dumps(payload)
        # Environment variable NAMES are allowed; resolved VALUES never appear.
        self.assertNotIn("admin-user", rendered)
        self.assertNotIn("admin-pass", rendered)
        self.assertEqual(payload["config"]["service"]["admin_basic_auth_user_env"], "TEST_ADMIN_USER")

    def test_logs_endpoint_returns_buffered_lines(self) -> None:
        self.context.log_buffer._lines.append("2026-12-02 INFO app: media listener up")
        status, payload = self.request("GET", "/admin/logs?lines=10")
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 1)
        self.assertIn("media listener up", payload["lines"][0])
        status, _payload = self.request("GET", "/admin/logs?lines=nope")
        self.assertEqual(status, 400)

    def test_config_endpoint_reports_writability(self) -> None:
        status, payload = self.request("GET", "/admin/config")
        self.assertEqual(status, 200)
        self.assertIn("config_path", payload)
        self.assertIn("writable", payload)
        self.assertIn("voicestudio", payload["config"])

    def test_validate_endpoint_round_trip(self) -> None:
        body = json.dumps({"yaml": "conversation:\n  greeting: Hi.\n"}).encode()
        status, payload = self.request("POST", "/admin/config/validate", body=body)
        self.assertEqual(status, 200)
        self.assertTrue(payload["valid"])

    def test_validate_endpoint_rejects_bad_payloads(self) -> None:
        status, _payload = self.request("POST", "/admin/config/validate", body=b"{}")
        self.assertEqual(status, 400)
        status, _payload = self.request("POST", "/admin/config/validate", body=b"not-json")
        self.assertEqual(status, 400)
        status, _payload = self.request("POST", "/admin/config/validate", body=b"x" * (300 * 1024))
        self.assertEqual(status, 413)

    def test_restart_endpoint_invokes_callback_once(self) -> None:
        status, payload = self.request("POST", "/admin/restart")
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "restarting")
        self.assertEqual(self.restart_calls, [1])

    def test_restart_endpoint_without_callback_returns_409(self) -> None:
        self.context.restart_callback = None
        status, payload = self.request("POST", "/admin/restart")
        self.assertEqual(status, 409)
        self.assertEqual(self.restart_calls, [])

    def test_unknown_paths_return_404(self) -> None:
        for path in ("/", "/admin", "/admin/unknown", "/audio"):
            status, payload = self.request("GET", path)
            self.assertEqual(status, 404, path)
            self.assertEqual(payload["error"], "Not found")

    def test_wrong_method_returns_404_for_get_on_post_endpoint(self) -> None:
        status, _payload = self.request("GET", "/admin/restart")
        self.assertEqual(status, 404)


class AdminCallsEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = tempfile.TemporaryDirectory()
        self.store = CallStore(Path(self._directory.name) / "calls.db")
        self.store.start(
            CALL_A,
            agent_slug="reception",
            started_at="2026-12-01T10:00:00+00:00",
        )
        self.store.start(
            CALL_B,
            agent_slug="reception",
            started_at="2026-12-01T10:05:00+00:00",
        )
        self.store.finish(CALL_A, outcome="completed", hangup_cause="NORMAL_CLEARING")
        self.store.start(
            CALL_C,
            agent_slug="sales",
            direction="outbound",
            started_at="2026-12-01T10:10:00+00:00",
            metadata={"caller": "hidden"},
        )
        self.context = build_context(call_store=self.store)
        self.server = AdminServer("127.0.0.1", 0, self.context)
        self.server.bind()
        self.server.start()
        self.port = self.server.port

    def tearDown(self) -> None:
        self.server.close()
        self.store.close()
        self._directory.cleanup()

    def request(
        self,
        method: str,
        path: str,
        *,
        auth: str | None = "admin",
    ) -> tuple[int, dict[str, object]]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5.0)
        headers = {}
        if auth == "admin":
            headers["Authorization"] = basic_header("admin-user", "admin-pass")
        elif auth is not None:
            headers["Authorization"] = auth
        connection.request(method, path, headers=headers)
        response = connection.getresponse()
        payload = json.loads(response.read().decode("utf-8"))
        connection.close()
        return response.status, payload

    def test_call_endpoints_require_valid_credentials(self) -> None:
        for path in ("/admin/calls", "/admin/calls/summary", f"/admin/calls/{CALL_A}"):
            status, _payload = self.request("GET", path, auth=None)
            self.assertEqual(status, 401, path)

    def test_list_returns_recent_calls_without_metadata(self) -> None:
        status, payload = self.request("GET", "/admin/calls")
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 3)
        self.assertEqual(payload["limit"], 50)
        self.assertEqual(payload["offset"], 0)
        uuids = [call["call_uuid"] for call in payload["calls"]]
        self.assertEqual(uuids, [CALL_C, CALL_B, CALL_A])
        self.assertEqual(payload["calls"][2]["outcome"], "completed")
        self.assertEqual(payload["calls"][2]["hangup_cause"], "NORMAL_CLEARING")
        self.assertNotIn("metadata", payload["calls"][0])
        self.assertNotIn("hidden", json.dumps(payload))

    def test_list_bounds_and_filters(self) -> None:
        status, payload = self.request("GET", "/admin/calls?limit=1&offset=1")
        self.assertEqual(status, 200)
        self.assertEqual([call["call_uuid"] for call in payload["calls"]], [CALL_B])
        status, payload = self.request("GET", "/admin/calls?agent=reception")
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 2)
        self.assertTrue(all(call["agent_slug"] == "reception" for call in payload["calls"]))

    def test_list_rejects_invalid_pagination_and_agent(self) -> None:
        for query in (
            "limit=abc",
            "limit=0",
            "limit=501",
            "offset=-1",
            "offset=nope",
            "agent=" + "a" * 129,
        ):
            status, payload = self.request("GET", f"/admin/calls?{query}")
            self.assertEqual(status, 400, query)
            self.assertIn("error", payload)

    def test_summary_aggregates_outcomes(self) -> None:
        status, payload = self.request("GET", "/admin/calls/summary")
        self.assertEqual(status, 200)
        self.assertEqual(payload["total"], 3)
        self.assertEqual(payload["outcomes"], {"active": 2, "completed": 1})

    def test_detail_returns_one_call_and_handles_lookup_errors(self) -> None:
        status, payload = self.request("GET", f"/admin/calls/{CALL_B}")
        self.assertEqual(status, 200)
        self.assertEqual(payload["call_uuid"], CALL_B)
        self.assertEqual(payload["outcome"], "active")
        self.assertNotIn("metadata", payload)
        status, _payload = self.request("GET", "/admin/calls/not-a-uuid")
        self.assertEqual(status, 400)
        status, payload = self.request(
            "GET", "/admin/calls/11111111-1111-4111-8111-111111111111"
        )
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"], "Call not found")

    def test_unknown_call_subpaths_return_404(self) -> None:
        for path in ("/admin/calls/", f"/admin/calls/{CALL_A}/extra"):
            status, payload = self.request("GET", path)
            self.assertEqual(status, 404, path)
            self.assertEqual(payload["error"], "Not found")
        status, _payload = self.request("POST", "/admin/calls")
        self.assertEqual(status, 404)

    def test_tool_call_history_and_summary(self) -> None:
        self.store.record_tool_call(
            CALL_A,
            agent_slug="reception",
            tool="transfer",
            status="ok",
            detail='{"destination":"1001"}',
        )
        self.store.record_tool_call(
            CALL_B, agent_slug="reception", tool="extension_status", status="error"
        )
        status, payload = self.request("GET", "/admin/tool-calls")
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 2)
        self.assertEqual(payload["tool_calls"][0]["tool"], "extension_status")
        status, payload = self.request("GET", f"/admin/tool-calls?call_uuid={CALL_A}")
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["tool_calls"][0]["detail"], '{"destination":"1001"}')
        status, payload = self.request("GET", "/admin/tool-calls?tool=transfer")
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 1)
        status, payload = self.request("GET", "/admin/tool-calls/summary")
        self.assertEqual(status, 200)
        self.assertEqual(payload, {"total": 2, "statuses": {"error": 1, "ok": 1}})
        for query in (
            "limit=abc",
            "limit=0",
            "limit=501",
            "offset=-1",
            "call_uuid=nope",
            "tool=" + "a" * 129,
        ):
            status, payload = self.request("GET", f"/admin/tool-calls?{query}")
            self.assertEqual(status, 400, query)
            self.assertIn("error", payload)
        status, _payload = self.request("GET", "/admin/tool-calls", auth=None)
        self.assertEqual(status, 401)

    def test_unconfigured_call_store_fails_closed_with_503(self) -> None:
        self.context.call_store = None
        for path in (
            "/admin/calls",
            "/admin/calls/summary",
            f"/admin/calls/{CALL_A}",
            "/admin/tool-calls",
            "/admin/tool-calls/summary",
        ):
            status, payload = self.request("GET", path)
            self.assertEqual(status, 503, path)
            self.assertIn("not configured", payload["error"])


class AdminAgentEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = tempfile.TemporaryDirectory()
        self.store = AgentStore(Path(self._directory.name) / "agents.db")
        self.context = build_context(agent_store=self.store)
        self.server = AdminServer("127.0.0.1", 0, self.context)
        self.server.bind()
        self.server.start()
        self.port = self.server.port

    def tearDown(self) -> None:
        self.server.close()
        self.store.close()
        self._directory.cleanup()

    def request(
        self,
        method: str,
        path: str,
        *,
        body: bytes | None = None,
        auth: str | None = "admin",
    ) -> tuple[int, dict[str, object]]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5.0)
        headers = {}
        if auth == "admin":
            headers["Authorization"] = basic_header("admin-user", "admin-pass")
        elif auth is not None:
            headers["Authorization"] = auth
        if body is not None:
            headers["Content-Type"] = "application/json"
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        payload = json.loads(response.read().decode("utf-8"))
        connection.close()
        return response.status, payload

    def test_tools_endpoint_lists_definitions(self) -> None:
        status, payload = self.request("GET", "/admin/tools")
        self.assertEqual(status, 200)
        names = [tool["name"] for tool in payload["tools"]]
        self.assertEqual(
            names,
            [
                "transfer",
                "extension_status",
                "voicemail",
                "send_dtmf",
                "hangup",
                "http_lookup",
            ],
        )
        self.assertIn("parameters", payload["tools"][0])

    def test_agent_endpoints_require_credentials(self) -> None:
        for method, path in (
            ("GET", "/admin/agents"),
            ("POST", "/admin/agents"),
            ("GET", "/admin/agents/default"),
            ("PATCH", "/admin/agents/default"),
            ("DELETE", "/admin/agents/default"),
        ):
            status, _payload = self.request(method, path, auth=None)
            self.assertEqual(status, 401, path)

    def test_agents_fail_closed_when_unconfigured(self) -> None:
        self.context.agent_store = None
        for method, path in (
            ("GET", "/admin/agents"),
            ("POST", "/admin/agents"),
            ("GET", "/admin/agents/default"),
        ):
            status, payload = self.request(method, path, body=b"{}")
            self.assertEqual(status, 503, path)
            self.assertIn("not configured", payload["error"])

    def test_agent_crud_round_trip(self) -> None:
        create = {
            "slug": "dispatch",
            "name": "Dispatch",
            "prompt": "Route calls.",
            "greeting": "Dispatch.",
            "tools_policy": {"transfer": {"mode": "selected", "destinations": ["1001"]}},
        }
        status, payload = self.request("POST", "/admin/agents", body=json.dumps(create).encode())
        self.assertEqual(status, 201)
        self.assertEqual(payload["slug"], "dispatch")
        self.assertEqual(payload["tools_policy"], create["tools_policy"])

        status, payload = self.request("GET", "/admin/agents")
        self.assertEqual(status, 200)
        self.assertEqual([agent["slug"] for agent in payload["agents"]], ["dispatch"])

        status, payload = self.request("GET", "/admin/agents/dispatch")
        self.assertEqual(status, 200)
        self.assertEqual(payload["name"], "Dispatch")

        status, payload = self.request(
            "PATCH",
            "/admin/agents/dispatch",
            body=json.dumps({"name": "Dispatch 2", "enabled": False}).encode(),
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["name"], "Dispatch 2")
        self.assertFalse(payload["enabled"])

        status, payload = self.request("DELETE", "/admin/agents/dispatch")
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "deleted")
        status, _payload = self.request("GET", "/admin/agents/dispatch")
        self.assertEqual(status, 404)

    def test_agent_create_rejects_invalid_payloads(self) -> None:
        base = {"slug": "a", "name": "A", "prompt": "p", "greeting": "g"}
        cases = [
            ({key: value for key, value in base.items() if key != "slug"}, "slug"),
            ({**base, "unknown": True}, "Unknown Agent field"),
            ({**base, "name": 5}, "name"),
            ({**base, "enabled": "yes"}, "enabled"),
            ({**base, "tools_policy": {"dial": {}}}, "Unknown tool"),
            ({**base, "tools_policy": ["transfer"]}, "tools_policy"),
        ]
        for payload, message in cases:
            with self.subTest(payload=payload):
                status, response = self.request(
                    "POST", "/admin/agents", body=json.dumps(payload).encode()
                )
                self.assertEqual(status, 400)
                self.assertIn(message, response["error"])

    def test_agent_update_rejects_invalid_and_missing(self) -> None:
        self.store.create(slug="a", name="A", prompt="p", greeting="g")
        status, payload = self.request(
            "PATCH", "/admin/agents/a", body=json.dumps({"tools_policy": {"dial": {}}}).encode()
        )
        self.assertEqual(status, 400)
        self.assertIn("Unknown tool", payload["error"])
        status, _payload = self.request(
            "PATCH", "/admin/agents/ghost", body=json.dumps({"name": "X"}).encode()
        )
        self.assertEqual(status, 404)
        status, _payload = self.request("DELETE", "/admin/agents/ghost")
        self.assertEqual(status, 404)

    def test_agent_routes_reject_unknown_methods_and_paths(self) -> None:
        status, _payload = self.request("POST", "/admin/agents/a/extra", body=b"{}")
        self.assertEqual(status, 404)
        status, _payload = self.request("GET", "/admin/tools/extra")
        self.assertEqual(status, 404)


class ConfigAdminValidationTests(unittest.TestCase):
    def load_yaml(self, text: str) -> Settings:
        from conviflow.config import load_settings

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "convi-flow.yaml"
            path.write_text(text, encoding="utf-8")
            return load_settings(path)

    def test_admin_disabled_by_default(self) -> None:
        settings = self.load_yaml("")
        self.assertFalse(settings.service.admin_enabled)
        self.assertIsNone(settings.service.admin_basic_auth_user_env)

    def test_admin_enabled_requires_paired_env_names(self) -> None:
        from conviflow.errors import ConfigError

        with self.assertRaisesRegex(ConfigError, "requires admin_basic_auth_user_env"):
            self.load_yaml("service:\n  admin_enabled: true\n")
        with self.assertRaisesRegex(ConfigError, "must be set together"):
            self.load_yaml("service:\n  admin_basic_auth_user_env: ONLY\n")

    def test_admin_enabled_with_env_names_parses(self) -> None:
        settings = self.load_yaml(
            "service:\n"
            "  admin_enabled: true\n"
            "  admin_basic_auth_user_env: CONVIFLOW_ADMIN_USER\n"
            "  admin_basic_auth_password_env: CONVIFLOW_ADMIN_PASSWORD\n"
        )
        self.assertTrue(settings.service.admin_enabled)
        self.assertEqual(settings.service.admin_basic_auth_user_env, "CONVIFLOW_ADMIN_USER")


if __name__ == "__main__":
    unittest.main()
