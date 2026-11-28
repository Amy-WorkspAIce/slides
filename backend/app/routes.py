"""Slides' web API (``/api``), live change events, images, and the MCP endpoint (``/mcp``)."""

import asyncio
import json
import re
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from app import __version__, export
from app.db import Conflict
from app.deck import DeckError
from app.images import TYPES, ImageError, Images
from app.security import require_api_key
from app.service import ALL, Decks

public = APIRouter()
router = APIRouter(prefix="/api", dependencies=[Depends(require_api_key)])
mcp = APIRouter(dependencies=[Depends(require_api_key)])

MAX_UPLOAD = 20_000_000


def _decks(request: Request) -> Decks:
    return request.app.state.decks


def _images(request: Request) -> Images:
    return request.app.state.images


@public.get("/health")
async def health() -> dict:
    return {"status": "ok", "version": __version__}


@router.get("/system")
async def system(request: Request) -> dict:
    s = request.app.state.settings
    return {"version": __version__, "ai": bool(s.ai_url and s.ai_key), "trash_days": s.trash_days}


# ---- decks ----


class NewDeck(BaseModel):
    title: str = Field(default="Untitled", max_length=300)
    deck: dict | None = None


class DeckPatch(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    deck: dict | None = None
    # The version the editor started from; a newer one on the server is a conflict (409).
    base_version: int | None = None


@router.get("/decks")
async def list_decks(
    request: Request, q: str = Query("", max_length=200), trash: bool = False
) -> list[dict]:
    db = _decks(request).db
    if q.strip() and not trash:
        found = [
            {**{k: v for k, v in d.items() if k != "text"}, "preview": d["text"][:200]}
            for d in db.search(q, limit=200)
        ]
    else:
        found = db.list_decks(trash=trash)
    covers = db.first_slides([d["id"] for d in found])
    return [d | {"cover": covers.get(d["id"])} for d in found]


@router.post("/decks", status_code=201)
async def create_deck(request: Request, body: NewDeck) -> dict:
    try:
        return _decks(request).create(body.title, body.deck)
    except DeckError as exc:
        raise HTTPException(400, str(exc)) from exc


def _get(request: Request, deck_id: str) -> dict:
    row = _decks(request).db.get(deck_id)
    if row is None:
        raise HTTPException(404, "No such deck")
    return row


@router.get("/decks/{deck_id}")
async def get_deck(request: Request, deck_id: str) -> dict:
    return _get(request, deck_id)


@router.put("/decks/{deck_id}")
async def save_deck(request: Request, deck_id: str, body: DeckPatch) -> dict:
    try:
        row = _decks(request).save(
            deck_id, title=body.title, deck=body.deck, base_version=body.base_version
        )
    except KeyError:
        raise HTTPException(404, "No such deck") from None
    except DeckError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Conflict as exc:
        return JSONResponse(
            {"detail": "This deck changed since you opened it", "current": exc.current},
            status_code=409,
        )
    return {k: row[k] for k in ("id", "title", "version", "updated_at", "updated_by")}


@router.delete("/decks/{deck_id}", status_code=204)
async def delete_deck(request: Request, deck_id: str, forever: bool = False) -> Response:
    decks = _decks(request)
    done = decks.db.purge(deck_id) if forever else decks.trash(deck_id)
    if not done:
        raise HTTPException(404, "No such deck" + (" in the trash" if forever else ""))
    return Response(status_code=204)


@router.post("/decks/{deck_id}/restore")
async def restore_deck(request: Request, deck_id: str) -> dict:
    if not _decks(request).untrash(deck_id):
        raise HTTPException(404, "No such deck in the trash")
    return _get(request, deck_id)


# ---- revisions ----


@router.get("/decks/{deck_id}/revisions")
async def list_revisions(request: Request, deck_id: str) -> list[dict]:
    _get(request, deck_id)
    return _decks(request).db.revisions(deck_id)


@router.get("/decks/{deck_id}/revisions/{rev_id}")
async def get_revision(request: Request, deck_id: str, rev_id: str) -> dict:
    rev = _decks(request).db.revision(deck_id, rev_id)
    if rev is None:
        raise HTTPException(404, "No such revision")
    return rev


@router.post("/decks/{deck_id}/revisions/{rev_id}/restore")
async def restore_revision(request: Request, deck_id: str, rev_id: str) -> dict:
    decks = _decks(request)
    rev = decks.db.revision(deck_id, rev_id)
    if rev is None:
        raise HTTPException(404, "No such revision")
    return decks.save(
        deck_id, title=rev["title"], deck=rev["deck"], author="you",
        note=f"Restored version {rev['version']}", new_revision=True,
    )  # fmt: skip


# ---- export ----

PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


@router.get("/decks/{deck_id}/export")
async def export_deck(request: Request, deck_id: str, format: Literal["pptx"] = "pptx") -> Response:
    row = _get(request, deck_id)
    body = export.export_pptx(row["title"], row["deck"], _images(request))
    name = re.sub(r"[^\w\- ]+", "", row["title"]).strip()[:80] or "deck"
    return Response(
        body,
        media_type=PPTX,
        headers={"Content-Disposition": f'attachment; filename="{name}.pptx"'},
    )


# ---- images ----


@router.post("/images", status_code=201)
async def upload_image(request: Request, file: UploadFile = File(...)) -> dict:  # noqa: B008
    data = await file.read(MAX_UPLOAD + 1)
    try:
        return {"src": _images(request).save(data)}
    except ImageError as exc:
        raise HTTPException(400, str(exc)) from exc


@public.get("/images/{name}")
async def image(request: Request, name: str) -> FileResponse:
    """Images load without the key (an <img> can't send it): the random name is the key."""
    path = _images(request).path(name)
    if path is None:
        raise HTTPException(404, "No such image")
    return FileResponse(
        path,
        media_type=TYPES[path.suffix[1:]],
        headers={
            "Cache-Control": "private, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'",
        },
    )


# ---- live changes ----


@router.get("/events")
async def events(request: Request, deck: str | None = None) -> StreamingResponse:
    """Server-sent events: {"type": "created" | "changed" | "deleted", "deck", "version",
    "by"} for one deck, or for all of them."""
    hub = _decks(request).events
    channel = deck or ALL

    async def stream():
        q = hub.subscribe(channel)
        try:
            yield "retry: 3000\n\n"
            while not await request.is_disconnected():
                try:
                    event = await asyncio.wait_for(q.get(), 15)
                except TimeoutError:
                    yield ": ping\n\n"
                    continue
                yield f"data: {json.dumps(event)}\n\n"
        finally:
            hub.unsubscribe(channel, q)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---- MCP ----


@mcp.post("/mcp")
async def mcp_post(request: Request) -> Response:
    return await request.app.state.mcp.handle(request)


@public.get("/mcp")
async def mcp_get() -> Response:
    # No server-initiated stream: every answer comes back on its POST.
    return Response(status_code=405, headers={"Allow": "POST"})
