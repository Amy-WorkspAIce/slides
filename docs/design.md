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

Why layouts first: Amy can write a good slide by filling named fields, without reasoning about
coordinates, and every slide stays consistent with the theme.

## The free layout

`{"layout": "free", "elements": [...], "notes"}`. An element is
`{id, kind: text|image|shape, x, y, w, h, z, text?, src?, shape?: rect|ellipse, style}` in the
1280 x 720 slide space; `style` is `size` (px), `bold`, `italic`, `align`, `valign`, `color`
(a theme role: ink, muted, accent, accent2) and, for shapes, `fill` (a role, `surface` or
`none`). Colors are theme roles, not hex, so a free slide still follows the dark/light theme.
List order is stacking order (`z` is kept in step). Element text is the same little Markdown as
bodies.

`deck.to_free` turns a layout slide into a free one by placing each field where the layout
draws it (`deck.GEOMETRY`) and the accent bars as shapes, so starting to arrange moves nothing.
The editor calls it (`POST /api/convert-free`) when you pick "Free layout"; Amy's
`add_element` does it on a layout slide. Going back to a layout keeps the words (the first box
becomes the title, the rest the body).

The editor (`src/free.tsx`) works in slide units: pointer deltas are divided by the frame's
scale. Snapping compares the moving edges and centre with the slide's edges, centre and
margins and the other elements' edges and centres, within 8 px.

## Import

`app/importer.py` reads a .pptx with python-pptx. A slide with only a title (and subtitle)
becomes a title slide, a title plus one text placeholder a bullets slide (paragraph levels
become indents, bold and italic runs become `**`/`*`), a title plus one picture an image
slide. Anything else becomes a free slide with each shape's position scaled into 1280 x 720
(a 4:3 deck is stretched to 16:9 horizontally). Pictures are stored like uploads (WMF/EMF are
skipped); speaker notes come along. Imported decks use the light theme, as most .pptx files
are light.

## AI in the editor

`app/assist.py`, through the AI Platform's `/v1/chat/completions` (`amy_common.ai`, the suite's
shared client; the suite's writing model unless one is picked in Settings). Each job asks for JSON in the deck's own shape and runs the answer through
`deck.clean_slide`, so a model can't add anything the editor couldn't (no images, no free
layout from a draft). Nothing is saved on the server: the browser shows the proposal and the
user accepts it, which is an ordinary edit (and a revision). The model is the one picked in
Settings, or the AI Platform's first chat model.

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

- More layouts (comparison, big number, agenda); custom themes and fonts; lines and arrows.
- Group, align and distribute several elements; undo in the editor.
- Presenter view with notes and a timer on a second screen.
