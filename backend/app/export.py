"""PowerPoint (.pptx) export: 16:9, each layout drawn as the editor draws it.

Positions are in the editor's slide pixels (1280 x 720, 96 per inch), so both share one set of
measurements (``deck.GEOMETRY``, mirrored in the frontend's slide styles). Free slides place
each element at its own position; grouped elements become a PowerPoint group, lines become
connectors with their arrowheads. Colors and fonts come from the deck's theme and style
(``deck.palette``).
"""

import io

from amy_common.images import Images
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

from app import deck as model

W, H = model.W, model.H
EMU_PER_PX = 9525

GEOMETRY = model.GEOMETRY


def px(v: float) -> Emu:
    return Emu(int(v * EMU_PER_PX))


def export_pptx(title: str, deck: dict, images: Images | None = None) -> bytes:
    prs = Presentation()
    prs.slide_width, prs.slide_height = px(W), px(H)
    prs.core_properties.title = title
    colors = model.palette(deck)
    _theme_fonts(prs, colors["heading_font"], colors["body_font"])
    blank = prs.slide_layouts[6]
    for s in deck.get("slides", []):
        slide = prs.slides.add_slide(blank)
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor.from_string(colors["bg"])
        _draw(slide.shapes, s, colors, images)
        if s.get("notes"):
            slide.notes_slide.notes_text_frame.text = s["notes"]
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _theme_fonts(prs, heading: str, body: str) -> None:
    """The deck's fonts as the file's theme fonts, so text added in PowerPoint matches."""
    from lxml import etree

    part = prs.slide_master.part.part_related_by(RT.THEME)
    root = etree.fromstring(part.blob)
    for tag, name in (("a:majorFont", heading), ("a:minorFont", body)):
        latin = root.find(f".//{qn(tag)}/{qn('a:latin')}")
        if latin is not None:
            latin.set("typeface", name)
    part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _draw(shapes, s: dict, c: dict, images: Images | None) -> None:
    layout = s["layout"]
    if layout == "free":
        _elements(shapes, s.get("elements") or [], c, images)
        return
    g = GEOMETRY[layout]
    head = c["heading_font"]
    if layout == "title":
        _bar(shapes, (W - 120) / 2, 196, 120, 6, c["accent"])
        _text(shapes, g["title"], s.get("title", ""), c["ink"], bold=True, align=PP_ALIGN.CENTER,
              anchor=MSO_ANCHOR.BOTTOM, font=head)  # fmt: skip
        _text(shapes, g["subtitle"], s.get("subtitle", ""), c["muted"], align=PP_ALIGN.CENTER,
              font=c["body_font"])  # fmt: skip
    elif layout == "section":
        _bar(shapes, 80, 250, 120, 6, c["accent"])
        _text(shapes, g["title"], s.get("title", ""), c["ink"], bold=True, anchor=MSO_ANCHOR.TOP,
              font=head)  # fmt: skip
        _text(shapes, g["subtitle"], s.get("subtitle", ""), c["muted"], font=c["body_font"])
    elif layout in ("bullets", "two_column", "comparison", "image_text"):
        _text(shapes, g["title"], s.get("title", ""), c["ink"], bold=True,
              anchor=MSO_ANCHOR.BOTTOM, font=head)  # fmt: skip
        _bar(shapes, 80, 158, 80, 4, c["accent"])
        names = {"bullets": ("body",), "two_column": ("left", "right"),
                 "comparison": ("left", "right"), "image_text": ("body",)}[layout]  # fmt: skip
        for name in names:
            _body(shapes, g[name], s.get(name, ""), c)
        if layout == "comparison":
            for name in ("left_title", "right_title"):
                _text(shapes, g[name], s.get(name, ""), c["accent"], bold=True,
                      anchor=MSO_ANCHOR.BOTTOM, font=head)  # fmt: skip
        if layout == "image_text":
            _picture(shapes, g["image"], s.get("image", ""), images, c)
    elif layout == "stat":
        _text(shapes, g["title"], s.get("title", ""), c["accent"], bold=True,
              align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.BOTTOM, font=head)  # fmt: skip
        _text(shapes, g["subtitle"], s.get("subtitle", ""), c["muted"], align=PP_ALIGN.CENTER,
              font=c["body_font"])  # fmt: skip
    elif layout == "image":
        has_title = bool(s.get("title"))
        box = g["image"] if has_title else (80, 50, 1120, 580, 0)
        if has_title:
            _text(shapes, g["title"], s["title"], c["ink"], bold=True, anchor=MSO_ANCHOR.BOTTOM,
                  font=head)  # fmt: skip
        _picture(shapes, box, s.get("image", ""), images, c)
        _text(shapes, g["caption"], s.get("caption", ""), c["muted"], align=PP_ALIGN.CENTER,
              font=c["body_font"])  # fmt: skip
    elif layout == "quote":
        _text(shapes, (110, 90, 200, 120, 120), "“", c["accent"], bold=True, font=head)
        _text(shapes, g["quote"], s.get("quote", ""), c["ink"], italic=True,
              anchor=MSO_ANCHOR.MIDDLE, font=c["body_font"])  # fmt: skip
        who = s.get("attribution", "")
        _text(shapes, g["attribution"], f"— {who}" if who else "", c["accent2"],
              font=c["body_font"])  # fmt: skip


def _flat(shape):
    """No shadow: PowerPoint's default shape style adds one, and Slides draws none."""
    sp_pr = shape._element.spPr
    if sp_pr.find(qn("a:effectLst")) is None:
        effects = sp_pr.makeelement(qn("a:effectLst"), {})
        ln = sp_pr.find(qn("a:ln"))
        if ln is not None:
            ln.addnext(effects)
        else:
            sp_pr.append(effects)
    return shape


def _bar(shapes, x, y, w, h, color: str) -> None:
    shape = shapes.add_shape(MSO_SHAPE.RECTANGLE, px(x), px(y), px(w), px(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string(color)
    shape.line.fill.background()
    _flat(shape)


def _frame(shapes, box):
    x, y, w, h, _ = box
    tb = shapes.add_textbox(px(x), px(y), px(w), px(h))
    tf = tb.text_frame
    tf.word_wrap = True
    for side in ("left", "right", "top", "bottom"):
        setattr(tf, f"margin_{side}", 0)
    return tf


def _style(run, size_px: float, color: str, bold=False, italic=False, code=False,
           font: str = "Arial") -> None:  # fmt: skip
    f = run.font
    f.size = Pt(size_px * 0.75)
    f.color.rgb = RGBColor.from_string(color)
    f.name = "Consolas" if code else font
    f.bold = bold or None
    f.italic = italic or None


def _text(shapes, box, text: str, color: str, bold=False, italic=False, align=None, anchor=None,
          font: str = "Arial"):  # fmt: skip
    if not text:
        return
    tf = _frame(shapes, box)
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
                   style == "code", font)  # fmt: skip


def _body(shapes, box, text: str, c: dict) -> None:
    paras = model.lines(text)
    if not paras:
        return
    tf = _frame(shapes, box)
    font = c["body_font"]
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
            _style(p.add_run(), size, c["accent"] if ln["kind"] == "bullet" else c["muted"],
                   font=font)  # fmt: skip
            p.runs[-1].text = marker
        for style, piece in model.runs(ln["text"]):
            r = p.add_run()
            r.text = piece
            _style(r, size, c["ink"], style == "bold", style == "italic", style == "code", font)


def _picture(shapes, box, src: str, images: Images | None, c: dict) -> None:
    found = images.read_src(src) if images and src else None
    x, y, w, h, _ = box
    if found is None or found[1] == "image/webp":
        if src:
            _text(
                shapes, (x, y + h / 2 - 20, w, 40, 20), "[image]", c["muted"], align=PP_ALIGN.CENTER
            )
        return
    from PIL import Image

    with Image.open(io.BytesIO(found[0])) as img:
        iw, ih = img.size
    scale = min(w / iw, h / ih)
    dw, dh = iw * scale, ih * scale
    shapes.add_picture(io.BytesIO(found[0]), px(x + (w - dw) / 2), px(y + (h - dh) / 2),
                             px(dw), px(dh))  # fmt: skip


FILL_ROLE = {"accent": "accent", "accent2": "accent2", "muted": "muted", "ink": "ink"}
ALIGN = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}
ANCHOR = {"top": MSO_ANCHOR.TOP, "middle": MSO_ANCHOR.MIDDLE, "bottom": MSO_ANCHOR.BOTTOM}


SHAPE_KIND = {"rect": MSO_SHAPE.RECTANGLE, "rounded": MSO_SHAPE.ROUNDED_RECTANGLE,
              "ellipse": MSO_SHAPE.OVAL}  # fmt: skip
DASH = {"dash": MSO_LINE_DASH_STYLE.DASH, "dot": MSO_LINE_DASH_STYLE.ROUND_DOT}
END = {"arrow": "triangle", "dot": "oval"}
ROUNDED = 16


def _elements(shapes, elements: list[dict], c: dict, images: Images | None) -> None:
    """Elements back to front; each group's members (kept next to each other by
    ``deck.clean_slide``) go into one PowerPoint group."""
    i = 0
    while i < len(elements):
        gid = elements[i].get("group")
        if not gid:
            _element(shapes, elements[i], c, images)
            i += 1
            continue
        group = shapes.add_group_shape()
        while i < len(elements) and elements[i].get("group") == gid:
            _element(group.shapes, elements[i], c, images)
            i += 1


def _element(shapes, el: dict, c: dict, images: Images | None) -> None:
    x, y, w, h = el["x"], el["y"], el["w"], el["h"]
    st = el.get("style") or {}
    if el["kind"] == "image":
        _picture(shapes, (x, y, w, h, 0), el.get("src", ""), images, c)
        return
    if el["kind"] == "diagram":
        _diagram_source(shapes, (x, y, w, h, 0), el.get("text", ""), c)
        return
    if el["kind"] == "line":
        _line(shapes, el, c)
        return
    if el["kind"] == "shape":
        kind = SHAPE_KIND.get(el.get("shape", "rect"), MSO_SHAPE.RECTANGLE)
        shape = shapes.add_shape(kind, px(x), px(y), px(w), px(h))
        if el.get("shape") == "rounded" and min(w, h) > 0:
            shape.adjustments[0] = min(0.5, ROUNDED / min(w, h))
        fill = st.get("fill", "accent")
        if fill == "none":
            shape.fill.background()
        else:
            shape.fill.solid()
            shape.fill.fore_color.rgb = RGBColor.from_string(
                c["bg"] if fill == "surface" else c[FILL_ROLE[fill]]
            )
        if st.get("stroke") in model.COLORS:
            shape.line.color.rgb = RGBColor.from_string(c[st["stroke"]])
            shape.line.width = Pt(st.get("width", 2) * 0.75)
        else:
            shape.line.fill.background()
        _flat(shape)
        tf = shape.text_frame
        tf.word_wrap = True
        for side, pad in (("left", 12), ("right", 12), ("top", 8), ("bottom", 8)):
            setattr(tf, f"margin_{side}", px(pad))
        if not el.get("text"):
            return
    else:
        tf = _frame(shapes, (x, y, w, h, 0))
    tf.vertical_anchor = ANCHOR.get(st.get("valign", "top"), MSO_ANCHOR.TOP)
    _paragraphs(tf, el.get("text", ""), st, c)


def _line(shapes, el: dict, c: dict) -> None:
    """A straight connector from the line's start to its end, with its color, width, dash and
    arrowheads (PowerPoint's "head" is the start of the line, "tail" its end)."""
    st = el.get("style") or {}
    x1, y1, x2, y2 = model.line_ends(el)
    conn = shapes.add_connector(MSO_CONNECTOR.STRAIGHT, px(x1), px(y1), px(x2), px(y2))
    line = conn.line
    line.color.rgb = RGBColor.from_string(c[st.get("stroke", "ink")])
    line.width = Pt(st.get("width", 3) * 0.75)
    if st.get("dash") in DASH:
        line.dash_style = DASH[st["dash"]]
    ln = line._get_or_add_ln()
    _flat(conn)
    for key, tag in (("start", "a:headEnd"), ("end", "a:tailEnd")):
        if st.get(key) in END:
            end = ln.makeelement(qn(tag), {"type": END[st[key]], "w": "med", "len": "med"})
            ln.append(end)


def _diagram_source(shapes, box, source: str, c: dict) -> None:
    """A diagram's Mermaid source as text: PowerPoint can't draw Mermaid (AMY-187)."""
    tf = _frame(shapes, box)
    label = tf.paragraphs[0].add_run()
    label.text = "Diagram (Mermaid source; Slides draws it)"
    _style(label, 14, c["muted"], italic=True, font=c["body_font"])
    for line in source.split("\n"):
        r = tf.add_paragraph().add_run()
        r.text = line
        _style(r, 14, c["ink"], code=True)


def _paragraphs(tf, text: str, st: dict, c: dict) -> None:
    """Element text: the same little Markdown as slide bodies, in the element's style."""
    size = st.get("size", 28)
    color = c[st.get("color", "ink")]
    font = c["heading_font" if st.get("font") == "heading" else "body_font"]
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
            _style(r, size, c["accent"] if ln["kind"] == "bullet" else c["muted"], font=font)
        for style, piece in model.runs(ln["text"]):
            r = p.add_run()
            r.text = piece
            _style(r, size, color, st.get("bold") or style == "bold",
                   st.get("italic") or style == "italic", style == "code", font)  # fmt: skip
