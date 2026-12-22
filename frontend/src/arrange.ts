import { newId, type SlideElement } from "./api";
const SLIDE_W = 1280;
const SLIDE_H = 720;

/** The same arranging as the backend's deck.arrange (Amy's arrange_elements tool). */
export type Arrange =
  | "align_left"
  | "align_center"
  | "align_right"
  | "align_top"
  | "align_middle"
  | "align_bottom"
  | "distribute_horizontally"
  | "distribute_vertically"
  | "group"
  | "ungroup";

type Box = { x: number; y: number; w: number; h: number };

export function bounds(items: Box[]): Box {
  const x = Math.min(...items.map((i) => i.x));
  const y = Math.min(...items.map((i) => i.y));
  return { x, y, w: Math.max(...items.map((i) => i.x + i.w)) - x, h: Math.max(...items.map((i) => i.y + i.h)) - y };
}

/** The ids together with every other member of their groups. */
export function withGroups(elements: SlideElement[], ids: string[]): string[] {
  const groups = new Set(elements.filter((e) => ids.includes(e.id) && e.group).map((e) => e.group));
  return elements.filter((e) => ids.includes(e.id) || (e.group && groups.has(e.group))).map((e) => e.id);
}

/** Back to front, each group's members together where its front member was, lone groups
 * dissolved, z renumbered. */
export function restack(elements: SlideElement[]): SlideElement[] {
  const sorted = [...elements].sort((a, b) => a.z - b.z);
  const sizes = new Map<string, number>();
  for (const e of sorted) if (e.group) sizes.set(e.group, (sizes.get(e.group) ?? 0) + 1);
  const clean: SlideElement[] = sorted.map((e) => {
    if (!e.group || (sizes.get(e.group) ?? 0) > 1) return e;
    const { group: _drop, ...rest } = e;
    return rest;
  });
  const last = new Map<string, number>();
  clean.forEach((e, i) => e.group && last.set(e.group, i));
  const out: SlideElement[] = [];
  clean.forEach((e, i) => {
    if (!e.group) out.push(e);
    else if (last.get(e.group) === i) out.push(...clean.filter((m) => m.group === e.group));
  });
  return out.map((e, z) => (e.z === z ? e : { ...e, z }));
}

/** Whether an action applies to this selection. */
export function canArrange(elements: SlideElement[], ids: string[], action: Arrange): boolean {
  const picked = elements.filter((e) => ids.includes(e.id));
  const blocks = new Set(picked.map((e) => e.group ?? e.id));
  if (action === "group") return picked.length > 1 && blocks.size > 1;
  if (action === "ungroup") return picked.some((e) => e.group);
  if (action.startsWith("distribute")) return blocks.size > 2;
  return picked.length > 0;
}

export function arrange(elements: SlideElement[], ids: string[], action: Arrange): SlideElement[] {
  const chosen = new Set(withGroups(elements, ids));
  const picked = elements.filter((e) => chosen.has(e.id));
  if (!picked.length) return elements;
  if (action === "group") {
    const group = newId();
    return restack(elements.map((e) => (chosen.has(e.id) ? { ...e, group } : e)));
  }
  if (action === "ungroup") {
    return restack(
      elements.map((e) => {
        if (!chosen.has(e.id)) return e;
        const { group: _drop, ...rest } = e;
        return rest;
      }),
    );
  }
  const blocks = new Map<string, SlideElement[]>();
  for (const e of picked) blocks.set(e.group ?? e.id, [...(blocks.get(e.group ?? e.id) ?? []), e]);
  const moves = new Map<string, [number, number]>();
  const r = (v: number) => Math.round(v * 10) / 10;
  if (action === "distribute_horizontally" || action === "distribute_vertically") {
    if (blocks.size < 3) return elements;
    const across = action === "distribute_horizontally";
    const ordered = [...blocks.values()].map((items) => ({ items, b: bounds(items) })).sort((a, b) => (across ? a.b.x - b.b.x : a.b.y - b.b.y));
    const start = across ? ordered[0].b.x : ordered[0].b.y;
    const end = Math.max(...ordered.map(({ b }) => (across ? b.x + b.w : b.y + b.h)));
    const total = ordered.reduce((n, { b }) => n + (across ? b.w : b.h), 0);
    const gap = (end - start - total) / (ordered.length - 1);
    let at = start;
    for (const { items, b } of ordered) {
      const d = at - (across ? b.x : b.y);
      for (const i of items) moves.set(i.id, across ? [d, 0] : [0, d]);
      at += (across ? b.w : b.h) + gap;
    }
  } else {
    const ref = blocks.size === 1 ? { x: 0, y: 0, w: SLIDE_W, h: SLIDE_H } : bounds(picked);
    for (const items of blocks.values()) {
      const b = bounds(items);
      const dx = { align_left: ref.x - b.x, align_center: ref.x + (ref.w - b.w) / 2 - b.x, align_right: ref.x + ref.w - b.w - b.x }[action as string] ?? 0;
      const dy = { align_top: ref.y - b.y, align_middle: ref.y + (ref.h - b.h) / 2 - b.y, align_bottom: ref.y + ref.h - b.h - b.y }[action as string] ?? 0;
      for (const i of items) moves.set(i.id, [dx, dy]);
    }
  }
  return elements.map((e) => {
    const m = moves.get(e.id);
    return m ? { ...e, x: r(e.x + m[0]), y: r(e.y + m[1]) } : e;
  });
}

/** A line element's start and end points. */
export function lineEnds(el: SlideElement): [number, number, number, number] {
  let [x1, x2] = [el.x, el.x + el.w];
  let [y1, y2] = [el.y, el.y + el.h];
  if (el.flip_h) [x1, x2] = [x2, x1];
  if (el.flip_v) [y1, y2] = [y2, y1];
  return [x1, y1, x2, y2];
}

/** A line from (x1, y1) to (x2, y2) as an element's box and flips. */
export function lineBox(x1: number, y1: number, x2: number, y2: number): Pick<SlideElement, "x" | "y" | "w" | "h" | "flip_h" | "flip_v"> {
  const r = (v: number) => Math.round(v * 10) / 10;
  return { x: r(Math.min(x1, x2)), y: r(Math.min(y1, y2)), w: r(Math.abs(x2 - x1)), h: r(Math.abs(y2 - y1)), flip_h: x2 < x1 || undefined, flip_v: y2 < y1 || undefined };
}
