"""Operator JSON API tests (pure dispatch, no sockets)."""

from __future__ import annotations

import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from conviflow.operator.agents import AgentStore
from conviflow.operator.api import OperatorApp
from conviflow.operator.calls import CallStore
from conviflow.operator.providers import ProviderStore

CALL_UUID = "6d5649b7-badf-47da-befd-5c56e1d06fb7"


def make_app() -> OperatorApp:
    directory = Path(tempfile.mkdtemp(prefix="conviflow-api-"))
    return OperatorApp(
        agents=AgentStore(directory / "agents.db"),
        providers=ProviderStore(directory / "providers.db"),
        calls=CallStore(directory / "calls.db"),
    )


def post(app: OperatorApp, path: str, payload: dict | None = None, **kwargs):
    body = json.dumps(payload).encode() if payload is not None else b""
    headers = {"content-type": "application/json"}
    headers.update(kwargs.pop("headers", {}))
    return app.dispatch("POST", path, body=body, headers=headers, **kwargs)


class OperatorAppTests(unittest.TestCase):
    def test_health(self) -> None:
        status, body = make_app().dispatch("GET", "/health")
        self.assertEqual((status, body["status"]), (200, "ok"))

    def test_agent_crud(self) -> None:
        app = make_app()
        status, body = post(
            app,
            "/api/agents",
            {"slug": "reception", "name": "Reception", "prompt": "p", "greeting": "g"},
        )
        self.assertEqual(status, 201)
        self.assertEqual(body["slug"], "reception")

        status, body = app.dispatch("GET", "/api/agents")
        self.assertEqual(status, 200)
        self.assertEqual(len(body["agents"]), 1)

        status, body = app.dispatch("GET", "/api/agents/reception")
        self.assertEqual((status, body["name"]), (200, "Reception"))

        status, body = app.dispatch(
            "PATCH",
            "/api/agents/reception",
            body=json.dumps({"voice": "nova"}).encode(),
            headers={"content-type": "application/json"},
        )
        self.assertEqual((status, body["voice"]), (200, "nova"))

        self.assertEqual(app.dispatch("DELETE", "/api/agents/reception")[0], 204)
        self.assertEqual(app.dispatch("GET", "/api/agents/reception")[0], 404)

    def test_validation_and_json_errors(self) -> None:
        app = make_app()
        status, body = post(app, "/api/agents", {"slug": "Bad Slug"})
        self.assertEqual(status, 400)
        self.assertIn("error", body)
        status, body = app.dispatch(
            "POST",
            "/api/agents",
            body=b"{oops",
            headers={"content-type": "application/json"},
        )
        self.assertEqual(status, 400)

    def test_providers(self) -> None:
        app = make_app()
        status, body = post(
            app,
            "/api/providers",
            {"key": "ollama", "name": "Ollama", "kind": "llm", "base_url": "http://127.0.0.1:11434/v1"},
        )
        self.assertEqual(status, 201)
        self.assertIsNone(body["api_key_env"])
        status, body = app.dispatch("GET", "/api/providers")
        self.assertEqual(len(body["providers"]), 1)

    def test_calls_lifecycle_and_summary(self) -> None:
        app = make_app()
        status, _ = post(app, "/api/calls", {"call_uuid": CALL_UUID, "agent_slug": "reception"})
        self.assertEqual(status, 201)
        status, body = post(app, f"/api/calls/{CALL_UUID}/finish", {"outcome": "completed"})
        self.assertEqual((status, body["outcome"]), (200, "completed"))
        status, body = app.dispatch("GET", "/api/calls/summary")
        self.assertEqual((status, body["completed"]), (200, 1))
        status, body = app.dispatch(
            "GET", "/api/calls/summary", query={"agent": "reception"}
        )
        self.assertEqual((status, body["completed"]), (200, 1))
        status, body = app.dispatch(
            "GET", "/api/calls/summary", query={"agent": "other"}
        )
        self.assertEqual((status, body), (200, {}))
        status, body = app.dispatch("GET", "/api/calls", query={"limit": "1"})
        self.assertEqual(len(body["calls"]), 1)

    def test_summary_by_agent_endpoint(self) -> None:
        app = make_app()
        post(app, "/api/calls", {"call_uuid": CALL_UUID, "agent_slug": "reception"})
        post(app, f"/api/calls/{CALL_UUID}/finish", {"outcome": "completed"})
        status, body = app.dispatch("GET", "/api/calls/summary/by-agent")
        self.assertEqual(
            (status, body["agents"]),
            (200, [{"agent_slug": "reception", "outcomes": {"completed": 1}, "total": 1}]),
        )

    def test_dispatch_is_safe_from_multiple_threads(self) -> None:
        from concurrent.futures import ThreadPoolExecutor

        app = make_app()

        def create(index: int) -> int:
            status, _ = post(
                app,
                "/api/agents",
                {
                    "slug": f"agent{index}",
                    "name": f"Agent {index}",
                    "prompt": "p",
                    "greeting": "g",
                },
            )
            return status

        with ThreadPoolExecutor(max_workers=8) as pool:
            statuses = list(pool.map(create, range(20)))
        self.assertEqual(statuses, [201] * 20)
        self.assertEqual(len(app.agents.list()), 20)

    def test_admin_page_markers(self) -> None:
        from conviflow.operator.ui import ADMIN_HTML

        self.assertIn("Convi-Flow Admin", ADMIN_HTML)
        self.assertIn("/api/agents", ADMIN_HTML)
        self.assertIn("Developed By Ernest Manamela", ADMIN_HTML)
        self.assertIn('id="agent-filter"', ADMIN_HTML)
        self.assertIn('id="login-form"', ADMIN_HTML)
        for field in ('name="provider"', 'name="voice"', 'name="enabled"', 'name="tools_policy"'):
            self.assertIn(field, ADMIN_HTML)
        self.assertIn('id="settings"', ADMIN_HTML)
        self.assertIn('id="call-search"', ADMIN_HTML)
        for control in ('id="calls-prev"', 'id="calls-next"', 'id="calls-page"'):
            self.assertIn(control, ADMIN_HTML)
        self.assertIn('id="call-tool-calls"', ADMIN_HTML)
        self.assertIn('id="call-turns"', ADMIN_HTML)
        self.assertIn('id="agent-summary"', ADMIN_HTML)
        self.assertIn("<th>Tools</th>", ADMIN_HTML)
        self.assertIn("c.tool_calls", ADMIN_HTML)
        self.assertIn("c.tool_errors", ADMIN_HTML)

    def test_calls_expose_per_call_tool_totals(self) -> None:
        app = make_app()
        status, created = post(app, "/api/calls", {"call_uuid": CALL_UUID, "agent_slug": "reception"})
        self.assertEqual(status, 201)
        self.assertEqual((created["tool_calls"], created["tool_errors"]), (0, 0))
        app.calls.record_tool_call(CALL_UUID, agent_slug="reception", tool="transfer", status="ok")
        app.calls.record_tool_call(CALL_UUID, agent_slug="reception", tool="voicemail", status="error")
        status, listed = app.dispatch("GET", "/api/calls")
        self.assertEqual(status, 200)
        self.assertEqual(
            (listed["calls"][0]["tool_calls"], listed["calls"][0]["tool_errors"]), (2, 1)
        )
        status, detail = app.dispatch("GET", f"/api/calls/{CALL_UUID}")
        self.assertEqual((status, detail["tool_calls"], detail["tool_errors"]), (200, 2, 1))
        status, finished = post(app, f"/api/calls/{CALL_UUID}/finish", {"outcome": "completed"})
        self.assertEqual((status, finished["tool_calls"], finished["tool_errors"]), (200, 2, 1))

    def test_call_tool_calls_listing(self) -> None:
        app = make_app()
        app.calls.record_tool_call(
            CALL_UUID, agent_slug="default", tool="transfer", status="ok", detail="to 1001"
        )
        status, body = app.dispatch("GET", f"/api/calls/{CALL_UUID}/tool-calls")
        self.assertEqual(status, 200)
        self.assertEqual(body["tool_calls"][0]["tool"], "transfer")
        self.assertEqual(body["tool_calls"][0]["detail"], "to 1001")
        status, body = app.dispatch(
            "GET", f"/api/calls/{CALL_UUID}/tool-calls", query={"tool": "voicemail"}
        )
        self.assertEqual((status, body["tool_calls"]), (200, []))
        self.assertEqual(
            app.dispatch("GET", "/api/calls/not-a-uuid/tool-calls")[0], 400
        )

    def test_call_turns_listing(self) -> None:
        app = make_app()
        app.calls.record_turn(CALL_UUID, role="caller", text="What are your hours?")
        app.calls.record_turn(CALL_UUID, role="assistant", text="We open at nine.")
        status, body = app.dispatch("GET", f"/api/calls/{CALL_UUID}/turns")
        self.assertEqual(status, 200)
        self.assertEqual([t["role"] for t in body["turns"]], ["caller", "assistant"])
        status, body = app.dispatch(
            "GET", f"/api/calls/{CALL_UUID}/turns", query={"limit": "1"}
        )
        self.assertEqual([t["text"] for t in body["turns"]], ["What are your hours?"])
        self.assertEqual(app.dispatch("GET", "/api/calls/not-a-uuid/turns")[0], 400)

    def test_settings_reports_runtime_without_secrets(self) -> None:
        app = make_app()
        status, body = app.dispatch("GET", "/api/settings")
        self.assertEqual(status, 200)
        self.assertFalse(body["auth_enabled"])
        self.assertIn("version", body)
        self.assertEqual(set(body["data"]), {"agents", "providers", "calls"})
        with patch.dict(
            os.environ, {"CONVIFLOW_ADMIN_USER": "admin", "CONVIFLOW_ADMIN_PASSWORD": "s3cret"}
        ):
            token = base64.b64encode(b"admin:s3cret").decode()
            status, body = app.dispatch(
                "GET", "/api/settings", headers={"authorization": f"Basic {token}"}
            )
        self.assertEqual(status, 200)
        self.assertTrue(body["auth_enabled"])
        self.assertNotIn("s3cret", json.dumps(body))

    def test_cross_origin_and_non_json_requests_are_rejected(self) -> None:
        app = make_app()
        payload = json.dumps({"slug": "x", "name": "X", "prompt": "p", "greeting": "g"}).encode()
        status, _ = app.dispatch(
            "POST",
            "/api/agents",
            body=payload,
            headers={"origin": "http://evil.example", "content-type": "application/json"},
        )
        self.assertEqual(status, 403)
        status, _ = app.dispatch(
            "POST", "/api/agents", body=payload, headers={"content-type": "text/plain"}
        )
        self.assertEqual(status, 415)
        self.assertEqual(app.dispatch("GET", "/api/agents", headers={"host": "evil.example"})[0], 403)

    def test_malformed_query_and_fields_return_400(self) -> None:
        app = make_app()
        self.assertEqual(app.dispatch("GET", "/api/calls", query={"limit": "abc"})[0], 400)
        status, _ = post(
            app,
            "/api/providers",
            {
                "key": "p1",
                "name": "P",
                "kind": "llm",
                "base_url": "http://x",
                "api_key_env": 123,
            },
        )
        self.assertEqual(status, 400)

    def test_unknown_route_is_404(self) -> None:
        self.assertEqual(make_app().dispatch("GET", "/api/nope")[0], 404)

    def test_create_with_invalid_field_types_returns_400(self) -> None:
        app = make_app()
        status, body = post(app, "/api/agents", {"slug": "bad", "name": None, "prompt": "p", "greeting": "g"})
        self.assertEqual(status, 400)
        self.assertIn("must not be empty", body["error"])
        status, body = post(
            app,
            "/api/providers",
            {"key": "bad", "name": "N", "kind": "llm", "base_url": "http://x", "enabled": "no"},
        )
        self.assertEqual(status, 400)
        self.assertIn("boolean", body["error"])

    def test_close_closes_all_store_connections(self) -> None:
        import contextlib
        import sqlite3

        app = make_app()
        with contextlib.ExitStack() as stack:
            mocks = [
                stack.enter_context(patch.object(store, "close", wraps=store.close))
                for store in (app.agents, app.providers, app.calls)
            ]
            app.close()
        for mock in mocks:
            mock.assert_called_once()
        for store in (app.agents, app.providers, app.calls):
            with self.assertRaises(sqlite3.ProgrammingError):
                store._db.execute("SELECT 1")

    def test_auth_required_when_configured(self) -> None:
        app = make_app()
        with patch.dict(
            os.environ, {"CONVIFLOW_ADMIN_USER": "admin", "CONVIFLOW_ADMIN_PASSWORD": "pw"}
        ):
            self.assertEqual(app.dispatch("GET", "/api/agents")[0], 401)
            # The UI shell path stays reachable so the login form can render.
            self.assertEqual(app.dispatch("GET", "/")[0], 200)
            token = base64.b64encode(b"admin:pw").decode()
            status, _ = app.dispatch(
                "GET", "/api/agents", headers={"authorization": f"Basic {token}"}
            )
            self.assertEqual(status, 200)

    def test_ui_xhr_401_omits_browser_basic_auth_challenge(self) -> None:
        import threading
        import urllib.error
        import urllib.request

        from conviflow.operator.api import serve

        app = make_app()
        server = serve(app, host="127.0.0.1", port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}"
            with patch.dict(
                os.environ,
                {"CONVIFLOW_ADMIN_USER": "admin", "CONVIFLOW_ADMIN_PASSWORD": "pw"},
            ):
                with self.assertRaises(urllib.error.HTTPError) as plain:
                    urllib.request.urlopen(f"{base}/api/settings", timeout=5)
                self.assertEqual(plain.exception.code, 401)
                self.assertIn("www-authenticate", plain.exception.headers)

                request = urllib.request.Request(
                    f"{base}/api/settings",
                    headers={"X-Requested-With": "ConviFlowUI"},
                )
                with self.assertRaises(urllib.error.HTTPError) as xhr:
                    urllib.request.urlopen(request, timeout=5)
                self.assertEqual(xhr.exception.code, 401)
                self.assertNotIn("www-authenticate", xhr.exception.headers)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
            app.close()


if __name__ == "__main__":
    unittest.main()
