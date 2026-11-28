"""Amy's tools over MCP: the protocol, and each tool against real decks."""

import base64
import io

from PIL import Image

from tests.conftest import AUTH

SLIDES = [
    {"layout": "title", "title": "Q3 review", "subtitle": "Team update"},
    {
        "layout": "bullets",
        "title": "Highlights",
        "body": "- Shipped Docs\n- Hired two",
        "notes": "Smile.",
    },
]


def deck_of(client, ref: str) -> dict:
    found = client.app.state.decks.find(ref)
    assert found is not None
    return found


def test_protocol(client, mcp):
    init = mcp.rpc("initialize", {"protocolVersion": "2025-06-18"}).json()["result"]
    assert init["serverInfo"]["name"] == "Slides" and "slides" in init["instructions"]
    tools = {t["name"]: t for t in mcp.rpc("tools/list").json()["result"]["tools"]}
    assert set(tools) == {
        "list_decks", "read_deck", "create_deck", "add_slide", "update_slide", "move_slide",
        "delete_slide", "add_chart_slide", "add_image_slide", "set_deck_theme", "delete_deck", "add_element", "update_element", "delete_element",
    }  # fmt: skip
    assert tools["read_deck"]["annotations"]["readOnlyHint"] is True
    assert tools["list_decks"]["annotations"]["readOnlyHint"] is True
    assert tools["delete_slide"]["annotations"]["destructiveHint"] is False
    assert tools["delete_deck"]["annotations"]["destructiveHint"] is True
    assert (
        client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401
    )
    evil = mcp.rpc("ping", headers={"Origin": "http://evil.example"})
    assert evil.status_code == 403
    text, err = mcp.call("read_deck")
    assert err and "Missing: deck" in text


def test_create_read_list(client, mcp):
    text, err = mcp.call("list_decks")
    assert not err and "no decks yet" in text
    text, err = mcp.call("create_deck", title="Q3", slides=SLIDES, theme="light")
    assert not err and "2 slide(s)" in text
    text, _ = mcp.call("list_decks", query="hired")
    assert '"Q3"' in text and "2 slides" in text
    text, err = mcp.call("read_deck", deck="Q3")
    assert not err
    assert "Theme: light · 2 slides" in text
    assert "## Slide 2 (bullets)" in text and "- Shipped Docs" in text and "Notes: Smile." in text
    # Amy is told about mistakes in a way she can fix.
    text, err = mcp.call("create_deck", title="Bad", slides=[{"layout": "marquee"}])
    assert err and "Use one of: title, section" in text
    text, err = mcp.call("read_deck", deck="Nope")
    assert err and 'No deck "Nope"' in text and '"Q3"' in text
    # A deck made with no slides gets a title slide.
    mcp.call("create_deck", title="Empty one")
    assert deck_of(client, "Empty one")["deck"]["slides"][0]["title"] == "Empty one"


def test_slide_edits(client, mcp):
    mcp.call("create_deck", title="Q3", slides=SLIDES)
    text, err = mcp.call("add_slide", deck="Q3", slide={"layout": "quote", "quote": "Ship it."})
    assert not err and "Added slide 3 (quote)" in text
    text, err = mcp.call("add_slide", deck="Q3", position=2,
                         slide={"layout": "section", "title": "Part one"})  # fmt: skip
    assert not err and "Added slide 2" in text
    titles = [s.get("title") for s in deck_of(client, "Q3")["deck"]["slides"]]
    assert titles == ["Q3 review", "Part one", "Highlights", None]

    text, err = mcp.call("update_slide", deck="Q3", slide_number=3, body="- Only this", notes="")
    assert not err and "Updated slide 3" in text
    s3 = deck_of(client, "Q3")["deck"]["slides"][2]
    assert s3["body"] == "- Only this" and "notes" not in s3 and s3["title"] == "Highlights"
    text, err = mcp.call("update_slide", deck="Q3", slide_number=3, layout="two_column",
                         left="- a", right="- b")  # fmt: skip
    assert not err and deck_of(client, "Q3")["deck"]["slides"][2]["layout"] == "two_column"
    # Hidden fields are kept and Amy is told.
    text, _ = mcp.call("read_deck", deck="Q3")
    assert "Kept but not shown in this layout: body" in text

    text, err = mcp.call("move_slide", deck="Q3", slide_number=4, to=1)
    assert not err and deck_of(client, "Q3")["deck"]["slides"][0]["layout"] == "quote"
    text, err = mcp.call("delete_slide", deck="Q3", slide_number=1)
    assert not err and len(deck_of(client, "Q3")["deck"]["slides"]) == 3

    for args, advice in [
        ({"slide_number": 9}, "There's no slide 9"),
        ({"slide_number": "x"}, "as a number"),
        ({"slide_number": 1}, "Say what to change"),
        ({"slide_number": 1, "layout": "marquee"}, "Unknown layout"),
    ]:
        text, err = mcp.call("update_slide", deck="Q3", **args)
        assert err and advice in text, (args, text)

    mcp.call("create_deck", title="One", slides=[SLIDES[0]])
    text, err = mcp.call("delete_slide", deck="One", slide_number=1)
    assert err and "only slide" in text

    # Every change is a revision by Amy.
    d = deck_of(client, "Q3")
    revs = client.get(f"/api/decks/{d['id']}/revisions", headers=AUTH).json()
    assert len(revs) == 7 and {r["author"] for r in revs} == {"amy"}


def test_amy_and_the_user_at_once(client, mcp):
    mcp.call("create_deck", title="Q3", slides=SLIDES)
    d = deck_of(client, "Q3")
    # The user saves from an editor opened at the same version Amy read.
    client.put(f"/api/decks/{d['id']}", headers=AUTH, json={"title": "Q3", "base_version": 1})
    text, err = mcp.call("set_deck_theme", deck="Q3", theme="light", title="Q3 final")
    assert not err and "Theme is light" in text  # Amy reads fresh before each change
    d = deck_of(client, "Q3 final")
    assert d["deck"]["theme"] == "light"
    text, err = mcp.call("set_deck_theme", deck="Q3 final", theme="neon")
    assert err and "dark, light" in text


def test_chart_and_image_slides(client, mcp):
    mcp.call("create_deck", title="Q3", slides=SLIDES)
    text, err = mcp.call("add_chart_slide", deck="Q3", title="Revenue", type="bar",
                         labels=["Q1", "Q2"], series=[{"name": "2026", "values": [1, 2]}],
                         notes="Up and to the right.", position=2)  # fmt: skip
    assert not err and "Added a bar chart as slide 2" in text
    s = deck_of(client, "Q3")["deck"]["slides"][1]
    assert s["layout"] == "image" and s["title"] == "Revenue" and s["notes"].startswith("Up")
    assert client.get(s["image"]).headers["content-type"] == "image/png"
    text, err = mcp.call("add_chart_slide", deck="Q3", type="radar", labels=["a"],
                         series=[{"values": [1]}])  # fmt: skip
    assert err and "Unknown chart type" in text

    out = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(out, format="PNG")
    data = base64.b64encode(out.getvalue()).decode()
    text, err = mcp.call("add_image_slide", deck="Q3", data=data, title="Logo", caption="Ours")
    assert not err and "as slide 4" in text
    for args, advice in [
        ({}, "url or as base64"),
        ({"data": "%%%"}, "valid base64"),
        ({"data": base64.b64encode(b"hi").decode()}, "isn't a PNG"),
        ({"url": "ftp://x"}, "http"),
    ]:
        text, err = mcp.call("add_image_slide", deck="Q3", **args)
        assert err and advice in text, (args, text)
    # An image src must be one of ours.
    text, err = mcp.call("add_slide", deck="Q3",
                         slide={"layout": "image", "image": "https://x.example/a.png"})  # fmt: skip
    assert err and "stored in Slides" in text


def test_delete_deck(client, mcp):
    mcp.call("create_deck", title="Q3", slides=SLIDES)
    text, err = mcp.call("delete_deck", deck="Q3")
    assert not err and "trash" in text
    assert client.app.state.decks.find("Q3") is None
