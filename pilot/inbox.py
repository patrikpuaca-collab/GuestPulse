"""SQLite inbox for the connected synthetic preview."""
from contextlib import closing
import datetime as dt
import hashlib
import os
from pathlib import Path
import sqlite3
import uuid


ROOT = Path(__file__).resolve().parents[1]
STATUSES = ("open", "in_progress", "resolved")


def utc_now():
    return dt.datetime.now(dt.timezone.utc)


class DemoStore:
    def __init__(self, directory, *, persistent=False, capacity=1000):
        directory = Path(directory).expanduser().resolve()
        if directory.is_relative_to(ROOT):
            raise ValueError("Inbox directory must be outside the repository")
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name == "posix" and directory.stat().st_mode & 0o077:
            raise ValueError("Use a private inbox directory (POSIX mode 0700)")
        self.path = directory / "inbox.sqlite3"
        self.storage_mode = "persistent" if persistent else "temporary"
        self.capacity = capacity
        try:
            os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            pass
        if self.path.is_symlink() or not self.path.is_file():
            raise ValueError("Use a regular inbox file")
        if os.name == "posix" and self.path.stat().st_mode & 0o077:
            raise ValueError("Use a private inbox file (POSIX mode 0600)")
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS demo_feedback (
                    id TEXT PRIMARY KEY NOT NULL,
                    property_id TEXT NOT NULL,
                    event_key BLOB NOT NULL,
                    received_at TEXT NOT NULL,
                    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
                    language TEXT NOT NULL CHECK (language IN ('en','hr','de','it','es','ja')),
                    eligible INTEGER NOT NULL CHECK (eligible IN (0,1)),
                    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','resolved')),
                    revision INTEGER NOT NULL DEFAULT 0 CHECK (revision >= 0),
                    updated_at TEXT,
                    updated_by TEXT,
                    UNIQUE (property_id, event_key)
                );
                CREATE INDEX IF NOT EXISTS demo_feedback_property_date
                    ON demo_feedback (property_id, received_at DESC);
            """)

    def connect(self):
        db = sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=3)
        db.row_factory = sqlite3.Row
        return db

    def accept(self, event):
        prop = event["property_id"]
        event_key = hashlib.sha256((prop + ":" + event["event_id"]).encode()).digest()
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM demo_feedback WHERE property_id=? AND event_key=?",
                          (prop, event_key)).fetchone():
                return "linked_duplicate"
            if db.execute("SELECT count(*) FROM demo_feedback").fetchone()[0] >= self.capacity:
                return "full"
            db.execute("""INSERT INTO demo_feedback
                (id, property_id, event_key, received_at, rating, language, eligible)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (uuid.uuid4().hex, prop, event_key, utc_now().isoformat(timespec="seconds"),
                 event["rating"], event["language"], event["review_invite_consent"]))
        return "linked_demo"

    def analytics(self, prop, start, end):
        with closing(self.connect()) as db:
            grouped = db.execute("""SELECT substr(received_at, 1, 10) AS day, rating,
                eligible, count(*) AS count FROM demo_feedback
                WHERE property_id=? AND received_at>=? AND received_at<?
                GROUP BY day, rating, eligible ORDER BY day, rating, eligible""",
                (prop, start.isoformat(), end.isoformat())).fetchall()
        return [
            dict(property_id=prop, day=row["day"], rating=row["rating"],
                 sentiment="unhappy" if row["rating"] <= 2 else "happy" if row["rating"] >= 4 else "neutral",
                 urgent=False, escalated=row["rating"] <= 2, eligible=bool(row["eligible"]), count=row["count"])
            for row in grouped
        ]

    def entries(self, prop):
        with closing(self.connect()) as db:
            rows = db.execute("""SELECT id, property_id, received_at, rating, language,
                status, revision, updated_at, updated_by FROM demo_feedback
                WHERE property_id=? ORDER BY received_at DESC, rowid DESC""", (prop,)).fetchall()
        return [dict(row) for row in rows]

    def update_status(self, prop, item_id, revision, status, username):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("""SELECT status, revision FROM demo_feedback
                WHERE property_id=? AND id=?""", (prop, item_id)).fetchone()
            if current is None:
                return "missing"
            if current["revision"] != revision:
                return "conflict"
            if current["status"] != status:
                db.execute("""UPDATE demo_feedback
                    SET status=?, revision=revision+1, updated_at=?, updated_by=?
                    WHERE property_id=? AND id=?""",
                    (status, utc_now().isoformat(timespec="seconds"), username, prop, item_id))
        return "saved"
