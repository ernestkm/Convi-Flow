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
TOOL_STATUSES = frozenset({"ok", "error"})
MAX_PAGE_SIZE = 500
MAX_TOOL_NAME_LENGTH = 128
MAX_TOOL_DETAIL_LENGTH = 500
MAX_TURN_TEXT_LENGTH = 2000
TURN_ROLES = frozenset({"caller", "assistant", "system"})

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
CREATE TABLE IF NOT EXISTS tool_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    call_uuid TEXT NOT NULL,
    agent_slug TEXT NOT NULL,
    tool TEXT NOT NULL,
    status TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS tool_calls_call ON tool_calls (call_uuid, id DESC);
CREATE INDEX IF NOT EXISTS tool_calls_created ON tool_calls (created_at DESC, id DESC);
CREATE TABLE IF NOT EXISTS call_turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    call_uuid TEXT NOT NULL,
    role TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS call_turns_call ON call_turns (call_uuid, id);
"""

_CALL_SELECT = """
SELECT calls.*,
       COALESCE(tools.tool_calls, 0) AS tool_calls,
       COALESCE(tools.tool_errors, 0) AS tool_errors
FROM calls
LEFT JOIN (
    SELECT call_uuid,
           COUNT(*) AS tool_calls,
           SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) AS tool_errors
    FROM tool_calls GROUP BY call_uuid
) AS tools ON tools.call_uuid = calls.call_uuid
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
    tool_calls: int = 0
    tool_errors: int = 0


@dataclass(frozen=True)
class ToolCallRecord:
    id: int
    call_uuid: str
    agent_slug: str
    tool: str
    status: str
    detail: str
    created_at: str


@dataclass(frozen=True)
class CallTurn:
    id: int
    call_uuid: str
    role: str
    text: str
    created_at: str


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
            tool_calls=row["tool_calls"],
            tool_errors=row["tool_errors"],
        )

    def get(self, call_uuid: str) -> CallRecord | None:
        call_uuid = _canonical_uuid(call_uuid)
        with self._lock:
            row = self._db.execute(
                _CALL_SELECT + "WHERE calls.call_uuid = ?", (call_uuid,)
            ).fetchone()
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
                    _CALL_SELECT + "WHERE calls.agent_slug = ? "
                    "ORDER BY calls.started_at DESC, calls.call_uuid LIMIT ? OFFSET ?",
                    (agent_slug, limit, offset),
                ).fetchall()
            else:
                rows = self._db.execute(
                    _CALL_SELECT + "ORDER BY calls.started_at DESC, calls.call_uuid LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def summary(self, agent_slug: str | None = None) -> dict[str, int]:
        with self._lock:
            if agent_slug:
                rows = self._db.execute(
                    "SELECT outcome, COUNT(*) AS total FROM calls WHERE agent_slug = ? "
                    "GROUP BY outcome ORDER BY outcome",
                    (agent_slug,),
                ).fetchall()
            else:
                rows = self._db.execute(
                    "SELECT outcome, COUNT(*) AS total FROM calls GROUP BY outcome ORDER BY outcome"
                ).fetchall()
        return {row["outcome"]: row["total"] for row in rows}

    def summary_by_agent(self) -> dict[str, dict[str, int]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT agent_slug, outcome, COUNT(*) AS total FROM calls "
                "GROUP BY agent_slug, outcome "
                "ORDER BY agent_slug COLLATE NOCASE, outcome"
            ).fetchall()
        grouped: dict[str, dict[str, int]] = {}
        for row in rows:
            grouped.setdefault(row["agent_slug"], {})[row["outcome"]] = row["total"]
        return grouped

    @staticmethod
    def _row_to_tool_call(row: sqlite3.Row) -> ToolCallRecord:
        return ToolCallRecord(
            id=row["id"],
            call_uuid=row["call_uuid"],
            agent_slug=row["agent_slug"],
            tool=row["tool"],
            status=row["status"],
            detail=row["detail"],
            created_at=row["created_at"],
        )

    def record_tool_call(
        self,
        call_uuid: str,
        *,
        agent_slug: str,
        tool: str,
        status: str,
        detail: str = "",
    ) -> ToolCallRecord:
        """Persist one bounded tool execution record for operator review."""
        call_uuid = _canonical_uuid(call_uuid)
        if not agent_slug.strip():
            raise ConfigError("agent_slug must not be empty")
        tool_name = tool.strip() if isinstance(tool, str) else ""
        if (
            not tool_name
            or len(tool_name) > MAX_TOOL_NAME_LENGTH
            or any(character.isspace() for character in tool_name)
        ):
            raise ConfigError("tool must be a single token")
        if status not in TOOL_STATUSES:
            raise ConfigError(f"status must be one of {', '.join(sorted(TOOL_STATUSES))}")
        detail_text = (detail or "")[:MAX_TOOL_DETAIL_LENGTH]
        with self._lock:
            cursor = self._db.execute(
                "INSERT INTO tool_calls (call_uuid, agent_slug, tool, status, detail, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    call_uuid,
                    agent_slug.strip(),
                    tool_name,
                    status,
                    detail_text,
                    _now(),
                ),
            )
            self._db.commit()
            row = self._db.execute(
                "SELECT * FROM tool_calls WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return self._row_to_tool_call(row)

    def list_tool_calls(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        call_uuid: str | None = None,
        tool: str | None = None,
    ) -> list[ToolCallRecord]:
        limit = max(1, min(int(limit), MAX_PAGE_SIZE))
        offset = max(0, int(offset))
        clauses: list[str] = []
        values: list[Any] = []
        if call_uuid:
            clauses.append("call_uuid = ?")
            values.append(_canonical_uuid(call_uuid))
        if tool:
            clauses.append("tool = ?")
            values.append(tool)
        where = f"WHERE {' AND '.join(clauses)} " if clauses else ""
        with self._lock:
            rows = self._db.execute(
                f"SELECT * FROM tool_calls {where}ORDER BY id DESC LIMIT ? OFFSET ?",
                (*values, limit, offset),
            ).fetchall()
        return [self._row_to_tool_call(row) for row in rows]

    def tool_call_summary(self) -> dict[str, int]:
        with self._lock:
            rows = self._db.execute(
                "SELECT status, COUNT(*) AS total FROM tool_calls GROUP BY status ORDER BY status"
            ).fetchall()
        return {row["status"]: row["total"] for row in rows}

    @staticmethod
    def _row_to_turn(row: sqlite3.Row) -> CallTurn:
        return CallTurn(
            id=row["id"],
            call_uuid=row["call_uuid"],
            role=row["role"],
            text=row["text"],
            created_at=row["created_at"],
        )

    def record_turn(self, call_uuid: str, *, role: str, text: str) -> CallTurn:
        """Persist one bounded conversation turn for operator review."""
        call_uuid = _canonical_uuid(call_uuid)
        if role not in TURN_ROLES:
            raise ConfigError(f"role must be one of {', '.join(sorted(TURN_ROLES))}")
        if not isinstance(text, str) or not text.strip():
            raise ConfigError("Turn text must not be empty")
        bounded = text.strip()[:MAX_TURN_TEXT_LENGTH]
        with self._lock:
            cursor = self._db.execute(
                "INSERT INTO call_turns (call_uuid, role, text, created_at) VALUES (?, ?, ?, ?)",
                (call_uuid, role, bounded, _now()),
            )
            self._db.commit()
            row = self._db.execute(
                "SELECT * FROM call_turns WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return self._row_to_turn(row)

    def list_turns(
        self,
        call_uuid: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[CallTurn]:
        call_uuid = _canonical_uuid(call_uuid)
        limit = max(1, min(int(limit), MAX_PAGE_SIZE))
        offset = max(0, int(offset))
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM call_turns WHERE call_uuid = ? "
                "ORDER BY id LIMIT ? OFFSET ?",
                (call_uuid, limit, offset),
            ).fetchall()
        return [self._row_to_turn(row) for row in rows]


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

    def tool_called(
        self, call_uuid: str, tool: str, status: str, detail: str = ""
    ) -> None:
        with self._lock:
            try:
                self.store.record_tool_call(
                    call_uuid,
                    agent_slug=self.agent_slug,
                    tool=tool,
                    status=status,
                    detail=detail,
                )
            except (ConfigError, sqlite3.Error) as exc:
                LOGGER.warning("Could not record tool call for %s: %s", call_uuid, exc)

    def turn_recorded(self, call_uuid: str, role: str, text: str) -> None:
        with self._lock:
            try:
                self.store.record_turn(call_uuid, role=role, text=text)
            except (ConfigError, sqlite3.Error) as exc:
                LOGGER.warning("Could not record turn for %s: %s", call_uuid, exc)


__all__ = [
    "ACTIVE",
    "CallRecord",
    "CallStore",
    "CallStoreRecorder",
    "CallTurn",
    "FINAL_OUTCOMES",
    "ToolCallRecord",
]
