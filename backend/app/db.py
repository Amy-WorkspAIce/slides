"""SQLite storage: decks and their revisions.

A deck's content is JSON (see app.deck). Every change is kept as a revision: Amy's edits and
restores always add one; the editor's autosaves update the latest revision while the same
person keeps working, and start a new one after a pause, so history stays readable without
losing anything worth going back to.
"""

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS decks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    content TEXT NOT NULL DEFAULT '{}',  -- the deck as JSON
    text TEXT NOT NULL DEFAULT '',  -- plain text, for search and previews
    slides INTEGER NOT NULL DEFAULT 0,
    version INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    updated_by TEXT NOT NULL DEFAULT 'you',
    deleted_at REAL
);
CREATE INDEX IF NOT EXISTS decks_by_update ON decks(deleted_at, updated_at);
CREATE TABLE IF NOT EXISTS revisions (
    id TEXT PRIMARY KEY,
    deck_id TEXT NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    author TEXT NOT NULL,  -- you, amy, restore
    note TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS revisions_by_deck ON revisions(deck_id, created_at);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

# The editor's saves update the latest revision while the same author keeps going.
COALESCE_SECONDS = 10 * 60
# Revisions kept per deck (the oldest go first).
MAX_REVISIONS = 200

SUMMARY = (
    "id, title, substr(text, 1, 200) AS preview, slides, version, created_at, updated_at, "
    "updated_by, deleted_at"
)


def new_id() -> str:
    return uuid.uuid4().hex[:12]


class Conflict(Exception):
    """The deck changed since the version the caller started from."""

    def __init__(self, current: dict):
        super().__init__("The deck changed since you opened it")
        self.current = current


def _full(row) -> dict:
    """A deck row with its content parsed (``deck``) and the search text left out."""
    out = dict(row)
    out["deck"] = json.loads(out.pop("content") or "{}")
    out.pop("text", None)
    return out


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    # ---- decks ----

    def all_ids(self) -> list[str]:
        with self.connect() as db:
            return [r[0] for r in db.execute("SELECT id FROM decks").fetchall()]

    def list_decks(self, trash: bool = False, limit: int = 500) -> list[dict]:
        where = "deleted_at IS NOT NULL" if trash else "deleted_at IS NULL"
        with self.connect() as db:
            sql = f"SELECT {SUMMARY} FROM decks WHERE {where} ORDER BY updated_at DESC LIMIT ?"
            rows = db.execute(sql, (limit,)).fetchall()
        return [dict(r) for r in rows]

    def first_slides(self, ids: list[str]) -> dict[str, dict]:
        """Each deck's theme and first slide, for thumbnails in the list."""
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        with self.connect() as db:
            rows = db.execute(
                f"SELECT id, content FROM decks WHERE id IN ({marks})", ids
            ).fetchall()
        out = {}
        for r in rows:
            deck = json.loads(r["content"] or "{}")
            slides = deck.get("slides") or []
            out[r["id"]] = {
                "theme": deck.get("theme", "dark"),
                "slide": slides[0] if slides else None,
            }
        return out

    def get(self, deck_id: str, deleted: bool = False) -> dict | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM decks WHERE id = ?", (deck_id,)).fetchone()
        if row is None or (row["deleted_at"] is not None and not deleted):
            return None
        return _full(row)

    def search(self, query: str, limit: int = 20) -> list[dict]:
        """Decks whose title or text contains every word of the query, titles first."""
        words = [w for w in query.lower().split() if w][:8]
        if not words:
            return self.list_decks(limit=limit)
        clauses = " AND ".join(["(lower(title) LIKE ? OR lower(text) LIKE ?)"] * len(words))
        params: list = []
        for w in words:
            params += [f"%{w}%", f"%{w}%"]
        with self.connect() as db:
            sql = (
                "SELECT id, title, text, slides, version, created_at, updated_at, updated_by "
                f"FROM decks WHERE deleted_at IS NULL AND {clauses} "
                "ORDER BY (lower(title) LIKE ?) DESC, updated_at DESC LIMIT ?"
            )
            rows = db.execute(sql, (*params, f"%{words[0]}%", limit)).fetchall()
        return [dict(r) for r in rows]

    def create(
        self, title: str, deck: dict, text: str, author: str = "you", note: str = ""
    ) -> dict:
        now = time.time()
        row = {
            "id": new_id(),
            "title": title,
            "content": json.dumps(deck),
            "text": text,
            "slides": len(deck.get("slides", [])),
            "version": 1,
            "created_at": now,
            "updated_at": now,
            "updated_by": author,
            "deleted_at": None,
        }
        with self.connect() as db:
            db.execute(
                "INSERT INTO decks VALUES (:id, :title, :content, :text, :slides, :version, "
                ":created_at, :updated_at, :updated_by, :deleted_at)",
                row,
            )
            self._add_revision(db, row, author, note, now)
        return _full(row)

    def save(
        self,
        deck_id: str,
        *,
        title: str | None = None,
        deck: dict | None = None,
        text: str | None = None,
        author: str = "you",
        note: str = "",
        base_version: int | None = None,
        new_revision: bool = False,
    ) -> dict:
        """Change a deck. With ``base_version``, refuse (Conflict) if it moved on since.
        Raises KeyError if there's no such deck."""
        now = time.time()
        with self.connect() as db:
            found = db.execute(
                "SELECT * FROM decks WHERE id = ? AND deleted_at IS NULL", (deck_id,)
            ).fetchone()
            if found is None:
                raise KeyError(deck_id)
            row = dict(found)
            if base_version is not None and base_version != row["version"]:
                raise Conflict(_full(found))
            if title is not None:
                row["title"] = title
            if deck is not None:
                row["content"] = json.dumps(deck)
                row["slides"] = len(deck.get("slides", []))
                row["text"] = text if text is not None else row["text"]
            row |= {"version": row["version"] + 1, "updated_at": now, "updated_by": author}
            db.execute(
                "UPDATE decks SET title = ?, content = ?, text = ?, slides = ?, version = ?, updated_at = ?, updated_by = ? WHERE id = ?",
                (
                    row["title"],
                    row["content"],
                    row["text"],
                    row["slides"],
                    row["version"],
                    now,
                    author,
                    deck_id,
                ),
            )
            last = db.execute(
                "SELECT * FROM revisions WHERE deck_id = ? ORDER BY created_at DESC LIMIT 1",
                (deck_id,),
            ).fetchone()
            if (
                not new_revision
                and last is not None
                and last["author"] == author
                and author == "you"
                and now - last["created_at"] < COALESCE_SECONDS
            ):
                db.execute(
                    "UPDATE revisions SET version = ?, title = ?, content = ?, updated_at = ? WHERE id = ?",
                    (row["version"], row["title"], row["content"], now, last["id"]),
                )
            else:
                self._add_revision(db, row, author, note, now)
        return _full(row)

    def _add_revision(self, db, row: dict, author: str, note: str, now: float) -> None:
        db.execute(
            "INSERT INTO revisions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (new_id(), row["id"], row["version"], row["title"], row["content"], author, note[:300],
             now, now),
        )  # fmt: skip
        db.execute(
            "DELETE FROM revisions WHERE deck_id = ? AND id NOT IN (SELECT id FROM revisions "
            "WHERE deck_id = ? ORDER BY created_at DESC LIMIT ?)",
            (row["id"], row["id"], MAX_REVISIONS),
        )

    def trash(self, deck_id: str) -> bool:
        with self.connect() as db:
            cur = db.execute(
                "UPDATE decks SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL",
                (time.time(), deck_id),
            )
        return cur.rowcount > 0

    def untrash(self, deck_id: str) -> bool:
        with self.connect() as db:
            cur = db.execute(
                "UPDATE decks SET deleted_at = NULL WHERE id = ? AND deleted_at IS NOT NULL",
                (deck_id,),
            )
        return cur.rowcount > 0

    def purge(self, deck_id: str) -> bool:
        with self.connect() as db:
            cur = db.execute(
                "DELETE FROM decks WHERE id = ? AND deleted_at IS NOT NULL", (deck_id,)
            )
        return cur.rowcount > 0

    def purge_older_than(self, seconds: float) -> int:
        with self.connect() as db:
            cur = db.execute(
                "DELETE FROM decks WHERE deleted_at IS NOT NULL AND deleted_at < ?",
                (time.time() - seconds,),
            )
        return cur.rowcount

    def image_names(self) -> set[str]:
        """Every stored image any deck or revision (trash included) points to."""
        from amy_common.images import names_in

        found: set[str] = set()
        with self.connect() as db:
            for table in ("decks", "revisions"):
                sql = f"SELECT content FROM {table} WHERE content LIKE '%/images/%'"
                for (content,) in db.execute(sql):
                    found |= names_in(content)
        return found

    # ---- settings ----

    def setting(self, key: str, default: str = "") -> str:
        with self.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.connect() as db:
            db.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    # ---- revisions ----

    def revisions(self, deck_id: str) -> list[dict]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT id, version, title, author, note, created_at, updated_at FROM revisions "
                "WHERE deck_id = ? ORDER BY created_at DESC",
                (deck_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def revision(self, deck_id: str, rev_id: str) -> dict | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM revisions WHERE deck_id = ? AND id = ?", (deck_id, rev_id)
            ).fetchone()
        if row is None:
            return None
        out = dict(row)
        out["deck"] = json.loads(out.pop("content") or "{}")
        return out
