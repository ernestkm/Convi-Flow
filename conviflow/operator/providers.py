# Developed By Ernest Manamela
"""SQLite-backed Provider store for the Convi-Flow operator surface.

A Provider describes an external service (speech, LLM, telephony). It stores
only the *name* of the environment variable that holds a credential - never the
credential value.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..errors import ConfigError
from .agents import validate_slug

ENV_NAME_PATTERN = re.compile(r"[A-Z][A-Z0-9_]*")
UPDATABLE_FIELDS = ("name", "kind", "base_url", "api_key_env", "enabled", "settings")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS providers (
    key TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    base_url TEXT NOT NULL,
    api_key_env TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    settings TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class Provider:
    key: str
    name: str
    kind: str
    base_url: str
    api_key_env: str | None = None
    enabled: bool = True
    settings: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""
    updated_at: str = ""


def validate_env_name(value: str) -> str:
    """Accept only an environment variable name, never a secret value."""
    if not isinstance(value, str) or not ENV_NAME_PATTERN.fullmatch(value):
        raise ConfigError(
            "api_key_env must be an environment variable name "
            "(uppercase letters, digits and underscores), not a secret value"
        )
    return value


def _validate_key(key: str) -> str:
    try:
        return validate_slug(key)
    except ConfigError as exc:
        raise ConfigError(f"Provider key is invalid: {exc}") from exc


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ProviderStore:
    """Persist Providers in a WAL-mode SQLite database."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.executescript(_SCHEMA)
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @staticmethod
    def _row_to_provider(row: sqlite3.Row) -> Provider:
        return Provider(
            key=row["key"],
            name=row["name"],
            kind=row["kind"],
            base_url=row["base_url"],
            api_key_env=row["api_key_env"],
            enabled=bool(row["enabled"]),
            settings=json.loads(row["settings"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def get(self, key: str) -> Provider | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM providers WHERE key = ?", (key,)).fetchone()
        return self._row_to_provider(row) if row else None

    def list(self) -> list[Provider]:
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM providers ORDER BY name COLLATE NOCASE, key"
            ).fetchall()
        return [self._row_to_provider(row) for row in rows]

    def create(
        self,
        *,
        key: str,
        name: str,
        kind: str,
        base_url: str,
        api_key_env: str | None = None,
        enabled: bool = True,
        settings: dict[str, Any] | None = None,
    ) -> Provider:
        _validate_key(key)
        for required, value in (("name", name), ("kind", kind), ("base_url", base_url)):
            if not isinstance(value, str) or not value.strip():
                raise ConfigError(f"Provider {required} must not be empty")
        if api_key_env is not None:
            validate_env_name(api_key_env)
        if not isinstance(enabled, bool):
            raise ConfigError("Provider enabled must be a boolean")
        if settings is not None and not isinstance(settings, dict):
            raise ConfigError("Provider settings must be an object")
        with self._lock:
            if self.get(key) is not None:
                raise ConfigError(f"Provider {key!r} already exists")
            now = _now()
            self._db.execute(
                "INSERT INTO providers "
                "(key, name, kind, base_url, api_key_env, enabled, settings, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    key,
                    name.strip(),
                    kind.strip(),
                    base_url.strip(),
                    api_key_env,
                    int(enabled),
                    json.dumps(settings or {}, sort_keys=True),
                    now,
                    now,
                ),
            )
            self._db.commit()
            provider = self.get(key)
        assert provider is not None
        return provider

    def update(self, key: str, **changes: Any) -> Provider:
        unknown = set(changes) - set(UPDATABLE_FIELDS)
        if unknown:
            raise ConfigError(f"Unknown Provider fields: {', '.join(sorted(unknown))}")
        for required in ("name", "kind", "base_url"):
            if required in changes:
                value = changes[required]
                if not isinstance(value, str) or not value.strip():
                    raise ConfigError(f"Provider {required} must not be empty")
        if "enabled" in changes and not isinstance(changes["enabled"], bool):
            raise ConfigError("Provider enabled must be a boolean")
        if "settings" in changes and not isinstance(changes["settings"], dict):
            raise ConfigError("Provider settings must be an object")
        if "api_key_env" in changes and changes["api_key_env"] is not None:
            validate_env_name(changes["api_key_env"])
        with self._lock:
            if self.get(key) is None:
                raise ConfigError(f"Provider {key!r} not found")
            if not changes:
                provider = self.get(key)
            else:
                assignments: list[str] = []
                values: list[Any] = []
                for field_name, value in changes.items():
                    if field_name == "enabled":
                        value = int(bool(value))
                    elif field_name == "settings":
                        value = json.dumps(value, sort_keys=True)
                    assignments.append(f"{field_name} = ?")
                    values.append(value)
                assignments.append("updated_at = ?")
                values.extend([_now(), key])
                self._db.execute(
                    f"UPDATE providers SET {', '.join(assignments)} WHERE key = ?", values
                )
                self._db.commit()
                provider = self.get(key)
        assert provider is not None
        return provider

    def delete(self, key: str) -> None:
        with self._lock:
            cursor = self._db.execute("DELETE FROM providers WHERE key = ?", (key,))
            self._db.commit()
        if cursor.rowcount == 0:
            raise ConfigError(f"Provider {key!r} not found")


__all__ = ["Provider", "ProviderStore", "validate_env_name"]
