"""PowerPoint (.pptx) export: 16:9, each layout drawn as the editor draws it.

Positions are in the editor's slide pixels (1280 x 720, 96 per inch), so both share one set of
measurements (``GEOMETRY``, mirrored in the frontend's slide styles).
"""

import io

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Pt

from app import deck as model
from app.images import Images

W, H = 1280, 720
EMU_PER_PX = 9525  # 914400 EMU per inch / 96 px per inch

THEMES = {
    "dark": {
        "bg": "0A0612", "ink": "F5F0FF", "muted": "B9ABDB", "accent": "FF2E97", "accent2": "22E4FF",
    },
    "light": {
        "bg": "FFFFFF", "ink": "170C2B", "muted": "5B4D78", "accent": "C2006A", "accent2": "006A80",
    },
}  # fmt: skip
FONT = "Arial"

# x, y, w, h in slide pixels; size in pixels (points = px * 0.75).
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
    },  # fmt: skip
    "quote": {"quote": (140, 170, 1000, 330, 40), "attribution": (140, 520, 1000, 60, 24)},
}


def px(v: float) -> Emu:
    return Emu(int(v * EMU_PER_PX))


def export_pptx(title: str, deck: dict, images: Images | None = None) -> bytes:
    prs = Presentation()
    prs.slide_width, prs.slide_height = px(W), px(H)
    prs.core_properties.title = title
    colors = THEMES.get(deck.get("theme", "dark"), THEMES["dark"])
    blank = prs.slide_layouts[6]
    for s in deck.get("slides", []):
        slide = prs.slides.add_slide(blank)
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor.from_string(colors["bg"])
        _draw(slide, s, colors, images)
        if s.get("notes"):
            slide.notes_slide.notes_text_frame.text = s["notes"]
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _draw(slide, s: dict, c: dict, images: Images | None) -> None:
    layout = s["layout"]
    g = GEOMETRY[layout]
    if layout == "title":
        _bar(slide, (W - 120) / 2, 196, 120, 6, c["accent"])
        _text(slide, g["title"], s.get("title", ""), c["ink"], bold=True, align=PP_ALIGN.CENTER,
              anchor=MSO_ANCHOR.BOTTOM)  # fmt: skip
        _text(slide, g["subtitle"], s.get("subtitle", ""), c["muted"], align=PP_ALIGN.CENTER)
    elif layout == "section":
        _bar(slide, 80, 250, 120, 6, c["accent"])
        _text(slide, g["title"], s.get("title", ""), c["ink"], bold=True, anchor=MSO_ANCHOR.TOP)
        _text(slide, g["subtitle"], s.get("subtitle", ""), c["muted"])
    elif layout in ("bullets", "two_column"):
        _text(slide, g["title"], s.get("title", ""), c["ink"], bold=True, anchor=MSO_ANCHOR.BOTTOM)
        _bar(slide, 80, 158, 80, 4, c["accent"])
        for name in ("body",) if layout == "bullets" else ("left", "right"):
            _body(slide, g[name], s.get(name, ""), c)
    elif layout == "image":
        has_title = bool(s.get("title"))
        box = g["image"] if has_title else (80, 50, 1120, 580, 0)
        if has_title:
            _text(slide, g["title"], s["title"], c["ink"], bold=True, anchor=MSO_ANCHOR.BOTTOM)
        _picture(slide, box, s.get("image", ""), images, c)
        _text(slide, g["caption"], s.get("caption", ""), c["muted"], align=PP_ALIGN.CENTER)
    elif layout == "quote":
        _text(slide, (110, 90, 200, 120, 120), "“", c["accent"], bold=True)
        _text(
            slide, g["quote"], s.get("quote", ""), c["ink"], italic=True, anchor=MSO_ANCHOR.MIDDLE
        )
        who = s.get("attribution", "")
        _text(slide, g["attribution"], f"— {who}" if who else "", c["accent2"])


def _bar(slide, x, y, w, h, color: str) -> None:
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, px(x), px(y), px(w), px(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string(color)
    shape.line.fill.background()


def _frame(slide, box):
    x, y, w, h, _ = box
    tb = slide.shapes.add_textbox(px(x), px(y), px(w), px(h))
    tf = tb.text_frame
    tf.word_wrap = True
    for side in ("left", "right", "top", "bottom"):
        setattr(tf, f"margin_{side}", 0)
    return tf


def _style(run, size_px: float, color: str, bold=False, italic=False, code=False) -> None:
    f = run.font
    f.size = Pt(size_px * 0.75)
    f.color.rgb = RGBColor.from_string(color)
    f.name = "Consolas" if code else FONT
    f.bold = bold or None
    f.italic = italic or None


def _text(slide, box, text: str, color: str, bold=False, italic=False, align=None, anchor=None):
    if not text:
        return
    tf = _frame(slide, box)
    if anchor is not None:
        tf.vertical_anchor = anchor
    for i, line in enumerate(text.split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        if align is not None:
            p.alignment = align
        for style, piece in model.runs(line):
            r = p.add_run()
            r.text = piece
            _style(r, box[4], color, bold or style == "bold", italic or style == "italic",
                   style == "code")  # fmt: skip


def _body(slide, box, text: str, c: dict) -> None:
    paras = model.lines(text)
    if not paras:
        return
    tf = _frame(slide, box)
    size = box[4] if len(paras) <= 7 else max(16, box[4] - (len(paras) - 7) * 2)
    numbers: dict[int, int] = {}
    for i, ln in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(size * 0.75 * 0.45)
        indent = "    " * ln["level"]
        if ln["kind"] == "number":
            numbers[ln["level"]] = numbers.get(ln["level"], 0) + 1
            marker = f"{indent}{numbers[ln['level']]}. "
        else:
            numbers.pop(ln["level"], None)
            marker = (
                f"{indent}{'•' if ln['level'] == 0 else '–'}  " if ln["kind"] == "bullet" else ""
            )
        if marker:
            _style(p.add_run(), size, c["accent"] if ln["kind"] == "bullet" else c["muted"])
            p.runs[-1].text = marker
        for style, piece in model.runs(ln["text"]):
            r = p.add_run()
            r.text = piece
            _style(r, size, c["ink"], style == "bold", style == "italic", style == "code")


def _picture(slide, box, src: str, images: Images | None, c: dict) -> None:
    found = images.read_src(src) if images and src else None
    x, y, w, h, _ = box
    if found is None or found[1] == "image/webp":  # PowerPoint can't place WebP
        if src:
            _text(
                slide, (x, y + h / 2 - 20, w, 40, 20), "[image]", c["muted"], align=PP_ALIGN.CENTER
            )
        return
    from PIL import Image

    with Image.open(io.BytesIO(found[0])) as img:
        iw, ih = img.size
    scale = min(w / iw, h / ih)
    dw, dh = iw * scale, ih * scale
    slide.shapes.add_picture(io.BytesIO(found[0]), px(x + (w - dw) / 2), px(y + (h - dh) / 2),
                             px(dw), px(dh))  # fmt: skip
