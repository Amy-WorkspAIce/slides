# Notes for AI coding assistants

**Slides** is an Amy-WorkspAIce app: presentations that Amy can build and edit (ADR-0011 in
the strategy repo). Read `docs/design.md` first.

- Same stack as the other suite apps: Python/FastAPI backend, React/Vite/TS frontend (no
  editor library: slides are our own components), SQLite in `/data`, one container, port 8520.
- A deck is JSON (`app/deck.py`): layouts with named text fields, or the `free` layout's
  positioned elements; never HTML. Every deck that's
  stored passes `deck.clean_deck`; the browser renders text as text (`src/slide.tsx`), so
  never add `dangerouslySetInnerHTML` for slide content.
- Slide geometry lives in two places that must agree: `backend/app/deck.py` (`GEOMETRY`,
  for .pptx export and the free-layout conversion) and the `.layout-*` rules in
  `frontend/src/styles.css`, both in 1280 x 720 px. Free elements are drawn by
  `ElementView` (`src/slide.tsx`) and `export._element`; keep them in step.
- Amy reaches Slides through MCP at `/mcp` (`app/mcp.py` is a small server of our own, not
  the SDK; `app/tools.py` holds the tools). The hub registers it with the AI Platform because
  `amy-app.json` has `"mcp": "/mcp"`. Keep tool results short and errors written as advice to
  the model. Every change is a revision; edits by Amy run without approval for that reason,
  deleting a deck asks first (`destructive=True`).
- AI inside the editor (`app/assist.py`) goes through the AI Platform's API at `AMY_AI_URL`
  with `AMY_AI_KEY` (optional; `app/ai.py` is Tavern's client). Answers are previews, cleaned
  like any slide, and only saved when the user accepts. Never load models here.
- `app/images.py` and `app/charts.py` are shared with Docs (copied, not a package yet); keep
  them in step.
- Brand: follow https://github.com/Amy-WorkspAIce/brand (tokens, fonts and logos are vendored
  in `frontend/src/brand` and `frontend/public/brand`). Name: `Amy-WorkspAIce`.
- Checks: `ruff check . && ruff format --check . && pytest` in `backend/`; `npm run build` in
  `frontend/`.
- License is AGPL-3.0-or-later (public repo); only add dependencies with compatible licenses.
