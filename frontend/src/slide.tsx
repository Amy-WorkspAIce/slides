import { Diagram } from "@amy-workspaice/suite/diagram";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import type { Look, Slide, SlideElement, TextField } from "./api";
import { lineEnds } from "./arrange";
import { lookVars } from "./look";

/** Slides are drawn at 1280 x 720 and scaled to fit; the backend's .pptx export uses the same
 * measurements (app/export.py GEOMETRY), so what you see is what PowerPoint gets. */
export const SLIDE_W = 1280;
export const SLIDE_H = 720;


type Line = { kind: "bullet" | "number" | "text"; level: number; text: string };

const LIST = /^(\s*)([-*+•]|\d+[.)])\s+(.*)$/;
const INLINE = /(\*\*[^*]+\*\*|__[^_]+__|\*[^*\s][^*]*\*|_[^_\s][^_]*_|`[^`]+`)/;

export function lines(text: string): Line[] {
  const out: Line[] = [];
  for (const raw of (text ?? "").split("\n")) {
    if (!raw.trim()) continue;
    const m = LIST.exec(raw);
    if (m) {
      const level = Math.min(Math.floor(m[1].replace(/\t/g, "  ").length / 2), 3);
      out.push({ kind: /\d/.test(m[2][0]) ? "number" : "bullet", level, text: m[3].trim() });
    } else out.push({ kind: "text", level: 0, text: raw.trim() });
  }
  return out;
}

/** Inline **bold**, *italic* and `code` as React elements: text is never parsed as HTML. */
export function Inline({ text }: { text: string }) {
  const parts = text.split(INLINE).filter(Boolean);
  return (
    <>
      {parts.map((p, i) => {
        if ((p.startsWith("**") || p.startsWith("__")) && p.length > 4) return <strong key={i}>{p.slice(2, -2)}</strong>;
        if (p.startsWith("`") && p.length > 2) return <code key={i}>{p.slice(1, -1)}</code>;
        if ((p[0] === "*" || p[0] === "_") && p.at(-1) === p[0] && p.length > 2) return <em key={i}>{p.slice(1, -1)}</em>;
        return <span key={i}>{p}</span>;
      })}
    </>
  );
}

export function Body({ text, shrink = true }: { text: string; shrink?: boolean }) {
  const ls = lines(text);
  const counters: number[] = [];
  const dense = shrink && ls.length > 7 ? Math.max(0.6, 1 - (ls.length - 7) * 0.07) : 1;
  return (
    <div className="s-body" style={{ fontSize: `${dense}em` }}>
      {ls.map((l, i) => {
        let marker = "";
        if (l.kind === "number") {
          counters[l.level] = (counters[l.level] ?? 0) + 1;
          counters.length = l.level + 1;
          marker = `${counters[l.level]}.`;
        } else {
          counters.length = l.level;
          if (l.kind === "bullet") marker = l.level === 0 ? "•" : "–";
        }
        return (
          <div key={i} className={`s-line ${l.kind}`} style={{ paddingLeft: `${l.level * 1.4 + (marker ? 1.2 : 0)}em` }}>
            {marker && (
              <span className="s-marker" style={{ left: `${l.level * 1.4}em` }}>
                {marker}
              </span>
            )}
            <Inline text={l.text} />
          </div>
        );
      })}
    </div>
  );
}


/** Fits a 1280 x 720 slide into its container: by width (thumbnails, the editor) or inside
 * the container's box (presenting). */
export function SlideFrame({ fit = "width", children }: { fit?: "width" | "contain"; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(0);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const measure = () => {
      const { width, height } = el.getBoundingClientRect();
      setScale(fit === "contain" ? Math.min(width / SLIDE_W, height / SLIDE_H) : width / SLIDE_W);
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [fit]);
  return (
    <div ref={box} className={`slide-frame fit-${fit}`} style={fit === "width" ? { height: SLIDE_H * scale } : undefined}>
      {scale > 0 && (
        <div className="slide-scaler" style={{ width: SLIDE_W * scale, height: SLIDE_H * scale }}>
          <div style={{ transform: `scale(${scale})`, transformOrigin: "0 0", width: SLIDE_W, height: SLIDE_H }}>{children}</div>
        </div>
      )}
    </div>
  );
}


type Edit = {
  onChange: (field: TextField, value: string) => void;
  onPickImage?: () => void;
};

const PLACEHOLDER: Partial<Record<TextField, string>> = {
  title: "Click to add a title",
  subtitle: "Click to add a subtitle",
  body: "- Click to add points\n- One per line",
  left: "- Left column",
  right: "- Right column",
  left_title: "Left heading",
  right_title: "Right heading",
  caption: "Add a caption",
  quote: "Click to add a quote",
  attribution: "Who said it",
};

/** A slide, drawn as it's presented in its deck's look. With ``edit``, clicking a text area
 * edits it in place. */
export function SlideView({ slide, look, edit }: { slide: Slide; look: Look; edit?: Edit }) {
  const field = (name: TextField, cls: string, rich = false) => (
    <Field key={name} name={name} cls={cls} rich={rich} value={slide[name] ?? ""} edit={edit} />
  );
  const L = slide.layout;
  const picture = (cls: string) => (
    <div className={`s-image ${cls}`} onClick={edit?.onPickImage}>
      {slide.image ? (
        <img src={slide.image} alt={slide.title || slide.caption || ""} draggable={false} />
      ) : (
        <span className="s-empty">{edit ? "Click to add an image, or paste or drop one" : ""}</span>
      )}
    </div>
  );
  return (
    <div className={`slide theme-${look.theme} layout-${L}`} style={lookVars(look)}>
      {L === "title" && (
        <>
          <div className="s-bar s-bar-title" />
          {field("title", "s-title")}
          {field("subtitle", "s-subtitle")}
        </>
      )}
      {L === "section" && (
        <>
          <div className="s-bar s-bar-section" />
          {field("title", "s-title")}
          {field("subtitle", "s-subtitle")}
        </>
      )}
      {(L === "bullets" || L === "two_column" || L === "comparison" || L === "image_text") && (
        <>
          {field("title", "s-title")}
          <div className="s-bar s-bar-head" />
          {L === "bullets" && field("body", "s-main", true)}
          {L === "two_column" && [field("left", "s-left", true), field("right", "s-right", true)]}
          {L === "comparison" && [field("left_title", "s-col-title s-left-title"), field("left", "s-left", true), field("right_title", "s-col-title s-right-title"), field("right", "s-right", true)]}
          {L === "image_text" && [field("body", "s-main", true), <span key="pic">{picture("s-side")}</span>]}
        </>
      )}
      {L === "stat" && (
        <>
          {field("title", "s-title s-number")}
          {field("subtitle", "s-subtitle")}
        </>
      )}
      {L === "image" && (
        <>
          {(slide.title || edit) && field("title", "s-title")}
          {picture(slide.title || edit ? "" : "full")}
          {(slide.caption || edit) && field("caption", "s-caption")}
        </>
      )}
      {L === "free" && (slide.elements ?? []).map((el) => <ElementView key={el.id} el={el} />)}
      {L === "quote" && (
        <>
          <div className="s-quote-mark">“</div>
          {field("quote", "s-quote")}
          {field("attribution", "s-attribution")}
        </>
      )}
    </div>
  );
}

function Field({ name, cls, rich, value, edit }: { name: TextField; cls: string; rich: boolean; value: string; edit?: Edit }) {
  const [editing, setEditing] = useState(false);
  const area = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (editing) area.current?.focus();
  }, [editing]);
  const shown = value || (edit ? PLACEHOLDER[name] ?? "" : "");
  const content =
    name === "attribution" && value ? `— ${value}` : rich ? <Body text={shown} /> : <Inline text={shown} />;
  if (edit && editing) {
    return (
      <textarea
        ref={area}
        className={`s-field s-edit ${cls}`}
        value={value}
        placeholder={PLACEHOLDER[name]}
        spellCheck
        onChange={(e) => edit.onChange(name, e.target.value)}
        onBlur={() => setEditing(false)}
        onKeyDown={(e) => {
          if (e.key === "Escape") (e.target as HTMLTextAreaElement).blur();
          if (!rich && e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            (e.target as HTMLTextAreaElement).blur();
          }
        }}
      />
    );
  }
  return (
    <div
      className={`s-field ${cls} ${edit ? "editable" : ""} ${value ? "" : "s-placeholder"}`}
      onClick={edit ? () => setEditing(true) : undefined}
      tabIndex={edit ? 0 : undefined}
      onKeyDown={edit ? (e) => e.key === "Enter" && setEditing(true) : undefined}
    >
      {content}
    </div>
  );
}


const VALIGN = { top: "flex-start", middle: "center", bottom: "flex-end" } as const;

export function elementStyle(el: SlideElement): React.CSSProperties {
  const st = el.style ?? {};
  const base: React.CSSProperties = { left: el.x, top: el.y, width: el.w, height: el.h };
  if (el.kind === "image" || el.kind === "line") return base;
  if (el.kind === "diagram") return { ...base, color: "var(--s-ink)" };
  const fill = st.fill ?? "accent";
  return {
    ...base,
    fontSize: st.size ?? 28,
    fontWeight: st.bold ? 700 : undefined,
    fontStyle: st.italic ? "italic" : undefined,
    fontFamily: st.font === "heading" ? "var(--s-font-heading)" : undefined,
    textAlign: st.align ?? "left",
    justifyContent: VALIGN[st.valign ?? "top"],
    color: `var(--s-${st.color ?? "ink"})`,
    background: el.kind === "shape" ? (fill === "none" ? "transparent" : fill === "surface" ? "var(--s-bg)" : `var(--s-${fill})`) : undefined,
    boxShadow: el.kind === "shape" && st.stroke ? `inset 0 0 0 ${st.width ?? 2}px var(--s-${st.stroke})` : undefined,
  };
}

const DASH = { solid: undefined, dash: (w: number) => `${w * 4} ${w * 3}`, dot: (w: number) => `0.01 ${w * 2.5}` } as const;

/** A line, drawn in SVG across its box. Arrowheads are 4 line-widths long, and the line stops
 * where the arrowhead starts, as PowerPoint draws them. A wide invisible stroke makes thin
 * lines easy to click while editing. */
function LineView({ el, hit }: { el: SlideElement; hit?: boolean }) {
  const st = el.style ?? {};
  const w = st.width ?? 3;
  const [x1, y1, x2, y2] = lineEnds(el).map((v, i) => v - (i % 2 ? el.y : el.x));
  const len = Math.hypot(x2 - x1, y2 - y1) || 1;
  const ux = (x2 - x1) / len;
  const uy = (y2 - y1) / len;
  const head = Math.max(10, w * 4);
  const cut = (end: string | undefined) => (end === "arrow" ? Math.min(head * 0.8, len / 2) : 0);
  const a = cut(st.start);
  const b = cut(st.end);
  const color = `var(--s-${st.stroke ?? "ink"})`;
  const tip = (px: number, py: number, dx: number, dy: number, kind: string | undefined) => {
    if (kind === "arrow") {
      const bx = px - dx * head;
      const by = py - dy * head;
      const half = head * 0.45;
      return <polygon points={`${px},${py} ${bx - dy * half},${by + dx * half} ${bx + dy * half},${by - dx * half}`} fill={color} />;
    }
    if (kind === "dot") return <circle cx={px} cy={py} r={Math.max(4, w * 1.6)} fill={color} />;
    return null;
  };
  const dash = st.dash && st.dash !== "solid" ? DASH[st.dash](w) : undefined;
  return (
    <svg className="s-line-svg" width={Math.max(el.w, 1)} height={Math.max(el.h, 1)} aria-hidden>
      {hit && <line x1={x1} y1={y1} x2={x2} y2={y2} className="line-hit" strokeWidth={Math.max(16, w + 12)} />}
      <line
        x1={x1 + ux * a}
        y1={y1 + uy * a}
        x2={x2 - ux * b}
        y2={y2 - uy * b}
        stroke={color}
        strokeWidth={w}
        strokeDasharray={dash}
        strokeLinecap={st.dash === "dot" ? "round" : "butt"}
      />
      {tip(x1, y1, -ux, -uy, st.start)}
      {tip(x2, y2, ux, uy, st.end)}
    </svg>
  );
}

/** One positioned element, drawn as it's presented. */
export function ElementView({ el, hit, children }: { el: SlideElement; hit?: boolean; children?: ReactNode }) {
  if (el.kind === "line")
    return (
      <div className="s-el s-el-line" style={elementStyle(el)}>
        <LineView el={el} hit={hit} />
      </div>
    );
  return (
    <div className={`s-el s-el-${el.kind} ${el.shape === "ellipse" || el.shape === "rounded" ? el.shape : ""}`} style={elementStyle(el)}>
      {el.kind === "image" ? (
        el.src ? <img src={el.src} alt="" draggable={false} /> : null
      ) : el.kind === "diagram" ? (
        el.text && <Diagram source={el.text} />
      ) : (
        el.text && <Body text={el.text} shrink={false} />
      )}
      {children}
    </div>
  );
}
