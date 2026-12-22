"""AI in the editor, through the AI Platform: draft a deck from a prompt, rewrite a slide,
write speaker notes, split a crowded slide.

Every job asks the model for JSON in the deck's own shape and runs the answer through the same
checks as any save (``deck.clean_slide``), so a model can't put anything in a deck that the
editor couldn't. Nothing is saved here: the editor shows the result and the user accepts it.
"""

import json
import re

from amy_common.ai import AIClient, AIError

from app import deck as model
from app.db import Database

LAYOUT_GUIDE = (
    "Slides are JSON objects with a layout and its fields:\n"
    '- {"layout": "title", "title": "...", "subtitle": "..."} (the first slide)\n'
    '- {"layout": "section", "title": "...", "subtitle": "..."} (a divider)\n'
    '- {"layout": "bullets", "title": "...", "body": "- point\\n- point\\n  - sub-point"}\n'
    '- {"layout": "two_column", "title": "...", "left": "- ...", "right": "- ..."}\n'
    '- {"layout": "comparison", "title": "...", "left_title": "Before", "left": "- ...", '
    '"right_title": "After", "right": "- ..."} (two things side by side)\n'
    '- {"layout": "stat", "title": "42%", "subtitle": "what the number means"} (one big '
    "number)\n"
    '- {"layout": "quote", "quote": "...", "attribution": "..."}\n'
    'Every slide may have "notes": what the speaker says (2-4 sentences).\n'
    "Body text is Markdown bullets with **bold** for key words. Keep slides short: a title "
    "and 3-6 bullets of under 12 words each; put detail in the notes."
)
MODES = {
    "shorter": "Make it shorter: fewer, tighter bullets; cut filler words.",
    "punchier": "Make it punchier: strong verbs, concrete numbers, a sharper title.",
    "detail": "Add a little more detail: one or two more specific points, still concise.",
}
MAX_TOKENS = 4000


async def pick_model(ai: AIClient, db: Database) -> str:
    """The model chosen in Settings, or the first chat model the AI Platform has."""
    chosen = db.setting("ai_model")
    if chosen:
        return chosen
    models = await ai.chat_models()
    if not models:
        raise AIError("The AI Platform has no chat models yet. Download one there first.")
    return models[0].id


def parse_json(text: str):
    """The JSON object or list in a model's answer (fences and chatter around it ignored)."""
    text = re.sub(r"```(?:json)?", "", text)
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    if starts:
        start = min(starts)
        end = max(text.rfind("}"), text.rfind("]"))
        if end > start:
            try:
                return json.loads(text[start : end + 1])
            except ValueError:
                pass
    raise AIError(
        "The model didn't answer in the expected format. Try again, or pick another model in Settings."
    )


async def _ask(ai: AIClient, name: str, system: str, user: str):
    reply = await ai.complete(
        name,
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        max_tokens=MAX_TOKENS,
        temperature=0.4,
    )
    return parse_json(reply)


def _slides(raw, limit: int) -> list[dict]:
    items = raw.get("slides") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise AIError("The model didn't answer with slides. Try again, or pick another model.")
    out = []
    for item in items[:limit]:
        if not isinstance(item, dict):
            continue
        if item.get("layout") in ("free", "image", "image_text"):
            item = {**item, "layout": "bullets"}
        item.pop("image", None)
        out.append(model.clean_slide(item))
    if not out:
        raise AIError("The model didn't write any slides. Try again, or pick another model.")
    return out


def _fields(slide: dict) -> dict:
    return {k: v for k, v in slide.items() if k in model.TEXT_FIELDS and k != "notes"}


async def new_deck(ai: AIClient, name: str, prompt: str, count: int, theme: str) -> dict:
    count = max(2, min(30, count))
    system = (
        "You write presentation decks. Answer with JSON only, no other text: "
        '{"title": "Deck title", "slides": [...]}.\n' + LAYOUT_GUIDE + f"\nWrite about {count} "
        "slides: a title slide first, then the story in order, ending with a summary or next "
        "steps. Give every slide notes."
    )
    raw = await _ask(ai, name, system, prompt)
    slides = _slides(raw, count + 5)
    title = ""
    if isinstance(raw, dict):
        title = model.clean_text(raw.get("title"), 300)
    title = title or slides[0].get("title") or "Untitled"
    deck = model.clean_deck({"theme": theme if theme in model.THEMES else "dark", "slides": slides})
    return {"title": title, "deck": deck}


async def rewrite(ai: AIClient, name: str, slide: dict, mode: str, instruction: str = "") -> dict:
    slide = model.clean_slide(slide)
    how = MODES.get(mode) or (instruction.strip() or MODES["shorter"])
    if slide["layout"] == "free":
        items = [
            {"id": e["id"], "text": e["text"]} for e in slide.get("elements", []) if e.get("text")
        ]
        if not items:
            raise AIError("This slide has no text to rewrite.")
        system = (
            "You improve the text on a presentation slide. The slide's text boxes are JSON "
            '[{"id": "...", "text": "..."}]. Answer with JSON only: the same list, same ids, '
            "new text. Keep each box about as long as it fits (shorter is fine), keep '- ' "
            "bullets where they are."
        )
        raw = await _ask(ai, name, system, f"{how}\n\n{json.dumps(items)}")
        new = (
            {str(i.get("id")): str(i.get("text") or "") for i in raw if isinstance(i, dict)}
            if isinstance(raw, list)
            else {}
        )
        if not new:
            raise AIError("The model didn't answer with the slide's text. Try again.")
        out = dict(slide)
        out["elements"] = [
            {**e, "text": new[e["id"]]} if e["id"] in new and new[e["id"]].strip() else e
            for e in slide["elements"]
        ]
        return model.clean_slide(out)
    system = (
        "You improve one presentation slide. " + LAYOUT_GUIDE + "\nAnswer with JSON only: the "
        "slide with the same layout and the same fields, rewritten."
    )
    raw = await _ask(
        ai,
        name,
        system,
        f"{how}\n\nThe slide:\n{json.dumps({'layout': slide['layout'], **_fields(slide)})}",
    )
    if not isinstance(raw, dict):
        raise AIError("The model didn't answer with a slide. Try again.")
    fields = {
        k: raw[k]
        for k in model.SHOWS[slide["layout"]]
        if k != "image" and isinstance(raw.get(k), str)
    }
    if not fields:
        raise AIError("The model didn't answer with the slide's text. Try again.")
    return model.clean_slide({**slide, **fields})


async def notes(ai: AIClient, name: str, title: str, slides: list[dict]) -> list[str]:
    slides = [model.clean_slide(s) for s in slides][:60]
    outline = model.outline(title, {"theme": "dark", "slides": slides})
    system = (
        "You write speaker notes for presentation slides: what the presenter says, in 2-4 "
        "natural spoken sentences per slide, adding context rather than reading the bullets. "
        f'Answer with JSON only: {{"notes": ["...", ...]}}, exactly {len(slides)} entries, '
        "one per slide in order."
    )
    raw = await _ask(ai, name, system, f"Deck: {title}\n\n{outline}")
    items = raw.get("notes") if isinstance(raw, dict) else raw
    if not isinstance(items, list) or not items:
        raise AIError("The model didn't answer with notes. Try again.")
    texts = [model.clean_text(x, model.LIMITS["notes"]) for x in items]
    return (texts + [""] * len(slides))[: len(slides)]


async def split(ai: AIClient, name: str, slide: dict) -> list[dict]:
    slide = model.clean_slide(slide)
    words = (
        model.element_text(slide)
        if slide["layout"] == "free"
        else "\n".join(f"{k}: {v}" for k, v in _fields(slide).items())
    )
    if not words.strip():
        raise AIError("This slide has no text to split.")
    system = (
        "A presentation slide holds too much. Split it into 2 or 3 clear slides that "
        "together say the same thing. "
        + LAYOUT_GUIDE
        + '\nAnswer with JSON only: {"slides": [...]}.'
    )
    raw = await _ask(
        ai,
        name,
        system,
        words + (f"\n\nSpeaker notes: {slide['notes']}" if slide.get("notes") else ""),
    )
    return _slides(raw, 3)
