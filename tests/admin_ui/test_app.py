# Developed By Ernest Manamela
"""Tests for the Admin UI FastAPI application surface."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from convi_ui.auth import LoginThrottle
from convi_ui.config_store import MAX_CONFIG_BYTES, ConfigStore
from convi_ui.engine import EngineUnavailable
from convi_ui.main import MAX_REQUEST_BODY_BYTES, _resolve_static, create_app
from convi_ui.settings import UiSettings

USERNAME = "operator"
PASSWORD = "synthetic-password"


class FakeEngine:
    """Records calls and returns prepared responses per (method, path)."""

    def __init__(
        self,
        responses: dict[tuple[str, str], httpx.Response] | None = None,
        failures: dict[tuple[str, str], Exception] | None = None,
    ) -> None:
        self.calls: list[dict[str, Any]] = []
        self.responses = responses or {}
        self.failures = failures or {}

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: list[tuple[str, str]] | None = None,
        content: bytes | None = None,
        json: Any = None,
    ) -> httpx.Response:
        self.calls.append(
            {"method": method, "path": path, "params": params, "content": content, "json": json}
        )
        failure = self.failures.get((method, path))
        if failure is not None:
            raise failure
        return self.responses.get(
            (method, path),
            httpx.Response(200, json={"status": "ok"}, headers={"content-type": "application/json"}),
        )

    async def aclose(self) -> None:  # pragma: no cover - not owned by tests
        return None


def make_settings(tmp_path: Path, **overrides: Any) -> UiSettings:
    values: dict[str, Any] = {
        "admin_user": USERNAME,
        "admin_password": PASSWORD,
        "admin_api_url": "http://127.0.0.1:8090",
        "config_path": tmp_path / "convi-flow.yaml",
        "frontend_dist": tmp_path / "dist",
        "session_secret": "synthetic-session-secret",
    }
    values.update(overrides)
    return UiSettings(**values)


def build_client(
    tmp_path: Path,
    *,
    engine: FakeEngine | None = None,
    settings: UiSettings | None = None,
    throttle: LoginThrottle | None = None,
) -> tuple[TestClient, FakeEngine, ConfigStore]:
    resolved = settings or make_settings(tmp_path)
    fake = engine or FakeEngine()
    store = ConfigStore(resolved.config_path)
    app = create_app(
        resolved,
        engine=fake,  # type: ignore[arg-type]
        config_store=store,
        throttle=throttle,
    )
    return TestClient(app), fake, store


def login(client: TestClient) -> None:
    response = client.post(
        "/auth/login", json={"username": USERNAME, "password": PASSWORD}
    )
    assert response.status_code == 200


def test_login_sets_session_cookie_and_session_endpoint_works(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path)
    with client:
        assert client.get("/auth/session").status_code == 401
        response = client.post(
            "/auth/login", json={"username": USERNAME, "password": PASSWORD}
        )
        assert response.status_code == 200
        assert response.json() == {"user": USERNAME}
        cookie = response.headers["set-cookie"]
        assert "convi_flow_session=" in cookie
        assert "HttpOnly" in cookie
        assert "SameSite=lax" in cookie
        session = client.get("/auth/session")
        assert session.status_code == 200
        assert session.json() == {"authenticated": True, "user": USERNAME}


def test_login_rejects_wrong_credentials(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path)
    with client:
        response = client.post(
            "/auth/login", json={"username": USERNAME, "password": "wrong"}
        )
        assert response.status_code == 401
        assert "convi_flow_session" not in response.headers.get("set-cookie", "")


def test_login_throttle_blocks_after_repeated_failures(tmp_path: Path) -> None:
    client, _, _ = build_client(
        tmp_path, throttle=LoginThrottle(max_failures=2, lockout_sec=60)
    )
    with client:
        for _ in range(2):
            assert (
                client.post(
                    "/auth/login", json={"username": USERNAME, "password": "wrong"}
                ).status_code
                == 401
            )
        blocked = client.post(
            "/auth/login", json={"username": USERNAME, "password": PASSWORD}
        )
        assert blocked.status_code == 429
        assert blocked.headers["retry-after"].isdigit()


def test_logout_clears_session(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path)
    with client:
        login(client)
        assert client.post("/auth/logout").status_code == 200
        assert client.get("/auth/session").status_code == 401


def test_admin_routes_require_authentication(tmp_path: Path) -> None:
    client, engine, _ = build_client(tmp_path)
    with client:
        assert client.get("/admin/status").status_code == 401
        assert client.get("/admin/calls").status_code == 401
        assert client.get("/admin/calls/summary").status_code == 401
        assert client.get("/admin/config/file").status_code == 401
        assert client.post("/admin/restart").status_code == 401
        assert engine.calls == []


def test_proxy_allows_only_allowlisted_routes(tmp_path: Path) -> None:
    engine = FakeEngine(
        responses={
            ("GET", "/admin/status"): httpx.Response(
                200, json={"version": "0.1.0"}, headers={"content-type": "application/json"}
            )
        }
    )
    client, _, _ = build_client(tmp_path, engine=engine)
    with client:
        login(client)
        status = client.get("/admin/status", params={"detail": "full"})
        assert status.status_code == 200
        assert status.json() == {"version": "0.1.0"}
        assert engine.calls[-1] == {
            "method": "GET",
            "path": "/admin/status",
            "params": [("detail", "full")],
            "content": None,
            "json": None,
        }
        assert client.get("/admin/secrets").status_code == 404
        assert client.post("/admin/config").status_code == 404
        assert client.put("/admin/restart").status_code == 405


def test_proxy_allows_call_history_routes(tmp_path: Path) -> None:
    call_uuid = "6d5649b7-badf-47da-befd-5c56e1d06fb7"
    engine = FakeEngine(
        responses={
            ("GET", "/admin/calls"): httpx.Response(
                200, json={"calls": [], "count": 0, "limit": 25, "offset": 0}
            ),
            ("GET", "/admin/calls/summary"): httpx.Response(
                200, json={"total": 0, "outcomes": {}}
            ),
            ("GET", f"/admin/calls/{call_uuid}"): httpx.Response(
                200, json={"call_uuid": call_uuid, "outcome": "active"}
            ),
        }
    )
    client, _, _ = build_client(tmp_path, engine=engine)
    with client:
        login(client)
        listed = client.get(
            "/admin/calls",
            params={"limit": "25", "offset": "0", "agent": "reception"},
        )
        assert listed.status_code == 200
        assert listed.json()["count"] == 0
        assert engine.calls[-1]["path"] == "/admin/calls"
        assert engine.calls[-1]["params"] == [
            ("limit", "25"),
            ("offset", "0"),
            ("agent", "reception"),
        ]
        summary = client.get("/admin/calls/summary")
        assert summary.status_code == 200
        assert summary.json() == {"total": 0, "outcomes": {}}
        detail = client.get(f"/admin/calls/{call_uuid}")
        assert detail.status_code == 200
        assert detail.json()["call_uuid"] == call_uuid


def test_proxy_allows_agent_and_tool_routes(tmp_path: Path) -> None:
    engine = FakeEngine(
        responses={
            ("GET", "/admin/tools"): httpx.Response(
                200, json={"tools": []}, headers={"content-type": "application/json"}
            ),
            ("POST", "/admin/agents"): httpx.Response(
                201, json={"slug": "a"}, headers={"content-type": "application/json"}
            ),
            ("PATCH", "/admin/agents/a"): httpx.Response(
                200, json={"slug": "a"}, headers={"content-type": "application/json"}
            ),
            ("DELETE", "/admin/agents/a"): httpx.Response(
                200, json={"status": "deleted"}, headers={"content-type": "application/json"}
            ),
        }
    )
    client, _, _ = build_client(tmp_path, engine=engine)
    with client:
        login(client)
        assert client.get("/admin/tools").status_code == 200
        assert client.get("/admin/agents").status_code == 200
        assert client.get("/admin/agents/a").status_code == 200
        assert client.post("/admin/agents", json={"slug": "a"}).status_code == 201
        assert client.patch("/admin/agents/a", json={"name": "A"}).status_code == 200
        assert client.delete("/admin/agents/a").status_code == 200
    assert [call["path"] for call in engine.calls] == [
        "/admin/tools",
        "/admin/agents",
        "/admin/agents/a",
        "/admin/agents",
        "/admin/agents/a",
        "/admin/agents/a",
    ]


def test_proxy_rejects_non_allowlisted_agent_paths(tmp_path: Path) -> None:
    client, fake, _ = build_client(tmp_path)
    with client:
        login(client)
        for path in ("/admin/agents/UPPER", "/admin/agents/a/extra", "/admin/agents/"):
            assert client.get(path).status_code == 404, path
        assert client.post("/admin/agents/a").status_code == 404
        assert client.patch("/admin/agents", json={}).status_code == 404
        assert client.delete("/admin/tools").status_code == 404
    assert fake.calls == []


def test_proxy_rejects_non_allowlisted_call_paths_and_oversized_bodies(tmp_path: Path) -> None:
    call_uuid = "6d5649b7-badf-47da-befd-5c56e1d06fb7"
    client, engine, _ = build_client(tmp_path)
    with client:
        login(client)
        for path in (
            f"/admin/calls/{call_uuid}/finish",
            "/admin/calls/not-a-uuid",
            "/admin/calls/extra/path",
        ):
            assert client.get(path).status_code == 404, path
        assert client.post("/admin/calls").status_code == 404
        assert client.post(f"/admin/calls/{call_uuid}").status_code == 404
        oversized = client.post(
            "/admin/restart", content=b"x" * (MAX_REQUEST_BODY_BYTES + 1)
        )
        assert oversized.status_code == 413
        assert engine.calls == []


def test_proxy_reports_unreachable_engine(tmp_path: Path) -> None:
    engine = FakeEngine(failures={("GET", "/admin/status"): EngineUnavailable("down")})
    client, _, _ = build_client(tmp_path, engine=engine)
    with client:
        login(client)
        assert client.get("/admin/status").status_code == 503


def test_config_file_read(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    settings.config_path.write_text("service:\n  name: convi-flow\n", encoding="utf-8")
    client, _, _ = build_client(tmp_path, settings=settings)
    with client:
        login(client)
        response = client.get("/admin/config/file")
        assert response.status_code == 200
        body = response.json()
        assert body["writable"] is True
        assert "convi-flow" in body["content"]


def test_config_file_missing_returns_404(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path)
    with client:
        login(client)
        assert client.get("/admin/config/file").status_code == 404


def test_config_apply_rejects_invalid_yaml_without_writing(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    settings.config_path.write_text("original\n", encoding="utf-8")
    engine = FakeEngine(
        responses={
            ("POST", "/admin/config/validate"): httpx.Response(
                200,
                json={"valid": False, "errors": ["service.name: required"]},
                headers={"content-type": "application/json"},
            )
        }
    )
    client, fake, store = build_client(tmp_path, engine=engine, settings=settings)
    with client:
        login(client)
        response = client.post("/admin/config/apply", json={"yaml": "bad: ["})
        assert response.status_code == 200
        assert response.json() == {"valid": False, "errors": ["service.name: required"]}
        assert store.read() == "original\n"
        assert [call["path"] for call in fake.calls] == ["/admin/config/validate"]


def test_config_apply_validates_writes_and_restarts(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    settings.config_path.write_text("original\n", encoding="utf-8")
    engine = FakeEngine(
        responses={
            ("POST", "/admin/config/validate"): httpx.Response(
                200, json={"valid": True, "errors": []}, headers={"content-type": "application/json"}
            ),
            ("POST", "/admin/restart"): httpx.Response(
                200, json={"status": "restarting"}, headers={"content-type": "application/json"}
            ),
        }
    )
    client, fake, store = build_client(tmp_path, engine=engine, settings=settings)
    with client:
        login(client)
        response = client.post("/admin/config/apply", json={"yaml": "updated: true\n"})
        assert response.status_code == 200
        assert response.json() == {
            "valid": True,
            "written": True,
            "restarted": True,
            "errors": [],
        }
        assert store.read() == "updated: true\n"
        assert [call["path"] for call in fake.calls] == [
            "/admin/config/validate",
            "/admin/restart",
        ]
        assert fake.calls[0]["json"] == {"yaml": "updated: true\n"}


def test_config_apply_treats_restart_disconnect_as_success(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    settings.config_path.write_text("original\n", encoding="utf-8")
    engine = FakeEngine(
        responses={
            ("POST", "/admin/config/validate"): httpx.Response(
                200, json={"valid": True}, headers={"content-type": "application/json"}
            )
        },
        failures={("POST", "/admin/restart"): EngineUnavailable("closing")},
    )
    client, _, store = build_client(tmp_path, engine=engine, settings=settings)
    with client:
        login(client)
        response = client.post("/admin/config/apply", json={"yaml": "updated: true\n"})
        assert response.status_code == 200
        assert response.json()["restarted"] is True
        assert store.read() == "updated: true\n"


def test_config_apply_reports_restart_refusal(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    settings.config_path.write_text("original\n", encoding="utf-8")
    engine = FakeEngine(
        responses={
            ("POST", "/admin/config/validate"): httpx.Response(
                200, json={"valid": True}, headers={"content-type": "application/json"}
            ),
            ("POST", "/admin/restart"): httpx.Response(500, json={"error": "no"}),
        }
    )
    client, _, store = build_client(tmp_path, engine=engine, settings=settings)
    with client:
        login(client)
        response = client.post("/admin/config/apply", json={"yaml": "updated: true\n"})
        assert response.status_code == 200
        body = response.json()
        assert body["restarted"] is False
        assert "error" in body
        assert store.read() == "updated: true\n"


def test_config_apply_returns_503_when_validation_unreachable(tmp_path: Path) -> None:
    engine = FakeEngine(
        failures={("POST", "/admin/config/validate"): EngineUnavailable("down")}
    )
    client, _, _ = build_client(tmp_path, engine=engine)
    with client:
        login(client)
        assert client.post("/admin/config/apply", json={"yaml": "x: 1\n"}).status_code == 503


def test_config_apply_rejects_engine_error_status(tmp_path: Path) -> None:
    engine = FakeEngine(
        responses={("POST", "/admin/config/validate"): httpx.Response(500, json={})}
    )
    client, _, _ = build_client(tmp_path, engine=engine)
    with client:
        login(client)
        assert client.post("/admin/config/apply", json={"yaml": "x: 1\n"}).status_code == 502


def test_config_apply_requires_non_empty_yaml(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path)
    with client:
        login(client)
        assert client.post("/admin/config/apply", json={"yaml": ""}).status_code == 422


def test_config_apply_rejects_oversized_yaml_before_engine(tmp_path: Path) -> None:
    client, fake, _ = build_client(tmp_path)
    with client:
        login(client)
        oversized = "x" * (MAX_CONFIG_BYTES + 1)
        response = client.post("/admin/config/apply", json={"yaml": oversized})
        assert response.status_code == 422
        assert fake.calls == []


def test_static_assets_and_spa_fallback(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    dist = settings.frontend_dist
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>console</html>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    client, _, _ = build_client(tmp_path, settings=settings)
    with client:
        index = client.get("/")
        assert index.status_code == 200
        assert "console" in index.text
        asset = client.get("/assets/app.js")
        assert asset.status_code == 200
        fallback = client.get("/dashboard")
        assert fallback.status_code == 200
        assert "console" in fallback.text


def test_missing_frontend_dist_returns_503(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path)
    with client:
        assert client.get("/").status_code == 503
        assert "has not been built" in client.get("/").text


def test_static_route_does_not_shadow_api_paths(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    (settings.frontend_dist).mkdir(parents=True)
    (settings.frontend_dist / "index.html").write_text("console", encoding="utf-8")
    client, _, _ = build_client(tmp_path, settings=settings)
    with client:
        assert client.get("/admin").status_code == 404
        assert client.get("/auth").status_code == 404


def test_security_headers_are_applied(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path)
    with client:
        response = client.get("/auth/session")
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert response.headers["cache-control"] == "no-store"


def test_content_security_policy_header(tmp_path: Path) -> None:
    client, _, _ = build_client(tmp_path)
    with client:
        response = client.get("/auth/session")
        csp = response.headers["content-security-policy"]
        assert "default-src 'self'" in csp
        assert "script-src 'self'" in csp
        assert "frame-ancestors 'none'" in csp
        assert "object-src 'none'" in csp


def test_resolve_static_blocks_traversal(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("console", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    assert _resolve_static(dist, "index.html") == (dist / "index.html").resolve()
    assert _resolve_static(dist, "../secret.txt") is None
    assert _resolve_static(dist, "missing.html") is None


@pytest.mark.parametrize("payload", [{}, {"username": USERNAME}, {"password": PASSWORD}])
def test_login_requires_both_fields(tmp_path: Path, payload: dict[str, str]) -> None:
    client, _, _ = build_client(tmp_path)
    with client:
        assert client.post("/auth/login", json=payload).status_code == 401
