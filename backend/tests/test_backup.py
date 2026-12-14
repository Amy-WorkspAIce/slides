"""Backup and export (AMY-63): restore itself is tested in amy-common and Tasks."""

import io
import tarfile
import zipfile

from tests.conftest import AUTH


def test_backup_and_export(client):
    from tests.test_slides import DECK

    client.post("/api/decks", headers=AUTH, json={"title": "Pitch", "deck": DECK})
    for path in ("/api/backup", "/api/export"):
        assert client.get(path).status_code == 401

    r = client.get("/api/backup", headers=AUTH)
    assert r.status_code == 200, r.text
    names = tarfile.open(fileobj=io.BytesIO(r.content)).getnames()
    assert "data/slides.db" in names

    r = client.get("/api/export", headers=AUTH)
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    for expected in ["decks/Pitch.pptx", "database/decks.json"]:
        assert expected in names, sorted(names)
    assert not any(n.startswith("secrets") for n in names)
