"""SQLite-backed event storage for the relay."""

import json
import sqlite3
from pathlib import Path
from typing import Protocol


class EventReader(Protocol):
    """Read-only view of EventStorage. RelayServer's REQ handling only
    ever needs query() — typing its storage reference this narrowly means
    a static checker (mypy/pyright) flags any accidental call to a write
    method (add/store_replaceable/store_addressable) from connection
    handling, where writes should only ever go through write_submitter."""

    def query(self, filters: list[dict]) -> list[dict]: ...


class EventStorage:
    """Stores and queries Nostr events in a SQLite database."""

    def __init__(self, db_path: Path | str = ":memory:"):
        self._conn = sqlite3.connect(db_path)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY,
                pubkey TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                kind INTEGER NOT NULL,
                tags TEXT NOT NULL,
                content TEXT NOT NULL,
                sig TEXT NOT NULL
            )
        """)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS event_tags (
                event_id TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
                tag_name TEXT NOT NULL,
                tag_value TEXT NOT NULL
            )
        """)
        self._conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_event_tags_lookup
            ON event_tags (tag_name, tag_value)
        """)
        self._conn.commit()

    def has(self, event_id: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM events WHERE id = ?", (event_id,)
        ).fetchone()
        return row is not None

    def _insert(self, event: dict) -> None:
        self._conn.execute(
            "INSERT INTO events (id, pubkey, created_at, kind, tags, content, sig) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                event["id"],
                event["pubkey"],
                event["created_at"],
                event["kind"],
                json.dumps(event["tags"]),
                event["content"],
                event["sig"],
            ),
        )
        for tag in event["tags"]:
            if len(tag) >= 2 and len(tag[0]) == 1 and tag[0].isalpha():
                self._conn.execute(
                    "INSERT INTO event_tags (event_id, tag_name, tag_value) VALUES (?, ?, ?)",
                    (event["id"], tag[0], tag[1]),
                )

    def add(self, event: dict) -> None:
        self._insert(event)
        self._conn.commit()

    def store_replaceable(self, event: dict) -> None:
        """Store a replaceable event, keeping only the latest per pubkey+kind.

        If an existing event has a newer timestamp (or same timestamp with
        a lower id), the incoming event is discarded.
        """
        existing = self._conn.execute(
            "SELECT id, created_at FROM events WHERE pubkey = ? AND kind = ?",
            (event["pubkey"], event["kind"]),
        ).fetchone()
        if existing is not None:
            old_id, old_ts = existing
            if (event["created_at"], old_id) <= (old_ts, event["id"]):
                return
            self._conn.execute("DELETE FROM events WHERE id = ?", (old_id,))
        self._insert(event)
        self._conn.commit()

    def store_addressable(self, event: dict) -> None:
        """Store an addressable event, keeping only the latest per pubkey+kind+d tag.

        Events with no d tag are treated as having an empty d tag value,
        matching the behavior of ["d", ""].
        """
        d_tag_values = [
            tag[1] for tag in event["tags"]
            if len(tag) >= 2 and tag[0] == "d"
        ]
        d_value = d_tag_values[0] if d_tag_values else ""
        existing = self._conn.execute(
            "SELECT e.id, e.created_at FROM events e "
            "JOIN event_tags t ON e.id = t.event_id "
            "WHERE e.pubkey = ? AND e.kind = ? AND t.tag_name = 'd' AND t.tag_value = ?",
            (event["pubkey"], event["kind"], d_value),
        ).fetchone()
        if existing is not None:
            old_id, old_ts = existing
            if (event["created_at"], old_id) <= (old_ts, event["id"]):
                return
            self._conn.execute("DELETE FROM events WHERE id = ?", (old_id,))
        self._insert(event)
        if not d_tag_values:
            self._conn.execute(
                "INSERT INTO event_tags (event_id, tag_name, tag_value) VALUES (?, 'd', '')",
                (event["id"],),
            )
        self._conn.commit()

    def _row_to_event(self, row: tuple) -> dict:
        return {
            "id": row[0],
            "pubkey": row[1],
            "created_at": row[2],
            "kind": row[3],
            "tags": json.loads(row[4]),
            "content": row[5],
            "sig": row[6],
        }

    @staticmethod
    def _build_filter_query(f: dict) -> tuple[str, list]:
        """Build a WHERE clause and params for a single NIP-01 filter."""
        clauses: list[str] = []
        params: list = []

        if "ids" in f:
            placeholders = ",".join("?" for _ in f["ids"])
            clauses.append(f"id IN ({placeholders})")
            params.extend(f["ids"])
        if "authors" in f:
            placeholders = ",".join("?" for _ in f["authors"])
            clauses.append(f"pubkey IN ({placeholders})")
            params.extend(f["authors"])
        if "kinds" in f:
            placeholders = ",".join("?" for _ in f["kinds"])
            clauses.append(f"kind IN ({placeholders})")
            params.extend(f["kinds"])
        if "since" in f:
            clauses.append("created_at >= ?")
            params.append(f["since"])
        if "until" in f:
            clauses.append("created_at <= ?")
            params.append(f["until"])
        for key, values in f.items():
            if key.startswith("#") and len(key) == 2 and key[1].isalpha():
                placeholders = ",".join("?" for _ in values)
                clauses.append(
                    f"id IN (SELECT event_id FROM event_tags "
                    f"WHERE tag_name = ? AND tag_value IN ({placeholders}))"
                )
                params.append(key[1])
                params.extend(values)

        where = " AND ".join(clauses) if clauses else "1"
        sql = f"SELECT id, pubkey, created_at, kind, tags, content, sig FROM events WHERE {where}"
        sql += " ORDER BY created_at DESC, id ASC"
        if "limit" in f:
            sql += " LIMIT ?"
            params.append(f["limit"])
        return sql, params

    def query(self, filters: list[dict]) -> list[dict]:
        """Return events matching any of the given filters (OR logic)."""
        matched_ids: set[str] = set()
        matched: list[dict] = []
        for f in filters:
            sql, params = self._build_filter_query(f)
            rows = self._conn.execute(sql, params).fetchall()
            for r in rows:
                event = self._row_to_event(r)
                if event["id"] not in matched_ids:
                    matched_ids.add(event["id"])
                    matched.append(event)
        return matched

    def close(self) -> None:
        self._conn.close()
