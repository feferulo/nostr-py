"""SQLite-backed event storage for the relay."""

import json
import sqlite3
from pathlib import Path



class EventStorage:
    """Stores and queries Nostr events in a SQLite database."""

    def __init__(self, db_path: Path | str = ":memory:"):
        self._conn = sqlite3.connect(db_path)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY,
                pubkey TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                kind INTEGER NOT NULL,
                tags TEXT NOT NULL,
                content TEXT NOT NULL,
                sig TEXT NOT NULL,
                d_tag TEXT NOT NULL DEFAULT ''
            )
        """)
        self._conn.commit()

    def has(self, event_id: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM events WHERE id = ?", (event_id,)
        ).fetchone()
        return row is not None

    @staticmethod
    def _extract_d_tag(event: dict) -> str:
        for tag in event["tags"]:
            if len(tag) >= 2 and tag[0] == "d":
                return tag[1]
        return ""

    def add(self, event: dict) -> None:
        self._conn.execute(
            "INSERT INTO events (id, pubkey, created_at, kind, tags, content, sig, d_tag) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                event["id"],
                event["pubkey"],
                event["created_at"],
                event["kind"],
                json.dumps(event["tags"]),
                event["content"],
                event["sig"],
                self._extract_d_tag(event),
            ),
        )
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
        self.add(event)

    def store_addressable(self, event: dict) -> None:
        """Store an addressable event, keeping only the latest per pubkey+kind+d tag."""
        d_tag = self._extract_d_tag(event)
        existing = self._conn.execute(
            "SELECT id, created_at FROM events WHERE pubkey = ? AND kind = ? AND d_tag = ?",
            (event["pubkey"], event["kind"], d_tag),
        ).fetchone()
        if existing is not None:
            old_id, old_ts = existing
            if (event["created_at"], old_id) <= (old_ts, event["id"]):
                return
            self._conn.execute("DELETE FROM events WHERE id = ?", (old_id,))
        self.add(event)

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

        where = " AND ".join(clauses) if clauses else "1"
        sql = f"SELECT id, pubkey, created_at, kind, tags, content, sig FROM events WHERE {where}"
        sql += " ORDER BY created_at DESC, id ASC"
        if "limit" in f:
            sql += " LIMIT ?"
            params.append(f["limit"])
        return sql, params

    @staticmethod
    def _matches_tag_filters(event: dict, f: dict) -> bool:
        for key, values in f.items():
            if key.startswith("#") and len(key) == 2 and key[1].isalpha():
                tag_letter = key[1]
                event_tag_values = {
                    tag[1] for tag in event["tags"]
                    if len(tag) >= 2 and tag[0] == tag_letter
                }
                if not event_tag_values.intersection(values):
                    return False
        return True

    def query(self, filters: list[dict]) -> list[dict]:
        """Return events matching any of the given filters (OR logic)."""
        matched_ids: set[str] = set()
        matched: list[dict] = []
        has_tag_filters = any(
            key.startswith("#") and len(key) == 2 and key[1].isalpha()
            for f in filters for key in f
        )
        for f in filters:
            sql, params = self._build_filter_query(f)
            rows = self._conn.execute(sql, params).fetchall()
            hits = [self._row_to_event(r) for r in rows]
            if has_tag_filters:
                hits = [e for e in hits if self._matches_tag_filters(e, f)]
            for e in hits:
                if e["id"] not in matched_ids:
                    matched_ids.add(e["id"])
                    matched.append(e)
        return matched

    def close(self) -> None:
        self._conn.close()
