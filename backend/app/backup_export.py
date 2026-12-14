"""Slides' export in open formats (AMY-63): what ``GET /api/export`` returns:
decks as PowerPoint files, images, and every table as JSON. Trashed items are only in database/."""

from pathlib import Path

from amy_common.backup import safe_name, sqlite_export

from app.export import export_pptx


def exporter(service, images, images_dir: Path):
    def files():
        for d in service.db.list_decks(limit=1_000_000):
            row = service.db.get(d["id"])
            if row is None:
                continue
            pptx = export_pptx(row["title"], row["deck"], images)
            yield f"decks/{safe_name(row['title'], 'deck')}.pptx", pptx
        if images_dir.is_dir():
            for p in sorted(images_dir.iterdir()):
                if p.is_file():
                    yield f"images/{p.name}", p.read_bytes()
        yield from sqlite_export(service.db.path)

    return files
