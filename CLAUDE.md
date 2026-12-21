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
- Amy reaches Slides through MCP at `/mcp` (`amy_common.mcp`, a small server of our own, not
  the SDK; `app/tools.py` holds the tools). The hub registers it with the AI Platform because
  `amy-app.json` has `"mcp": "/mcp"`. Keep tool results short and errors written as advice to
  the model. Every change is a revision; edits by Amy run without approval for that reason,
  deleting a deck asks first (`destructive=True`).
- AI inside the editor (`app/assist.py`) goes through the AI Platform's API at `AMY_AI_URL`
  with `AMY_AI_KEY` (optional; `amy_common.ai`). Answers are previews, cleaned
  like any slide, and only saved when the user accepts. Never load models here.
- Shared code comes from `amy-common` (https://github.com/Amy-WorkspAIce/common), pinned to a
  release tag in `backend/pyproject.toml`: `ai`, `mcp`, `charts`, `images`. Fix bugs there, not with a local
  copy; while working on both, `pip install -e ../common` into this venv.
- Brand: follow https://github.com/Amy-WorkspAIce/brand (tokens, fonts and logos are vendored
  in `frontend/src/brand` and `frontend/public/brand`). Name: `Amy-WorkspAIce`.
- Checks: `ruff check . && ruff format --check . && pytest` in `backend/`; `npm run build` in
  `frontend/`.
- License is AGPL-3.0-or-later (public repo); only add dependencies with compatible licenses.
- **No comments in code** (ADR-0018). Explain with clear names, and Python docstrings or JSDoc
  on declarations. A workaround, to-do or known limit goes on a card in the AMY backlog, never
  in a comment. Linter directives (`# noqa`, `# type: ignore`, `// @ts-expect-error`) are fine.
  CI enforces it: `python scripts/no_comments.py` (Python, YAML, TOML, shell, Dockerfiles) and
  `node ../scripts/no-comments.mjs` from `frontend/` (TS, JS, CSS, HTML).
- Scripts print UTF-8 (AMY-186): every Python script's entry point calls `utf8_output()` first, which reconfigures stdout and stderr to UTF-8 with `errors="replace"` (copy it from `scripts/no_comments.py`), so non-ASCII text can't crash on a Windows console or a pipe. Node scripts already write UTF-8.
