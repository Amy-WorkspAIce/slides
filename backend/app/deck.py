"""What a deck is, and the checks every deck passes before it's stored.

A deck is JSON: ``{"theme": "dark" | "light", "slides": [slide, ...]}``. A slide has an id, a
layout and the text fields that layout shows. Text is plain text, with a little Markdown in
the body fields (``- bullets``, ``1. numbers``, ``**bold**``, ``*italic*``, ```code```); it's
never HTML, and the browser renders it as text, so nothing in a deck can run.

The ``free`` layout has no fields: it holds positioned ``elements`` (text boxes, images and
shapes) in the 1280 x 720 slide space. Any layout slide converts to one (``to_free``), placing
its fields exactly where the layout drew them, so nothing moves when you start arranging.
"""

import re
import secrets

LAYOUTS = ("title", "section", "bullets", "two_column", "image", "quote", "free")
THEMES = ("dark", "light")

# Which fields each layout shows (all fields are kept, so switching layouts loses nothing).
SHOWS = {
    "title": ("title", "subtitle"),
    "section": ("title", "subtitle"),
    "bullets": ("title", "body"),
    "two_column": ("title", "left", "right"),
    "image": ("title", "image", "caption"),
    "quote": ("quote", "attribution"),
    "free": (),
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


# The slide is 1280 x 720 px (96 per inch: 13.333 x 7.5 in). Where each layout draws its fields:
# x, y, w, h and the font size in px. Mirrored in the frontend's slide styles; the .pptx export
# and the free-layout conversion use these.
W, H = 1280, 720
GEOMETRY = {
    "title": {"title": (80, 220, 1120, 170, 64), "subtitle": (80, 410, 1120, 110, 28)},
    "section": {"title": (80, 270, 1120, 140, 56), "subtitle": (80, 420, 1120, 90, 26)},
    "bullets": {"title": (80, 50, 1120, 100, 42), "body": (80, 180, 1120, 490, 28)},
    "two_column": {
        "title": (80, 50, 1120, 100, 42),
        "left": (80, 180, 540, 490, 26),
        "right": (660, 180, 540, 490, 26),
    },
    "image": {
        "title": (80, 40, 1120, 90, 38),
        "image": (80, 150, 1120, 480, 0),
        "caption": (80, 640, 1120, 50, 20),
    },
    "quote": {"quote": (140, 170, 1000, 330, 40), "attribution": (140, 520, 1000, 60, 24)},
}

# Positioned elements (the free layout).
KINDS = ("text", "image", "shape")
SHAPES = ("rect", "ellipse")
COLORS = ("ink", "muted", "accent", "accent2")
FILLS = ("none", "accent", "accent2", "muted", "ink", "surface")
ALIGNS = ("left", "center", "right")
VALIGNS = ("top", "middle", "bottom")
MAX_ELEMENTS = 100
ELEMENT_TEXT = 6000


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
    if layout == "free":
        # A free slide is its elements (and notes); layout fields would only go stale.
        slide = {
            "id": slide["id"],
            "layout": "free",
            **({"notes": slide["notes"]} if "notes" in slide else {}),
        }
        items = raw.get("elements") or []
        if not isinstance(items, list):
            raise DeckError("elements must be a list.")
        if len(items) > MAX_ELEMENTS:
            if strict:
                raise DeckError(f"A slide holds at most {MAX_ELEMENTS} elements.")
            items = items[:MAX_ELEMENTS]
        elements, seen = [], set()
        for item in items:
            try:
                el = clean_element(item, strict)
            except DeckError:
                if strict:
                    raise
                continue
            while el["id"] in seen:
                el["id"] = new_id()
            seen.add(el["id"])
            elements.append(el)
        # Stacking order is list order; z is kept in step so it reads naturally.
        elements.sort(key=lambda e: e["z"])
        for i, el in enumerate(elements):
            el["z"] = i
        slide["elements"] = elements
    return slide


def _num(v, low: float, high: float, default: float) -> float:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return default
    if n != n:  # NaN
        return default
    return round(max(low, min(high, n)), 1)


def clean_element(raw: object, strict: bool = False) -> dict:
    """One positioned element: geometry in slide px, a known kind, text within limits, an
    image only if it's stored here, and a style of known values."""
    if not isinstance(raw, dict):
        raise DeckError('An element is an object, like {"kind": "text", "x": 80, "y": 60, ...}.')
    kind = raw.get("kind")
    if kind not in KINDS:
        raise DeckError(f'Unknown element kind "{kind}". Use one of: {", ".join(KINDS)}.')
    eid = str(raw.get("id") or "")
    el: dict = {
        "id": eid if _ID.match(eid) else new_id(),
        "kind": kind,
        "x": _num(raw.get("x"), -W, 2 * W, 80),
        "y": _num(raw.get("y"), -H, 2 * H, 80),
        "w": _num(raw.get("w"), 4, 2 * W, 400),
        "h": _num(raw.get("h"), 4, 2 * H, 120),
        "z": int(_num(raw.get("z"), -1000, 1000, 0)),
    }
    text = clean_text(raw.get("text"), ELEMENT_TEXT)
    if text and kind in ("text", "shape"):
        el["text"] = text
    if kind == "image":
        src = str(raw.get("src") or "").strip()
        if not IMAGE_SRC.fullmatch(src):
            raise DeckError(
                "An image element needs src: an image stored in Slides (upload it, or use "
                "add_image_slide for a picture from a URL)."
            )
        el["src"] = src
    if kind == "shape":
        el["shape"] = raw.get("shape") if raw.get("shape") in SHAPES else "rect"
    st = raw.get("style") if isinstance(raw.get("style"), dict) else {}
    style: dict = {}
    if kind != "image":
        style["size"] = int(_num(st.get("size"), 8, 200, 28))
        for flag in ("bold", "italic"):
            if st.get(flag):
                style[flag] = True
        style["align"] = st.get("align") if st.get("align") in ALIGNS else "left"
        style["valign"] = st.get("valign") if st.get("valign") in VALIGNS else "top"
        style["color"] = st.get("color") if st.get("color") in COLORS else "ink"
    if kind == "shape":
        style["fill"] = st.get("fill") if st.get("fill") in FILLS else "accent"
    el["style"] = style
    return el


def element_text(slide: dict) -> str:
    """The words on a free slide, in reading order (top to bottom, left to right)."""
    els = sorted(slide.get("elements") or [], key=lambda e: (e["y"], e["x"]))
    return "\n".join(e["text"] for e in els if e.get("text"))


def slide_label(slide: dict) -> str:
    """A short name for a slide: its title, or the first words on it."""
    if slide.get("layout") == "free":
        first = element_text(slide).split("\n", 1)[0]
        return first[:60]
    return (slide.get("title") or slide.get("quote") or "")[:60]


def _box(layout: str, name: str) -> dict:
    x, y, w, h, size = GEOMETRY[layout][name]
    return {"x": x, "y": y, "w": w, "h": h, "size": size}


def _text_el(box: dict, text: str, **style) -> dict:
    return {"id": new_id(), "kind": "text", "x": box["x"], "y": box["y"], "w": box["w"],
            "h": box["h"], "text": text, "style": {"size": box["size"], **style}}  # fmt: skip


def _bar(x: float, y: float, w: float, h: float) -> dict:
    return {"id": new_id(), "kind": "shape", "shape": "rect", "x": x, "y": y, "w": w, "h": h,
            "style": {"fill": "accent"}}  # fmt: skip


def to_free(slide: dict) -> dict:
    """A layout slide as positioned elements, placed exactly where the layout draws them (the
    accent bars become shapes). Free slides come back unchanged."""
    slide = clean_slide(slide)
    layout = slide["layout"]
    if layout == "free":
        return slide
    els: list[dict] = []
    get = slide.get
    if layout in ("title", "section"):
        center = layout == "title"
        els.append(_bar((W - 120) / 2, 196, 120, 6) if center else _bar(80, 250, 120, 6))
        if get("title"):
            els.append(_text_el(_box(layout, "title"), get("title"), bold=True,
                                align="center" if center else "left",
                                valign="bottom" if center else "top"))  # fmt: skip
        if get("subtitle"):
            els.append(_text_el(_box(layout, "subtitle"), get("subtitle"), color="muted",
                                align="center" if center else "left"))  # fmt: skip
    elif layout in ("bullets", "two_column"):
        if get("title"):
            els.append(_text_el(_box(layout, "title"), get("title"), bold=True, valign="bottom"))
        els.append(_bar(80, 158, 80, 4))
        for name in ("body",) if layout == "bullets" else ("left", "right"):
            if get(name):
                els.append(_text_el(_box(layout, name), get(name)))
    elif layout == "image":
        has_title = bool(get("title"))
        if has_title:
            els.append(_text_el(_box("image", "title"), get("title"), bold=True, valign="bottom"))
        if get("image"):
            b = _box("image", "image") if has_title else {"x": 80, "y": 50, "w": 1120, "h": 580}
            els.append({"id": new_id(), "kind": "image", "src": get("image"), "x": b["x"],
                        "y": b["y"], "w": b["w"], "h": b["h"]})  # fmt: skip
        if get("caption"):
            els.append(_text_el(_box("image", "caption"), get("caption"), color="muted",
                                align="center"))  # fmt: skip
    elif layout == "quote":
        els.append(_text_el({"x": 110, "y": 70, "w": 200, "h": 170, "size": 160}, "\u201c",
                            bold=True, color="accent"))  # fmt: skip
        if get("quote"):
            els.append(_text_el(_box("quote", "quote"), get("quote"), italic=True,
                                valign="middle"))  # fmt: skip
        if get("attribution"):
            els.append(_text_el(_box("quote", "attribution"), f"\u2014 {get('attribution')}",
                                color="accent2"))  # fmt: skip
    for i, el in enumerate(els):
        el["z"] = i
    return clean_slide({"id": slide["id"], "layout": "free", "elements": els,
                        **({"notes": get("notes")} if get("notes") else {})})  # fmt: skip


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
        parts += [e.get("text", "") for e in s.get("elements") or []]
    return re.sub(r"\s+", " ", " ".join(p for p in parts if p)).strip()


def image_names(deck: dict) -> set[str]:
    names = set()
    for s in deck.get("slides", []):
        if s.get("image"):
            names.add(s["image"].rsplit("/", 1)[-1])
        for e in s.get("elements") or []:
            if e.get("src"):
                names.add(e["src"].rsplit("/", 1)[-1])
    return names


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
        if s["layout"] == "free":
            out.append("Elements (x, y, w, h in the 1280 x 720 slide; first is at the back):")
            out += [f"  {element_line(e)}" for e in s.get("elements") or []] or ["  (none)"]
        hidden = [f for f in TEXT_FIELDS if s.get(f) and f not in SHOWS[s["layout"]]]
        hidden = [f for f in hidden if f != "notes"]
        if hidden:
            out.append(f"(Kept but not shown in this layout: {', '.join(hidden)})")
        if s.get("notes"):
            out.append(f"Notes: {s['notes']}")
    return "\n".join(out)


def element_line(e: dict) -> str:
    """One element as Amy reads it."""
    st = e.get("style") or {}
    what = {"text": "text", "image": "image", "shape": e.get("shape", "rect")}[e["kind"]]
    bits = [f"[{e['id']}] {what} at x={e['x']:g} y={e['y']:g} w={e['w']:g} h={e['h']:g}"]
    if e["kind"] != "image":
        look = [f"size {st.get('size', 28)}"]
        look += [k for k in ("bold", "italic") if st.get(k)]
        if st.get("align", "left") != "left":
            look.append(st["align"])
        if st.get("color", "ink") != "ink":
            look.append(st["color"])
        if e["kind"] == "shape":
            look.append(f"fill {st.get('fill', 'accent')}")
        bits.append(", ".join(look))
    if e.get("src"):
        bits.append(e["src"])
    if e.get("text"):
        t = e["text"].replace("\n", " / ")
        bits.append(f'"{t[:200]}{"…" if len(t) > 200 else ""}"')
    return " · ".join(bits)
