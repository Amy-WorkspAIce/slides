"""The web API: decks, revisions, conflicts, what gets stored, images and the .pptx export."""

import io
import time

from PIL import Image
from pptx import Presentation

from app import db as dbmod
from app import deck as model
from tests.conftest import AUTH

DECK = {
    "theme": "light",
    "slides": [
        {"layout": "title", "title": "Q3 review", "subtitle": "Team update"},
        {"layout": "bullets", "title": "Highlights", "body": "- Shipped **Docs**\n  - and *Sheets*\n- Hired two",
         "notes": "Mention the launch."},
        {"layout": "two_column", "title": "Before / after", "left": "- slow", "right": "- fast"},
        {"layout": "quote", "quote": "Ship it.", "attribution": "Everyone"},
        {"layout": "section", "title": "Next"},
    ],
}  # fmt: skip


def png(w: int = 64, h: int = 48) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (w, h), "#2a78d6").save(out, format="PNG")
    return out.getvalue()


def make(client, title: str = "Q3", deck: dict | None = None) -> dict:
    resp = client.post("/api/decks", headers=AUTH, json={"title": title, "deck": deck or DECK})
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_needs_the_key(client):
    assert client.get("/api/decks").status_code == 401
    assert client.get("/health").json()["status"] == "ok"


def test_create_read_list_search(client):
    new = client.post("/api/decks", headers=AUTH, json={}).json()
    assert new["title"] == "Untitled" and new["deck"]["slides"][0]["layout"] == "title"
    d = make(client)
    assert d["deck"]["theme"] == "light" and len(d["deck"]["slides"]) == 5
    assert all(s["id"] for s in d["deck"]["slides"])
    got = client.get(f"/api/decks/{d['id']}", headers=AUTH).json()
    assert got["deck"] == d["deck"]
    listed = client.get("/api/decks", headers=AUTH).json()
    assert {x["id"] for x in listed} == {d["id"], new["id"]}
    row = next(x for x in listed if x["id"] == d["id"])
    assert row["slides"] == 5 and row["cover"]["slide"]["title"] == "Q3 review"
    assert row["cover"]["theme"] == "light"
    found = client.get("/api/decks?q=hired", headers=AUTH).json()
    assert [x["id"] for x in found] == [d["id"]] and "Hired" in found[0]["preview"]


def test_save_conflict_and_revisions(client):
    d = make(client)
    deck = d["deck"]
    deck["slides"][0]["title"] = "Q3 review!"
    saved = client.put(f"/api/decks/{d['id']}", headers=AUTH,
                       json={"deck": deck, "base_version": 1}).json()  # fmt: skip
    assert saved["version"] == 2
    stale = client.put(f"/api/decks/{d['id']}", headers=AUTH,
                       json={"title": "x", "base_version": 1})  # fmt: skip
    assert stale.status_code == 409
    assert stale.json()["current"]["deck"]["slides"][0]["title"] == "Q3 review!"
    revs = client.get(f"/api/decks/{d['id']}/revisions", headers=AUTH).json()
    assert len(revs) == 1 and revs[0]["version"] == 2
    first = revs[0]["id"]
    client.put(f"/api/decks/{d['id']}", headers=AUTH, json={"title": "Renamed"})
    rev = client.get(f"/api/decks/{d['id']}/revisions/{first}", headers=AUTH).json()
    assert rev["deck"]["slides"][0]["title"] == "Q3 review!"
    restored = client.post(f"/api/decks/{d['id']}/revisions/{first}/restore", headers=AUTH).json()
    assert restored["title"] == "Renamed" and restored["version"] == 4
    assert len(client.get(f"/api/decks/{d['id']}/revisions", headers=AUTH).json()) == 2


def test_revisions_coalesce_only_for_a_while(client, monkeypatch):
    d = make(client)
    client.put(f"/api/decks/{d['id']}", headers=AUTH, json={"title": "a"})
    later = time.time() + dbmod.COALESCE_SECONDS + 5
    monkeypatch.setattr(dbmod.time, "time", lambda: later)
    client.put(f"/api/decks/{d['id']}", headers=AUTH, json={"title": "b"})
    assert len(client.get(f"/api/decks/{d['id']}/revisions", headers=AUTH).json()) == 2


def test_what_gets_stored_is_clean(client):
    evil = {
        "theme": "neon",
        "slides": [
            {"layout": "marquee", "title": "<script>alert(1)</script>\x00", "onclick": "x()",
             "image": "https://tracker.example/p.gif", "id": "../../x"},
            {"layout": "image", "image": "/images/" + "a" * 32 + ".png", "title": "t" * 999},
            "not a slide",
        ],
    }  # fmt: skip
    d = make(client, deck=evil)["deck"]
    assert d["theme"] == "dark"
    a, b = d["slides"]
    assert a["layout"] == "bullets" and a["title"] == "<script>alert(1)</script>"
    assert "onclick" not in a and "image" not in a and a["id"] != "../../x"
    assert b["image"].endswith(".png") and len(b["title"]) == 300

    dup = {
        "slides": [{"id": "abcdef1234", "layout": "title"}, {"id": "abcdef1234", "layout": "title"}]
    }
    ids = [s["id"] for s in make(client, deck=dup)["deck"]["slides"]]
    assert len(set(ids)) == 2
    too_many = {"slides": [{"layout": "title"}] * (model.MAX_SLIDES + 1)}
    assert client.post("/api/decks", headers=AUTH, json={"deck": too_many}).status_code == 400


def test_trash(client):
    d = make(client)
    assert client.delete(f"/api/decks/{d['id']}", headers=AUTH).status_code == 204
    assert client.get(f"/api/decks/{d['id']}", headers=AUTH).status_code == 404
    assert [x["id"] for x in client.get("/api/decks?trash=true", headers=AUTH).json()] == [d["id"]]
    assert client.post(f"/api/decks/{d['id']}/restore", headers=AUTH).status_code == 200
    client.delete(f"/api/decks/{d['id']}", headers=AUTH)
    assert client.delete(f"/api/decks/{d['id']}?forever=true", headers=AUTH).status_code == 204
    assert client.get("/api/decks?trash=true", headers=AUTH).json() == []


def test_images(client):
    up = client.post("/api/images", headers=AUTH, files={"file": ("a.png", png(), "image/png")})
    assert up.status_code == 201
    src = up.json()["src"]
    got = client.get(src)
    assert got.status_code == 200 and got.headers["x-content-type-options"] == "nosniff"
    bad = client.post(
        "/api/images", headers=AUTH, files={"file": ("x.svg", b"<svg/>", "image/svg+xml")}
    )
    assert bad.status_code == 400

    images, db = client.app.state.images, client.app.state.decks.db
    unused = images.save(png()).split("/")[-1]
    make(client, deck={"slides": [{"layout": "image", "image": src}]})
    assert images.prune(db.image_names(), grace=0) == 1
    assert images.path(src.split("/")[-1]) and not images.path(unused)


def test_pptx_export(client):
    src = client.post("/api/images", headers=AUTH,
                      files={"file": ("a.png", png(), "image/png")}).json()["src"]  # fmt: skip
    deck = {**DECK, "slides": [*DECK["slides"], {"layout": "image", "image": src, "caption": "c"},
                               {"layout": "image", "title": "No file", "image": "/images/" + "b" * 32 + ".png"}]}  # fmt: skip
    d = make(client, "Q3: review/final", deck)
    resp = client.get(f"/api/decks/{d['id']}/export?format=pptx", headers=AUTH)
    assert resp.status_code == 200
    assert 'filename="Q3 reviewfinal.pptx"' in resp.headers["content-disposition"]
    prs = Presentation(io.BytesIO(resp.content))
    assert len(prs.slides) == 7
    assert prs.slide_width * 9 == prs.slide_height * 16
    text = [
        " ".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame) for s in prs.slides
    ]
    assert "Q3 review" in text[0] and "Team update" in text[0]
    assert "Shipped Docs" in text[1] and "and Sheets" in text[1] and "**" not in text[1]
    assert "slow" in text[2] and "fast" in text[2]
    assert "Ship it." in text[3] and "Everyone" in text[3]
    assert prs.slides[1].notes_slide.notes_text_frame.text == "Mention the launch."
    pictures = [sh for sh in prs.slides[5].shapes if sh.shape_type == 13]
    assert len(pictures) == 1
    assert "[image]" in text[6]


def test_markdown_helpers():
    assert model.lines("- a\n  - b\n1. c\ntext\n\n") == [
        {"kind": "bullet", "level": 0, "text": "a"},
        {"kind": "bullet", "level": 1, "text": "b"},
        {"kind": "number", "level": 0, "text": "c"},
        {"kind": "text", "level": 0, "text": "text"},
    ]
    assert model.runs("a **b** *c* `d`") == [("", "a "), ("bold", "b"), ("", " "), ("italic", "c"),
                                             ("", " "), ("code", "d")]  # fmt: skip
    assert model.as_text("- **x**\n  - y") == "- x\n  - y"


def test_the_deck_list_sorts_like_home(client, mcp):
    for title in ("banana", "Apple", "cherry"):
        client.post("/api/decks", json={"title": title}, headers=AUTH)

    def titles(q):
        return [d["title"] for d in client.get(f"/api/decks?{q}", headers=AUTH).json()]

    assert titles("") == ["cherry", "Apple", "banana"]
    assert titles("sort=name") == ["Apple", "banana", "cherry"]
    assert titles("sort=name&dir=desc") == ["cherry", "banana", "Apple"]
    assert titles("sort=updated&dir=asc") == ["banana", "Apple", "cherry"]
    assert client.get("/api/decks?sort=colour", headers=AUTH).status_code == 400
    text, err = mcp.call("list_decks", sort="name")
    assert not err and text.index('"Apple"') < text.index('"banana"') < text.index('"cherry"')
    _, err = mcp.call("list_decks", sort="colour")
    assert err
