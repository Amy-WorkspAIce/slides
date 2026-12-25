# Slides

Presentations for [Amy-WorkspAIce](https://github.com/Amy-WorkspAIce): a slide editor like
PowerPoint or Google Slides that **Amy can build and edit**. Ask in chat ("make a 6-slide deck
about our Q3 results", "add a chart of revenue by quarter after slide 2", "tighten the bullets
on slide 4") and Amy writes the slides, with speaker notes. Every change, yours or Amy's, is
kept in the deck's history.

## Features (v0.2)

- **Layouts**: title, section, title and bullets, two columns, comparison (two headed
  columns), image (with caption), text and image, big number, quote.
  Text is edited in place on the slide; bullets are written one per line (`- point`, indent
  two spaces for a sub-point) with `**bold**`, `*italic*` and `` `code` ``.
- **Diagrams (v0.11, AMY-187)**: add a diagram on a free slide (the **Diagram** button) and
  double-click to write its Mermaid source; it's drawn on the slide and when presenting. Amy adds
  one with `add_diagram_slide` (or `add_element` kind `diagram`). PowerPoint export keeps the
  Mermaid source as text, since PowerPoint can't draw Mermaid.
- **Free layout**: place text boxes, images, rectangles, rounded rectangles, ellipses, lines and
  arrows (solid, dashed or dotted; arrow or dot at either end) anywhere. Shapes can have an
  outline. Click selects, Shift+click adds, drag on the background selects everything inside;
  **group** (Ctrl+G) so things move as one, **align** edges or centres and **spread out**
  evenly (v0.12, AMY-38). Drag to move,
  handles to resize (Shift keeps proportions), guides snap to the slide's edges, centre and
  other elements (Alt to place freely), arrows nudge (Shift: 10 px), double-click to type,
  Ctrl+D duplicates, bring to front / send to back. Any layout slide turns into a free slide
  with its text exactly where it was.
- **Slides** down the side: add, duplicate, delete, reorder (drag or the arrows).
- **Images**: toolbar button, paste or drop onto the slide.
- **Undo and redo** (Ctrl+Z, Ctrl+Shift+Z or Ctrl+Y) for every edit in the editor; a drag or
  typing in one field is one step (v0.12, AMY-38).
- **Speaker notes** under every slide.
- **Look** (v0.12, AMY-40): six themes (dark, light, paper, ocean, forest, mono), any of their
  colors changed, and heading and body fonts (Arial, Calibri, Verdana, Trebuchet MS, Georgia,
  Times New Roman, Courier New, or Amy's own). It warns when text is hard to read. The export
  uses the same colors and fonts, and sets them as the file's theme fonts.
- **Present**: full screen, arrows / space / Page Up and Down (clickers) / Home / End, click to go
  on, a slide number then Enter to jump, B or . for a black screen, W or , for white, Esc to stop.
- **Presenter view**: your screen shows the current and next slide, speaker notes (A-/A+ to
  resize), a timer you can pause and restart, the time, and time on this slide; the audience
  screen opens in its own window. Press S while presenting to open it. Windows stay in step
  through the browser and the server, so **Phone remote** gives an address to open on a phone
  (signed in to Slides) and move the slides from there. Anyone who can view a deck can present it.
- **Print with speaker notes**: each slide beside its notes, one per page.
- **Import** PowerPoint (.pptx): titles, bullets with their levels, pictures, groups, lines and
  arrows, the theme's fonts, and speaker notes.
  Slides that are clearly a title, bullet or picture slide get that layout; the rest keep their
  shapes where they were, as free slides.
- **Export** to PowerPoint (.pptx, with notes, images, free-layout positions, groups, lines and
  arrows; checked in real PowerPoint), or print /
  save as PDF (one slide per page).
- **AI in the editor** (with an AI Platform connected; pick the model in Settings): **draft a
  deck** from a description, **rewrite a slide** (shorter, punchier, more detail, or your own
  instruction), **split** a crowded slide into 2-3, and **write speaker notes** for a slide or
  the whole deck. Every result is shown before it changes anything.
- **Sort the list** by last changed, name or who changed it last, either way, like Home's
  Files page (`GET /api/decks?sort=&dir=`; `list_decks` takes them too).
- **History**: every version, who made it (you or Amy); preview and restore. **Live**: when
  Amy changes a deck you have open, it updates in place; with unsaved changes of yours, theirs
  are merged in, and it asks only where you both changed the same thing. Every tab of a
  browser shares one stream of changes. **Trash** keeps deleted decks 30 days.
- **Amy's tools (MCP)** at `/mcp`: `list_decks`, `read_deck`, `create_deck`, `add_slide`,
  `update_slide`, `move_slide`, `delete_slide`, `add_chart_slide` (bar, line, area, pie,
  scatter... drawn from numbers), `add_image_slide` (from a URL or base64), `add_element`,
  `update_element`, `delete_element` (text boxes, shapes, lines and arrows on free slides, in
  the 1280 x 720 slide space), `arrange_elements` (align, spread out, group, ungroup),
  `set_deck_theme` (theme, custom colors, heading and body fonts), `delete_deck` (asks first). `read_deck` lists each free
  slide's elements with their ids and positions.

## Sharing, phones and customizing (v0.6)

- **Your own decks:** a new deck belongs to whoever made it. **Share** (next to Export)
  adds people as viewer (look only) or editor (change, trash), or everyone signed in, and can
  give the deck to someone else. Only the owner shares it or deletes it for good.
  Decks from before accounts belong to the first admin who signs in and stay shared with
  everyone as editor. Lists, search, live changes and Home's files only show what you can see.
  The app's key and hub service accounts still see everything (AMY-54).
- **Dragging works on phones:** the slide rail reorders with a finger after a short hold (AMY-84).
- **Admins can turn parts off** in the Admin Dashboard (Apps → Customize): AI help (AMY-87).

## Bots work for someone (v0.9)

What a hub service account makes (a deck, by the API or an Amy tool) is shared with the person
who made or approved the account in the hub, as editor, and the response says who
(`shared_with`). Without one, the install's owner sees it, as before (AMY-183).

A service account may only do what its scopes list. A grant from an Admin Dashboard too old to send scopes may do nothing:
every request gets a 403 asking to update the Admin Dashboard (AMY-129).

## Signing in and Home (v0.5)

- **Sign in with your account:** Open in the Admin Dashboard (or Home) now signs you in as
  yourself (`#amy-id=`), and the app's key no longer goes to the browser. Everyone signed in
  sees what they own or what was shared with them (v0.6).
- **Files for Home:** `GET/PATCH/DELETE /api/files` lists decks for the Home app, which calls it
  with a 5-minute access token from the hub.

## Service accounts (v0.4)

The hub's **service accounts** (bots, agents, scripts) can be given this app with chosen
**scopes** (files:read, files:write, ai:use; listed in `amy-app.json` and `GET /api/scopes`). The hub sends the
account's name, a hash of its key and its scopes; the key then works here with only those
(a refusal names the missing scope). Backups, exports, settings and service accounts stay with
the main key. `GET /api/service-accounts/me` says what a key may do.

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
| POST | `/api/import` | Multipart `file`: a .pptx; creates a deck. |
| POST | `/api/convert-free` | `{slide}`: the slide as positioned elements (not saved). |
| GET/PUT | `/api/settings` | `{ai_model}`: the AI Platform model the editor uses (empty: the first chat model). |
| GET | `/api/ai/models` | `{configured, models, error}`. |
| POST | `/api/ai/deck` | `{prompt, slides, theme}` → `{title, deck}`: a draft, not saved. |
| POST | `/api/ai/rewrite` | `{slide, mode: shorter\|punchier\|detail\|custom, instruction}` → `{slide}`. |
| POST | `/api/ai/notes` | `{title, slides}` → `{notes}`, one per slide. |
| POST | `/api/ai/split` | `{slide}` → `{slides}` (2-3). |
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

## License

[AGPL-3.0-or-later](LICENSE). You may self-host, modify, and redistribute it. If you
offer a modified version to users over a network, you must publish your changes.
