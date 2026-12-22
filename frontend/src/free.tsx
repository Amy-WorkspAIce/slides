import { useEffect, useRef, useState } from "react";
import { newId, type ElementStyle, type Look, type Slide, type SlideElement } from "./api";
import { Icon, type IconName } from "@amy-workspaice/suite/icons";
import { arrange, bounds, canArrange, lineBox, lineEnds, restack, withGroups, type Arrange } from "./arrange";
import { ElementView, SLIDE_H, SLIDE_W, elementStyle } from "./slide";
import { lookVars } from "./look";

/** Where things snap while dragging: the slide's edges, centre and 80 px margins. */
const SLIDE_LINES_X = [0, 80, SLIDE_W / 2, SLIDE_W - 80, SLIDE_W];
const SLIDE_LINES_Y = [0, 60, SLIDE_H / 2, SLIDE_H - 60, SLIDE_H];
const SNAP = 8;
const MIN = 16;

type Handle = "n" | "s" | "e" | "w" | "ne" | "nw" | "se" | "sw";
type Mode = "move" | Handle | "start" | "end" | "marquee";
type Drag = {
  mode: Mode;
  ids: string[];
  startX: number;
  startY: number;
  orig: Map<string, SlideElement>;
  scale: number;
  key: string;
  base: string[];
  moved: boolean;
};
type Guides = { x: number[]; y: number[] };
type Rect = { x: number; y: number; w: number; h: number };

/** A change to a slide's elements. ``key`` names one continuing edit (a drag, typing a size),
 * so undo takes it back in one step. */
export type ChangeElements = (elements: SlideElement[], key?: string) => void;

const HANDLES: Handle[] = ["nw", "n", "ne", "e", "se", "s", "sw", "w"];
let drags = 0;

/** The best snap for some edges against some lines: [offset to apply, the line], or null. */
function snap(edges: number[], lines: number[]): [number, number] | null {
  let best: [number, number] | null = null;
  for (const e of edges)
    for (const l of lines) {
      const d = l - e;
      if (Math.abs(d) <= SNAP && (!best || Math.abs(d) < Math.abs(best[0]))) best = [d, l];
    }
  return best;
}

const r1 = (v: number) => Math.round(v * 10) / 10;

/** Copies of some elements, nudged down and right, with new ids and new groups. */
export function duplicates(elements: SlideElement[], ids: string[]): SlideElement[] {
  const groups = new Map<string, string>();
  return elements
    .filter((e) => ids.includes(e.id))
    .map((e, i) => {
      const group = e.group ? groups.get(e.group) ?? groups.set(e.group, newId()).get(e.group) : undefined;
      return { ...e, id: newId(), x: e.x + 20, y: e.y + 20, z: elements.length + i, group };
    });
}

/**
 * A free slide, editable. Click selects (a group as one), Shift+click adds or removes, dragging
 * on the background selects everything inside. Drag to move what's selected and handles to
 * resize one element (snapping to the slide's edges, centre and other elements; Alt turns
 * snapping off). A line has a handle at each end (Shift keeps it at 45° steps). Arrows nudge
 * (Shift: 10 px), double-click or Enter edits text, Delete removes, Ctrl+D duplicates, Ctrl+A
 * selects all, Ctrl+G groups and Ctrl+Shift+G ungroups.
 */
export function FreeCanvas({
  slide,
  look,
  selected,
  onSelect,
  onChange,
}: {
  slide: Slide;
  look: Look;
  selected: string[];
  onSelect: (ids: string[]) => void;
  onChange: ChangeElements;
}) {
  const root = useRef<HTMLDivElement>(null);
  const drag = useRef<Drag | null>(null);
  const [guides, setGuides] = useState<Guides>({ x: [], y: [] });
  const [marquee, setMarquee] = useState<Rect | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const elements = slide.elements ?? [];
  const elementsRef = useRef(elements);
  elementsRef.current = elements;
  const chosen = new Set(selected);

  useEffect(() => setEditing(null), [slide.id]);

  const patch = (id: string, next: Partial<SlideElement>, key?: string) =>
    onChange(
      elementsRef.current.map((e) => (e.id === id ? { ...e, ...next } : e)),
      key,
    );

  function point(e: React.PointerEvent | PointerEvent) {
    const rect = root.current!.getBoundingClientRect();
    const scale = rect.width / SLIDE_W;
    return { x: (e.clientX - rect.left) / scale, y: (e.clientY - rect.top) / scale, scale };
  }

  function begin(e: React.PointerEvent, mode: Mode, ids: string[]) {
    e.stopPropagation();
    e.preventDefault();
    const p = point(e);
    drag.current = {
      mode,
      ids,
      startX: p.x,
      startY: p.y,
      orig: new Map(elementsRef.current.filter((x) => ids.includes(x.id)).map((x) => [x.id, x])),
      scale: p.scale,
      key: `drag-${++drags}`,
      base: selected,
      moved: false,
    };
    root.current!.setPointerCapture(e.pointerId);
    root.current!.focus();
  }

  function pick(e: React.PointerEvent, el: SlideElement) {
    if (editing === el.id) return;
    const ids = withGroups(elementsRef.current, [el.id]);
    if (e.shiftKey) {
      e.stopPropagation();
      e.preventDefault();
      const all = ids.every((id) => chosen.has(id));
      onSelect(all ? selected.filter((id) => !ids.includes(id)) : [...new Set([...selected, ...ids])]);
      root.current!.focus();
      return;
    }
    const next = ids.every((id) => chosen.has(id)) ? selected : ids;
    onSelect(next);
    begin(e, "move", next);
  }

  function move(e: React.PointerEvent) {
    const d = drag.current;
    if (!d) return;
    const p = point(e);
    const dx = p.x - d.startX;
    const dy = p.y - d.startY;
    if (d.mode === "marquee") {
      if (!d.moved && Math.hypot(dx, dy) < 3) return;
      d.moved = true;
      const rect = { x: Math.min(d.startX, p.x), y: Math.min(d.startY, p.y), w: Math.abs(dx), h: Math.abs(dy) };
      setMarquee(rect);
      const inside = elementsRef.current
        .filter((x) => x.x >= rect.x && x.y >= rect.y && x.x + x.w <= rect.x + rect.w && x.y + x.h <= rect.y + rect.h)
        .map((x) => x.id);
      const hit = withGroups(elementsRef.current, inside);
      onSelect(e.shiftKey ? [...new Set([...d.base, ...hit])] : hit);
      return;
    }
    const others = elementsRef.current.filter((x) => !d.orig.has(x.id));
    const linesX = [...SLIDE_LINES_X, ...others.flatMap((x) => [x.x, x.x + x.w / 2, x.x + x.w])];
    const linesY = [...SLIDE_LINES_Y, ...others.flatMap((x) => [x.y, x.y + x.h / 2, x.y + x.h])];
    const g: Guides = { x: [], y: [] };
    if (d.mode === "move") {
      const b = bounds([...d.orig.values()]);
      let mx = dx;
      let my = dy;
      if (!e.altKey) {
        const x = b.x + dx;
        const y = b.y + dy;
        const sx = snap([x, x + b.w / 2, x + b.w], linesX);
        const sy = snap([y, y + b.h / 2, y + b.h], linesY);
        if (sx) (mx += sx[0]), g.x.push(sx[1]);
        if (sy) (my += sy[0]), g.y.push(sy[1]);
      }
      setGuides(g);
      onChange(
        elementsRef.current.map((x) => {
          const o = d.orig.get(x.id);
          return o ? { ...x, x: r1(o.x + mx), y: r1(o.y + my) } : x;
        }),
        d.key,
      );
      return;
    }
    const o = d.orig.get(d.ids[0])!;
    if (d.mode === "start" || d.mode === "end") {
      const [x1, y1, x2, y2] = lineEnds(o);
      const [fx, fy] = d.mode === "start" ? [x2, y2] : [x1, y1];
      let px = (d.mode === "start" ? x1 : x2) + dx;
      let py = (d.mode === "start" ? y1 : y2) + dy;
      if (e.shiftKey) {
        const angle = Math.round(Math.atan2(py - fy, px - fx) / (Math.PI / 4)) * (Math.PI / 4);
        const len = Math.hypot(px - fx, py - fy);
        px = fx + Math.cos(angle) * len;
        py = fy + Math.sin(angle) * len;
      } else if (!e.altKey) {
        const sx = snap([px], linesX);
        const sy = snap([py], linesY);
        if (sx) (px += sx[0]), g.x.push(sx[1]);
        if (sy) (py += sy[0]), g.y.push(sy[1]);
      }
      setGuides(g);
      patch(o.id, d.mode === "start" ? lineBox(px, py, fx, fy) : lineBox(fx, fy, px, py), d.key);
      return;
    }
    let { x, y, w, h } = o;
    const m = d.mode;
    if (m.includes("e")) w = Math.max(MIN, o.w + dx);
    if (m.includes("s")) h = Math.max(MIN, o.h + dy);
    if (m.includes("w")) {
      w = Math.max(MIN, o.w - dx);
      x = o.x + o.w - w;
    }
    if (m.includes("n")) {
      h = Math.max(MIN, o.h - dy);
      y = o.y + o.h - h;
    }
    if (e.shiftKey && o.w && o.h) {
      const ratio = o.w / o.h;
      if (m === "n" || m === "s") w = h * ratio;
      else h = w / ratio;
      if (m.includes("n")) y = o.y + o.h - h;
      if (m.includes("w")) x = o.x + o.w - w;
    }
    if (!e.altKey && !e.shiftKey) {
      if (m.includes("e")) {
        const s = snap([x + w], linesX);
        if (s) (w += s[0]), g.x.push(s[1]);
      }
      if (m.includes("w")) {
        const s = snap([x], linesX);
        if (s) (x += s[0]), (w -= s[0]), g.x.push(s[1]);
      }
      if (m.includes("s")) {
        const s = snap([y + h], linesY);
        if (s) (h += s[0]), g.y.push(s[1]);
      }
      if (m.includes("n")) {
        const s = snap([y], linesY);
        if (s) (y += s[0]), (h -= s[0]), g.y.push(s[1]);
      }
    }
    setGuides(g);
    patch(o.id, { x: r1(x), y: r1(y), w: r1(w), h: r1(h) }, d.key);
  }

  function end(e: React.PointerEvent) {
    const d = drag.current;
    if (d?.mode === "marquee" && !d.moved && !e.shiftKey) onSelect([]);
    drag.current = null;
    setGuides({ x: [], y: [] });
    setMarquee(null);
  }

  function onKey(e: React.KeyboardEvent) {
    if (editing) return;
    const mod = e.ctrlKey || e.metaKey;
    const k = e.key.toLowerCase();
    if (mod && k === "a") {
      e.preventDefault();
      onSelect(elements.map((x) => x.id));
      return;
    }
    if (!selected.length) return;
    const step = e.shiftKey ? 10 : 1;
    const arrows: Record<string, [number, number]> = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    if (arrows[e.key]) {
      e.preventDefault();
      const [mx, my] = arrows[e.key];
      onChange(
        elements.map((x) => (chosen.has(x.id) ? { ...x, x: x.x + mx, y: x.y + my } : x)),
        `nudge-${selected.join()}`,
      );
    } else if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      onChange(restack(elements.filter((x) => !chosen.has(x.id))));
      onSelect([]);
    } else if (mod && k === "d") {
      e.preventDefault();
      const copies = duplicates(elements, selected);
      onChange(restack([...elements, ...copies]));
      onSelect(copies.map((c) => c.id));
    } else if (mod && k === "g") {
      e.preventDefault();
      const action: Arrange = e.shiftKey ? "ungroup" : "group";
      if (canArrange(elements, selected, action)) onChange(arrange(elements, selected, action));
    } else if (e.key === "Enter" && selected.length === 1) {
      const el = elements.find((x) => x.id === selected[0]);
      if (el && el.kind !== "image" && el.kind !== "line") {
        e.preventDefault();
        setEditing(el.id);
      }
    } else if (e.key === "Escape") onSelect([]);
  }

  const picked = elements.filter((x) => chosen.has(x.id) && editing !== x.id);
  const single = picked.length === 1 ? picked[0] : null;
  const groupBox = picked.length > 1 ? bounds(picked) : null;

  return (
    <div
      ref={root}
      className={`slide theme-${look.theme} layout-free free-edit`}
      style={lookVars(look)}
      tabIndex={0}
      onPointerMove={move}
      onPointerUp={end}
      onPointerCancel={end}
      onPointerDown={(e) => {
        setEditing(null);
        begin(e, "marquee", []);
      }}
      onKeyDown={onKey}
    >
      {elements.map((el) =>
        editing === el.id ? (
          <textarea
            key={el.id}
            autoFocus
            className={`s-el s-el-edit s-el-${el.kind}`}
            style={elementStyle(el)}
            defaultValue={el.text ?? ""}
            onPointerDown={(e) => e.stopPropagation()}
            onBlur={(e) => {
              if (e.target.value !== (el.text ?? "")) patch(el.id, { text: e.target.value });
              setEditing(null);
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") (e.target as HTMLTextAreaElement).blur();
            }}
          />
        ) : (
          <div
            key={el.id}
            className={`el-hit ${chosen.has(el.id) ? "selected" : ""}`}
            onPointerDown={(e) => pick(e, el)}
            onDoubleClick={() => el.kind !== "image" && el.kind !== "line" && setEditing(el.id)}
          >
            <ElementView el={el} hit>
              {!el.text && el.kind === "text" && <span className="s-placeholder">Double-click to type</span>}
              {!el.text && el.kind === "diagram" && <span className="s-placeholder">Double-click to write the diagram (Mermaid)</span>}
            </ElementView>
          </div>
        ),
      )}
      {picked
        .filter((el) => el.kind !== "line" || !single)
        .map((el) => (
          <div key={`sel-${el.id}`} className={`sel-box ${single ? "" : "member"}`} style={{ left: el.x, top: el.y, width: el.w, height: el.h }}>
            {single && HANDLES.map((hd) => <span key={hd} className={`handle h-${hd}`} onPointerDown={(e) => begin(e, hd, [el.id])} />)}
          </div>
        ))}
      {groupBox && <div className="sel-box group-box" style={{ left: groupBox.x - 6, top: groupBox.y - 6, width: groupBox.w + 12, height: groupBox.h + 12 }} />}
      {single?.kind === "line" &&
        (["start", "end"] as const).map((which) => {
          const [x1, y1, x2, y2] = lineEnds(single);
          const [x, y] = which === "start" ? [x1, y1] : [x2, y2];
          return (
            <span
              key={which}
              className="end-handle"
              style={{ left: x, top: y }}
              title={which === "start" ? "Start of the line" : "End of the line"}
              onPointerDown={(e) => begin(e, which, [single.id])}
            />
          );
        })}
      {marquee && <div className="marquee" style={{ left: marquee.x, top: marquee.y, width: marquee.w, height: marquee.h }} />}
      {guides.x.map((x) => (
        <div key={`x${x}`} className="guide gx" style={{ left: x }} />
      ))}
      {guides.y.map((y) => (
        <div key={`y${y}`} className="guide gy" style={{ top: y }} />
      ))}
    </div>
  );
}

export function newElement(kind: SlideElement["kind"], z: number, extra: Partial<SlideElement> = {}): SlideElement {
  const base: SlideElement = { id: newId(), kind, x: 440, y: 260, w: 400, h: 200, z };
  if (kind === "text") return { ...base, y: 300, h: 120, text: "", style: { size: 32 }, ...extra };
  if (kind === "diagram") return { ...base, x: 240, y: 180, w: 800, h: 360, text: "flowchart LR\n  Idea --> Draft --> Done", style: {}, ...extra };
  if (kind === "shape") return { ...base, shape: "rect", w: 240, h: 240, x: 520, y: 240, style: { fill: "accent", align: "center", valign: "middle", size: 28 }, ...extra };
  if (kind === "line") return { ...base, x: 440, y: 360, w: 400, h: 0, style: { stroke: "ink", width: 4 }, ...extra };
  return { ...base, ...extra };
}

const ALIGN_TOOLS: [Arrange, IconName, string][] = [
  ["align_left", "alignEdgeLeft", "Align left edges"],
  ["align_center", "alignEdgeCenter", "Align centres"],
  ["align_right", "alignEdgeRight", "Align right edges"],
  ["align_top", "alignEdgeTop", "Align tops"],
  ["align_middle", "alignEdgeMiddle", "Align middles"],
  ["align_bottom", "alignEdgeBottom", "Align bottoms"],
  ["distribute_horizontally", "distributeH", "Spread out evenly across (3 or more)"],
  ["distribute_vertically", "distributeV", "Spread out evenly down (3 or more)"],
];

const ROLE_OPTIONS = (
  <>
    <option value="ink">Text color</option>
    <option value="muted">Muted</option>
    <option value="accent">Accent</option>
    <option value="accent2">Accent 2</option>
  </>
);

/** The tools for a free slide: add elements, style what's selected (every selected element
 * the setting applies to), line it up, group, stack and remove it. */
export function FreeTools({
  slide,
  selected,
  onChange,
  onSelect,
  onAddImage,
}: {
  slide: Slide;
  selected: string[];
  onChange: ChangeElements;
  onSelect: (ids: string[]) => void;
  onAddImage: () => void;
}) {
  const elements = slide.elements ?? [];
  const chosen = new Set(selected);
  const picked = elements.filter((e) => chosen.has(e.id));
  const texty = picked.filter((e) => e.kind === "text" || e.kind === "shape");
  const shapes = picked.filter((e) => e.kind === "shape");
  const lines = picked.filter((e) => e.kind === "line");
  const add = (kind: SlideElement["kind"], extra: Partial<SlideElement> = {}) => {
    const n = newElement(kind, elements.length, extra);
    onChange([...elements, n]);
    onSelect([n.id]);
  };
  const setStyle = (of: SlideElement[], st: Partial<ElementStyle>, key?: string) => {
    const ids = new Set(of.map((e) => e.id));
    onChange(
      elements.map((e) => (ids.has(e.id) ? { ...e, style: { ...e.style, ...st } } : e)),
      key,
    );
  };
  const restackTo = (front: boolean) => {
    const rest = elements.filter((e) => !chosen.has(e.id));
    const moved = elements.filter((e) => chosen.has(e.id));
    onChange(restack((front ? [...rest, ...moved] : [...moved, ...rest]).map((e, z) => ({ ...e, z }))));
  };
  const st = texty[0]?.style ?? {};
  const sh = shapes[0]?.style ?? {};
  const ln = lines[0]?.style ?? {};
  const one = picked.length === 1 ? picked[0] : null;
  return (
    <div className="free-tools" onPointerDown={(e) => e.stopPropagation()}>
      <span className="tool-group">
        <button className="tool wide" title="Add a text box" onClick={() => add("text")}>
          <Icon name="edit" /> Text
        </button>
        <button className="tool" title="Add an image" aria-label="Add an image" onClick={onAddImage}>
          <Icon name="image" />
        </button>
        <button className="tool wide" title="Add a diagram (Mermaid)" onClick={() => add("diagram")}>
          <Icon name="codeBlock" /> Diagram
        </button>
        <button className="tool" title="Add a rectangle" aria-label="Add a rectangle" onClick={() => add("shape")}>
          <span className="shape-icon rect" />
        </button>
        <button className="tool" title="Add a rounded rectangle" aria-label="Add a rounded rectangle" onClick={() => add("shape", { shape: "rounded" })}>
          <span className="shape-icon rounded" />
        </button>
        <button className="tool" title="Add an ellipse" aria-label="Add an ellipse" onClick={() => add("shape", { shape: "ellipse" })}>
          <span className="shape-icon ellipse" />
        </button>
        <button className="tool" title="Add a line" aria-label="Add a line" onClick={() => add("line")}>
          <Icon name="line" />
        </button>
        <button className="tool" title="Add an arrow" aria-label="Add an arrow" onClick={() => add("line", { style: { stroke: "ink", width: 4, end: "arrow" } })}>
          <Icon name="arrow" />
        </button>
      </span>
      {texty.length > 0 && (
        <span className="tool-group">
          <input
            className="size-input"
            type="number"
            min={8}
            max={200}
            value={st.size ?? 28}
            aria-label="Font size"
            title="Font size"
            onChange={(e) => setStyle(texty, { size: Math.max(8, Math.min(200, Number(e.target.value) || 28)) }, `size-${selected.join()}`)}
          />
          <button className={`tool t-bold ${st.bold ? "on" : ""}`} aria-pressed={!!st.bold} title="Bold" onClick={() => setStyle(texty, { bold: !st.bold })}>
            B
          </button>
          <button className={`tool t-italic ${st.italic ? "on" : ""}`} aria-pressed={!!st.italic} title="Italic" onClick={() => setStyle(texty, { italic: !st.italic })}>
            I
          </button>
          {(["left", "center", "right"] as const).map((a) => (
            <button key={a} className={`tool ${(st.align ?? "left") === a ? "on" : ""}`} title={`Align text ${a}`} aria-label={`Align text ${a}`} onClick={() => setStyle(texty, { align: a })}>
              <Icon name={a === "left" ? "alignLeft" : a === "center" ? "alignCenter" : "alignRight"} />
            </button>
          ))}
          <select value={st.valign ?? "top"} aria-label="Vertical alignment" onChange={(e) => setStyle(texty, { valign: e.target.value as ElementStyle["valign"] })}>
            <option value="top">Top</option>
            <option value="middle">Middle</option>
            <option value="bottom">Bottom</option>
          </select>
          <select value={st.color ?? "ink"} aria-label="Text color" onChange={(e) => setStyle(texty, { color: e.target.value as ElementStyle["color"] })}>
            {ROLE_OPTIONS}
          </select>
          <select value={st.font ?? "body"} aria-label="Font" title="The deck's heading or body font" onChange={(e) => setStyle(texty, { font: e.target.value === "heading" ? "heading" : undefined })}>
            <option value="body">Body font</option>
            <option value="heading">Heading font</option>
          </select>
        </span>
      )}
      {shapes.length > 0 && (
        <span className="tool-group">
          <select value={sh.fill ?? "accent"} aria-label="Fill" onChange={(e) => setStyle(shapes, { fill: e.target.value as ElementStyle["fill"] })}>
            <option value="accent">Accent fill</option>
            <option value="accent2">Accent 2 fill</option>
            <option value="muted">Muted fill</option>
            <option value="ink">Text-color fill</option>
            <option value="surface">Background fill</option>
            <option value="none">No fill</option>
          </select>
          <select
            value={sh.stroke ?? "none"}
            aria-label="Outline"
            onChange={(e) => setStyle(shapes, e.target.value === "none" ? { stroke: undefined } : { stroke: e.target.value as ElementStyle["stroke"], width: sh.width ?? 2 })}
          >
            <option value="none">No outline</option>
            <option value="ink">Text-color outline</option>
            <option value="muted">Muted outline</option>
            <option value="accent">Accent outline</option>
            <option value="accent2">Accent 2 outline</option>
          </select>
          {sh.stroke && (
            <input className="size-input" type="number" min={1} max={24} value={sh.width ?? 2} aria-label="Outline width" title="Outline width" onChange={(e) => setStyle(shapes, { width: Math.max(1, Math.min(24, Number(e.target.value) || 2)) }, `ow-${selected.join()}`)} />
          )}
        </span>
      )}
      {lines.length > 0 && (
        <span className="tool-group">
          <select value={ln.stroke ?? "ink"} aria-label="Line color" onChange={(e) => setStyle(lines, { stroke: e.target.value as ElementStyle["stroke"] })}>
            {ROLE_OPTIONS}
          </select>
          <input className="size-input" type="number" min={1} max={24} value={ln.width ?? 3} aria-label="Line width" title="Line width" onChange={(e) => setStyle(lines, { width: Math.max(1, Math.min(24, Number(e.target.value) || 3)) }, `lw-${selected.join()}`)} />
          <select value={ln.dash ?? "solid"} aria-label="Line style" onChange={(e) => setStyle(lines, { dash: e.target.value as ElementStyle["dash"] })}>
            <option value="solid">Solid</option>
            <option value="dash">Dashed</option>
            <option value="dot">Dotted</option>
          </select>
          <select value={ln.start ?? "none"} aria-label="Start of the line" title="Start of the line" onChange={(e) => setStyle(lines, { start: e.target.value as ElementStyle["start"] })}>
            <option value="none">Start: plain</option>
            <option value="arrow">Start: arrow</option>
            <option value="dot">Start: dot</option>
          </select>
          <select value={ln.end ?? "none"} aria-label="End of the line" title="End of the line" onChange={(e) => setStyle(lines, { end: e.target.value as ElementStyle["end"] })}>
            <option value="none">End: plain</option>
            <option value="arrow">End: arrow</option>
            <option value="dot">End: dot</option>
          </select>
        </span>
      )}
      {picked.length > 0 && (
        <>
          <span className="tool-group" role="group" aria-label="Line up">
            {ALIGN_TOOLS.map(([action, icon, label]) => (
              <button key={action} className="tool" title={picked.length === 1 && action.startsWith("align") ? `${label} (to the slide)` : label} aria-label={label} disabled={!canArrange(elements, selected, action)} onClick={() => onChange(arrange(elements, selected, action))}>
                <Icon name={icon} />
              </button>
            ))}
            <button className="tool" title="Group (Ctrl+G)" aria-label="Group" disabled={!canArrange(elements, selected, "group")} onClick={() => onChange(arrange(elements, selected, "group"))}>
              <Icon name="group" />
            </button>
            <button className="tool" title="Ungroup (Ctrl+Shift+G)" aria-label="Ungroup" disabled={!canArrange(elements, selected, "ungroup")} onClick={() => onChange(arrange(elements, selected, "ungroup"))}>
              <Icon name="ungroup" />
            </button>
          </span>
          <span className="tool-group">
            <button className="tool" title="Bring to front" aria-label="Bring to front" onClick={() => restackTo(true)}>
              <Icon name="up" />
            </button>
            <button className="tool" title="Send to back" aria-label="Send to back" onClick={() => restackTo(false)}>
              <Icon name="down" />
            </button>
            <button
              className="tool"
              title="Duplicate (Ctrl+D)"
              aria-label="Duplicate"
              onClick={() => {
                const copies = duplicates(elements, selected);
                onChange(restack([...elements, ...copies]));
                onSelect(copies.map((c) => c.id));
              }}
            >
              <Icon name="copy" />
            </button>
            <button
              className="tool danger"
              title="Delete (Del)"
              aria-label="Delete"
              onClick={() => {
                onChange(restack(elements.filter((e) => !chosen.has(e.id))));
                onSelect([]);
              }}
            >
              <Icon name="trash" />
            </button>
          </span>
          <span className="muted small readout">
            {one?.kind === "line"
              ? (() => {
                  const [x1, y1, x2, y2] = lineEnds(one).map(Math.round);
                  return `${x1}, ${y1} → ${x2}, ${y2}`;
                })()
              : one
                ? `${Math.round(one.x)}, ${Math.round(one.y)} · ${Math.round(one.w)} × ${Math.round(one.h)}`
                : `${picked.length} selected`}
          </span>
        </>
      )}
    </div>
  );
}
