"""AMY-187: diagram elements and slides from Mermaid source."""

import io

from pptx import Presentation

from app import deck as model
from tests.conftest import AUTH
from tests.test_mcp import SLIDES, deck_of


def test_amy_187_add_diagram_slide(client, mcp):
    mcp.call("create_deck", title="Q3", slides=SLIDES)
    text, err = mcp.call("add_diagram_slide", deck="Q3", title="How it flows",
                         source="flowchart LR\n  Idea --> Draft --> Done", position=2)  # fmt: skip
    assert not err and "Added a flowchart diagram as slide 2" in text
    s = deck_of(client, "Q3")["deck"]["slides"][1]
    assert s["layout"] == "free"
    kinds = [e["kind"] for e in s["elements"]]
    assert kinds == ["text", "diagram"]
    assert s["elements"][1]["text"] == "flowchart LR\n  Idea --> Draft --> Done"
    read, _ = mcp.call("read_deck", deck="Q3")
    assert "diagram (Mermaid)" in read

    d = deck_of(client, "Q3")
    pptx = client.get(f"/api/decks/{d['id']}/export?format=pptx", headers=AUTH).content
    texts = [sh.text_frame.text for sh in Presentation(io.BytesIO(pptx)).slides[1].shapes
             if sh.has_text_frame]  # fmt: skip
    assert any("Diagram (Mermaid source" in t and "Idea --> Draft" in t for t in texts)


def test_amy_187_diagram_needs_a_type(mcp):
    mcp.call("create_deck", title="Q3", slides=SLIDES)
    text, err = mcp.call("add_diagram_slide", deck="Q3", source="A -> B")
    assert err and "Mermaid diagram type" in text
    text, err = mcp.call("add_element", deck="Q3", slide_number=1, kind="diagram",
                         x=80, y=80, w=600, h=400, text="nonsense")  # fmt: skip
    assert err and "Mermaid diagram type" in text


def test_amy_187_saved_diagram_keeps_its_source_even_while_broken():
    el = model.clean_element({"kind": "diagram", "x": 1, "y": 1, "w": 10, "h": 10,
                              "text": "flowchart LR\n  A -->"})  # fmt: skip
    assert el["text"] == "flowchart LR\n  A -->" and el["style"] == {}
    half = model.clean_element({"kind": "diagram", "text": "still typing"})
    assert half["text"] == "still typing"
