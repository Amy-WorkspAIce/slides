# Slides: design

## A deck is JSON, not a canvas

`{"theme": "dark" | "light", "slides": [...]}`. Each slide has an `id`, a `layout` and named
text fields:

| Layout | Shows |
|---|---|
| `title` | title, subtitle |
| `section` | title, subtitle |
| `bullets` | title, body |
| `two_column` | title, left, right |
| `image` | title (optional), image, caption |
| `quote` | quote, attribution |

Every slide can have `notes`. Fields a layout doesn't show are kept, so switching layouts
loses nothing (Amy is told about them in `read_deck`).

Why layouts instead of free-positioned boxes: Amy can write a good slide by filling named
fields, without reasoning about coordinates, and every slide stays consistent with the theme.
Free positioning, shapes and custom themes can come later as more layouts or an optional
`boxes` field without breaking this.

Body text is plain text with a little Markdown: `- ` bullets (two spaces of indent per level),
`1.` numbers, `**bold**`, `*italic*`, `` `code` ``. It's parsed the same way in
`app/deck.py` (for .pptx and Amy's outline) and `src/slide.tsx` (for the browser), and the
browser builds React elements from it, never HTML, so nothing in a deck can run.

## Storage

One SQLite database (`/data/slides.db`): `decks` (title, the deck as JSON, plain text for
search, slide count, version, who changed it last, `deleted_at` for the trash) and `revisions`
(full snapshots). As in Docs: editor autosaves update the newest revision while the same person
keeps editing within 10 minutes; Amy's edits and restores always add one; at most 200 per deck.

`deck.clean_deck` runs on every save: known layouts and fields only, text length limits,
control characters stripped, unique slide ids, at most 300 slides, and an image only if its
src is one stored here.

## Drawing slides

Slides are drawn at 1280 x 720 px and scaled to fit (thumbnails, the editor, present mode).
The same pixel geometry drives the .pptx export (`app/export.py` `GEOMETRY`, 96 px per inch,
so 13.333 x 7.5 in) and printing (`@page` 13.333in x 7.5in: one slide per page at full size).
Change one, change the other.

Long bullet lists shrink a little past seven lines, in both the browser and PowerPoint.

## Images and charts

Same as Docs (`app/images.py`, `app/charts.py`): files in `/data/images` named by 128 random
bits, served at `/images/<name>` without the key, decoded with Pillow (PNG, JPEG, GIF, WebP;
no SVG), large ones scaled down; a daily sweep deletes images no deck or revision uses.
`add_chart_slide` draws with matplotlib in the colorblind-safe palette and adds an image
slide.

## Live changes and conflicts

As in Docs: `service.Events` publishes `{type, deck, version, by}` to `/api/events`; the editor
saves with `base_version`, and a 409 brings back the current deck with **Use theirs** /
**Keep mine**. Without unsaved edits, the editor just loads Amy's version and says so.

## Later

- In-editor AI through the AI Platform (draft a slide, shorten bullets, write notes).
- Import .pptx; more layouts (comparison, big number, agenda); custom themes and fonts.
- Presenter view with notes and a timer on a second screen.
