"""What a deck is, and the checks every deck passes before it's stored.

A deck is JSON: ``{"theme": <a THEMES name>, "style": {...}, "slides": [slide, ...]}``. The
optional style overrides theme colors and picks heading and body fonts. A slide has an id, a
layout and the text fields that layout shows. Text is plain text, with a little Markdown in
the body fields (``- bullets``, ``1. numbers``, ``**bold**``, ``*italic*``, ```code```); it's
never HTML, and the browser renders it as text, so nothing in a deck can run.

The ``free`` layout has no fields: it holds positioned ``elements`` (text boxes, images, shapes,
diagrams and lines) in the 1280 x 720 slide space; elements sharing a ``group`` move as one.
Any layout slide converts to one (``to_free``), placing its fields exactly where the layout
drew them, so nothing moves when you start arranging.
"""

import re
import secrets

from amy_common import diagrams

LAYOUTS = (
    "title", "section", "bullets", "two_column", "comparison", "image", "image_text", "stat",
    "quote", "free",
)  # fmt: skip
ROLES = ("bg", "ink", "muted", "accent", "accent2")
PALETTES = {
    "dark": ("0A0612", "F5F0FF", "B9ABDB", "FF2E97", "22E4FF"),
    "light": ("FFFFFF", "170C2B", "5B4D78", "C2006A", "006A80"),
    "paper": ("F7F3EA", "2B2118", "6B5B4B", "B4441E", "2F6B5E"),
    "ocean": ("0B1D33", "EAF2FB", "9DB4CC", "4FC3F7", "FFB547"),
    "forest": ("12261C", "EEF5EC", "A7C0A9", "8FD16A", "F2C14E"),
    "mono": ("FFFFFF", "111111", "555555", "111111", "666666"),
}
THEMES = tuple(PALETTES)
FONTS = {
    "amy": "Arial",
    "arial": "Arial",
    "calibri": "Calibri",
    "verdana": "Verdana",
    "trebuchet": "Trebuchet MS",
    "georgia": "Georgia",
    "times": "Times New Roman",
    "courier": "Courier New",
}
HEX = re.compile(r"^#?([0-9a-fA-F]{6})$")

SHOWS = {
    "title": ("title", "subtitle"),
    "section": ("title", "subtitle"),
    "bullets": ("title", "body"),
    "two_column": ("title", "left", "right"),
    "comparison": ("title", "left_title", "left", "right_title", "right"),
    "image": ("title", "image", "caption"),
    "image_text": ("title", "body", "image"),
    "stat": ("title", "subtitle"),
    "quote": ("quote", "attribution"),
    "free": (),
}
LIMITS = {
    "title": 300,
    "subtitle": 600,
    "body": 6000,
    "left": 4000,
    "right": 4000,
    "left_title": 200,
    "right_title": 200,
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
    "comparison": {
        "title": (80, 50, 1120, 100, 42),
        "left_title": (80, 180, 540, 56, 30),
        "left": (80, 250, 540, 420, 24),
        "right_title": (660, 180, 540, 56, 30),
        "right": (660, 250, 540, 420, 24),
    },
    "image_text": {
        "title": (80, 50, 1120, 100, 42),
        "body": (80, 180, 520, 490, 26),
        "image": (660, 180, 540, 490, 0),
    },
    "stat": {"title": (80, 150, 1120, 280, 160), "subtitle": (80, 450, 1120, 140, 32)},
    "quote": {"quote": (140, 170, 1000, 330, 40), "attribution": (140, 520, 1000, 60, 24)},
}

KINDS = ("text", "image", "shape", "diagram", "line")
SHAPES = ("rect", "rounded", "ellipse")
COLORS = ("ink", "muted", "accent", "accent2")
FILLS = ("none", "accent", "accent2", "muted", "ink", "surface")
STROKES = ("none", *COLORS)
DASHES = ("solid", "dash", "dot")
ENDS = ("none", "arrow", "dot")
FONT_ROLES = ("body", "heading")
ALIGNS = ("left", "center", "right")
VALIGNS = ("top", "middle", "bottom")
ARRANGE = (
    "align_left", "align_center", "align_right", "align_top", "align_middle", "align_bottom",
    "distribute_horizontally", "distribute_vertically", "group", "ungroup",
)  # fmt: skip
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
        slide["elements"] = _restack(elements)
    return slide


def _restack(elements: list[dict]) -> list[dict]:
    """Elements back to front, with each group's members next to each other (where its front
    member was), a group of one dissolved, and z renumbered 0, 1, 2..."""
    elements = sorted(elements, key=lambda e: e["z"])
    sizes: dict[str, int] = {}
    for e in elements:
        if e.get("group"):
            sizes[e["group"]] = sizes.get(e["group"], 0) + 1
    for e in elements:
        if e.get("group") and sizes[e["group"]] < 2:
            del e["group"]
    last = {e["group"]: i for i, e in enumerate(elements) if e.get("group")}
    out: list[dict] = []
    for i, e in enumerate(elements):
        g = e.get("group")
        if not g:
            out.append(e)
        elif last[g] == i:
            out += [m for m in elements if m.get("group") == g]
    for i, el in enumerate(out):
        el["z"] = i
    return out


def _num(v, low: float, high: float, default: float) -> float:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return default
    if n != n:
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
    least = 0 if kind == "line" else 4
    el: dict = {
        "id": eid if _ID.match(eid) else new_id(),
        "kind": kind,
        "x": _num(raw.get("x"), -W, 2 * W, 80),
        "y": _num(raw.get("y"), -H, 2 * H, 80),
        "w": _num(raw.get("w"), least, 2 * W, 400),
        "h": _num(raw.get("h"), least, 2 * H, 120),
        "z": int(_num(raw.get("z"), -1000, 1000, 0)),
    }
    group = str(raw.get("group") or "")
    if _ID.match(group):
        el["group"] = group
    if kind == "line":
        for flip in ("flip_h", "flip_v"):
            if raw.get(flip):
                el[flip] = True
    text = clean_text(raw.get("text"), ELEMENT_TEXT)
    if text and kind in ("text", "shape"):
        el["text"] = text
    if kind == "diagram":
        try:
            el["text"] = diagrams.check(text)
        except diagrams.DiagramError as exc:
            if strict:
                raise DeckError(str(exc)) from exc
            if text:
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

    def pick(key: str, options: tuple, default: str) -> str:
        return st.get(key) if st.get(key) in options else default

    style: dict = {}
    if kind in ("text", "shape"):
        style["size"] = int(_num(st.get("size"), 8, 200, 28))
        for flag in ("bold", "italic"):
            if st.get(flag):
                style[flag] = True
        style["align"] = pick("align", ALIGNS, "left")
        style["valign"] = pick("valign", VALIGNS, "top")
        style["color"] = pick("color", COLORS, "ink")
        if st.get("font") == "heading":
            style["font"] = "heading"
    if kind == "shape":
        style["fill"] = pick("fill", FILLS, "accent")
        if st.get("stroke") in COLORS:
            style["stroke"] = st["stroke"]
            style["width"] = int(_num(st.get("width"), 1, 24, 2))
    if kind == "line":
        style["stroke"] = pick("stroke", COLORS, "ink")
        style["width"] = int(_num(st.get("width"), 1, 24, 3))
        style["dash"] = pick("dash", DASHES, "solid")
        style["start"] = pick("start", ENDS, "none")
        style["end"] = pick("end", ENDS, "none")
    el["style"] = style
    return el


def line_box(x1: float, y1: float, x2: float, y2: float) -> dict:
    """A line from (x1, y1) to (x2, y2) as an element's box and flips: the box is the line's
    bounds, and it runs from the top left corner to the bottom right unless flipped."""
    return {
        "x": min(x1, x2), "y": min(y1, y2), "w": abs(x2 - x1), "h": abs(y2 - y1),
        "flip_h": x2 < x1, "flip_v": y2 < y1,
    }  # fmt: skip


def line_ends(el: dict) -> tuple[float, float, float, float]:
    """A line element's start and end points: (x1, y1, x2, y2)."""
    x1, x2 = el["x"], el["x"] + el["w"]
    y1, y2 = el["y"], el["y"] + el["h"]
    if el.get("flip_h"):
        x1, x2 = x2, x1
    if el.get("flip_v"):
        y1, y2 = y2, y1
    return x1, y1, x2, y2


def arrange(elements: list[dict], ids: list[str], action: str) -> list[dict]:
    """Align, distribute, group or ungroup some elements of a slide (the editor does the same
    in free.tsx). One element aligns to the slide; several align to the box around them.
    Distributing needs three or more and leaves equal gaps between them, keeping the first and
    last where they are. A group counts as one block. Returns the new element list."""
    if action not in ARRANGE:
        raise DeckError(f'Unknown action "{action}". Use one of: {", ".join(ARRANGE)}.')
    chosen = set(ids)
    groups = {e["group"] for e in elements if e["id"] in chosen and e.get("group")}
    chosen |= {e["id"] for e in elements if e.get("group") in groups}
    picked = [e for e in elements if e["id"] in chosen]
    if not picked:
        raise DeckError("None of those elements are on the slide.")
    out = [dict(e) for e in elements]
    by_id = {e["id"]: e for e in out}
    if action == "group":
        if len(picked) < 2:
            raise DeckError("Grouping needs two or more elements.")
        gid = new_id()
        for e in picked:
            by_id[e["id"]]["group"] = gid
        return _restack(out)
    if action == "ungroup":
        for e in picked:
            by_id[e["id"]].pop("group", None)
        return _restack(out)
    blocks: dict[str, list[dict]] = {}
    for e in picked:
        blocks.setdefault(e.get("group") or e["id"], []).append(by_id[e["id"]])

    def bounds(items: list[dict]) -> tuple[float, float, float, float]:
        x0 = min(i["x"] for i in items)
        y0 = min(i["y"] for i in items)
        x1 = max(i["x"] + i["w"] for i in items)
        y1 = max(i["y"] + i["h"] for i in items)
        return x0, y0, x1 - x0, y1 - y0

    def shift(items: list[dict], dx: float, dy: float) -> None:
        for i in items:
            i["x"] = round(i["x"] + dx, 1)
            i["y"] = round(i["y"] + dy, 1)

    if action.startswith("distribute"):
        if len(blocks) < 3:
            raise DeckError("Distributing needs three or more elements (a group counts as one).")
        across = action.endswith("horizontally")
        k = 0 if across else 1
        size = 2 if across else 3
        ordered = sorted(blocks.values(), key=lambda b: bounds(b)[k])
        boxes = [bounds(b) for b in ordered]
        start = boxes[0][k]
        end = max(b[k] + b[size] for b in boxes)
        gap = (end - start - sum(b[size] for b in boxes)) / (len(boxes) - 1)
        at = start
        for items, box in zip(ordered, boxes, strict=True):
            shift(items, at - box[0] if across else 0, 0 if across else at - box[1])
            at += box[size] + gap
        return out
    if len(blocks) == 1:
        ref = (0.0, 0.0, float(W), float(H))
    else:
        ref = bounds([by_id[e["id"]] for e in picked])
    rx, ry, rw, rh = ref
    for items in blocks.values():
        x, y, w, h = bounds(items)
        dx = {"align_left": rx - x, "align_center": rx + (rw - w) / 2 - x,
              "align_right": rx + rw - w - x}.get(action, 0)  # fmt: skip
        dy = {"align_top": ry - y, "align_middle": ry + (rh - h) / 2 - y,
              "align_bottom": ry + rh - h - y}.get(action, 0)  # fmt: skip
        shift(items, dx, dy)
    return out


def clean_style(raw: object) -> dict:
    """A deck's look beyond its theme: colors (hex, per role) and heading / body fonts."""
    if not isinstance(raw, dict):
        return {}
    out: dict = {}
    colors = raw.get("colors") if isinstance(raw.get("colors"), dict) else {}
    picked = {}
    for role in ROLES:
        m = HEX.match(str(colors.get(role) or ""))
        if m:
            picked[role] = m[1].upper()
    if picked:
        out["colors"] = picked
    for key in ("heading_font", "body_font"):
        if raw.get(key) in FONTS and raw.get(key) != "amy":
            out[key] = raw[key]
    return out


def palette(deck: dict) -> dict:
    """The deck's colors by role (hex without #), theme first, then the style's overrides, and
    its fonts as PowerPoint names: {"bg": ..., ..., "heading_font": ..., "body_font": ...}."""
    base = PALETTES.get(deck.get("theme", "dark"), PALETTES["dark"])
    style = deck.get("style") or {}
    out = dict(zip(ROLES, base, strict=True)) | (style.get("colors") or {})
    out["heading_font"] = FONTS[style.get("heading_font", "amy")]
    out["body_font"] = FONTS[style.get("body_font", "amy")]
    return out


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio of two hex colors."""

    def lum(h: str) -> float:
        def ch(v: int) -> float:
            c = v / 255
            return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

        r, g, b_ = (int(h[i : i + 2], 16) for i in (0, 2, 4))
        return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b_)

    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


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


def _head_el(box: dict, text: str, **style) -> dict:
    return _text_el(box, text, bold=True, font="heading", **style)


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
            els.append(_head_el(_box(layout, "title"), get("title"),
                                align="center" if center else "left",
                                valign="bottom" if center else "top"))  # fmt: skip
        if get("subtitle"):
            els.append(_text_el(_box(layout, "subtitle"), get("subtitle"), color="muted",
                                align="center" if center else "left"))  # fmt: skip
    elif layout in ("bullets", "two_column", "comparison", "image_text"):
        if get("title"):
            els.append(_head_el(_box(layout, "title"), get("title"), valign="bottom"))
        els.append(_bar(80, 158, 80, 4))
        names = {"bullets": ("body",), "two_column": ("left", "right"),
                 "comparison": ("left_title", "left", "right_title", "right"),
                 "image_text": ("body",)}[layout]  # fmt: skip
        for name in names:
            if get(name) and name.endswith("_title"):
                els.append(_head_el(_box(layout, name), get(name), color="accent"))
            elif get(name):
                els.append(_text_el(_box(layout, name), get(name)))
        if layout == "image_text" and get("image"):
            b = _box(layout, "image")
            els.append({"id": new_id(), "kind": "image", "src": get("image"), "x": b["x"],
                        "y": b["y"], "w": b["w"], "h": b["h"]})  # fmt: skip
    elif layout == "stat":
        if get("title"):
            els.append(_head_el(_box("stat", "title"), get("title"), align="center",
                                valign="bottom", color="accent"))  # fmt: skip
        if get("subtitle"):
            els.append(_text_el(_box("stat", "subtitle"), get("subtitle"), align="center",
                                color="muted"))  # fmt: skip
    elif layout == "image":
        has_title = bool(get("title"))
        if has_title:
            els.append(_head_el(_box("image", "title"), get("title"), valign="bottom"))
        if get("image"):
            b = _box("image", "image") if has_title else {"x": 80, "y": 50, "w": 1120, "h": 580}
            els.append({"id": new_id(), "kind": "image", "src": get("image"), "x": b["x"],
                        "y": b["y"], "w": b["w"], "h": b["h"]})  # fmt: skip
        if get("caption"):
            els.append(_text_el(_box("image", "caption"), get("caption"), color="muted",
                                align="center"))  # fmt: skip
    elif layout == "quote":
        els.append(_head_el({"x": 110, "y": 70, "w": 200, "h": 170, "size": 160}, "\u201c",
                            color="accent"))  # fmt: skip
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
    for s in out:
        while s["id"] in seen:
            s["id"] = new_id()
        seen.add(s["id"])
    style = clean_style(raw.get("style"))
    return {"theme": theme, **({"style": style} if style else {}), "slides": out}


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
    style = deck.get("style") or {}
    look = [f"{k} #{v}" for k, v in (style.get("colors") or {}).items()]
    fonts = ("heading_font", "body_font")
    look += [f"{k.replace('_', ' ')} {style[k]}" for k in fonts if k in style]
    if look:
        head += f" · custom look: {', '.join(look)}"
    out = [head]
    for i, s in enumerate(slides, 1):
        out.append(f"\n## Slide {i} ({s['layout']})")
        for name in ("title", "subtitle", "quote", "attribution", "caption"):
            if s.get(name):
                label = "Number" if name == "title" and s["layout"] == "stat" else name.capitalize()
                out.append(f"{label}: {s[name]}")
        if s.get("image"):
            out.append(f"Image: {s['image']}")
        for name in ("body", "left_title", "left", "right_title", "right"):
            if s.get(name):
                label = {
                    "body": "Body", "left": "Left column", "right": "Right column",
                    "left_title": "Left heading", "right_title": "Right heading",
                }[name]  # fmt: skip
                out.append(f"{label}:\n{s[name]}" if "_" not in name else f"{label}: {s[name]}")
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
    what = {"text": "text", "image": "image", "shape": e.get("shape", "rect"),
            "diagram": "diagram (Mermaid)", "line": "line"}[e["kind"]]  # fmt: skip
    if e["kind"] == "line":
        x1, y1, x2, y2 = line_ends(e)
        bits = [f"[{e['id']}] line from ({x1:g}, {y1:g}) to ({x2:g}, {y2:g})"]
        look = [st.get("stroke", "ink"), f"width {st.get('width', 3)}"]
        if st.get("dash", "solid") != "solid":
            look.append(st["dash"])
        ends = [f"{k} {st[k]}" for k in ("start", "end") if st.get(k, "none") != "none"]
        bits.append(", ".join(look + ends))
    else:
        bits = [f"[{e['id']}] {what} at x={e['x']:g} y={e['y']:g} w={e['w']:g} h={e['h']:g}"]
    if e.get("group"):
        bits.append(f"group {e['group']}")
    if e["kind"] in ("text", "shape"):
        look = [f"size {st.get('size', 28)}"]
        look += [k for k in ("bold", "italic") if st.get(k)]
        if st.get("font") == "heading":
            look.append("heading font")
        if st.get("align", "left") != "left":
            look.append(st["align"])
        if st.get("color", "ink") != "ink":
            look.append(st["color"])
        if e["kind"] == "shape":
            look.append(f"fill {st.get('fill', 'accent')}")
            if st.get("stroke"):
                look.append(f"outline {st['stroke']} {st.get('width', 2)}")
        bits.append(", ".join(look))
    if e.get("src"):
        bits.append(e["src"])
    if e.get("text"):
        t = e["text"].replace("\n", " / ")
        bits.append(f'"{t[:200]}{"…" if len(t) > 200 else ""}"')
    return " · ".join(bits)
