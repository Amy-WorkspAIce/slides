"""Deck operations shared by the web API and Amy's tools: storage plus change events."""

import asyncio
from collections import defaultdict

from app import deck as decks_model
from app.db import Database

ALL = "*"


class Events:
    """Change notices for open editors and deck lists (server-sent events)."""

    def __init__(self):
        self.queues: dict[str, set[asyncio.Queue]] = defaultdict(set)

    def publish(self, deck_id: str, event: dict) -> None:
        for channel in (deck_id, ALL):
            for q in list(self.queues.get(channel, ())):
                if not q.full():
                    q.put_nowait({"deck": deck_id, **event})

    def publish_deck_only(self, deck_id: str, event: dict) -> None:
        """An event for the deck's own followers only (not the deck list): presenting moves."""
        for q in list(self.queues.get(deck_id, ())):
            if not q.full():
                q.put_nowait({"deck": deck_id, **event})

    def subscribe(self, channel: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self.queues[channel].add(q)
        return q

    def unsubscribe(self, channel: str, q: asyncio.Queue) -> None:
        self.queues[channel].discard(q)
        if not self.queues[channel]:
            self.queues.pop(channel, None)


class Decks:
    def __init__(self, db: Database, events: Events):
        self.db = db
        self.events = events

    def _changed(self, row: dict, kind: str = "changed") -> None:
        self.events.publish(
            row["id"],
            {"type": kind, "version": row.get("version"), "by": row.get("updated_by", "you")},
        )

    def create(
        self, title: str, deck: dict | None = None, author: str = "you", note: str = ""
    ) -> dict:
        deck = decks_model.clean_deck(deck) if deck else decks_model.empty_deck()
        row = self.db.create(
            title.strip() or "Untitled", deck, decks_model.plain_text(deck), author, note
        )
        self._changed(row, "created")
        return row

    def save(self, deck_id: str, **fields) -> dict:
        """Change a deck (see Database.save); raises KeyError, Conflict or DeckError."""
        if fields.get("deck") is not None:
            fields["deck"] = decks_model.clean_deck(fields["deck"])
            fields["text"] = decks_model.plain_text(fields["deck"])
        if fields.get("title") is not None:
            fields["title"] = fields["title"].strip() or "Untitled"
        row = self.db.save(deck_id, **fields)
        self._changed(row)
        return row

    def trash(self, deck_id: str) -> bool:
        if self.db.trash(deck_id):
            self.events.publish(deck_id, {"type": "deleted"})
            return True
        return False

    def untrash(self, deck_id: str) -> bool:
        if self.db.untrash(deck_id):
            self.events.publish(deck_id, {"type": "created"})
            return True
        return False

    def find(self, ref: str) -> dict | None:
        """A deck by id, or by title (exact, then a unique partial match)."""
        ref = ref.strip()
        if not ref:
            return None
        row = self.db.get(ref)
        if row:
            return row
        wanted = ref.lower().strip("\"'“”")
        rows = self.db.list_decks()
        exact = [d for d in rows if d["title"].lower() == wanted]
        partial = [d for d in rows if wanted in d["title"].lower()]
        match = exact[:1] or (partial if len(partial) == 1 else [])
        return self.db.get(match[0]["id"]) if match else None
