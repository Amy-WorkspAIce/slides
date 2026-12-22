"""PowerPoint (.pptx) import.

Each slide becomes a layout slide when it clearly is one (a title slide, a title with bullets,
a title with one picture), so it stays easy to edit and for Amy to read. Anything else keeps
its shapes where they were, as a free slide, scaled into the 1280 x 720 space: groups stay
groups, connectors become lines (with their arrowheads). Text keeps its bullet levels, pictures
are stored like uploads, speaker notes come along, and the file's theme fonts become the deck's
heading and body fonts when Slides has them.
"""

import io
import re

from amy_common.images import ImageError, Images
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Emu

from app import deck as model

TITLE_TYPES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE}
IGNORED = {PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER}


class ImportError_(ValueError):
    """A file that can't be imported; the message says why."""


def _placeholder_type(shape):
    try:
        return shape.placeholder_format.type if shape.is_placeholder else None
    except ValueError:
        return None


def _paragraph_text(p) -> str:
    """A paragraph's text with **bold** and *italic* runs marked (as slide text uses)."""
    out = []
    for r in p.runs:
        t = r.text
        if not t:
            continue
        if r.font.bold and t.strip():
            t = f"**{t.strip()}**" + (" " if t.endswith(" ") else "")
        elif r.font.italic and t.strip():
            t = f"*{t.strip()}*" + (" " if t.endswith(" ") else "")
        out.append(t)
    return re.sub(r"\s+", " ", "".join(out)).strip()


def _body(shape, bullets: bool) -> str:
    """A text frame as slide Markdown: bullet paragraphs (with their indent levels) or plain
    lines."""
    lines = []
    for p in shape.text_frame.paragraphs:
        text = _paragraph_text(p)
        if not text:
            continue
        lines.append(f"{'  ' * min(p.level, 3)}- {text}" if bullets else text)
    return "\n".join(lines)


def _font_px(shape, sx: float) -> int:
    for p in shape.text_frame.paragraphs:
        for r in p.runs:
            if r.font.size:
                return max(8, min(200, round(r.font.size.pt / 0.75 * sx)))
    return 28


def _theme_fonts(prs) -> dict:
    """The file's theme fonts as deck style: {"heading_font": key, "body_font": key} for those
    Slides offers (Calibri, Georgia...)."""
    by_name = {v: k for k, v in model.FONTS.items() if k != "amy"}
    try:
        theme = prs.slide_master.part.part_related_by(RT.THEME)
        from lxml import etree

        root = etree.fromstring(theme.blob)
    except Exception:  # noqa: BLE001
        return {}
    out = {}
    for tag, key in (("a:majorFont", "heading_font"), ("a:minorFont", "body_font")):
        latin = root.find(f".//{qn(tag)}/{qn('a:latin')}")
        name = latin.get("typeface") if latin is not None else None
        if name in by_name:
            out[key] = by_name[name]
    return out


def _flatten(shapes, place, group: str | None = None):
    """Every shape on a slide with its box in slide EMU and the group it belongs to (nested
    groups count as their outermost group): (shape, (x, y, w, h), place, group)."""
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            xfrm = shape._element.grpSpPr.find(qn("a:xfrm"))
            off, ext = xfrm.find(qn("a:off")), xfrm.find(qn("a:ext"))
            ch_off, ch_ext = xfrm.find(qn("a:chOff")), xfrm.find(qn("a:chExt"))
            if None in (off, ext, ch_off, ch_ext):
                continue
            ox, oy = int(off.get("x")), int(off.get("y"))
            kx = int(ext.get("cx")) / max(1, int(ch_ext.get("cx")))
            ky = int(ext.get("cy")) / max(1, int(ch_ext.get("cy")))
            cx, cy = int(ch_off.get("x")), int(ch_off.get("y"))

            def inner(x, y, w, h, ox=ox, oy=oy, kx=kx, ky=ky, cx=cx, cy=cy):
                return place(ox + (x - cx) * kx, oy + (y - cy) * ky, w * kx, h * ky)

            yield from _flatten(shape.shapes, inner, group or model.new_id())
            continue
        yield shape, place, group


def _auto_shape(shape) -> str:
    try:
        kind = shape.auto_shape_type
    except (ValueError, NotImplementedError):
        return "rect"
    if kind == MSO_SHAPE.OVAL:
        return "ellipse"
    if kind in (MSO_SHAPE.ROUNDED_RECTANGLE, MSO_SHAPE.ROUND_2_SAME_RECTANGLE):
        return "rounded"
    return "rect"


def _line_style(shape, sx: float) -> dict:
    """A connector's width, dash and arrowheads as line style (its color becomes the theme's
    text color: the deck's colors are the theme's)."""
    style: dict = {"stroke": "ink"}
    ln = shape._element.spPr.find(qn("a:ln"))
    if ln is None:
        return style
    if ln.get("w"):
        style["width"] = max(1, round(int(ln.get("w")) / 9525 * sx))
    dash = ln.find(qn("a:prstDash"))
    if dash is not None and dash.get("val") not in (None, "solid"):
        style["dash"] = "dot" if "dot" in dash.get("val", "").lower() else "dash"
    for tag, key in (("a:headEnd", "start"), ("a:tailEnd", "end")):
        end = ln.find(qn(tag))
        kind = end.get("type") if end is not None else None
        if kind in ("triangle", "arrow", "stealth"):
            style[key] = "arrow"
        elif kind in ("oval", "diamond"):
            style[key] = "dot"
    return style


def _store(shape, images: Images) -> str | None:
    try:
        return images.save(shape.image.blob)
    except (ImageError, ValueError, AttributeError):
        return None


def import_pptx(name: str, data: bytes, images: Images) -> tuple[str, dict]:
    """(title, deck) from a .pptx file. Raises ImportError_ for what can't be read."""
    try:
        prs = Presentation(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001
        raise ImportError_("That doesn't look like a PowerPoint file (.pptx).") from exc
    sw = Emu(prs.slide_width or 12192000).inches * 96
    sh = Emu(prs.slide_height or 6858000).inches * 96
    sx, sy = model.W / sw, model.H / sh
    slides = []
    for src in list(prs.slides)[: model.MAX_SLIDES]:
        slides.append(_slide(src, images, sx, sy))
    if not slides:
        slides = model.empty_deck()["slides"]
    title = (prs.core_properties.title or "").strip()
    if not title:
        first = slides[0]
        title = (
            first.get("title")
            or model.slide_label(first)
            or re.sub(r"\.pptx$", "", name, flags=re.I)
        )
    deck = model.clean_deck({"theme": "light", "style": _theme_fonts(prs), "slides": slides})
    return title.strip()[:300] or "Imported", deck


def _slide(src, images: Images, sx: float, sy: float) -> dict:
    title_shape = None
    subtitle = None
    bodies, pictures, others = [], [], []
    for shape in src.shapes:
        ptype = _placeholder_type(shape)
        if ptype in IGNORED:
            continue
        if ptype in TITLE_TYPES and shape.has_text_frame and title_shape is None:
            title_shape = shape
        elif ptype == PP_PLACEHOLDER.SUBTITLE and shape.has_text_frame:
            subtitle = shape
        elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE or (
            ptype == PP_PLACEHOLDER.PICTURE and hasattr(shape, "image")
        ):
            pictures.append(shape)
        elif shape.shape_type in (MSO_SHAPE_TYPE.AUTO_SHAPE, MSO_SHAPE_TYPE.GROUP,
                                  MSO_SHAPE_TYPE.LINE):  # fmt: skip
            others.append(shape)
        elif shape.has_text_frame and shape.text_frame.text.strip():
            bodies.append(shape)
    title = title_shape.text_frame.text.strip() if title_shape else ""
    notes = ""
    if src.has_notes_slide:
        notes = (
            src.notes_slide.notes_text_frame.text.strip()
            if src.notes_slide.notes_text_frame
            else ""
        )
    base = {"id": model.new_id(), **({"notes": notes} if notes else {})}

    if not pictures and not others:
        if subtitle is not None and not bodies:
            return {**base, "layout": "title", "title": title,
                    "subtitle": _body(subtitle, bullets=False)}  # fmt: skip
        if not bodies and title:
            return {**base, "layout": "title", "title": title}
        if len(bodies) == 1:
            bullets = _placeholder_type(bodies[0]) is not None
            return {**base, "layout": "bullets", "title": title, "body": _body(bodies[0], bullets)}
    if len(pictures) == 1 and not others and len(bodies) <= 1:
        src_path = _store(pictures[0], images)
        if src_path:
            caption = _body(bodies[0], bullets=False).replace("\n", " ") if bodies else ""
            return {**base, "layout": "image", "title": title, "image": src_path,
                    **({"caption": caption} if caption else {})}  # fmt: skip

    els = []

    def slide_px(x, y, w, h) -> dict:
        k = 96 / 914400
        return {"x": x * k * sx, "y": y * k * sy, "w": w * k * sx, "h": h * k * sy}

    for shape, place, group in _flatten(src.shapes, slide_px):
        ptype = _placeholder_type(shape)
        if ptype in IGNORED:
            continue
        start = len(els)

        def geo(shape, place=place) -> dict:
            return place(shape.left or 0, shape.top or 0, shape.width or 0, shape.height or 0)

        if shape.shape_type == MSO_SHAPE_TYPE.LINE and hasattr(shape, "begin_x"):
            a = place(shape.begin_x, shape.begin_y, 0, 0)
            b = place(shape.end_x, shape.end_y, 0, 0)
            els.append({"kind": "line", **model.line_box(a["x"], a["y"], b["x"], b["y"]),
                        "style": _line_style(shape, sx)})  # fmt: skip
        elif shape in pictures or (group and shape.shape_type == MSO_SHAPE_TYPE.PICTURE):
            path = _store(shape, images)
            if path:
                els.append({"kind": "image", "src": path, **geo(shape)})
        elif shape is title_shape and title:
            els.append({"kind": "text", "text": title, **geo(shape),
                        "style": {"size": _font_px(shape, sx), "bold": True}})  # fmt: skip
        elif shape in bodies or shape is subtitle:
            bullets = ptype is not None and ptype not in (PP_PLACEHOLDER.SUBTITLE,)
            els.append({"kind": "text", "text": _body(shape, bullets), **geo(shape),
                        "style": {"size": _font_px(shape, sx),
                                  "color": "muted" if shape is subtitle else "ink"}})  # fmt: skip
        elif shape in others or (group and shape.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE):
            kind = _auto_shape(shape)
            text = shape.text_frame.text.strip() if shape.has_text_frame else ""
            els.append({"kind": "shape", "shape": kind, **geo(shape),
                        **({"text": text} if text else {}),
                        "style": {"fill": "accent", "align": "center", "valign": "middle",
                                  "size": _font_px(shape, sx) if text else 24}})  # fmt: skip
        elif group and shape.has_text_frame and shape.text_frame.text.strip():
            els.append({"kind": "text", "text": _body(shape, False), **geo(shape),
                        "style": {"size": _font_px(shape, sx)}})  # fmt: skip
        for el in els[start:]:
            if group:
                el["group"] = group
    for i, el in enumerate(els):
        el["z"] = i
    return {**base, "layout": "free", "elements": els[: model.MAX_ELEMENTS]}
