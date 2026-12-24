# Developed By Ernest Manamela
"""SQLite-backed Agent store for the Convi-Flow operator surface.

An Agent is the Convi-Flow equivalent of an inherited Core agent: a named bundle of
prompt, greeting, provider/voice selection, tool policy and enabled state. The
store is deliberately small and dependency-free; the Admin API layers on top.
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
from ..tools import validate_tools_policy

SLUG_PATTERN = re.compile(r"[a-z0-9](?:[a-z0-9_-]{0,62}[a-z0-9])?")
UPDATABLE_FIELDS = ("name", "prompt", "greeting", "provider", "voice", "enabled", "tools_policy")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
    slug TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    prompt TEXT NOT NULL,
    greeting TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'voicestudio',
    voice TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    tools_policy TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class Agent:
    slug: str
    name: str
    prompt: str
    greeting: str
    provider: str = "voicestudio"
    voice: str | None = None
    enabled: bool = True
    tools_policy: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""
    updated_at: str = ""


def validate_slug(slug: str) -> str:
    if not isinstance(slug, str) or not SLUG_PATTERN.fullmatch(slug):
        raise ConfigError(
            "Agent slug must be 1-64 lowercase letters, digits, hyphens or "
            "underscores, starting and ending with a letter or digit"
        )
    return slug


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class AgentStore:
    """Persist Agents in a WAL-mode SQLite database."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA foreign_keys=ON")
            self._db.executescript(_SCHEMA)
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @staticmethod
    def _row_to_agent(row: sqlite3.Row) -> Agent:
        return Agent(
            slug=row["slug"],
            name=row["name"],
            prompt=row["prompt"],
            greeting=row["greeting"],
            provider=row["provider"],
            voice=row["voice"],
            enabled=bool(row["enabled"]),
            tools_policy=json.loads(row["tools_policy"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def get(self, slug: str) -> Agent | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM agents WHERE slug = ?", (slug,)).fetchone()
        return self._row_to_agent(row) if row else None

    def list(self) -> list[Agent]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM agents ORDER BY name COLLATE NOCASE, slug").fetchall()
        return [self._row_to_agent(row) for row in rows]

    def create(
        self,
        *,
        slug: str,
        name: str,
        prompt: str,
        greeting: str,
        provider: str = "voicestudio",
        voice: str | None = None,
        enabled: bool = True,
        tools_policy: dict[str, Any] | None = None,
    ) -> Agent:
        validate_slug(slug)
        for required, value in (("name", name), ("prompt", prompt), ("greeting", greeting)):
            if not isinstance(value, str) or not value.strip():
                raise ConfigError(f"Agent {required} must not be empty")
        if not isinstance(provider, str) or not provider.strip():
            raise ConfigError("Agent provider must not be empty")
        if not isinstance(enabled, bool):
            raise ConfigError("Agent enabled must be a boolean")
        if voice is not None and not isinstance(voice, str):
            raise ConfigError("Agent voice must be a string or null")
        policy = validate_tools_policy(tools_policy)
        with self._lock:
            if self.get(slug) is not None:
                raise ConfigError(f"Agent {slug!r} already exists")
            now = _now()
            self._db.execute(
                "INSERT INTO agents "
                "(slug, name, prompt, greeting, provider, voice, enabled, tools_policy, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    slug,
                    name.strip(),
                    prompt,
                    greeting,
                    provider,
                    voice,
                    int(enabled),
                    json.dumps(policy, sort_keys=True),
                    now,
                    now,
                ),
            )
            self._db.commit()
            agent = self.get(slug)
        assert agent is not None
        return agent

    def update(self, slug: str, **changes: Any) -> Agent:
        unknown = set(changes) - set(UPDATABLE_FIELDS)
        if unknown:
            raise ConfigError(f"Unknown Agent fields: {', '.join(sorted(unknown))}")
        for required in ("name", "prompt", "greeting"):
            if required in changes:
                value = changes[required]
                if not isinstance(value, str) or not value.strip():
                    raise ConfigError(f"Agent {required} must not be empty")
        if "provider" in changes:
            value = changes["provider"]
            if not isinstance(value, str) or not value.strip():
                raise ConfigError("Agent provider must not be empty")
        if "enabled" in changes and not isinstance(changes["enabled"], bool):
            raise ConfigError("Agent enabled must be a boolean")
        if "voice" in changes:
            value = changes["voice"]
            if value is not None and not isinstance(value, str):
                raise ConfigError("Agent voice must be a string or null")
        with self._lock:
            if self.get(slug) is None:
                raise ConfigError(f"Agent {slug!r} not found")
            if not changes:
                agent = self.get(slug)
            else:
                assignments: list[str] = []
                values: list[Any] = []
                for key, value in changes.items():
                    if key == "enabled":
                        value = int(bool(value))
                    elif key == "tools_policy":
                        value = json.dumps(validate_tools_policy(value), sort_keys=True)
                    assignments.append(f"{key} = ?")
                    values.append(value)
                assignments.append("updated_at = ?")
                values.append(_now())
                values.append(slug)
                self._db.execute(
                    f"UPDATE agents SET {', '.join(assignments)} WHERE slug = ?", values
                )
                self._db.commit()
                agent = self.get(slug)
        assert agent is not None
        return agent

    def delete(self, slug: str) -> None:
        with self._lock:
            cursor = self._db.execute("DELETE FROM agents WHERE slug = ?", (slug,))
            self._db.commit()
        if cursor.rowcount == 0:
            raise ConfigError(f"Agent {slug!r} not found")


__all__ = ["Agent", "AgentStore", "validate_slug"]
