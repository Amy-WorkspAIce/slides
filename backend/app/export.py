"""PowerPoint (.pptx) export: 16:9, each layout drawn as the editor draws it.

Positions are in the editor's slide pixels (1280 x 720, 96 per inch), so both share one set of
measurements (``deck.GEOMETRY``, mirrored in the frontend's slide styles). Free slides place
each element at its own position.
"""

import io

from amy_common.images import Images
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Pt

from app import deck as model

W, H = model.W, model.H
EMU_PER_PX = 9525

THEMES = {
    "dark": {
        "bg": "0A0612", "ink": "F5F0FF", "muted": "B9ABDB", "accent": "FF2E97", "accent2": "22E4FF",
    },
    "light": {
        "bg": "FFFFFF", "ink": "170C2B", "muted": "5B4D78", "accent": "C2006A", "accent2": "006A80",
    },
}  # fmt: skip
FONT = "Arial"

GEOMETRY = model.GEOMETRY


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
    if layout == "free":
        for el in s.get("elements") or []:
            _element(slide, el, c, images)
        return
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
    if found is None or found[1] == "image/webp":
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


FILL_ROLE = {"accent": "accent", "accent2": "accent2", "muted": "muted", "ink": "ink"}
ALIGN = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}
ANCHOR = {"top": MSO_ANCHOR.TOP, "middle": MSO_ANCHOR.MIDDLE, "bottom": MSO_ANCHOR.BOTTOM}


def _element(slide, el: dict, c: dict, images: Images | None) -> None:
    x, y, w, h = el["x"], el["y"], el["w"], el["h"]
    st = el.get("style") or {}
    if el["kind"] == "image":
        _picture(slide, (x, y, w, h, 0), el.get("src", ""), images, c)
        return
    if el["kind"] == "diagram":
        _diagram_source(slide, (x, y, w, h, 0), el.get("text", ""), c)
        return
    if el["kind"] == "shape":
        kind = MSO_SHAPE.OVAL if el.get("shape") == "ellipse" else MSO_SHAPE.RECTANGLE
        shape = slide.shapes.add_shape(kind, px(x), px(y), px(w), px(h))
        fill = st.get("fill", "accent")
        if fill == "none":
            shape.fill.background()
        else:
            shape.fill.solid()
            shape.fill.fore_color.rgb = RGBColor.from_string(
                c["bg"] if fill == "surface" else c[FILL_ROLE[fill]]
            )
        shape.line.fill.background()
        tf = shape.text_frame
        tf.word_wrap = True
        if not el.get("text"):
            return
    else:
        tf = _frame(slide, (x, y, w, h, 0))
    tf.vertical_anchor = ANCHOR.get(st.get("valign", "top"), MSO_ANCHOR.TOP)
    _paragraphs(tf, el.get("text", ""), st, c)


def _diagram_source(slide, box, source: str, c: dict) -> None:
    """A diagram's Mermaid source as text: PowerPoint can't draw Mermaid (AMY-187)."""
    tf = _frame(slide, box)
    label = tf.paragraphs[0].add_run()
    label.text = "Diagram (Mermaid source; Slides draws it)"
    _style(label, 14, c["muted"], italic=True)
    for line in source.split("\n"):
        r = tf.add_paragraph().add_run()
        r.text = line
        _style(r, 14, c["ink"], code=True)


def _paragraphs(tf, text: str, st: dict, c: dict) -> None:
    """Element text: the same little Markdown as slide bodies, in the element's style."""
    size = st.get("size", 28)
    color = c[st.get("color", "ink")]
    first = True
    numbers: dict[int, int] = {}
    for ln in model.lines(text):
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.alignment = ALIGN.get(st.get("align", "left"), PP_ALIGN.LEFT)
        p.space_after = Pt(size * 0.75 * 0.3)
        indent = "    " * ln["level"]
        marker = ""
        if ln["kind"] == "number":
            numbers[ln["level"]] = numbers.get(ln["level"], 0) + 1
            marker = f"{indent}{numbers[ln['level']]}. "
        elif ln["kind"] == "bullet":
            marker = f"{indent}{'•' if ln['level'] == 0 else '–'}  "
        if marker:
            r = p.add_run()
            r.text = marker
            _style(r, size, c["accent"] if ln["kind"] == "bullet" else c["muted"])
        for style, piece in model.runs(ln["text"]):
            r = p.add_run()
            r.text = piece
            _style(r, size, color, st.get("bold") or style == "bold",
                   st.get("italic") or style == "italic", style == "code")  # fmt: skip
