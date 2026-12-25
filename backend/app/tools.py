"""Amy's tools for Slides (served over MCP at /mcp).

Amy addresses decks by id or title and slides by number (1 is the first). Every change is a
revision by "amy", so the user can see and undo it; only deleting a deck asks first.
"""

import base64
import binascii
import time
from collections.abc import Callable

import httpx
from amy_common import charts, diagrams
from amy_common.files import FileError, sort_rows
from amy_common.identity import AccessError, current
from amy_common.images import MAX_BYTES, ImageError, Images
from amy_common.mcp import McpTool, ToolFailed

from app import deck as model
from app.db import Conflict
from app.service import Decks

INSTRUCTIONS = (
    "The user's presentations (slide decks). A deck is a list of slides; each slide has a "
    "layout and the text that layout shows: title (title, subtitle), section (title, "
    "subtitle), bullets (title, body), two_column (title, left, right), comparison (title, "
    "left_title, left, right_title, right), image (title, image, caption), image_text (title, "
    "body, image), stat (title is one big number, subtitle says what it means) and quote "
    "(quote, attribution). Body text is Markdown bullets (- point, "
    "indent two spaces for sub-points) with **bold** and *italic*. Every slide can have "
    "speaker notes. Read a deck with read_deck, build one with create_deck, and change it "
    "slide by slide (slides are numbered from 1). Put charts on slides with add_chart_slide "
    "(give the numbers; it draws them), boxes-and-arrows diagrams with add_diagram_slide "
    "(Mermaid source) and pictures with add_image_slide. Keep slides short: "
    "a title and 3-6 bullets, with detail in the notes. For a custom arrangement, use the free "
    "layout: positioned text boxes, images, shapes and lines or arrows (add_element; x, y, w, h "
    "in a 1280 x 720 slide), lined up or grouped with arrange_elements. Adding an element to a "
    "layout slide turns it into a free slide, keeping its text where it was. Prefer layouts "
    "unless asked for a specific arrangement. A deck's look is a theme ("
    + ", ".join(model.THEMES)
    + ") plus optional custom colors and heading/body fonts (set_deck_theme)."
)

DECK = {"type": "string", "description": "The deck's id or exact title"}
LIST_ORDER = {
    "sort": {
        "type": "string",
        "enum": ["updated", "name", "updated_by"],
        "description": "Order: updated (default, newest first), name, or updated_by",
    },
    "dir": {
        "type": "string",
        "enum": ["asc", "desc"],
        "description": "Direction (optional; newest first and A to Z by default)",
    },
}
NUMBER = {"type": "integer", "minimum": 1, "description": "Slide number (1 is the first)"}
TEXT = {
    "title": {"type": "string"},
    "subtitle": {"type": "string", "description": "title, section and stat layouts"},
    "body": {
        "type": "string",
        "description": "bullets and image_text layouts: Markdown, one '- ' point per line",
    },
    "left": {"type": "string", "description": "two_column and comparison layouts: Markdown"},
    "right": {"type": "string", "description": "two_column and comparison layouts: Markdown"},
    "left_title": {"type": "string", "description": "comparison layout: the left heading"},
    "right_title": {"type": "string", "description": "comparison layout: the right heading"},
    "caption": {"type": "string", "description": "image layout: a line under the image"},
    "quote": {"type": "string", "description": "quote layout"},
    "attribution": {"type": "string", "description": "quote layout: who said it"},
    "notes": {"type": "string", "description": "Speaker notes"},
}
SLIDE = {
    "type": "object",
    "properties": {"layout": {"type": "string", "enum": list(model.LAYOUTS)}, **TEXT},
    "required": ["layout"],
}
ELEMENT = {
    "x": {"type": "number", "description": "Left edge, 0-1280"},
    "y": {"type": "number", "description": "Top edge, 0-720"},
    "w": {"type": "number", "description": "Width in slide px"},
    "h": {"type": "number", "description": "Height in slide px"},
    "text": {"type": "string", "description": "Markdown ('- ' bullets, **bold**)"},
    "shape": {"type": "string", "enum": list(model.SHAPES)},
    "size": {"type": "integer", "description": "Font size in slide px (body 24-32, titles 40-64)"},
    "bold": {"type": "boolean"},
    "italic": {"type": "boolean"},
    "align": {"type": "string", "enum": list(model.ALIGNS)},
    "valign": {"type": "string", "enum": list(model.VALIGNS)},
    "color": {
        "type": "string",
        "enum": list(model.COLORS),
        "description": "Text color from the theme",
    },
    "fill": {
        "type": "string",
        "enum": list(model.FILLS),
        "description": "Shape fill from the theme",
    },
    "font": {
        "type": "string",
        "enum": list(model.FONT_ROLES),
        "description": "Text in the deck's heading or body font",
    },
    "x1": {"type": "number", "description": "line: start x"},
    "y1": {"type": "number", "description": "line: start y"},
    "x2": {"type": "number", "description": "line: end x"},
    "y2": {"type": "number", "description": "line: end y"},
    "stroke": {
        "type": "string",
        "enum": list(model.STROKES),
        "description": "line color, or a shape's outline (none: no outline)",
    },
    "width": {"type": "integer", "description": "line or outline width in px (1-24)"},
    "dash": {"type": "string", "enum": list(model.DASHES)},
    "start": {
        "type": "string",
        "enum": list(model.ENDS),
        "description": "line: what its start looks like",
    },
    "end": {"type": "string", "enum": list(model.ENDS), "description": "line: arrow for an arrow"},
}
POSITION = {
    "type": "integer",
    "minimum": 1,
    "description": "Where it goes: its slide number once added (default: at the end)",
}


def _ago(ts: float) -> str:
    s = max(0, time.time() - ts)
    if s < 90:
        return "just now"
    if s < 3600:
        return f"{int(s // 60)} min ago"
    if s < 86400:
        return f"{int(s // 3600)} h ago"
    return f"{int(s // 86400)} days ago"


def _who(by: str) -> str:
    return "Amy" if by == "amy" else "the user" if by == "you" else by


def tools(
    decks: Decks, images: Images, http: Callable[[], httpx.AsyncClient], sharing=None
) -> list[McpTool]:
    def me():
        """The person Amy is working for, or None for the app's key (sees everything)."""
        a = current()
        return None if a.service or a.bot else a

    def seen(rows: list[dict]) -> list[dict]:
        ids = sharing.visible(me()) if sharing is not None else None
        return rows if ids is None else [r for r in rows if r["id"] in ids]

    def allowed(item_id: str, need: str) -> None:
        if sharing is None:
            return
        try:
            sharing.require(item_id, me(), need)
        except AccessError as exc:
            raise ToolFailed(str(exc)) from exc

    def get(args: dict, need: str = "editor") -> dict:
        ref = str(args.get("deck") or "")
        row = decks.find(ref)
        if row is not None and sharing is not None and sharing.role(row["id"], me()) is None:
            row = None
        if row is None:
            mine = seen(decks.db.list_decks(limit=50))[:8]
            recent = ", ".join(f'"{d["title"]}"' for d in mine)
            raise ToolFailed(
                f'No deck "{ref}". Use list_decks to find it'
                + (f" (recent: {recent})." if recent else "; there are no decks yet.")
            )
        allowed(row["id"], need)
        return row

    def slide_index(row: dict, args: dict, key: str = "slide_number") -> int:
        n = len(row["deck"]["slides"])
        try:
            number = int(args.get(key))
        except (TypeError, ValueError) as exc:
            raise ToolFailed(f"Give {key} as a number from 1 to {n}.") from exc
        if not 1 <= number <= n:
            raise ToolFailed(f"There's no slide {number}; this deck has {n} slide(s).")
        return number - 1

    def insert_at(row: dict, args: dict) -> int:
        n = len(row["deck"]["slides"])
        if args.get("position") in (None, ""):
            return n
        try:
            return max(0, min(n, int(args["position"]) - 1))
        except (TypeError, ValueError) as exc:
            raise ToolFailed("position must be a slide number.") from exc

    def change(row: dict, deck: dict, note: str, title: str | None = None) -> str:
        if len(deck["slides"]) > model.MAX_SLIDES:
            raise ToolFailed(f"A deck holds at most {model.MAX_SLIDES} slides.")
        try:
            saved = decks.save(
                row["id"],
                deck=deck,
                title=title,
                author="amy",
                note=note,
                base_version=row["version"],
                new_revision=True,
            )
        except Conflict as exc:
            raise ToolFailed(
                "The deck changed while you were editing it; read it again and redo the edit."
            ) from exc
        n = saved["slides"]
        return (
            f'Saved "{saved["title"]}" (id {saved["id"]}, {n} slide{"s" if n != 1 else ""}, '
            f"version {saved['version']}). {note}"
        )

    def strict(raw: object) -> dict:
        try:
            return model.clean_slide(raw, strict=True)
        except model.DeckError as exc:
            raise ToolFailed(str(exc)) from exc

    async def list_decks(args: dict) -> str:
        query = str(args.get("query") or "").strip()
        order = args.get("sort") or None
        found = (
            decks.db.search(query, limit=200)
            if query
            else decks.db.list_decks(limit=2000 if order else 500)
        )
        try:
            found = sort_rows(seen(found), order, args.get("dir") or None)[:25]
        except FileError as exc:
            raise ToolFailed(str(exc)) from exc
        if not found:
            return "No decks match." if query else "There are no decks yet."
        return "\n".join(
            f'- "{d["title"]}" (id {d["id"]}), {d["slides"]} slides, updated '
            f"{_ago(d['updated_at'])} by {_who(d['updated_by'])}"
            for d in found
        )

    async def read_deck(args: dict) -> str:
        row = get(args, "viewer")
        head = (
            f"Title: {row['title']}\nId: {row['id']} · version {row['version']} · updated "
            f"{_ago(row['updated_at'])} by {_who(row['updated_by'])}\n"
        )
        return head + model.outline(row["title"], row["deck"])

    async def create_deck(args: dict) -> str:
        title = str(args.get("title") or "").strip()
        raw = args.get("slides") or []
        if not isinstance(raw, list):
            raise ToolFailed("slides must be a list of slide objects.")
        slides = [strict(s) for s in raw]
        if not slides:
            slides = [model.clean_slide({"layout": "title", "title": title})]
        theme = args.get("theme") if args.get("theme") in model.THEMES else "dark"
        row = decks.create(title, {"theme": theme, "slides": slides}, "amy", "Created")
        shared = sharing.claim_made(row["id"], current()) if sharing is not None else None
        also = f" Shared with {shared}." if shared else ""
        return f'Created "{row["title"]}" (id {row["id"]}) with {len(slides)} slide(s).{also}'

    async def add_slide(args: dict) -> str:
        row = get(args)
        slide = strict(args.get("slide"))
        at = insert_at(row, args)
        deck = row["deck"]
        deck["slides"].insert(at, slide)
        return change(row, deck, f"Added slide {at + 1} ({slide['layout']}).")

    async def update_slide(args: dict) -> str:
        row = get(args)
        i = slide_index(row, args)
        deck = row["deck"]
        current = dict(deck["slides"][i])
        fields = [k for k in TEXT if k != "notes" and args.get(k) not in (None, "")]
        if current["layout"] == "free" and fields and args.get("layout") in (None, "", "free"):
            raise ToolFailed(
                f"Slide {i + 1} is a free slide (positioned elements); change its text with "
                "update_element (read_deck lists the element ids), or give a layout to start "
                "it over from fields."
            )
        if args.get("layout") not in (None, ""):
            current["layout"] = args["layout"]
        changed = [k for k in TEXT if k in args and args[k] is not None]
        for k in changed:
            if args[k] == "":
                current.pop(k, None)
            else:
                current[k] = args[k]
        if not changed and args.get("layout") in (None, ""):
            raise ToolFailed("Say what to change: a layout or any of " + ", ".join(TEXT) + ".")
        deck["slides"][i] = strict(current)
        what = ", ".join(changed + (["layout"] if args.get("layout") else []))
        return change(row, deck, f"Updated slide {i + 1} ({what}).")

    async def move_slide(args: dict) -> str:
        row = get(args)
        i = slide_index(row, args)
        j = slide_index(row, args, "to")
        deck = row["deck"]
        deck["slides"].insert(j, deck["slides"].pop(i))
        return change(row, deck, f"Moved slide {i + 1} to {j + 1}.")

    async def delete_slide(args: dict) -> str:
        row = get(args)
        i = slide_index(row, args)
        deck = row["deck"]
        if len(deck["slides"]) == 1:
            raise ToolFailed("That's the only slide; a deck keeps at least one.")
        gone = deck["slides"].pop(i)
        label = model.slide_label(gone)[:40] or gone["layout"]
        return change(row, deck, f'Deleted slide {i + 1} ("{label}").')

    def image_slide(row: dict, args: dict, src: str, title: str, note: str) -> str:
        fields = {k: args[k] for k in ("caption", "notes") if args.get(k)}
        slide = strict({"layout": "image", "title": title, "image": src, **fields})
        at = insert_at(row, args)
        deck = row["deck"]
        deck["slides"].insert(at, slide)
        return change(row, deck, f"Added {note} as slide {at + 1}.")

    async def add_chart_slide(args: dict) -> str:
        row = get(args)
        title = str(args.get("title") or "").strip()
        try:
            png = charts.render(
                str(args.get("type") or "bar"),
                args.get("labels") or [],
                args.get("series") or [],
                x_label=str(args.get("x_label") or ""),
                y_label=str(args.get("y_label") or ""),
                width=11,
                height=4.7,
            )
        except charts.ChartError as exc:
            raise ToolFailed(str(exc)) from exc
        return image_slide(row, args, images.save(png), title, f"a {args.get('type')} chart")

    async def add_diagram_slide(args: dict) -> str:
        row = get(args)
        try:
            source = diagrams.check(str(args.get("source") or ""))
        except diagrams.DiagramError as exc:
            raise ToolFailed(str(exc)) from exc
        title = str(args.get("title") or "").strip()
        elements = []
        if title:
            elements.append({"kind": "text", "x": 80, "y": 40, "w": 1120, "h": 90, "z": 0,
                             "text": title, "style": {"size": 44, "bold": True}})  # fmt: skip
        top = 150 if title else 60
        elements.append({"kind": "diagram", "x": 80, "y": top, "w": 1120, "h": 680 - top,
                         "z": len(elements), "text": source})  # fmt: skip
        fields = {"notes": args["notes"]} if args.get("notes") else {}
        slide = strict({"layout": "free", "elements": elements, **fields})
        at = insert_at(row, args)
        deck = row["deck"]
        deck["slides"].insert(at, slide)
        return change(row, deck, f"Added a {diagrams.kind_of(source)} diagram as slide {at + 1}.")

    async def add_image_slide(args: dict) -> str:
        row = get(args)
        url, data64 = str(args.get("url") or "").strip(), str(args.get("data") or "").strip()
        if bool(url) == bool(data64):
            raise ToolFailed("Give the image as a url or as base64 data (one of them).")
        if url:
            if not url.lower().startswith(("http://", "https://")):
                raise ToolFailed("The url must start with http:// or https://.")
            try:
                async with http().stream("GET", url, timeout=20, follow_redirects=True) as resp:
                    if resp.status_code >= 400:
                        raise ToolFailed(f"Couldn't download it (HTTP {resp.status_code}).")
                    data = b""
                    async for chunk in resp.aiter_bytes():
                        data += chunk
                        if len(data) > MAX_BYTES:
                            raise ToolFailed("That image is too big (15 MB at most).")
            except httpx.HTTPError as exc:
                raise ToolFailed(f"Couldn't download it ({exc.__class__.__name__}).") from exc
        else:
            try:
                data = base64.b64decode(data64.split(",", 1)[-1], validate=True)
            except (binascii.Error, ValueError) as exc:
                raise ToolFailed("That isn't valid base64.") from exc
        try:
            src = images.save(data)
        except ImageError as exc:
            raise ToolFailed(str(exc)) from exc
        return image_slide(row, args, src, str(args.get("title") or "").strip(), "an image")

    async def set_theme(args: dict) -> str:
        row = get(args)
        deck = dict(row["deck"])
        theme = str(args.get("theme") or deck.get("theme") or "dark")
        if theme not in model.THEMES:
            raise ToolFailed(f"Use one of: {', '.join(model.THEMES)}.")
        deck["theme"] = theme
        style = dict(deck.get("style") or {})
        if args.get("reset_colors"):
            style.pop("colors", None)
        colors = args.get("colors")
        if isinstance(colors, dict) and colors:
            bad = [k for k, v in colors.items() if k not in model.ROLES or not model.HEX.match(
                str(v or ""))]  # fmt: skip
            if bad:
                raise ToolFailed(
                    f"Colors are {', '.join(model.ROLES)}, each a hex color like #1A2B3C "
                    f"(not usable: {', '.join(bad)})."
                )
            style["colors"] = {**(style.get("colors") or {}), **colors}
        for key in ("heading_font", "body_font"):
            if args.get(key):
                if args[key] not in model.FONTS:
                    raise ToolFailed(f"Fonts are: {', '.join(model.FONTS)}.")
                style[key] = args[key]
        deck["style"] = model.clean_style(style)
        title = str(args.get("title") or "").strip() or None
        look = model.palette(deck)
        note = f"Theme is {theme}."
        if model.contrast(look["ink"], look["bg"]) < 4.5:
            note += " Careful: text and background are close in color, so text is hard to read."
        return change(row, deck, note + (" Renamed it." if title else ""), title)

    def free_slide(row: dict, args: dict) -> tuple[int, dict, bool]:
        i = slide_index(row, args)
        slide = row["deck"]["slides"][i]
        if slide["layout"] == "free":
            return i, slide, False
        return i, model.to_free(slide), True

    def find_element(slide: dict, args: dict) -> int:
        eid = str(args.get("element") or "").strip()
        for j, e in enumerate(slide.get("elements") or []):
            if e["id"] == eid:
                return j
        ids = ", ".join(e["id"] for e in slide.get("elements") or []) or "none"
        raise ToolFailed(
            f'No element "{eid}" on that slide. Its elements: {ids} (read_deck shows them).'
        )

    STYLE_KEYS = ("size", "bold", "italic", "align", "valign", "color", "fill", "font", "stroke",
                  "width", "dash", "start", "end")  # fmt: skip

    def element_from(args: dict, base: dict | None = None) -> dict:
        el = dict(base or {})
        for k in ("kind", "x", "y", "w", "h", "text", "shape"):
            if args.get(k) is not None:
                el[k] = args[k]
        ends = ("x1", "y1", "x2", "y2")
        if el.get("kind") == "line" and any(args.get(k) is not None for k in ends):
            if base and base.get("kind") == "line":
                now = model.line_ends(base)
            else:
                now = (el.get("x", 80), el.get("y", 80), el.get("x", 80) + el.get("w", 400),
                       el.get("y", 80) + el.get("h", 0))  # fmt: skip
            x1, y1, x2, y2 = (args[k] if args.get(k) is not None else v
                              for k, v in zip(ends, now, strict=True))  # fmt: skip
            el.update(model.line_box(x1, y1, x2, y2))
        style = dict(el.get("style") or {})
        for k in STYLE_KEYS:
            if args.get(k) is not None:
                style[k] = args[k]
        if style.get("stroke") == "none":
            style.pop("stroke")
        el["style"] = style
        return el

    async def add_element(args: dict) -> str:
        row = get(args)
        i, slide, converted = free_slide(row, args)
        kind = args.get("kind")
        if kind == "image":
            raise ToolFailed(
                "Put pictures on slides with add_image_slide; an image element needs a stored image."
            )
        el = element_from(args, {"z": len(slide.get("elements") or [])})
        try:
            el = model.clean_element(el, strict=True)
        except model.DeckError as exc:
            raise ToolFailed(str(exc)) from exc
        slide = {**slide, "elements": [*(slide.get("elements") or []), el]}
        deck = row["deck"]
        deck["slides"][i] = strict(slide)
        note = f"Added a {kind} element ({el['id']}) to slide {i + 1}."
        if converted:
            note += " The slide is now a free slide; its text stays where it was."
        return change(row, deck, note)

    async def update_element(args: dict) -> str:
        row = get(args)
        i = slide_index(row, args)
        slide = row["deck"]["slides"][i]
        if slide["layout"] != "free":
            raise ToolFailed(
                f"Slide {i + 1} uses the {slide['layout']} layout; change it with update_slide."
            )
        j = find_element(slide, args)
        elements = list(slide["elements"])
        if args.get("to_front") or args.get("to_back"):
            el = elements.pop(j)
            elements.insert(len(elements) if args.get("to_front") else 0, el)
            j = elements.index(el)
            for z, e in enumerate(elements):
                e["z"] = z
        try:
            elements[j] = model.clean_element(element_from(args, elements[j]), strict=True)
        except model.DeckError as exc:
            raise ToolFailed(str(exc)) from exc
        deck = row["deck"]
        deck["slides"][i] = strict({**slide, "elements": elements})
        return change(row, deck, f"Updated element {elements[j]['id']} on slide {i + 1}.")

    async def arrange_elements(args: dict) -> str:
        row = get(args)
        i = slide_index(row, args)
        slide = row["deck"]["slides"][i]
        if slide["layout"] != "free":
            raise ToolFailed(
                f"Slide {i + 1} uses the {slide['layout']} layout, which arranges itself; add an "
                "element to it first to make it a free slide."
            )
        ids = [str(x) for x in args.get("elements") or []]
        try:
            elements = model.arrange(slide["elements"], ids, str(args.get("action") or ""))
        except model.DeckError as exc:
            raise ToolFailed(str(exc)) from exc
        deck = row["deck"]
        deck["slides"][i] = strict({**slide, "elements": elements})
        what = str(args["action"]).replace("_", " ")
        return change(row, deck, f"Did {what} on {len(ids)} element(s) on slide {i + 1}.")

    async def delete_element(args: dict) -> str:
        row = get(args)
        i = slide_index(row, args)
        slide = row["deck"]["slides"][i]
        if slide["layout"] != "free":
            raise ToolFailed(
                f"Slide {i + 1} uses the {slide['layout']} layout; clear a field with update_slide instead."
            )
        j = find_element(slide, args)
        elements = [e for k, e in enumerate(slide["elements"]) if k != j]
        deck = row["deck"]
        deck["slides"][i] = strict({**slide, "elements": elements})
        return change(
            row, deck, f"Removed element {slide['elements'][j]['id']} from slide {i + 1}."
        )

    async def delete_deck(args: dict) -> str:
        row = get(args)
        decks.trash(row["id"])
        return f'Moved "{row["title"]}" to the trash (the user can restore it for 30 days).'

    chart_props = {
        "type": {"type": "string", "enum": list(charts.KINDS)},
        "labels": {
            "type": "array",
            "items": {"type": "string"},
            "description": "One per value: categories or dates along the axis",
        },
        "series": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "values": {"type": "array", "items": {"type": "number"}},
                },
                "required": ["values"],
            },
        },
        "x_label": {"type": "string"},
        "y_label": {"type": "string"},
    }

    return [
        McpTool(
            "list_decks",
            "Find decks",
            "List the user's slide decks, most recently changed first (or sorted by name or by "
            "who changed them last), or find them by words in their title or slides.",
            list_decks,
            {
                "query": {"type": "string", "description": "Words to look for (optional)"},
                **LIST_ORDER,
            },
            read_only=True,
        ),
        McpTool(
            "read_deck",
            "Read a deck",
            "Read a deck: every slide, numbered, with its layout, text and speaker notes (free "
            "slides list their elements with ids and positions).",
            read_deck,
            {"deck": DECK},
            ["deck"],
            read_only=True,
        ),
        McpTool(
            "create_deck",
            "Create a deck",
            'Create a new deck from a list of slides. Example slides: [{"layout": "title", '
            '"title": "Q3 review", "subtitle": "Team update"}, {"layout": "bullets", "title": '
            '"Highlights", "body": "- Shipped Docs\\n- Hired two people", "notes": "..."}].',
            create_deck,
            {
                "title": {"type": "string"},
                "slides": {"type": "array", "items": SLIDE},
                "theme": {"type": "string", "enum": list(model.THEMES)},
            },
            ["title"],
        ),
        McpTool(
            "add_slide",
            "Add a slide",
            "Add one slide to a deck, at the end or at a position.",
            add_slide,
            {"deck": DECK, "slide": SLIDE, "position": POSITION},
            ["deck", "slide"],
        ),
        McpTool(
            "update_slide",
            "Change a slide",
            "Change a slide's layout or text. Give only the fields to change; an empty string "
            "clears a field.",
            update_slide,
            {
                "deck": DECK,
                "slide_number": NUMBER,
                "layout": {"type": "string", "enum": list(model.LAYOUTS)},
                **TEXT,
            },
            ["deck", "slide_number"],
        ),
        McpTool(
            "move_slide",
            "Move a slide",
            "Move a slide to another position.",
            move_slide,
            {"deck": DECK, "slide_number": NUMBER, "to": NUMBER},
            ["deck", "slide_number", "to"],
        ),
        McpTool(
            "delete_slide",
            "Delete a slide",
            "Remove one slide (the deck's history keeps it).",
            delete_slide,
            {"deck": DECK, "slide_number": NUMBER},
            ["deck", "slide_number"],
        ),
        McpTool(
            "add_diagram_slide",
            "Add a diagram slide",
            "Draw boxes and arrows from Mermaid source and add it as a slide: flowcharts, "
            "sequence, state, class and ER diagrams, timelines, mind maps. Slides draws it and it "
            "can be edited later (double-click). Example source: "
            '"flowchart LR\\n  Idea --> Draft --> Review". For charts of numbers, use '
            "add_chart_slide.",
            add_diagram_slide,
            {
                "deck": DECK,
                "title": {"type": "string"},
                "source": {
                    "type": "string",
                    "description": "Mermaid source, starting with the diagram type (flowchart LR, "
                    "sequenceDiagram, stateDiagram-v2, timeline, mindmap...)",
                },
                "notes": TEXT["notes"],
                "position": POSITION,
            },
            ["deck", "source"],
        ),
        McpTool(
            "add_chart_slide",
            "Add a chart slide",
            "Draw a chart from numbers and add it as a slide. Types: bar, horizontal_bar, "
            'stacked_bar, line, area, pie, scatter. Example: labels ["Q1","Q2","Q3"], series '
            '[{"name": "Revenue", "values": [12, 15, 19]}]. At most 8 series; a pie takes one.',
            add_chart_slide,
            {
                "deck": DECK,
                "title": {"type": "string"},
                **chart_props,
                "caption": TEXT["caption"],
                "notes": TEXT["notes"],
                "position": POSITION,
            },
            ["deck", "type", "labels", "series"],
        ),
        McpTool(
            "add_image_slide",
            "Add an image slide",
            "Add a slide showing a picture, from a web address or base64 data (PNG, JPEG, GIF "
            "or WebP). For charts of numbers, use add_chart_slide.",
            add_image_slide,
            {
                "deck": DECK,
                "url": {"type": "string", "description": "http(s) address of the image"},
                "data": {"type": "string", "description": "Base64 image data"},
                "title": {"type": "string"},
                "caption": TEXT["caption"],
                "notes": TEXT["notes"],
                "position": POSITION,
            },
            ["deck"],
        ),
        McpTool(
            "set_deck_theme",
            "Change the deck's look or title",
            "Change a deck's theme (a color set), its custom colors (hex per role: bg, ink for "
            "text, muted, accent, accent2) and its heading and body fonts, and optionally rename "
            "it. Give only what changes. Fonts: amy (the suite's), arial, calibri, verdana, "
            "trebuchet, georgia, times, courier; all but amy look the same in PowerPoint.",
            set_theme,
            {
                "deck": DECK,
                "theme": {"type": "string", "enum": list(model.THEMES)},
                "colors": {
                    "type": "object",
                    "properties": {r: {"type": "string"} for r in model.ROLES},
                    "description": 'Hex colors to override, like {"accent": "#E4572E"}',
                },
                "reset_colors": {"type": "boolean", "description": "Go back to the theme's colors"},
                "heading_font": {"type": "string", "enum": list(model.FONTS)},
                "body_font": {"type": "string", "enum": list(model.FONTS)},
                "title": {"type": "string", "description": "A new title (optional)"},
            },  # fmt: skip
            ["deck"],
        ),
        McpTool(
            "add_element",
            "Add a text box, shape, line or diagram",
            "Put a positioned text box, shape (rect, rounded, ellipse), line or diagram on a "
            "slide. The slide is 1280 wide and 720 tall, (0, 0) is the top left; keep 60-80 px "
            "margins. Text is Markdown ('- ' bullets, **bold**); a diagram's text is Mermaid "
            "source. A line goes from (x1, y1) to (x2, y2) (give those instead of x, y, w, h); "
            'end "arrow" makes it an arrow. A layout slide becomes a free slide, keeping its '
            "text in place. Pictures go on slides with add_image_slide.",
            add_element,
            {
                "deck": DECK,
                "slide_number": NUMBER,
                **ELEMENT,
                "kind": {"type": "string", "enum": ["text", "shape", "diagram", "line"]},
            },
            ["deck", "slide_number", "kind"],
        ),
        McpTool(
            "update_element",
            "Move or change an element",
            "Change an element on a free slide: its position or size (slide is 1280 x 720), "
            "text or style; to_front / to_back change the stacking. read_deck lists element ids.",
            update_element,
            {
                "deck": DECK,
                "slide_number": NUMBER,
                "element": {"type": "string"},
                **ELEMENT,
                "to_front": {"type": "boolean"},
                "to_back": {"type": "boolean"},
            },  # fmt: skip
            ["deck", "slide_number", "element"],
        ),
        McpTool(
            "arrange_elements",
            "Line up or group elements",
            "Arrange elements on a free slide: align them (one element aligns to the slide, "
            "several to the box around them), spread three or more out evenly "
            "(distribute_horizontally / distribute_vertically), or group them so they move as "
            "one (and ungroup). read_deck lists element ids and groups.",
            arrange_elements,
            {
                "deck": DECK,
                "slide_number": NUMBER,
                "elements": {"type": "array", "items": {"type": "string"}},
                "action": {"type": "string", "enum": list(model.ARRANGE)},
            },
            ["deck", "slide_number", "elements", "action"],
        ),
        McpTool(
            "delete_element",
            "Remove an element",
            "Remove one element from a free slide (the deck's history keeps it).",
            delete_element,
            {"deck": DECK, "slide_number": NUMBER, "element": {"type": "string"}},
            ["deck", "slide_number", "element"],
        ),
        McpTool(
            "delete_deck",
            "Delete a deck",
            "Move a deck to the trash.",
            delete_deck,
            {"deck": DECK},
            ["deck"],
            destructive=True,
        ),
    ]
