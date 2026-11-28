"""What a deck is, and the checks every deck passes before it's stored.

A deck is JSON: ``{"theme": "dark" | "light", "slides": [slide, ...]}``. A slide has an id, a
layout and the text fields that layout shows. Text is plain text, with a little Markdown in
the body fields (``- bullets``, ``1. numbers``, ``**bold**``, ``*italic*``, ```code```); it's
never HTML, and the browser renders it as text, so nothing in a deck can run.
"""

import re
import secrets

LAYOUTS = ("title", "section", "bullets", "two_column", "image", "quote")
THEMES = ("dark", "light")

# Which fields each layout shows (all fields are kept, so switching layouts loses nothing).
SHOWS = {
    "title": ("title", "subtitle"),
    "section": ("title", "subtitle"),
    "bullets": ("title", "body"),
    "two_column": ("title", "left", "right"),
    "image": ("title", "image", "caption"),
    "quote": ("quote", "attribution"),
}
LIMITS = {
    "title": 300,
    "subtitle": 600,
    "body": 6000,
    "left": 4000,
    "right": 4000,
    "caption": 600,
    "quote": 2000,
    "attribution": 300,
    "notes": 20000,
}
TEXT_FIELDS = tuple(LIMITS)
MAX_SLIDES = 300
IMAGE_SRC = re.compile(r"/images/[0-9a-f]{32}\.(?:png|jpg|gif|webp)")
_ID = re.compile(r"^[0-9a-f]{8,16}$")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class DeckError(ValueError):
    """A deck or slide that doesn't fit; the message says how to fix it."""


def new_id() -> str:
    return secrets.token_hex(5)


def clean_text(value: object, limit: int) -> str:
    text = _CONTROL.sub("", str(value or "")).replace("\r\n", "\n").replace("\r", "\n")
    return text.strip()[:limit]


def clean_slide(raw: object, strict: bool = False) -> dict:
    """A slide with only known fields, plain text within limits, and an image only if it's
    one stored here. ``strict`` raises for problems instead of dropping them (for Amy, so
    she hears why)."""
    if not isinstance(raw, dict):
        raise DeckError('A slide is an object, like {"layout": "bullets", "title": "...", ...}.')
    layout = str(raw.get("layout") or "bullets")
    if layout not in LAYOUTS:
        if strict:
            raise DeckError(f'Unknown layout "{layout}". Use one of: {", ".join(LAYOUTS)}.')
        layout = "bullets"
    sid = str(raw.get("id") or "")
    slide: dict = {"id": sid if _ID.match(sid) else new_id(), "layout": layout}
    for name in TEXT_FIELDS:
        if raw.get(name) not in (None, ""):
            slide[name] = clean_text(raw[name], LIMITS[name])
    image = str(raw.get("image") or "").strip()
    if image:
        if IMAGE_SRC.fullmatch(image):
            slide["image"] = image
        elif strict:
            raise DeckError(
                "A slide's image must be one stored in Slides; use add_image_slide to add "
                "a picture from a URL or data."
            )
    return slide


def clean_deck(raw: object) -> dict:
    if not isinstance(raw, dict):
        raw = {}
    theme = raw.get("theme") if raw.get("theme") in THEMES else "dark"
    slides = raw.get("slides") if isinstance(raw.get("slides"), list) else []
    if len(slides) > MAX_SLIDES:
        raise DeckError(f"A deck holds at most {MAX_SLIDES} slides.")
    out = [clean_slide(s) for s in slides if isinstance(s, dict)]
    seen: set[str] = set()
    for s in out:  # ids must be unique (duplicated slides from older clients get new ones)
        while s["id"] in seen:
            s["id"] = new_id()
        seen.add(s["id"])
    return {"theme": theme, "slides": out}


def empty_deck() -> dict:
    return {"theme": "dark", "slides": [{"id": new_id(), "layout": "title", "title": ""}]}


def plain_text(deck: dict) -> str:
    """Every slide's words, for search and previews."""
    parts = []
    for s in deck.get("slides", []):
        parts += [s.get(f, "") for f in TEXT_FIELDS if f != "notes"]
    return re.sub(r"\s+", " ", " ".join(p for p in parts if p)).strip()


def image_names(deck: dict) -> set[str]:
    return {s["image"].rsplit("/", 1)[-1] for s in deck.get("slides", []) if s.get("image")}


# ---- the little Markdown slide bodies use ----

_LIST = re.compile(r"^(\s*)([-*+•]|\d+[.)])\s+(.*)$")
_INLINE = re.compile(r"(\*\*[^*]+\*\*|__[^_]+__|\*[^*\s][^*]*\*|_[^_\s][^_]*_|`[^`]+`)")


def lines(text: str) -> list[dict]:
    """Body text as paragraphs: {"kind": "bullet" | "number" | "text", "level", "text"}."""
    out = []
    for raw in (text or "").split("\n"):
        if not raw.strip():
            continue
        m = _LIST.match(raw)
        if m:
            level = min(len(m[1].replace("\t", "  ")) // 2, 3)
            kind = "number" if m[2][0].isdigit() else "bullet"
            out.append({"kind": kind, "level": level, "text": m[3].strip()})
        else:
            out.append({"kind": "text", "level": 0, "text": raw.strip()})
    return out


def runs(text: str) -> list[tuple[str, str]]:
    """Inline text as (style, text) pieces: style is "", "bold", "italic" or "code"."""
    out: list[tuple[str, str]] = []
    for part in _INLINE.split(text):
        if not part:
            continue
        if part.startswith(("**", "__")) and len(part) > 4:
            out.append(("bold", part[2:-2]))
        elif part.startswith("`"):
            out.append(("code", part[1:-1]))
        elif part[0] in "*_" and part[-1] == part[0] and len(part) > 2:
            out.append(("italic", part[1:-1]))
        else:
            out.append(("", part))
    return out


def as_text(text: str) -> str:
    """Body Markdown as readable plain text (markers removed)."""
    return "\n".join(
        "  " * ln["level"] + ("- " if ln["kind"] == "bullet" else "")
        + "".join(t for _, t in runs(ln["text"]))
        for ln in lines(text)
    )  # fmt: skip


def outline(title: str, deck: dict) -> str:
    """The deck as Amy reads it: numbered slides with their layout, words and notes."""
    slides = deck.get("slides", [])
    head = (
        f"Theme: {deck.get('theme', 'dark')} · {len(slides)} slide{'s' if len(slides) != 1 else ''}"
    )
    out = [head]
    for i, s in enumerate(slides, 1):
        out.append(f"\n## Slide {i} ({s['layout']})")
        for name in ("title", "subtitle", "quote", "attribution", "caption"):
            if s.get(name):
                out.append(f"{name.capitalize()}: {s[name]}")
        if s.get("image"):
            out.append(f"Image: {s['image']}")
        for name in ("body", "left", "right"):
            if s.get(name):
                label = {"body": "Body", "left": "Left column", "right": "Right column"}[name]
                out.append(f"{label}:\n{s[name]}")
        hidden = [f for f in TEXT_FIELDS if s.get(f) and f not in SHOWS[s["layout"]]]
        hidden = [f for f in hidden if f != "notes"]
        if hidden:
            out.append(f"(Kept but not shown in this layout: {', '.join(hidden)})")
        if s.get("notes"):
            out.append(f"Notes: {s['notes']}")
    return "\n".join(out)
