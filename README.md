# Slides

Presentations for [Amy-WorkspAIce](https://github.com/Amy-WorkspAIce): a slide editor like
PowerPoint or Google Slides that **Amy can build and edit**. Ask in chat ("make a 6-slide deck
about our Q3 results", "add a chart of revenue by quarter after slide 2", "tighten the bullets
on slide 4") and Amy writes the slides, with speaker notes. Every change, yours or Amy's, is
kept in the deck's history.

## Features (v0.1)

- **Layouts**: title, section, title and bullets, two columns, image (with caption), quote.
  Text is edited in place on the slide; bullets are written one per line (`- point`, indent
  two spaces for a sub-point) with `**bold**`, `*italic*` and `` `code` ``.
- **Slides** down the side: add, duplicate, delete, reorder (drag or the arrows).
- **Images**: toolbar button, paste or drop onto the slide.
- **Speaker notes** under every slide. **Dark and light** themes.
- **Present**: full screen, arrows / space / Page Up and Down / Home / End, click to go on, Esc
  to stop.
- **Export** to PowerPoint (.pptx, with notes and images), or print / save as PDF (one slide
  per page).
- **History**: every version, who made it (you or Amy); preview and restore. **Live**: when
  Amy changes a deck you have open, it updates in place. **Trash** keeps deleted decks 30 days.
- **Amy's tools (MCP)** at `/mcp`: `list_decks`, `read_deck`, `create_deck`, `add_slide`,
  `update_slide`, `move_slide`, `delete_slide`, `add_chart_slide` (bar, line, area, pie,
  scatter... drawn from numbers), `add_image_slide` (from a URL or base64), `set_deck_theme`,
  `delete_deck` (asks first).

## Install

From the **hub**: install the AI Platform first, then Slides. The hub connects Slides to the
AI Platform (it appears under *Settings → Connected apps* there), and **Open** signs you in.

Standalone:

```bash
docker run -d --name amy-slides -p 8520:8520 -v amy-slides-data:/data ghcr.io/amy-workspaice/slides
docker logs amy-slides   # prints the generated API key once
```

Then connect it in the AI Platform: *Settings → Connected apps → Add*, URL
`http://<host>:8520/mcp`, and Slides' API key.

| Variable | Default | |
|---|---|---|
| `AMY_API_KEY` | generated into `/data/secrets/api_key` | Key for the web UI, API and MCP. |
| `AMY_DATA_DIR` | `/data` | SQLite database, images and secrets. |
| `AMY_TRASH_DAYS` | `30` | Days deleted decks are kept. |
| `AMY_AI_URL`, `AMY_AI_KEY` | | The AI Platform, for in-editor AI (coming). |

## API

All under `/api`, with `Authorization: Bearer <key>`:

| Method | Path | |
|---|---|---|
| GET/POST | `/api/decks` | List (`?q=` searches, `?trash=true`; each with its first slide as `cover`) or create (`{title, deck?}`). |
| GET/PUT/DELETE | `/api/decks/{id}` | Read; save `{title?, deck?, base_version?}` (409 with the current deck if it changed since `base_version`); move to trash (`?forever=true` from the trash). |
| POST | `/api/decks/{id}/restore` | Take it out of the trash. |
| GET | `/api/decks/{id}/revisions[/{rev}]` | History; one version with its deck. |
| POST | `/api/decks/{id}/revisions/{rev}/restore` | Restore a version (as a new one). |
| GET | `/api/decks/{id}/export?format=pptx` | Download as PowerPoint. |
| POST | `/api/images` | Multipart `file` (PNG, JPEG, GIF, WebP): `{src}` to put on a slide. |
| GET | `/images/{name}` | A stored image. No key needed (an `<img>` can't send one): the random name is the key. |
| GET | `/api/events[?deck=id]` | Server-sent events: `{type: created\|changed\|deleted, deck, version, by}`. |
| POST | `/mcp` | MCP (Streamable HTTP, JSON responses). |

A deck is `{"theme": "dark" | "light", "slides": [{"id", "layout", "title", "subtitle",
"body", "left", "right", "image", "caption", "quote", "attribution", "notes"}]}`; see
[docs/design.md](docs/design.md).

## Develop

```bash
cd backend && pip install -e ".[dev]" && ruff check . && ruff format --check . && pytest
AMY_DATA_DIR=./data AMY_API_KEY=dev AMY_STATIC_DIR=../frontend/dist uvicorn app.main:create_app --factory --port 8520
cd frontend && npm ci && npm run dev   # proxies /api, /images and /mcp to :8520
```

Design notes: [docs/design.md](docs/design.md). Decision: strategy ADR-0011.
