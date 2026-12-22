import { Diagram } from "@amy-workspaice/suite/diagram";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import type { Slide, SlideElement, TextField, Theme } from "./api";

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
  caption: "Add a caption",
  quote: "Click to add a quote",
  attribution: "Who said it",
};

/** A slide, drawn as it's presented. With ``edit``, clicking a text area edits it in place. */
export function SlideView({ slide, theme, edit }: { slide: Slide; theme: Theme; edit?: Edit }) {
  const field = (name: TextField, cls: string, rich = false) => (
    <Field key={name} name={name} cls={cls} rich={rich} value={slide[name] ?? ""} edit={edit} />
  );
  const L = slide.layout;
  return (
    <div className={`slide theme-${theme} layout-${L}`}>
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
      {(L === "bullets" || L === "two_column") && (
        <>
          {field("title", "s-title")}
          <div className="s-bar s-bar-head" />
          {L === "bullets" ? field("body", "s-main", true) : [field("left", "s-left", true), field("right", "s-right", true)]}
        </>
      )}
      {L === "image" && (
        <>
          {(slide.title || edit) && field("title", "s-title")}
          <div className={`s-image ${slide.title || edit ? "" : "full"}`} onClick={edit?.onPickImage}>
            {slide.image ? (
              <img src={slide.image} alt={slide.title || slide.caption || ""} draggable={false} />
            ) : (
              <span className="s-empty">{edit ? "Click to add an image, or paste or drop one" : ""}</span>
            )}
          </div>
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
  if (el.kind === "image") return base;
  if (el.kind === "diagram") return { ...base, color: "var(--s-ink)" };
  const fill = st.fill ?? "accent";
  return {
    ...base,
    fontSize: st.size ?? 28,
    fontWeight: st.bold ? 700 : undefined,
    fontStyle: st.italic ? "italic" : undefined,
    textAlign: st.align ?? "left",
    justifyContent: VALIGN[st.valign ?? "top"],
    color: `var(--s-${st.color ?? "ink"})`,
    background: el.kind === "shape" ? (fill === "none" ? "transparent" : fill === "surface" ? "var(--s-bg)" : `var(--s-${fill})`) : undefined,
  };
}

/** One positioned element, drawn as it's presented. */
export function ElementView({ el, children }: { el: SlideElement; children?: ReactNode }) {
  return (
    <div className={`s-el s-el-${el.kind} ${el.shape === "ellipse" ? "ellipse" : ""}`} style={elementStyle(el)}>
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
