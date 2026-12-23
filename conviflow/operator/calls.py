# Developed By Ernest Manamela
"""SQLite-backed call history for the Convi-Flow operator surface."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..errors import ConfigError

ACTIVE = "active"
FINAL_OUTCOMES = frozenset({"completed", "transferred", "abandoned", "failed", "no_response"})
DIRECTIONS = frozenset({"inbound", "outbound"})
MAX_PAGE_SIZE = 500

LOGGER = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
    call_uuid TEXT PRIMARY KEY,
    agent_slug TEXT NOT NULL,
    direction TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    duration_sec REAL NOT NULL DEFAULT 0,
    outcome TEXT NOT NULL DEFAULT 'active',
    hangup_cause TEXT,
    metadata TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS calls_started_at ON calls (started_at DESC);
CREATE INDEX IF NOT EXISTS calls_agent ON calls (agent_slug, started_at DESC);
"""


@dataclass(frozen=True)
class CallRecord:
    call_uuid: str
    agent_slug: str
    direction: str
    started_at: str
    outcome: str = ACTIVE
    ended_at: str | None = None
    duration_sec: float = 0.0
    hangup_cause: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _canonical_uuid(value: str) -> str:
    try:
        canonical = str(uuid.UUID(value))
    except (ValueError, AttributeError) as exc:
        raise ConfigError("Call UUID must be a valid UUID") from exc
    if value != canonical:
        raise ConfigError("Call UUID must be canonical lowercase")
    return canonical


def _seconds_between(start: str, end: str) -> float:
    try:
        delta = datetime.fromisoformat(end) - datetime.fromisoformat(start)
    except ValueError:
        return 0.0
    return max(0.0, delta.total_seconds())


class CallStore:
    """Persist call records in a WAL-mode SQLite database."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # The connection is shared by media call threads and the admin API;
        # serialize access so concurrent reads and writes stay consistent.
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False, timeout=5.0)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(_SCHEMA)
        self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> CallRecord:
        return CallRecord(
            call_uuid=row["call_uuid"],
            agent_slug=row["agent_slug"],
            direction=row["direction"],
            started_at=row["started_at"],
            outcome=row["outcome"],
            ended_at=row["ended_at"],
            duration_sec=row["duration_sec"],
            hangup_cause=row["hangup_cause"],
            metadata=json.loads(row["metadata"]),
        )

    def get(self, call_uuid: str) -> CallRecord | None:
        call_uuid = _canonical_uuid(call_uuid)
        with self._lock:
            row = self._db.execute("SELECT * FROM calls WHERE call_uuid = ?", (call_uuid,)).fetchone()
        return self._row_to_record(row) if row else None

    def start(
        self,
        call_uuid: str,
        *,
        agent_slug: str,
        direction: str = "inbound",
        started_at: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> CallRecord:
        call_uuid = _canonical_uuid(call_uuid)
        if not agent_slug.strip():
            raise ConfigError("agent_slug must not be empty")
        if direction not in DIRECTIONS:
            raise ConfigError(f"direction must be one of {', '.join(sorted(DIRECTIONS))}")
        with self._lock:
            if self.get(call_uuid) is not None:
                raise ConfigError(f"Call {call_uuid!r} already exists")
            self._db.execute(
                "INSERT INTO calls "
                "(call_uuid, agent_slug, direction, started_at, outcome, metadata) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    call_uuid,
                    agent_slug.strip(),
                    direction,
                    started_at or _now(),
                    ACTIVE,
                    json.dumps(metadata or {}, sort_keys=True),
                ),
            )
            self._db.commit()
            record = self.get(call_uuid)
        assert record is not None
        return record

    def finish(
        self,
        call_uuid: str,
        *,
        outcome: str,
        hangup_cause: str | None = None,
    ) -> CallRecord:
        call_uuid = _canonical_uuid(call_uuid)
        if outcome not in FINAL_OUTCOMES:
            raise ConfigError(f"outcome must be one of {', '.join(sorted(FINAL_OUTCOMES))}")
        with self._lock:
            record = self.get(call_uuid)
            if record is None:
                raise ConfigError(f"Call {call_uuid!r} not found")
            ended_at = _now()
            self._db.execute(
                "UPDATE calls SET outcome = ?, ended_at = ?, duration_sec = ?, hangup_cause = ? "
                "WHERE call_uuid = ?",
                (
                    outcome,
                    ended_at,
                    _seconds_between(record.started_at, ended_at),
                    hangup_cause,
                    call_uuid,
                ),
            )
            self._db.commit()
            finished = self.get(call_uuid)
        assert finished is not None
        return finished

    def list(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        agent_slug: str | None = None,
    ) -> list[CallRecord]:
        limit = max(1, min(int(limit), MAX_PAGE_SIZE))
        offset = max(0, int(offset))
        with self._lock:
            if agent_slug:
                rows = self._db.execute(
                    "SELECT * FROM calls WHERE agent_slug = ? "
                    "ORDER BY started_at DESC, call_uuid LIMIT ? OFFSET ?",
                    (agent_slug, limit, offset),
                ).fetchall()
            else:
                rows = self._db.execute(
                    "SELECT * FROM calls ORDER BY started_at DESC, call_uuid LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def summary(self) -> dict[str, int]:
        with self._lock:
            rows = self._db.execute(
                "SELECT outcome, COUNT(*) AS total FROM calls GROUP BY outcome ORDER BY outcome"
            ).fetchall()
        return {row["outcome"]: row["total"] for row in rows}


class CallStoreRecorder:
    """CallRecorder adapter that persists lifecycle events in a CallStore."""

    def __init__(self, store: CallStore, agent_slug: str = "default") -> None:
        self.store = store
        self.agent_slug = agent_slug
        # The recorder is shared by all media call threads; the SQLite
        # connection is not safe for concurrent use.
        self._lock = threading.Lock()

    def started(self, call_uuid: str) -> None:
        with self._lock:
            try:
                self.store.start(call_uuid, agent_slug=self.agent_slug)
            except (ConfigError, sqlite3.Error) as exc:
                LOGGER.warning("Could not record call start for %s: %s", call_uuid, exc)

    def finished(
        self, call_uuid: str, outcome: str = "completed", hangup_cause: str | None = None
    ) -> None:
        with self._lock:
            try:
                self.store.finish(call_uuid, outcome=outcome, hangup_cause=hangup_cause)
            except (ConfigError, sqlite3.Error) as exc:
                LOGGER.warning("Could not record call finish for %s: %s", call_uuid, exc)


__all__ = ["ACTIVE", "CallRecord", "CallStore", "CallStoreRecorder", "FINAL_OUTCOMES"]
