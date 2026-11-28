"""v0.2: free-form elements, .pptx import, and AI in the editor."""

import io
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.util import Inches, Pt

from app import deck as model
from app.config import Settings
from app.main import create_app
from tests.conftest import AUTH

EMU = 9525


def png(w=60, h=40) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (w, h), "#2a78d6").save(out, format="PNG")
    return out.getvalue()


def upload(client) -> str:
    r = client.post("/api/images", headers=AUTH, files={"file": ("a.png", png(), "image/png")})
    return r.json()["src"]


# ---- the element model ----


def test_elements_are_cleaned():
    src = "/images/" + "a" * 32 + ".png"
    slide = model.clean_slide({
        "layout": "free", "title": "dropped", "notes": "kept",
        "elements": [
            {"kind": "text", "x": 5000, "y": -9999, "w": 1, "h": "tall", "text": "Hi\x00", "z": 3,
             "style": {"size": 999, "bold": 1, "align": "justify", "color": "red"}},
            {"kind": "shape", "shape": "star", "x": 10, "y": 10, "w": 50, "h": 50, "z": 1,
             "style": {"fill": "nope"}},
            {"kind": "image", "src": src, "x": 0, "y": 0, "w": 100, "h": 100, "z": 2},
            {"kind": "image", "src": "https://evil.example/x.png"},
            {"kind": "video"},
        ],
    })  # fmt: skip
    assert "title" not in slide and slide["notes"] == "kept"
    kinds = [e["kind"] for e in slide["elements"]]
    assert kinds == ["shape", "image", "text"]  # bad ones dropped, sorted by z
    assert [e["z"] for e in slide["elements"]] == [0, 1, 2]
    text = slide["elements"][2]
    assert (text["x"], text["y"], text["w"], text["h"]) == (2560, -720, 4, 120)
    assert text["text"] == "Hi"
    assert text["style"] == {
        "size": 200,
        "bold": True,
        "align": "left",
        "valign": "top",
        "color": "ink",
    }
    assert (
        slide["elements"][0]["shape"] == "rect"
        and slide["elements"][0]["style"]["fill"] == "accent"
    )
    with pytest.raises(model.DeckError, match="kind"):
        model.clean_slide({"layout": "free", "elements": [{"kind": "video"}]}, strict=True)
    with pytest.raises(model.DeckError, match="stored in Slides"):
        model.clean_slide(
            {"layout": "free", "elements": [{"kind": "image", "src": "x"}]}, strict=True
        )


@pytest.mark.parametrize("layout", ["title", "section", "bullets", "two_column", "image", "quote"])
def test_every_layout_converts_in_place(layout):
    src = "/images/" + "b" * 32 + ".png"
    slide = {"id": "abcdef1234", "layout": layout, "title": "T", "subtitle": "S", "body": "- a\n- b",
             "left": "- l", "right": "- r", "image": src, "caption": "C", "quote": "Q",
             "attribution": "A", "notes": "N"}  # fmt: skip
    free = model.to_free(slide)
    assert free["layout"] == "free" and free["id"] == "abcdef1234" and free["notes"] == "N"
    texts = {e["text"]: e for e in free["elements"] if e.get("text")}
    for name in model.SHOWS[layout]:
        if name == "image":
            img = next(e for e in free["elements"] if e["kind"] == "image")
            assert img["src"] == src and (img["x"], img["y"], img["w"], img["h"]) == (
                80,
                150,
                1120,
                480,
            )
            continue
        value = slide[name] if name != "attribution" else "— A"
        el = texts[value]
        x, y, w, h, size = model.GEOMETRY[layout][name]
        assert (el["x"], el["y"], el["w"], el["h"], el["style"]["size"]) == (x, y, w, h, size)
    assert model.to_free(free) == free  # already free
    if layout in ("title", "section", "bullets", "two_column"):
        assert any(e["kind"] == "shape" for e in free["elements"])  # the accent bar


def test_free_slides_in_text_images_and_outline():
    src = "/images/" + "c" * 32 + ".png"
    deck = {"theme": "dark", "slides": [{"layout": "free", "elements": [
        {"kind": "text", "x": 80, "y": 60, "w": 600, "h": 100, "text": "Big **news**", "style": {"size": 48, "bold": True}},
        {"kind": "image", "src": src, "x": 700, "y": 100, "w": 400, "h": 300},
        {"kind": "shape", "shape": "ellipse", "x": 100, "y": 400, "w": 200, "h": 200, "text": "42"},
    ]}]}  # fmt: skip
    clean = model.clean_deck(deck)
    assert "Big **news**" in model.plain_text(clean) and "42" in model.plain_text(clean)
    assert model.image_names(clean) == {"c" * 32 + ".png"}
    out = model.outline("x", clean)
    assert "## Slide 1 (free)" in out and "text at x=80 y=60 w=600 h=100 · size 48, bold" in out
    assert "ellipse at x=100 y=400" in out and src in out
    assert model.slide_label(clean["slides"][0]) == "Big **news**"


# ---- API: convert, save, export ----


def test_convert_save_and_export_positions(client):
    src = upload(client)
    free = client.post(
        "/api/convert-free",
        headers=AUTH,
        json={"slide": {"layout": "bullets", "title": "Plan", "body": "- one"}},
    ).json()
    assert free["layout"] == "free" and len(free["elements"]) == 3
    free["elements"] += [
        {
            "kind": "shape",
            "shape": "ellipse",
            "x": 900,
            "y": 400,
            "w": 200,
            "h": 100,
            "z": 9,
            "text": "Go",
        },
        {"kind": "image", "src": src, "x": 640, "y": 200, "w": 300, "h": 200, "z": 10},
    ]
    doc = client.post(
        "/api/decks",
        headers=AUTH,
        json={"title": "Free", "deck": {"theme": "light", "slides": [free]}},
    ).json()
    assert [e["kind"] for e in doc["deck"]["slides"][0]["elements"]] == [
        "text",
        "shape",
        "text",
        "shape",
        "image",
    ]

    pptx = client.get(f"/api/decks/{doc['id']}/export", headers=AUTH).content
    shapes = list(Presentation(io.BytesIO(pptx)).slides[0].shapes)
    texts = {s.text_frame.text: s for s in shapes if s.has_text_frame and s.text_frame.text}
    plan = texts["Plan"]
    assert (plan.left, plan.top, plan.width, plan.height) == (
        80 * EMU,
        50 * EMU,
        1120 * EMU,
        100 * EMU,
    )
    assert plan.text_frame.paragraphs[0].runs[0].font.bold
    oval = texts["Go"]
    assert oval.auto_shape_type == MSO_SHAPE.OVAL and oval.left == 900 * EMU
    pics = [s for s in shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert len(pics) == 1  # contained in its 300 x 200 box (the image is 60 x 40: fills it)
    assert pics[0].left == 640 * EMU and pics[0].width == 300 * EMU


# ---- .pptx import ----


def make_pptx(widescreen=True) -> bytes:
    prs = Presentation()
    if widescreen:
        prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    prs.core_properties.title = "Imported deck"
    s1 = prs.slides.add_slide(prs.slide_layouts[0])
    s1.shapes.title.text = "Welcome"
    s1.placeholders[1].text = "An imported deck"
    s2 = prs.slides.add_slide(prs.slide_layouts[1])
    s2.shapes.title.text = "Agenda"
    tf = s2.placeholders[1].text_frame
    tf.text = "First"
    p = tf.add_paragraph()
    p.text = "Detail"
    p.level = 1
    r = tf.add_paragraph().add_run()
    r.text = "Bold point"
    r.font.bold = True
    s2.notes_slide.notes_text_frame.text = "Say hello"
    s3 = prs.slides.add_slide(prs.slide_layouts[5])
    s3.shapes.title.text = "A chart"
    s3.shapes.add_picture(io.BytesIO(png(200, 100)), Inches(1), Inches(2), Inches(4), Inches(2))
    s4 = prs.slides.add_slide(prs.slide_layouts[6])
    box = s4.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1))
    box.text_frame.text = "Free text"
    box.text_frame.paragraphs[0].runs[0].font.size = Pt(30)
    oval = s4.shapes.add_shape(MSO_SHAPE.OVAL, Inches(6), Inches(3), Inches(2), Inches(2))
    oval.text_frame.text = "42"
    s4.shapes.add_picture(io.BytesIO(png()), Inches(9), Inches(1), Inches(2), Inches(2))
    s4.shapes.add_textbox(Inches(1), Inches(5), Inches(5), Inches(1)).text_frame.text = "Second box"
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def test_pptx_import(client):
    r = client.post("/api/import", headers=AUTH,
                    files={"file": ("talk.pptx", make_pptx(), "application/octet-stream")})  # fmt: skip
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["title"] == "Imported deck" and doc["updated_by"] == "import"
    s = doc["deck"]["slides"]
    assert s[0] == {
        "id": s[0]["id"],
        "layout": "title",
        "title": "Welcome",
        "subtitle": "An imported deck",
    }
    assert s[1]["layout"] == "bullets" and s[1]["body"] == "- First\n  - Detail\n- **Bold point**"
    assert s[1]["notes"] == "Say hello"
    assert (
        s[2]["layout"] == "image"
        and s[2]["title"] == "A chart"
        and client.get(s[2]["image"]).status_code == 200
    )
    free = s[3]
    assert free["layout"] == "free"
    by_text = {e.get("text"): e for e in free["elements"]}
    ft = by_text["Free text"]
    assert (round(ft["x"]), round(ft["y"]), round(ft["w"])) == (96, 96, 480)
    assert ft["style"]["size"] == 40  # 30 pt
    assert by_text["42"]["kind"] == "shape" and by_text["42"]["shape"] == "ellipse"
    assert any(e["kind"] == "image" for e in free["elements"])

    # A 4:3 deck is scaled into 1280 x 720.
    r = client.post(
        "/api/import", headers=AUTH, files={"file": ("old.pptx", make_pptx(False), "x/y")}
    )
    old = {e.get("text"): e for e in r.json()["deck"]["slides"][3]["elements"]}
    assert round(old["Free text"]["x"]) == 128 and round(old["Free text"]["y"]) == 96

    bad = client.post("/api/import", headers=AUTH, files={"file": ("x.pptx", b"nope", "x/y")})
    assert bad.status_code == 400 and "PowerPoint" in bad.json()["detail"]
    assert (
        client.post(
            "/api/import", headers=AUTH, files={"file": ("x.key", b"nope", "x/y")}
        ).status_code
        == 400
    )


# ---- Amy's element tools ----


def test_amy_arranges_a_slide(client, mcp):
    mcp.call(
        "create_deck",
        title="Pitch",
        slides=[{"layout": "bullets", "title": "Why", "body": "- Fast"}],
    )
    text, err = mcp.call("add_element", deck="Pitch", slide_number=1, kind="shape", shape="ellipse",
                         x=1000, y=500, w=200, h=150, text="**3x**", fill="accent2", size=48)  # fmt: skip
    assert not err and "now a free slide" in text, text
    out, _ = mcp.call("read_deck", deck="Pitch")
    assert (
        "## Slide 1 (free)" in out
        and "ellipse at x=1000 y=500 w=200 h=150" in out
        and "fill accent2" in out
    )
    why = next(line for line in out.splitlines() if '"Why"' in line)
    eid = why.split("[", 1)[1].split("]", 1)[0]

    text, err = mcp.call(
        "update_element",
        deck="Pitch",
        slide_number=1,
        element=eid,
        x=100,
        text="Why now",
        to_front=True,
    )
    assert not err, text
    slide = client.get("/api/decks", headers=AUTH).json()[0]
    deck = client.get(f"/api/decks/{slide['id']}", headers=AUTH).json()["deck"]
    els = deck["slides"][0]["elements"]
    assert els[-1]["id"] == eid and els[-1]["x"] == 100 and els[-1]["text"] == "Why now"

    _, err = mcp.call("delete_element", deck="Pitch", slide_number=1, element=eid)
    assert not err
    for tool, args, advice in [
        ("update_element", {"element": "nope"}, "No element"),
        ("update_slide", {"title": "x"}, "free slide"),
        ("add_element", {"kind": "image", "x": 0, "y": 0, "w": 10, "h": 10}, "add_image_slide"),
    ]:
        text, err = mcp.call(tool, deck="Pitch", slide_number=1, **args)
        assert err and advice in text, (tool, text)
    mcp.call("add_slide", deck="Pitch", slide={"layout": "quote", "quote": "Q"})
    text, err = mcp.call("update_element", deck="Pitch", slide_number=2, element="x")
    assert err and "update_slide" in text


# ---- AI in the editor ----


class FakeAI:
    """The AI Platform's /v1 API: answers each job with canned JSON, by what the system prompt
    asks for."""

    def __init__(self):
        self.answers: dict[str, str] = {}
        self.requests: list[dict] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.headers.get("Authorization") != "Bearer ai-key":
            return httpx.Response(401, json={"detail": "bad key"})
        if request.url.path == "/v1/models":
            return httpx.Response(
                200, json={"data": [{"id": "ollama/embed-x"}, {"id": "ollama/qwen3:8b"}]}
            )
        body = json.loads(request.content)
        self.requests.append(body)
        system = body["messages"][0]["content"]
        key = next((k for k in self.answers if k in system), None)
        text = self.answers.get(key, "no json here")
        chunks = [text[i : i + 40] for i in range(0, len(text), 40)]
        sse = "".join(
            f"data: {json.dumps({'choices': [{'delta': {'content': c}}]})}\n\n" for c in chunks
        )
        return httpx.Response(
            200, text=sse + "data: [DONE]\n\n", headers={"content-type": "text/event-stream"}
        )


@pytest.fixture
def ai_client(tmp_path):
    fake = FakeAI()
    settings = Settings(data_dir=tmp_path, api_key="test-key", static_dir=tmp_path / "x",
                        ai_url="http://ai-platform:8484", ai_key="ai-key")  # fmt: skip
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handle))
    with TestClient(create_app(settings, http=http)) as c:
        yield c, fake


def test_ai_not_connected(client):
    assert client.get("/api/ai/models", headers=AUTH).json() == {
        "configured": False,
        "models": [],
        "error": None,
    }
    r = client.post("/api/ai/deck", headers=AUTH, json={"prompt": "A talk on bees"})
    assert r.status_code == 502 and "No AI Platform" in r.json()["detail"]


def test_ai_jobs(ai_client):
    client, fake = ai_client
    assert client.get("/api/ai/models", headers=AUTH).json()["models"] == ["ollama/qwen3:8b"]
    assert client.put(
        "/api/settings", headers=AUTH, json={"ai_model": "ollama/qwen3:8b"}
    ).json() == {"ai_model": "ollama/qwen3:8b"}

    fake.answers["presentation decks"] = "```json\n" + json.dumps({"title": "Bees", "slides": [
        {"layout": "title", "title": "Bees", "subtitle": "Why they matter", "notes": "Hi"},
        {"layout": "bullets", "title": "Facts", "body": "- Pollinate\n- Make honey"},
        {"layout": "image", "title": "No images", "image": "https://x/y.png"},
        {"layout": "free", "title": "No free"},
    ]}) + "\n```"  # fmt: skip
    r = client.post(
        "/api/ai/deck",
        headers=AUTH,
        json={"prompt": "A talk on bees", "slides": 4, "theme": "light"},
    )
    assert r.status_code == 200, r.text
    draft = r.json()
    assert draft["title"] == "Bees" and draft["deck"]["theme"] == "light"
    assert [s["layout"] for s in draft["deck"]["slides"]] == [
        "title",
        "bullets",
        "bullets",
        "bullets",
    ]
    assert "image" not in draft["deck"]["slides"][2]
    assert fake.requests[-1]["model"] == "ollama/qwen3:8b"
    assert client.get("/api/decks", headers=AUTH).json() == []  # a preview, not saved

    fake.answers["improve one presentation slide"] = (
        '{"layout": "bullets", "title": "Facts!", "body": "- Pollinate crops"}'
    )
    r = client.post(
        "/api/ai/rewrite",
        headers=AUTH,
        json={
            "slide": {"layout": "bullets", "title": "Facts", "body": "- a\n- b", "notes": "keep"},
            "mode": "shorter",
        },
    )
    assert r.json()["slide"]["title"] == "Facts!" and r.json()["slide"]["notes"] == "keep"
    assert "shorter" in fake.requests[-1]["messages"][1]["content"]

    free = client.post(
        "/api/convert-free",
        headers=AUTH,
        json={"slide": {"layout": "title", "title": "Old", "subtitle": "Sub"}},
    ).json()
    title_el = next(e for e in free["elements"] if e.get("text") == "Old")
    fake.answers["text on a presentation slide"] = json.dumps(
        [{"id": title_el["id"], "text": "New"}]
    )
    r = client.post(
        "/api/ai/rewrite",
        headers=AUTH,
        json={"slide": free, "mode": "custom", "instruction": "Make it about wasps"},
    )
    texts = [e.get("text") for e in r.json()["slide"]["elements"]]
    assert (
        "New" in texts and "Sub" in texts and "wasps" in fake.requests[-1]["messages"][1]["content"]
    )

    fake.answers["speaker notes"] = '{"notes": ["Open warmly.", "Explain the facts."]}'
    r = client.post(
        "/api/ai/notes",
        headers=AUTH,
        json={
            "title": "Bees",
            "slides": [
                {"layout": "title", "title": "Bees"},
                {"layout": "bullets", "title": "Facts"},
                {"layout": "quote", "quote": "Buzz"},
            ],
        },
    )
    assert r.json()["notes"] == ["Open warmly.", "Explain the facts.", ""]

    fake.answers["Split it"] = (
        '{"slides": [{"layout": "bullets", "title": "Part 1", "body": "- a"}, {"layout": "bullets", "title": "Part 2", "body": "- b"}]}'
    )
    r = client.post(
        "/api/ai/split",
        headers=AUTH,
        json={"slide": {"layout": "bullets", "title": "Too much", "body": "- a\n- b"}},
    )
    assert [s["title"] for s in r.json()["slides"]] == ["Part 1", "Part 2"]

    fake.answers.clear()
    r = client.post(
        "/api/ai/split",
        headers=AUTH,
        json={"slide": {"layout": "bullets", "title": "x", "body": "- a"}},
    )
    assert r.status_code == 502 and "expected format" in r.json()["detail"]
    r = client.post("/api/ai/split", headers=AUTH, json={"slide": {"layout": "bullets"}})
    assert r.status_code == 502 and "no text" in r.json()["detail"]
