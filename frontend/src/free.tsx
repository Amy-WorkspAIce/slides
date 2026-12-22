import { useEffect, useRef, useState } from "react";
import { newId, type ElementStyle, type Slide, type SlideElement, type Theme } from "./api";
import { Icon } from "@amy-workspaice/suite/icons";
import { ElementView, SLIDE_H, SLIDE_W, elementStyle } from "./slide";

/** Where things snap while dragging: the slide's edges, centre and 80 px margins. */
const SLIDE_LINES_X = [0, 80, SLIDE_W / 2, SLIDE_W - 80, SLIDE_W];
const SLIDE_LINES_Y = [0, 60, SLIDE_H / 2, SLIDE_H - 60, SLIDE_H];
const SNAP = 8;
const MIN = 16;

type Handle = "n" | "s" | "e" | "w" | "ne" | "nw" | "se" | "sw";
type Drag = { id: string; mode: "move" | Handle; startX: number; startY: number; orig: SlideElement; scale: number };
type Guides = { x: number[]; y: number[] };

const HANDLES: Handle[] = ["nw", "n", "ne", "e", "se", "s", "sw", "w"];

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

/**
 * A free slide, editable: click to select, drag to move, handles to resize (snapping to the
 * slide's edges, centre and other elements), arrows nudge (Shift: 10 px), double-click edits
 * text, Delete removes, Ctrl+D duplicates.
 */
export function FreeCanvas({
  slide,
  theme,
  selected,
  onSelect,
  onChange,
}: {
  slide: Slide;
  theme: Theme;
  selected: string | null;
  onSelect: (id: string | null) => void;
  onChange: (elements: SlideElement[]) => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const drag = useRef<Drag | null>(null);
  const [guides, setGuides] = useState<Guides>({ x: [], y: [] });
  const [editing, setEditing] = useState<string | null>(null);
  const elements = slide.elements ?? [];
  const elementsRef = useRef(elements);
  elementsRef.current = elements;

  useEffect(() => setEditing(null), [slide.id]);

  const patch = (id: string, next: Partial<SlideElement>) =>
    onChange(elementsRef.current.map((e) => (e.id === id ? { ...e, ...next } : e)));

  function start(e: React.PointerEvent, el: SlideElement, mode: Drag["mode"]) {
    if (editing === el.id) return;
    e.stopPropagation();
    e.preventDefault();
    onSelect(el.id);
    const rect = root.current!.getBoundingClientRect();
    drag.current = { id: el.id, mode, startX: e.clientX, startY: e.clientY, orig: el, scale: rect.width / SLIDE_W };
    root.current!.setPointerCapture(e.pointerId);
    root.current!.focus();
  }

  function move(e: React.PointerEvent) {
    const d = drag.current;
    if (!d) return;
    const dx = (e.clientX - d.startX) / d.scale;
    const dy = (e.clientY - d.startY) / d.scale;
    const o = d.orig;
    const others = elementsRef.current.filter((x) => x.id !== d.id);
    const linesX = [...SLIDE_LINES_X, ...others.flatMap((x) => [x.x, x.x + x.w / 2, x.x + x.w])];
    const linesY = [...SLIDE_LINES_Y, ...others.flatMap((x) => [x.y, x.y + x.h / 2, x.y + x.h])];
    let { x, y, w, h } = o;
    const g: Guides = { x: [], y: [] };
    if (d.mode === "move") {
      x = o.x + dx;
      y = o.y + dy;
      if (!e.altKey) {
        const sx = snap([x, x + w / 2, x + w], linesX);
        const sy = snap([y, y + h / 2, y + h], linesY);
        if (sx) (x += sx[0]), g.x.push(sx[1]);
        if (sy) (y += sy[0]), g.y.push(sy[1]);
      }
    } else {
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
    }
    setGuides(g);
    const r = (v: number) => Math.round(v * 10) / 10;
    patch(d.id, { x: r(x), y: r(y), w: r(w), h: r(h) });
  }

  function end() {
    drag.current = null;
    setGuides({ x: [], y: [] });
  }

  function onKey(e: React.KeyboardEvent) {
    if (editing) return;
    const el = elements.find((x) => x.id === selected);
    if (!el) return;
    const step = e.shiftKey ? 10 : 1;
    const arrows: Record<string, [number, number]> = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    if (arrows[e.key]) {
      e.preventDefault();
      patch(el.id, { x: el.x + arrows[e.key][0], y: el.y + arrows[e.key][1] });
    } else if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      onChange(elements.filter((x) => x.id !== el.id));
      onSelect(null);
    } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "d") {
      e.preventDefault();
      const copy = { ...el, id: newId(), x: el.x + 20, y: el.y + 20 };
      onChange([...elements, copy]);
      onSelect(copy.id);
    } else if (e.key === "Enter" && el.kind !== "image") {
      e.preventDefault();
      setEditing(el.id);
    } else if (e.key === "Escape") onSelect(null);
  }

  return (
    <div
      ref={root}
      className={`slide theme-${theme} layout-free free-edit`}
      tabIndex={0}
      onPointerMove={move}
      onPointerUp={end}
      onPointerCancel={end}
      onPointerDown={() => {
        onSelect(null);
        setEditing(null);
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
              patch(el.id, { text: e.target.value });
              setEditing(null);
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") (e.target as HTMLTextAreaElement).blur();
            }}
          />
        ) : (
          <div
            key={el.id}
            className={`el-hit ${selected === el.id ? "selected" : ""}`}
            onPointerDown={(e) => start(e, el, "move")}
            onDoubleClick={() => el.kind !== "image" && setEditing(el.id)}
          >
            <ElementView el={el}>
              {!el.text && el.kind === "text" && <span className="s-placeholder">Double-click to type</span>}
              {!el.text && el.kind === "diagram" && <span className="s-placeholder">Double-click to write the diagram (Mermaid)</span>}
            </ElementView>
          </div>
        ),
      )}
      {elements
        .filter((el) => el.id === selected && editing !== el.id)
        .map((el) => (
          <div key="sel" className="sel-box" style={{ left: el.x, top: el.y, width: el.w, height: el.h }}>
            {HANDLES.map((hd) => (
              <span key={hd} className={`handle h-${hd}`} onPointerDown={(e) => start(e, el, hd)} />
            ))}
          </div>
        ))}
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
  return { ...base, ...extra };
}

/** The tools for a free slide: add elements, style the selected one, stack and remove it. */
export function FreeTools({
  slide,
  selected,
  onChange,
  onSelect,
  onAddImage,
}: {
  slide: Slide;
  selected: string | null;
  onChange: (elements: SlideElement[]) => void;
  onSelect: (id: string | null) => void;
  onAddImage: () => void;
}) {
  const elements = slide.elements ?? [];
  const el = elements.find((e) => e.id === selected);
  const add = (kind: "text" | "shape" | "diagram", extra: Partial<SlideElement> = {}) => {
    const n = newElement(kind, elements.length, extra);
    onChange([...elements, n]);
    onSelect(n.id);
  };
  const setStyle = (st: Partial<ElementStyle>) =>
    el && onChange(elements.map((e) => (e.id === el.id ? { ...e, style: { ...e.style, ...st } } : e)));
  const restack = (front: boolean) => {
    if (!el) return;
    const rest = elements.filter((e) => e.id !== el.id);
    onChange((front ? [...rest, el] : [el, ...rest]).map((e, z) => ({ ...e, z })));
  };
  const st = el?.style ?? {};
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
        <button className="tool" title="Add an ellipse" aria-label="Add an ellipse" onClick={() => add("shape", { shape: "ellipse" })}>
          <span className="shape-icon ellipse" />
        </button>
      </span>
      {el && (
        <>
          {el.kind !== "image" && el.kind !== "diagram" && (
            <span className="tool-group">
              <input
                className="size-input"
                type="number"
                min={8}
                max={200}
                value={st.size ?? 28}
                aria-label="Font size"
                title="Font size"
                onChange={(e) => setStyle({ size: Math.max(8, Math.min(200, Number(e.target.value) || 28)) })}
              />
              <button className={`tool t-bold ${st.bold ? "on" : ""}`} aria-pressed={!!st.bold} title="Bold" onClick={() => setStyle({ bold: !st.bold })}>
                B
              </button>
              <button className={`tool t-italic ${st.italic ? "on" : ""}`} aria-pressed={!!st.italic} title="Italic" onClick={() => setStyle({ italic: !st.italic })}>
                I
              </button>
              {(["left", "center", "right"] as const).map((a) => (
                <button key={a} className={`tool ${(st.align ?? "left") === a ? "on" : ""}`} title={`Align ${a}`} aria-label={`Align ${a}`} onClick={() => setStyle({ align: a })}>
                  <Icon name={a === "left" ? "alignLeft" : a === "center" ? "alignCenter" : "alignRight"} />
                </button>
              ))}
              <select value={st.valign ?? "top"} aria-label="Vertical alignment" onChange={(e) => setStyle({ valign: e.target.value as ElementStyle["valign"] })}>
                <option value="top">Top</option>
                <option value="middle">Middle</option>
                <option value="bottom">Bottom</option>
              </select>
              <select value={st.color ?? "ink"} aria-label="Text color" onChange={(e) => setStyle({ color: e.target.value as ElementStyle["color"] })}>
                <option value="ink">Text</option>
                <option value="muted">Muted</option>
                <option value="accent">Accent</option>
                <option value="accent2">Accent 2</option>
              </select>
            </span>
          )}
          {el.kind === "shape" && (
            <select value={st.fill ?? "accent"} aria-label="Fill" onChange={(e) => setStyle({ fill: e.target.value as ElementStyle["fill"] })}>
              <option value="accent">Accent fill</option>
              <option value="accent2">Accent 2 fill</option>
              <option value="muted">Muted fill</option>
              <option value="ink">Text-color fill</option>
              <option value="surface">Background fill</option>
              <option value="none">No fill</option>
            </select>
          )}
          <span className="tool-group">
            <button className="tool" title="Bring to front" aria-label="Bring to front" onClick={() => restack(true)}>
              <Icon name="up" />
            </button>
            <button className="tool" title="Send to back" aria-label="Send to back" onClick={() => restack(false)}>
              <Icon name="down" />
            </button>
            <button
              className="tool"
              title="Duplicate (Ctrl+D)"
              aria-label="Duplicate element"
              onClick={() => {
                const copy = { ...el, id: newId(), x: el.x + 20, y: el.y + 20 };
                onChange([...elements, copy]);
                onSelect(copy.id);
              }}
            >
              <Icon name="copy" />
            </button>
            <button
              className="tool danger"
              title="Delete (Del)"
              aria-label="Delete element"
              onClick={() => {
                onChange(elements.filter((e) => e.id !== el.id));
                onSelect(null);
              }}
            >
              <Icon name="trash" />
            </button>
          </span>
          <span className="muted small readout">
            {Math.round(el.x)}, {Math.round(el.y)} · {Math.round(el.w)} × {Math.round(el.h)}
          </span>
        </>
      )}
    </div>
  );
}
