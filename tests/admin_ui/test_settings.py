# Developed By Ernest Manamela
"""Tests for environment-driven Admin UI settings."""

from __future__ import annotations

from pathlib import Path

import pytest

from convi_ui.settings import UiConfigError, UiSettings, is_loopback


def base_env(**overrides: str) -> dict[str, str]:
    env = {
        "CONVIFLOW_ADMIN_USER": "operator",
        "CONVIFLOW_ADMIN_PASSWORD": "synthetic-password",
        "CONVIFLOW_UI_SESSION_SECRET": "synthetic-session-secret",
    }
    env.update(overrides)
    return env


def test_missing_admin_credentials_fail_closed() -> None:
    with pytest.raises(UiConfigError):
        UiSettings.from_env({"CONVIFLOW_ADMIN_USER": "operator"})
    with pytest.raises(UiConfigError):
        UiSettings.from_env({"CONVIFLOW_ADMIN_PASSWORD": "synthetic-password"})


def test_defaults_bind_loopback() -> None:
    settings = UiSettings.from_env(base_env())
    assert settings.host == "127.0.0.1"
    assert settings.port == 3003
    assert settings.loopback_only is True
    assert settings.admin_api_url == "http://127.0.0.1:8090"
    assert settings.secure_cookie is False
    assert settings.session_max_age_sec == 12 * 60 * 60


def test_session_secret_is_generated_when_absent() -> None:
    env = base_env()
    env.pop("CONVIFLOW_UI_SESSION_SECRET")
    first = UiSettings.from_env(env)
    second = UiSettings.from_env(env)
    assert first.session_secret
    assert first.session_secret != second.session_secret


def test_non_loopback_requires_explicit_remote_opt_in() -> None:
    with pytest.raises(UiConfigError):
        UiSettings.from_env(base_env(CONVIFLOW_UI_HOST="0.0.0.0"))
    settings = UiSettings.from_env(
        base_env(CONVIFLOW_UI_HOST="0.0.0.0", CONVIFLOW_UI_ALLOW_REMOTE="1")
    )
    assert settings.loopback_only is False
    assert settings.allow_remote is True


def test_invalid_url_and_bounds_are_rejected() -> None:
    with pytest.raises(UiConfigError):
        UiSettings.from_env(base_env(CONVIFLOW_ADMIN_API_URL="file:///tmp/x"))
    with pytest.raises(UiConfigError):
        UiSettings.from_env(base_env(CONVIFLOW_UI_PORT="70000"))
    with pytest.raises(UiConfigError):
        UiSettings.from_env(base_env(CONVIFLOW_UI_SESSION_MAX_AGE_SEC="1"))
    with pytest.raises(UiConfigError):
        UiSettings.from_env(base_env(CONVIFLOW_UI_REQUEST_TIMEOUT_SEC="120"))


def test_paths_expand_from_environment(tmp_path: Path) -> None:
    settings = UiSettings.from_env(
        base_env(
            CONVIFLOW_CONFIG_PATH=str(tmp_path / "config.yaml"),
            CONVIFLOW_UI_FRONTEND_DIST=str(tmp_path / "dist"),
        )
    )
    assert settings.config_path == tmp_path / "config.yaml"
    assert settings.frontend_dist == tmp_path / "dist"


def test_loopback_detection() -> None:
    assert is_loopback("localhost") is True
    assert is_loopback("127.0.0.1") is True
    assert is_loopback("::1") is True
    assert is_loopback("[::1]") is True
    assert is_loopback("10.0.0.5") is False
    assert is_loopback("example.com") is False
