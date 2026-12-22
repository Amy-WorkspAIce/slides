"""Themes, fonts, more layouts, lines and arrows, groups, align and distribute (AMY-38, AMY-40)."""

import io

import pytest
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn

from app import deck as model
from app.export import export_pptx
from app.importer import import_pptx
from tests.conftest import AUTH


def box(eid, x, y, w=100, h=50, **extra):
    return {"id": eid, "kind": "shape", "x": x, "y": y, "w": w, "h": h, "z": 0, **extra}


@pytest.mark.parametrize("theme", model.THEMES)
def test_every_theme_is_readable(theme):
    c = model.palette({"theme": theme})
    assert model.contrast(c["ink"], c["bg"]) >= 7
    assert model.contrast(c["muted"], c["bg"]) >= 4.5
    assert model.contrast(c["accent"], c["bg"]) >= 3
    assert model.contrast(c["accent2"], c["bg"]) >= 3


def test_style_is_cleaned_and_kept():
    deck = model.clean_deck({
        "theme": "ocean",
        "style": {"colors": {"accent": "#e4572e", "ink": "red", "nope": "#000000"},
                  "heading_font": "georgia", "body_font": "comic"},
        "slides": [],
    })  # fmt: skip
    assert deck["theme"] == "ocean"
    assert deck["style"] == {"colors": {"accent": "E4572E"}, "heading_font": "georgia"}
    look = model.palette(deck)
    assert look["accent"] == "E4572E" and look["bg"] == model.PALETTES["ocean"][0]
    assert look["heading_font"] == "Georgia" and look["body_font"] == "Arial"
    assert "style" not in model.clean_deck({"style": {"heading_font": "amy"}, "slides": []})
    assert model.clean_deck({"theme": "neon", "slides": []})["theme"] == "dark"


def test_lines_keep_direction_and_style():
    el = model.clean_element({"kind": "line", **model.line_box(900, 100, 300, 100),
                              "style": {"end": "arrow", "dash": "dot", "width": 99}})  # fmt: skip
    assert el["h"] == 0 and el["w"] == 600 and el.get("flip_h") and not el.get("flip_v")
    assert model.line_ends(el) == (900, 100, 300, 100)
    assert el["style"] == {"stroke": "ink", "width": 24, "dash": "dot", "start": "none",
                           "end": "arrow"}  # fmt: skip
    shape = model.clean_element(box("a" * 10, 0, 0, style={"stroke": "accent", "width": 4}))
    assert shape["style"]["stroke"] == "accent" and shape["style"]["width"] == 4
    assert "stroke" not in model.clean_element(box("a" * 10, 0, 0))["style"]


def test_group_members_stay_together_and_lone_groups_dissolve():
    g = "b" * 10
    slide = model.clean_slide({"layout": "free", "elements": [
        box("a000000001", 0, 0, z=0, group=g),
        box("a000000002", 0, 0, z=1),
        box("a000000003", 0, 0, z=2, group=g),
        box("a000000004", 0, 0, z=3, group="c" * 10),
    ]})  # fmt: skip
    ids = [e["id"] for e in slide["elements"]]
    assert ids == ["a000000002", "a000000001", "a000000003", "a000000004"]
    assert [e["z"] for e in slide["elements"]] == [0, 1, 2, 3]
    assert "group" not in slide["elements"][3]


def test_align_and_distribute():
    els = [box("a000000001", 100, 100), box("a000000002", 300, 260, 200, 80),
           box("a000000003", 700, 40)]  # fmt: skip
    left = model.arrange(els, ["a000000001", "a000000002"], "align_left")
    assert [e["x"] for e in left] == [100, 100, 700]
    alone = model.arrange(els, ["a000000003"], "align_center")
    assert alone[2]["x"] == (1280 - 100) / 2
    mid = model.arrange(els, [e["id"] for e in els], "align_middle")
    centers = {e["y"] + e["h"] / 2 for e in mid}
    assert len(centers) == 1
    spread = model.arrange(els, [e["id"] for e in els], "distribute_horizontally")
    xs = sorted((e["x"], e["w"]) for e in spread)
    gaps = [xs[i + 1][0] - (xs[i][0] + xs[i][1]) for i in range(2)]
    assert xs[0][0] == 100 and xs[-1][0] == 700 and gaps[0] == pytest.approx(gaps[1])
    with pytest.raises(model.DeckError, match="three or more"):
        model.arrange(els[:2], ["a000000001", "a000000002"], "distribute_vertically")


def test_group_then_align_moves_the_group_as_one():
    els = [box("a000000001", 100, 100), box("a000000002", 300, 300), box("a000000003", 600, 500)]
    grouped = model.arrange(els, ["a000000001", "a000000002"], "group")
    gid = grouped[0]["group"]
    assert grouped[1]["group"] == gid and "group" not in grouped[2]
    moved = model.arrange(grouped, ["a000000001", "a000000003"], "align_top")
    by = {e["id"]: e for e in moved}
    assert by["a000000001"]["y"] == 100 and by["a000000002"]["y"] == 300
    assert by["a000000003"]["y"] == 100
    apart = model.arrange(moved, ["a000000002"], "ungroup")
    assert not any(e.get("group") for e in apart)


@pytest.mark.parametrize("layout", ["comparison", "image_text", "stat"])
def test_new_layouts_convert_to_free_in_place(layout):
    src = "/images/" + "a" * 32 + ".png"
    slide = model.clean_slide({"layout": layout, "title": "42%", "subtitle": "of people",
                               "body": "- one", "left_title": "Before", "left": "- a",
                               "right_title": "After", "right": "- b", "image": src})  # fmt: skip
    free = model.to_free(slide)
    texts = {e.get("text") for e in free["elements"]}
    shown = [slide[f] for f in model.SHOWS[layout] if f != "image"]
    assert set(shown) <= texts
    if layout == "image_text":
        assert any(e["kind"] == "image" for e in free["elements"])
    heads = [e for e in free["elements"] if e.get("text") == "42%"]
    assert heads[0]["style"]["font"] == "heading"


def _deck() -> dict:
    g = "d" * 10
    return model.clean_deck({
        "theme": "paper",
        "style": {"colors": {"accent": "#E4572E"}, "heading_font": "georgia",
                  "body_font": "verdana"},
        "slides": [
            {"layout": "comparison", "title": "Then and now", "left_title": "Then",
             "left": "- slow", "right_title": "Now", "right": "- fast"},
            {"layout": "stat", "title": "42%", "subtitle": "of decks have arrows"},
            {"layout": "free", "elements": [
                {"kind": "shape", "shape": "rounded", "x": 100, "y": 100, "w": 300, "h": 160,
                 "text": "Start", "group": g, "z": 0, "style": {"stroke": "ink", "width": 3}},
                {"kind": "text", "x": 100, "y": 280, "w": 300, "h": 60, "text": "under",
                 "group": g, "z": 1, "style": {"font": "heading"}},
                {"kind": "line", **model.line_box(800, 400, 420, 180), "z": 2,
                 "style": {"end": "arrow", "stroke": "accent", "width": 4, "dash": "dash"}},
            ]},
        ],
    })  # fmt: skip


def test_export_draws_groups_lines_fonts_and_colors():
    prs = Presentation(io.BytesIO(export_pptx("Look", _deck())))
    s1, s2, s3 = prs.slides
    fonts = {r.font.name for sh in s1.shapes if sh.has_text_frame
             for p in sh.text_frame.paragraphs for r in p.runs}  # fmt: skip
    assert fonts == {"Georgia", "Verdana"}
    num = next(sh for sh in s2.shapes if sh.has_text_frame and sh.text_frame.text == "42%")
    assert str(num.text_frame.paragraphs[0].runs[0].font.color.rgb) == "E4572E"
    assert str(s3.background.fill.fore_color.rgb) == model.PALETTES["paper"][0]
    kinds = [sh.shape_type for sh in s3.shapes]
    assert kinds == [MSO_SHAPE_TYPE.GROUP, MSO_SHAPE_TYPE.LINE]
    group, line = s3.shapes
    assert len(group.shapes) == 2
    assert round(group.left / 9525) == 100 and round(group.width / 9525) == 300
    assert (round(line.begin_x / 9525), round(line.begin_y / 9525)) == (800, 400)
    assert (round(line.end_x / 9525), round(line.end_y / 9525)) == (420, 180)
    ln = line._element.spPr.find(qn("a:ln"))
    assert ln.find(qn("a:tailEnd")).get("type") == "triangle"
    assert ln.find(qn("a:headEnd")) is None
    assert ln.find(qn("a:prstDash")).get("val") == "dash"


def test_import_brings_back_groups_lines_and_fonts(tmp_path):
    from amy_common.images import Images

    _, deck = import_pptx("look.pptx", export_pptx("Look", _deck()), Images(tmp_path))
    assert deck["style"] == {"heading_font": "georgia", "body_font": "verdana"}
    free = deck["slides"][2]
    assert free["layout"] == "free"
    groups = [e.get("group") for e in free["elements"]]
    assert groups[0] and groups[0] == groups[1] and not groups[2]
    assert free["elements"][0]["shape"] == "rounded"
    line = free["elements"][2]
    assert line["kind"] == "line"
    assert [round(v) for v in model.line_ends(line)] == [800, 400, 420, 180]
    assert line["style"]["end"] == "arrow" and line["style"]["dash"] == "dash"


def test_amy_sets_the_look_draws_arrows_and_arranges(client, mcp):
    mcp.call("create_deck", title="Plan", slides=[{"layout": "title", "title": "Plan"}])
    text, err = mcp.call("set_deck_theme", deck="Plan", theme="forest",
                         colors={"accent": "#E4572E"}, heading_font="georgia")  # fmt: skip
    assert not err and "forest" in text
    text, err = mcp.call("set_deck_theme", deck="Plan", colors={"ink": "#13281D"})
    assert not err and "hard to read" in text
    text, err = mcp.call("set_deck_theme", deck="Plan", colors={"ink": "green"})
    assert err and "hex" in text
    deck = client.get("/api/decks", headers=AUTH).json()[0]
    assert deck["cover"]["style"]["heading_font"] == "georgia"

    text, err = mcp.call("add_element", deck="Plan", slide_number=1, kind="line", x1=900,
                         y1=600, x2=400, y2=600, end="arrow")  # fmt: skip
    assert not err, text
    read, _ = mcp.call("read_deck", deck="Plan")
    assert "line from (900, 600) to (400, 600)" in read and "end arrow" in read
    full = client.get(f"/api/decks/{deck['id']}", headers=AUTH).json()["deck"]
    ids = [e["id"] for e in full["slides"][0]["elements"]]
    text, err = mcp.call("arrange_elements", deck="Plan", slide_number=1, elements=ids[:2],
                         action="group")  # fmt: skip
    assert not err, text
    read, _ = mcp.call("read_deck", deck="Plan")
    assert read.count("group ") == 2
    text, err = mcp.call("arrange_elements", deck="Plan", slide_number=1, elements=ids[:1],
                         action="distribute_horizontally")  # fmt: skip
    assert err and "three or more" in text


def test_the_editor_mirrors_the_backend_themes_fonts_and_layouts():
    import re
    from pathlib import Path

    src = Path(__file__).resolve().parents[2] / "frontend" / "src"
    look = (src / "look.ts").read_text(encoding="utf-8")
    for theme, colors in model.PALETTES.items():
        m = re.search(rf"^\s+{theme}: \{{([^}}]+)\}}", look, re.M)
        assert m, theme
        found = dict(re.findall(r'(\w+): "([0-9A-F]{6})"', m[1]))
        assert found == dict(zip(model.ROLES, colors, strict=True)), theme
    pptx = dict(re.findall(r'^\s+(\w+): \{ label: .*pptx: "([^"]+)" \}', look, re.M))
    assert pptx == model.FONTS
    api = (src / "api.ts").read_text(encoding="utf-8")
    layouts = re.search(r"export const LAYOUTS = \[([^\]]+)\]", api)[1]
    assert tuple(re.findall(r'"(\w+)"', layouts)) == model.LAYOUTS
    themes = re.search(r"export const THEMES = \[([^\]]+)\]", api)[1]
    assert tuple(re.findall(r'"(\w+)"', themes)) == model.THEMES
