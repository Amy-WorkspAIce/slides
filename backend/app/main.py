"""Application entrypoint: ``uvicorn app.main:create_app --factory``."""

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

import httpx
from amy_common.ai import AIClient
from amy_common.backup import apply_pending_restore, backup_router
from amy_common.files import files_router
from amy_common.hub_accounts import HubAccounts
from amy_common.images import Images
from amy_common.mcp import McpServer
from amy_common.people import People
from amy_common.sharing import Sharing
from fastapi import FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import __version__, backup_export, routes, search_api, tools, trash_api
from app.config import Settings, get_settings
from app.db import Database
from app.file_api import SlidesFiles
from app.scopes import SCOPES
from app.security import load_or_create_api_key, require_api_key
from app.service import Decks, Events

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, http: httpx.AsyncClient | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        sweeper = asyncio.create_task(_empty_trash_daily(app))
        yield
        sweeper.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await sweeper
        await app.state.http.aclose()

    apply_pending_restore(settings.data_dir)
    app = FastAPI(title="Slides", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.api_key = load_or_create_api_key(settings)
    app.state.hub_accounts = HubAccounts(
        settings.data_dir / "service-accounts.db", "Slides", SCOPES
    )
    app.state.people = People(settings.data_dir / "accounts.db", settings.hub_secret, "slides",
                              "Slides", "sls_")  # fmt: skip
    app.state.http = http or httpx.AsyncClient(timeout=30)
    app.state.decks = Decks(Database(settings.data_dir / "slides.db"), Events())
    app.state.sharing = Sharing(app.state.people, "deck", "deck", param="deck_id")
    app.state.sharing.accounts = app.state.hub_accounts
    app.state.sharing.adopt(app.state.decks.db.all_ids())
    app.state.images = Images(settings.data_dir / "images")
    app.state.ai = AIClient(settings.ai_url, settings.ai_key, app.state.http, app="Slides")
    app.state.mcp = McpServer(
        "Slides",
        __version__,
        tools.INSTRUCTIONS,
        tools.tools(app.state.decks, app.state.images, lambda: app.state.http, app.state.sharing),
        scopes=SCOPES,
    )

    app.add_middleware(GZipMiddleware, minimum_size=2048)
    exporter = backup_export.exporter(
        app.state.decks, app.state.images, settings.data_dir / "images"
    )
    app.include_router(backup_router(settings.data_dir, "slides", __version__, exporter=exporter))
    app.include_router(routes.public)
    app.include_router(app.state.people.router(databases=[settings.data_dir / "slides.db"]))
    app.include_router(trash_api.router)
    app.include_router(routes.router)
    app.include_router(app.state.sharing.router(require_api_key))
    files = SlidesFiles(app.state.decks, app.state.sharing)
    app.include_router(files_router(files, require_api_key))
    app.include_router(search_api.search(files, require_api_key))
    app.include_router(app.state.hub_accounts.router(require_api_key))
    app.include_router(routes.mcp)
    _mount_frontend(app, settings)
    return app


async def _empty_trash_daily(app: FastAPI) -> None:
    while True:
        try:
            gone = app.state.decks.db.purge_older_than(app.state.settings.trash_days * 86400)
            if gone:
                log.info("Emptied %d deck(s) from the trash", gone)
            unused = app.state.images.prune(app.state.decks.db.image_names())
            if unused:
                log.info("Deleted %d image(s) no deck uses", unused)
        except Exception:  # noqa: BLE001
            log.exception("Emptying the trash failed")
        await asyncio.sleep(86400)


def _mount_frontend(app: FastAPI, settings: Settings) -> None:
    """Serve the built React app, falling back to index.html for client-side routes."""
    static = settings.static_dir
    index = static / "index.html"
    if not index.exists():
        return

    if (static / "assets").is_dir():
        app.mount("/assets", ImmutableStaticFiles(directory=static / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str) -> FileResponse:
        if path.split("/", 1)[0] in ("api", "mcp"):
            raise HTTPException(404, "Not found")
        candidate = (static / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(static.resolve()):
            return FileResponse(candidate, headers=NO_CACHE)
        return FileResponse(index, headers=NO_CACHE)


NO_CACHE = {"Cache-Control": "no-cache"}


class ImmutableStaticFiles(StaticFiles):
    """Vite bundles have content hashes in their names, so they can be cached forever."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response
