# Developed By Ernest Manamela
"""Tests for the bounded atomic configuration store."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from convi_ui.config_store import ConfigStore, ConfigStoreError, MAX_CONFIG_BYTES


def test_read_and_write_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "convi-flow.yaml"
    path.write_text("service:\n  name: convi-flow\n", encoding="utf-8")
    store = ConfigStore(path)
    assert store.exists is True
    assert store.writable() is True
    assert "convi-flow" in store.read()
    store.write_atomic("service:\n  name: updated\n")
    assert path.read_text(encoding="utf-8") == "service:\n  name: updated\n"


def test_write_preserves_existing_mode(tmp_path: Path) -> None:
    path = tmp_path / "convi-flow.yaml"
    path.write_text("old\n", encoding="utf-8")
    os.chmod(path, 0o640)
    ConfigStore(path).write_atomic("new\n")
    assert stat.S_IMODE(path.stat().st_mode) == 0o640


def test_write_uses_default_mode_for_new_file(tmp_path: Path) -> None:
    path = tmp_path / "new.yaml"
    ConfigStore(path).write_atomic("new\n")
    assert stat.S_IMODE(path.stat().st_mode) == 0o640


def test_missing_file_read_fails(tmp_path: Path) -> None:
    store = ConfigStore(tmp_path / "missing.yaml")
    assert store.exists is False
    assert store.writable() is False
    with pytest.raises(ConfigStoreError):
        store.read()


def test_missing_directory_write_fails(tmp_path: Path) -> None:
    store = ConfigStore(tmp_path / "absent" / "config.yaml")
    with pytest.raises(ConfigStoreError):
        store.write_atomic("new\n")


def test_size_and_encoding_are_bounded(tmp_path: Path) -> None:
    path = tmp_path / "convi-flow.yaml"
    store = ConfigStore(path, max_bytes=16)
    with pytest.raises(ConfigStoreError):
        store.write_atomic("x" * 17)
    with pytest.raises(ConfigStoreError):
        store.write_atomic(b"not-text")  # type: ignore[arg-type]

    path.write_bytes(b"x" * 17)
    with pytest.raises(ConfigStoreError):
        store.read()

    path.write_bytes(b"\xff\xfe")
    with pytest.raises(ConfigStoreError):
        store.read()


def test_max_bytes_is_capped(tmp_path: Path) -> None:
    store = ConfigStore(tmp_path / "config.yaml", max_bytes=MAX_CONFIG_BYTES * 4)
    assert store.max_bytes == MAX_CONFIG_BYTES


def test_failed_replace_cleans_temporary_file(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "convi-flow.yaml"
    path.write_text("old\n", encoding="utf-8")
    store = ConfigStore(path)

    def fail_replace(source: str, destination: Path) -> None:
        raise OSError("synthetic failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(ConfigStoreError):
        store.write_atomic("new\n")
    assert path.read_text(encoding="utf-8") == "old\n"
    leftovers = [p.name for p in tmp_path.iterdir() if p.name.startswith(".convi-flow-config-")]
    assert leftovers == []
