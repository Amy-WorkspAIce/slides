import { applyPlan, mergePlan } from "@amy-workspaice/suite/merge";
import type { Deck, Slide, SlideElement } from "./api";

/**
 * Three-way merge of a deck (AMY-213, the rule from AMY-28): `base` is the version this tab
 * last loaded or saved, `theirs` is a newer save from elsewhere (Amy, another tab), `mine` is
 * what's on screen with edits not saved yet. Their changes come in and none of mine are lost:
 * slides merge as a list (added, removed, moved), a slide both sides changed merges field by
 * field and element by element, and where both changed the same thing mine is kept (theirs
 * stays in History). `conflicts` counts those places.
 */
export type Merged = { deck: Deck; conflicts: number };

export function stable(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(stable).join(",")}]`;
  if (value && typeof value === "object") {
    const o = value as Record<string, unknown>;
    return `{${Object.keys(o)
      .filter((k) => o[k] !== undefined)
      .sort()
      .map((k) => `${JSON.stringify(k)}:${stable(o[k])}`)
      .join(",")}}`;
  }
  return JSON.stringify(value) ?? "null";
}

const same = (a: unknown, b: unknown) => stable(a) === stable(b);

/** One value both sides may have changed: whichever side changed it wins; both is a conflict. */
export function pick<T>(base: T, theirs: T, mine: T): { value: T; conflict: boolean } {
  if (same(mine, base)) return { value: theirs, conflict: false };
  if (same(theirs, base) || same(theirs, mine)) return { value: mine, conflict: false };
  return { value: mine, conflict: true };
}

type WithId = { id: string };

function mergeList<T extends WithId>(base: T[], theirs: T[], mine: T[], item: (b: T, t: T, m: T) => { value: T; conflicts: number }): { items: T[]; conflicts: number } {
  const plan = mergePlan(base, theirs, mine, same, "mine");
  const out = applyPlan(mine, plan);
  const baseById = new Map(base.map((x) => [x.id, x]));
  const theirsById = new Map(theirs.map((x) => [x.id, x]));
  let resolved = 0;
  let conflicts = 0;
  const items = out.map((m) => {
    const b = baseById.get(m.id);
    const t = theirsById.get(m.id);
    if (!b || !t || same(t, b) || same(m, b) || same(m, t)) return m;
    resolved++;
    const r = item(b, t, m);
    conflicts += r.conflicts;
    return r.value;
  });
  return { items, conflicts: conflicts + Math.max(0, plan.conflicts - resolved) };
}

function mergeFields<T extends object>(base: T, theirs: T, mine: T, skip: string[] = []): { value: T; conflicts: number } {
  const b = base as Record<string, unknown>;
  const t = theirs as Record<string, unknown>;
  const m = mine as Record<string, unknown>;
  const out: Record<string, unknown> = {};
  let conflicts = 0;
  for (const k of new Set([...Object.keys(b), ...Object.keys(t), ...Object.keys(m)])) {
    if (skip.includes(k)) {
      out[k] = m[k];
      continue;
    }
    const r = pick(b[k], t[k], m[k]);
    if (r.conflict) conflicts++;
    if (r.value !== undefined) out[k] = r.value;
  }
  return { value: out as T, conflicts };
}

function mergeSlide(base: Slide, theirs: Slide, mine: Slide): { value: Slide; conflicts: number } {
  const fields = mergeFields(base, theirs, mine, ["elements"]);
  if (!base.elements && !theirs.elements && !mine.elements) return fields;
  const els = mergeList<SlideElement>(base.elements ?? [], theirs.elements ?? [], mine.elements ?? [], (b, t, m) => mergeFields(b, t, m));
  return { value: { ...fields.value, elements: els.items }, conflicts: fields.conflicts + els.conflicts };
}

export function mergeDeck(base: Deck, theirs: Deck, mine: Deck): Merged {
  const look = mergeFields(base, theirs, mine, ["slides"]);
  const slides = mergeList<Slide>(base.slides, theirs.slides, mine.slides, mergeSlide);
  return { deck: { ...look.value, slides: slides.items }, conflicts: look.conflicts + slides.conflicts };
}
