"""PowerPoint (.pptx) import.

Each slide becomes a layout slide when it clearly is one (a title slide, a title with bullets,
a title with one picture), so it stays easy to edit and for Amy to read. Anything else keeps
its shapes where they were, as a free slide, scaled into the 1280 x 720 space. Text keeps its
bullet levels, pictures are stored like uploads, and speaker notes come along.
"""

import io
import re

from amy_common.images import ImageError, Images
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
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


def _store(shape, images: Images) -> str | None:
    try:
        return images.save(shape.image.blob)
    except (ImageError, ValueError, AttributeError):
        return None  # a WMF/EMF or broken picture: skip it


def import_pptx(name: str, data: bytes, images: Images) -> tuple[str, dict]:
    """(title, deck) from a .pptx file. Raises ImportError_ for what can't be read."""
    try:
        prs = Presentation(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001 - any parse failure means "not a PowerPoint file"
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
    deck = model.clean_deck({"theme": "light", "slides": slides})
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
        elif shape.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE:
            others.append(shape)  # a drawn shape, even with text in it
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
            bullets = _placeholder_type(bodies[0]) is not None  # a body placeholder: bullets
            return {**base, "layout": "bullets", "title": title, "body": _body(bodies[0], bullets)}
    if len(pictures) == 1 and not others and len(bodies) <= 1:
        src_path = _store(pictures[0], images)
        if src_path:
            caption = _body(bodies[0], bullets=False).replace("\n", " ") if bodies else ""
            return {**base, "layout": "image", "title": title, "image": src_path,
                    **({"caption": caption} if caption else {})}  # fmt: skip

    # Anything else keeps its shapes where they were.
    els = []

    def geo(shape) -> dict:
        return {
            "x": Emu(shape.left or 0).inches * 96 * sx,
            "y": Emu(shape.top or 0).inches * 96 * sy,
            "w": Emu(shape.width or 0).inches * 96 * sx,
            "h": Emu(shape.height or 0).inches * 96 * sy,
        }

    for shape in src.shapes:
        ptype = _placeholder_type(shape)
        if ptype in IGNORED:
            continue
        if shape in pictures:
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
        elif shape in others:
            oval = "OVAL" in str(getattr(shape, "auto_shape_type", "")).upper()
            text = shape.text_frame.text.strip() if shape.has_text_frame else ""
            els.append({"kind": "shape", "shape": "ellipse" if oval else "rect", **geo(shape),
                        **({"text": text} if text else {}),
                        "style": {"fill": "accent", "align": "center", "valign": "middle",
                                  "size": _font_px(shape, sx) if text else 24}})  # fmt: skip
    for i, el in enumerate(els):
        el["z"] = i
    return {**base, "layout": "free", "elements": els[: model.MAX_ELEMENTS]}
