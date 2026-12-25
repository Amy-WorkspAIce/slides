import asyncio

from app.service import ALL, Events
from tests.conftest import AUTH


def _deck(client) -> str:
    resp = client.post("/api/decks", json={"title": "Talk"}, headers=AUTH)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_present_move_reaches_the_deck_and_the_shared_stream():
    events = Events()
    deck = events.subscribe("d1")
    other = events.subscribe("d2")
    everything = events.subscribe(ALL)
    events.publish("d1", {"type": "present", "at": 3})
    assert deck.get_nowait() == {"deck": "d1", "type": "present", "at": 3}
    assert everything.get_nowait() == {"deck": "d1", "type": "present", "at": 3}
    assert other.empty()


def test_present_relay_accepts_a_move(client):
    deck = _deck(client)
    body = {"session": "abcdefgh12", "kind": "state", "at": 2, "blank": "black"}
    resp = client.post(f"/api/decks/{deck}/present", json=body, headers=AUTH)
    assert resp.status_code == 204, resp.text


def test_present_relay_publishes_to_followers(client):
    deck = _deck(client)
    hub = client.app.state.decks.events
    q = hub.subscribe(deck)
    body = {"session": "abcdefgh12", "kind": "end", "at": 0}
    assert client.post(f"/api/decks/{deck}/present", json=body, headers=AUTH).status_code == 204
    event = asyncio.run(asyncio.wait_for(q.get(), 1))
    assert event["type"] == "present"
    assert event["kind"] == "end"
    assert event["session"] == "abcdefgh12"
    hub.unsubscribe(deck, q)


def test_present_relay_checks_its_input(client):
    deck = _deck(client)
    bad = [
        {"session": "short", "at": 0},
        {"session": "abcdefgh12", "at": -1},
        {"session": "abcdefgh12", "at": 0, "blank": "red"},
        {"session": "abc def gh12", "at": 0},
    ]
    for body in bad:
        resp = client.post(f"/api/decks/{deck}/present", json=body, headers=AUTH)
        assert resp.status_code == 422, body


def test_present_relay_needs_a_real_deck(client):
    resp = client.post(
        "/api/decks/nosuchdeck/present", json={"session": "abcdefgh12"}, headers=AUTH
    )
    assert resp.status_code == 404


def test_present_relay_is_a_read_scope():
    from app.scopes import SCOPES

    assert SCOPES.scope_for("POST", "/api/decks/abc/present") == "files:read"
    assert SCOPES.scope_for("POST", "/api/decks/abc") == "files:write"


def test_a_viewer_may_present_but_a_stranger_may_not(tmp_path):
    import time

    from amy_common.identity import sign_token
    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app

    secret = "hub-secret"  # noqa: S105
    settings = Settings(data_dir=tmp_path, api_key="test-key", hub_secret=secret,
                        static_dir=tmp_path / "no-static")  # fmt: skip
    now = int(time.time())

    def person(name: str) -> dict:
        token = sign_token(secret, {"kind": "access", "name": name, "role": "member",
                                    "aud": "slides", "iat": now, "exp": now + 300})  # fmt: skip
        return {"Authorization": f"Bearer {token}"}

    sam, kim, lee = person("sam"), person("kim"), person("lee")
    move = {"session": "abcdefgh12", "at": 1}
    with TestClient(create_app(settings)) as hub:
        deck = hub.post("/api/decks", headers=sam, json={"title": "Talk"}).json()["id"]
        assert hub.post(f"/api/decks/{deck}/present", headers=lee, json=move).status_code == 404
        hub.put(f"/api/shares/{deck}", headers=sam, json={"username": "kim", "role": "viewer"})
        assert hub.post(f"/api/decks/{deck}/present", headers=kim, json=move).status_code == 204
        assert hub.put(f"/api/decks/{deck}", headers=kim, json={"title": "x"}).status_code == 403
