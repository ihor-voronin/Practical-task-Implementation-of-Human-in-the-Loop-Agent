"""SQLite storage of the admin service."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from parking_bot.approval.application.ports import RequestNotFoundError
from parking_bot.approval.domain import ApprovalRequest
from parking_bot.approval.domain.request import FINAL_STATUSES

SCHEMA = """
CREATE TABLE IF NOT EXISTS approval_requests (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    -- UNIQUE: a retry must not create a second request
    reservation_id INTEGER NOT NULL UNIQUE,
    message        TEXT NOT NULL,
    details        TEXT NOT NULL DEFAULT '{}',
    status         TEXT NOT NULL DEFAULT 'pending'
                   CHECK (status IN ('pending', 'replied', 'approved', 'refused')),
    admin_reply    TEXT,
    agent_note     TEXT,
    comment        TEXT,
    decided_by     TEXT,
    created_at     TEXT NOT NULL,
    decided_at     TEXT
);
"""


def connect(path: Path | str) -> sqlite3.Connection:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _to_request(row: sqlite3.Row) -> ApprovalRequest:
    data = dict(row)
    data["details"] = json.loads(data["details"])
    data["created_at"] = datetime.fromisoformat(data["created_at"])
    if data["decided_at"]:
        data["decided_at"] = datetime.fromisoformat(data["decided_at"])
    return ApprovalRequest(**data)


def _same_booking(old: dict[str, str], new: dict[str, str]) -> bool:
    return all(old.get(key) == new.get(key) for key in ("customer", "car_number", "period"))


class SqliteRequestRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        # the API serves requests from a thread pool
        self._lock = threading.RLock()

    def add(
        self, reservation_id: int, message: str, details: dict[str, str]
    ) -> tuple[ApprovalRequest, bool]:
        """Returns (request, created)."""
        with self._lock:
            old = self._conn.execute(
                "SELECT status, details FROM approval_requests WHERE reservation_id = ?",
                (reservation_id,),
            ).fetchone()
            if old and (
                old["status"] in FINAL_STATUSES
                or not _same_booking(json.loads(old["details"]), details)
            ):
                # the bot only sends pending reservations, so this one is left over
                # from an earlier parking.db where the number was already used
                self._conn.execute(
                    "DELETE FROM approval_requests WHERE reservation_id = ?", (reservation_id,)
                )
            cursor = self._conn.execute(
                "INSERT OR IGNORE INTO approval_requests "
                "(reservation_id, message, details, created_at) VALUES (?, ?, ?, ?)",
                (
                    reservation_id,
                    message,
                    json.dumps(details),
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            row = self._conn.execute(
                "SELECT * FROM approval_requests WHERE reservation_id = ?", (reservation_id,)
            ).fetchone()
            return _to_request(row), cursor.rowcount == 1

    def get(self, request_id: int) -> ApprovalRequest:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM approval_requests WHERE id = ?", (request_id,)
            ).fetchone()
        if row is None:
            raise RequestNotFoundError(request_id)
        return _to_request(row)

    def list(self, status: str | None = None) -> list[ApprovalRequest]:
        query = "SELECT * FROM approval_requests"
        params: tuple = ()
        if status:
            query += " WHERE status = ?"
            params = (status,)
        with self._lock:
            rows = self._conn.execute(query + " ORDER BY id", params).fetchall()
        return [_to_request(row) for row in rows]

    def update(self, request_id: int, change: Callable[[ApprovalRequest], None]) -> ApprovalRequest:
        """Apply change() to the stored request and save it."""
        with self._lock:
            request = self.get(request_id)
            change(request)
            self._conn.execute(
                "UPDATE approval_requests SET status = ?, admin_reply = ?, agent_note = ?, "
                "comment = ?, decided_by = ?, decided_at = ? WHERE id = ?",
                (
                    request.status,
                    request.admin_reply,
                    request.agent_note,
                    request.comment,
                    request.decided_by,
                    request.decided_at.isoformat(timespec="seconds")
                    if request.decided_at
                    else None,
                    request.id,
                ),
            )
            return request
