"""Slides' web API (``/api``), live change events, images, and the MCP endpoint (``/mcp``)."""

import asyncio
import json
import re
from typing import Literal

from amy_common.ai import AIClient, AIError
from amy_common.create import CreateIn, created
from amy_common.files import FileError, sort_rows
from amy_common.identity import AccessError
from amy_common.images import TYPES, ImageError, Images
from amy_common.sharing import actor_of
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from app import __version__, assist, export, importer
from app import deck as model
from app.db import Conflict
from app.deck import DeckError
from app.security import require_api_key
from app.service import ALL, Decks

public = APIRouter()


def _sharing_guard(request: Request) -> None:
    """Decks in the path: viewer to read, editor to change (amy_common.sharing). Presenting
    only reads, so its relay checks viewer itself."""
    if request.method == "POST" and request.url.path.endswith("/present"):
        return
    request.app.state.sharing.guard()(request)


router = APIRouter(prefix="/api", dependencies=[Depends(require_api_key), Depends(_sharing_guard)])
mcp = APIRouter(dependencies=[Depends(require_api_key)])

MAX_UPLOAD = 20_000_000


def _decks(request: Request) -> Decks:
    return request.app.state.decks


def _images(request: Request) -> Images:
    return request.app.state.images


def _by(request: Request) -> str:
    """Who a change is credited to: the person signed in, or "you" for the app's key."""
    a = actor_of(request)
    return a.username if a else "you"


def _need(request: Request, deck_id: str, need: str) -> str:
    try:
        return request.app.state.sharing.require(deck_id, actor_of(request), need)
    except AccessError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@public.get("/health")
async def health() -> dict:
    return {"status": "ok", "version": __version__}


@router.get("/system")
async def system(request: Request) -> dict:
    s = request.app.state.settings
    me = actor_of(request)
    return {"version": __version__, "ai": bool(s.ai_url and s.ai_key), "trash_days": s.trash_days,
            "accounts": bool(s.hub_secret), "me": me.username if me else None}  # fmt: skip


class NewDeck(BaseModel):
    title: str = Field(default="Untitled", max_length=300)
    deck: dict | None = None


class DeckPatch(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    deck: dict | None = None
    base_version: int | None = None


@router.get("/decks")
async def list_decks(
    request: Request,
    q: str = Query("", max_length=200),
    trash: bool = False,
    sort: str | None = None,
    dir: str | None = None,
) -> list[dict]:
    """Decks, newest first, or in the files API's order with ``sort`` and ``dir``
    (updated, name, updated_by; asc or desc), the same as Home's Files page (AMY-212)."""
    db = _decks(request).db
    if q.strip() and not trash:
        found = [
            {**{k: v for k, v in d.items() if k != "text"}, "preview": d["text"][:200]}
            for d in db.search(q, limit=200)
        ]
    else:
        found = db.list_decks(trash=trash, limit=2000 if sort else 500)
    seen = request.app.state.sharing.visible(actor_of(request))
    if seen is not None:
        found = [d | {"role": seen[d["id"]]} for d in found if d["id"] in seen]
    try:
        found = sort_rows(found, sort, dir)
    except FileError as exc:
        raise HTTPException(400, str(exc)) from exc
    covers = db.first_slides([d["id"] for d in found])
    return [d | {"cover": covers.get(d["id"])} for d in found]


@router.post("/decks", status_code=201)
async def create_deck(request: Request, body: NewDeck) -> dict:
    try:
        row = _decks(request).create(body.title, body.deck, author=_by(request))
    except DeckError as exc:
        raise HTTPException(400, str(exc)) from exc
    shared = request.app.state.sharing.claim_request(row["id"], request)
    return row | ({"shared_with": shared} if shared else {})


@router.get("/create")
async def create_kinds() -> dict:
    """What Home's New menu can make here (AMY-267, ``amy_common.create``)."""
    return {"kinds": ["deck"]}


@router.post("/create/{kind}", status_code=201)
async def create_from_home(request: Request, kind: str, body: CreateIn) -> dict:
    """A new deck made from Home's New menu, with where it opens."""
    if kind != "deck":
        raise HTTPException(404, f"Slides can't make a {kind} from Home.")
    row = _decks(request).create(body.title, None, author=_by(request))
    request.app.state.sharing.claim_request(row["id"], request)
    return created({"id": row["id"], "title": row["title"], "open": f"/d/{row['id']}"})


def _get(request: Request, deck_id: str) -> dict:
    row = _decks(request).db.get(deck_id)
    if row is None:
        raise HTTPException(404, "No such deck")
    return row


@router.get("/decks/{deck_id}")
async def get_deck(request: Request, deck_id: str) -> dict:
    return {**_get(request, deck_id), "role": _need(request, deck_id, "viewer")}


@router.put("/decks/{deck_id}")
async def save_deck(request: Request, deck_id: str, body: DeckPatch) -> dict:
    try:
        row = _decks(request).save(
            deck_id,
            title=body.title,
            deck=body.deck,
            base_version=body.base_version,
            author=_by(request),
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
    if forever:
        _need(request, deck_id, "owner")
    done = decks.db.purge(deck_id) if forever else decks.trash(deck_id)
    if not done:
        raise HTTPException(404, "No such deck" + (" in the trash" if forever else ""))
    if forever:
        request.app.state.sharing.forget(deck_id)
    return Response(status_code=204)


@router.post("/decks/{deck_id}/restore")
async def restore_deck(request: Request, deck_id: str) -> dict:
    if not _decks(request).untrash(deck_id):
        raise HTTPException(404, "No such deck in the trash")
    return _get(request, deck_id)


class PresentMove(BaseModel):
    session: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    kind: Literal["state", "hello", "end"] = "state"
    at: int = Field(0, ge=0, le=10_000)
    blank: Literal["black", "white"] | None = None
    sender: str = Field("", max_length=40, pattern=r"^[A-Za-z0-9_-]*$")
    seq: int = Field(0, ge=0)


@router.post("/decks/{deck_id}/present", status_code=204)
async def present_move(request: Request, deck_id: str, move: PresentMove) -> Response:
    """Relay a presenting move (next slide, black screen, end) to the deck's other open
    windows, so a presenter view or a phone used as a remote can drive the audience screen.
    Anyone who may view the deck may present it; nothing is stored."""
    _need(request, deck_id, "viewer")
    _get(request, deck_id)
    _decks(request).events.publish(
        deck_id, {"type": "present", **move.model_dump(), "by": _by(request)}
    )
    return Response(status_code=204)


class SlideBody(BaseModel):
    slide: dict


@router.post("/convert-free")
async def convert_free(body: SlideBody) -> dict:
    """A layout slide as positioned elements, placed where the layout draws them."""
    try:
        return model.to_free(body.slide)
    except DeckError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/import", status_code=201)
async def import_deck(request: Request, file: UploadFile = File(...)) -> dict:  # noqa: B008
    data = await file.read(MAX_UPLOAD * 3 + 1)
    if len(data) > MAX_UPLOAD * 3:
        raise HTTPException(413, "That file is too big (60 MB at most).")
    if not (file.filename or "").lower().endswith(".pptx"):
        raise HTTPException(400, "Import a PowerPoint file (.pptx).")
    try:
        title, deck = importer.import_pptx(file.filename or "Imported", data, _images(request))
    except importer.ImportError_ as exc:
        raise HTTPException(400, str(exc)) from exc
    by = _by(request) if actor_of(request) else "import"
    row = _decks(request).create(title, deck, author=by, note=f"Imported {file.filename}")
    shared = request.app.state.sharing.claim_request(row["id"], request)
    return row | ({"shared_with": shared} if shared else {})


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


def _ai(request: Request) -> AIClient:
    return request.app.state.ai


class AppSettings(BaseModel):
    ai_model: str | None = Field(default=None, max_length=200)


@router.get("/settings")
async def get_settings(request: Request) -> dict:
    return {"ai_model": _decks(request).db.setting("ai_model") or None}


@router.put("/settings")
async def put_settings(request: Request, body: AppSettings) -> dict:
    _decks(request).db.set_setting("ai_model", (body.ai_model or "").strip())
    return await get_settings(request)


@router.get("/ai/models")
async def ai_models(request: Request) -> dict:
    """Installed models for the picker, and ``suite_default``: the suite's writing model,
    which Slides uses unless one is picked here (AMY-269)."""
    out = await _ai(request).choices("writing", _decks(request).db.setting("ai_model") or None)
    return {k: out[k] for k in ("configured", "models", "error", "suite_default")}


async def _run_ai(request: Request, job):
    ai = _ai(request)
    try:
        name = await assist.pick_model(ai, _decks(request).db)
        return await job(ai, name)
    except AIError as exc:
        raise HTTPException(502, str(exc)) from exc
    except DeckError as exc:
        raise HTTPException(502, f"The model's answer didn't fit a slide: {exc}") from exc


class DraftRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=8000)
    slides: int = Field(default=8, ge=2, le=30)
    theme: str = "dark"


class RewriteRequest(BaseModel):
    slide: dict
    mode: Literal["shorter", "punchier", "detail", "custom"] = "shorter"
    instruction: str = Field(default="", max_length=2000)


class NotesRequest(BaseModel):
    title: str = Field(default="", max_length=300)
    slides: list[dict] = Field(min_length=1, max_length=60)


@router.post("/ai/deck")
async def ai_deck(request: Request, body: DraftRequest) -> dict:
    """A deck drafted from a prompt: {title, deck}, not saved."""
    return await _run_ai(
        request, lambda ai, name: assist.new_deck(ai, name, body.prompt, body.slides, body.theme)
    )


@router.post("/ai/rewrite")
async def ai_rewrite(request: Request, body: RewriteRequest) -> dict:
    slide = await _run_ai(
        request, lambda ai, name: assist.rewrite(ai, name, body.slide, body.mode, body.instruction)
    )
    return {"slide": slide}


@router.post("/ai/notes")
async def ai_notes(request: Request, body: NotesRequest) -> dict:
    out = await _run_ai(request, lambda ai, name: assist.notes(ai, name, body.title, body.slides))
    return {"notes": out}


@router.post("/ai/split")
async def ai_split(request: Request, body: SlideBody) -> dict:
    return {"slides": await _run_ai(request, lambda ai, name: assist.split(ai, name, body.slide))}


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


@router.get("/events")
async def events(request: Request, deck: str | None = None) -> StreamingResponse:
    """Server-sent events: {"type": "created" | "changed" | "deleted", "deck", "version",
    "by"} and presenting moves ({"type": "present", ...}), for one deck or for every deck the
    person can see. The browser opens the all-decks stream once and shares it between tabs
    (AMY-213); the deck list ignores presenting moves."""
    hub = _decks(request).events
    channel = deck or ALL
    if deck:
        _need(request, deck, "viewer")
    sharing = request.app.state.sharing
    actor = actor_of(request)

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
                if channel == ALL and actor and not sharing.role(event.get("deck", ""), actor):
                    continue
                yield f"data: {json.dumps(event)}\n\n"
        finally:
            hub.unsubscribe(channel, q)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@mcp.post("/mcp")
async def mcp_post(request: Request) -> Response:
    return await request.app.state.mcp.handle(request)


@public.get("/mcp")
async def mcp_get() -> Response:
    return Response(status_code=405, headers={"Allow": "POST"})
