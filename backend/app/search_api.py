"""Home's one search box for Slides (AMY-270): Decks whose title or slides match, with the
line that shows why, as the person asking may see them."""

from amy_common.search import search_item, search_router, snippet_around

from app.file_api import SlidesFiles


def finder(files: SlidesFiles):
    """``find(q, limit)`` for ``search_router``, from the files source (which applies sharing)."""

    def find(q: str, limit: int) -> list[dict]:
        out = []
        for item in files.items(None, q, False, limit):
            row = files.s.db.get(item["id"]) or {}
            out.append(search_item({"id": item["id"], "title": item["name"], "kind": "deck",
                                    "snippet": snippet_around(row.get("text") or "", q),
                                    "when": None, "open": item["open"]}))  # fmt: skip
        return out

    return find


def search(files: SlidesFiles, dependency):
    return search_router("Slides", finder(files), dependency)
