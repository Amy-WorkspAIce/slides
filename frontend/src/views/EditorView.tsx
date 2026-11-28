import { useCallback, useEffect, useRef, useState } from "react";
import type { Route } from "../App";
import {
  ConflictError,
  LAYOUTS,
  LAYOUT_NAMES,
  newId,
  whoDid,
  type Api,
  type Deck,
  type DeckDoc,
  type Layout,
  type Slide,
  type TextField,
} from "../api";
import { follow } from "../events";
import { Icon } from "../icons";
import { SlideFrame, SlideView } from "../slide";
import { Present } from "./Present";
import { Revisions } from "./Revisions";

type Props = { api: Api; id: string; onError: (e: unknown) => void; go: (r: Route) => void };
type Status = "saved" | "unsaved" | "saving" | "error" | "conflict";

const STATUS: Record<Status, string> = {
  saved: "Saved",
  unsaved: "Unsaved",
  saving: "Saving…",
  error: "Couldn't save",
  conflict: "Changed elsewhere",
};
const IMAGE_TYPES = ["image/png", "image/jpeg", "image/gif", "image/webp"];
const imagesIn = (files: FileList | null | undefined) => Array.from(files ?? []).filter((f) => IMAGE_TYPES.includes(f.type));

/**
 * One deck: slides down the side, the selected slide large and editable in place, speaker
 * notes under it. Saves as you type. When Amy (or another tab) changes the deck it reloads,
 * or asks which version to keep if you have unsaved changes.
 */
export function EditorView({ api, id, onError, go }: Props) {
  const [doc, setDoc] = useState<DeckDoc | null>(null);
  const [deck, setDeck] = useState<Deck | null>(null);
  const [title, setTitle] = useState("");
  const [current, setCurrent] = useState(0);
  const [status, setStatus] = useState<Status>("saved");
  const [conflict, setConflict] = useState<DeckDoc | null>(null);
  const [notice, setNotice] = useState("");
  const [deleted, setDeleted] = useState(false);
  const [panel, setPanel] = useState(false);
  const [presenting, setPresenting] = useState<number | null>(null);
  const [dragging, setDragging] = useState<number | null>(null);

  // What the server has: its version, and whether we hold changes it doesn't.
  const version = useRef(0);
  const dirty = useRef(false);
  const edits = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const saving = useRef(false);
  const again = useRef(false);
  const deckRef = useRef<Deck | null>(null);
  const titleRef = useRef("");
  const picker = useRef<HTMLInputElement>(null);

  const show = useCallback((d: DeckDoc) => {
    setDoc(d);
    setDeck(d.deck);
    setTitle(d.title);
    deckRef.current = d.deck;
    titleRef.current = d.title;
    version.current = d.version;
    dirty.current = false;
    setStatus("saved");
    setConflict(null);
    setCurrent((c) => Math.min(c, Math.max(0, d.deck.slides.length - 1)));
  }, []);

  useEffect(() => {
    api.deck(id).then(show).catch(onError);
  }, [api, id, show, onError]);

  const save = useCallback(async () => {
    if (timer.current) clearTimeout(timer.current);
    if (!dirty.current || !deckRef.current) return;
    if (saving.current) {
      again.current = true;
      return;
    }
    saving.current = true;
    const started = edits.current;
    setStatus("saving");
    try {
      const saved = await api.save(id, { title: titleRef.current, deck: deckRef.current, base_version: version.current });
      version.current = saved.version;
      setDoc((d) => (d ? { ...d, ...saved } : d));
      if (edits.current === started) {
        dirty.current = false;
        setStatus("saved");
      } else again.current = true;
    } catch (e) {
      if (e instanceof ConflictError) {
        setConflict(e.current);
        setStatus("conflict");
      } else {
        setStatus("error");
        onError(e);
      }
    } finally {
      saving.current = false;
      if (again.current) {
        again.current = false;
        void save();
      }
    }
  }, [api, id, onError]);

  const changed = useCallback(() => {
    dirty.current = true;
    edits.current += 1;
    setStatus((s) => (s === "conflict" ? s : "unsaved"));
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => void save(), 800);
  }, [save]);

  // Save what's pending when leaving; warn before closing the tab with unsaved changes.
  useEffect(() => {
    const before = (e: BeforeUnloadEvent) => {
      if (dirty.current) e.preventDefault();
    };
    addEventListener("beforeunload", before);
    return () => {
      removeEventListener("beforeunload", before);
      void save();
    };
  }, [save]);

  // Live: Amy or another tab changed this deck.
  useEffect(
    () =>
      follow(api, id, (ev) => {
        if (ev.type === "deleted") setDeleted(true);
        if (ev.type === "created") setDeleted(false);
        if (ev.type !== "changed" || (ev.version ?? 0) <= version.current) return;
        if (dirty.current) return; // the next save reports the conflict
        api
          .deck(id)
          .then((next) => {
            if (dirty.current || next.version <= version.current) return;
            show(next);
            setNotice(`${whoDid(next.updated_by)} just updated this presentation.`);
            setTimeout(() => setNotice(""), 5000);
          })
          .catch(() => {});
      }),
    [api, id, show],
  );

  function update(fn: (d: Deck) => Deck) {
    const next = fn(deckRef.current!);
    deckRef.current = next;
    setDeck(next);
    changed();
  }

  function setSlide(i: number, patch: Partial<Slide>) {
    update((d) => ({ ...d, slides: d.slides.map((s, j) => (j === i ? { ...s, ...patch } : s)) }));
  }

  function addSlide(layout: Layout) {
    const at = current + 1;
    update((d) => ({ ...d, slides: [...d.slides.slice(0, at), { id: newId(), layout }, ...d.slides.slice(at)] }));
    setCurrent(at);
  }

  function duplicate(i: number) {
    update((d) => ({ ...d, slides: [...d.slides.slice(0, i + 1), { ...d.slides[i], id: newId() }, ...d.slides.slice(i + 1)] }));
    setCurrent(i + 1);
  }

  function remove(i: number) {
    const n = deckRef.current!.slides.length;
    if (n === 1) return;
    update((d) => ({ ...d, slides: d.slides.filter((_, j) => j !== i) }));
    setCurrent(Math.min(i, n - 2));
  }

  function move(from: number, to: number) {
    const n = deckRef.current!.slides.length;
    if (to < 0 || to >= n || from === to) return;
    update((d) => {
      const slides = [...d.slides];
      slides.splice(to, 0, slides.splice(from, 1)[0]);
      return { ...d, slides };
    });
    setCurrent(to);
  }

  async function putImage(files: File[]) {
    if (!files.length) return;
    const at = current;
    setNotice("Uploading image…");
    try {
      const { src } = await api.uploadImage(files[0]);
      const s = deckRef.current!.slides[at];
      setSlide(at, s.layout === "image" ? { image: src } : { layout: "image", image: src });
      setNotice("");
    } catch (e) {
      setNotice("");
      onError(e);
    }
  }

  async function keepMine() {
    if (!conflict) return;
    version.current = conflict.version;
    setConflict(null);
    dirty.current = true;
    await save();
  }

  const endPresenting = useCallback((at: number) => {
    setPresenting(null);
    setCurrent(at);
  }, []);

  // Paste an image onto the selected slide (when not typing in a field).
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && /^(INPUT|TEXTAREA)$/.test(target.tagName)) return;
      const files = imagesIn(e.clipboardData?.files);
      if (!files.length) return;
      e.preventDefault();
      void putImage(files);
    };
    addEventListener("paste", onPaste);
    return () => removeEventListener("paste", onPaste);
  });

  if (!doc || !deck) return <div className="page muted">Loading…</div>;
  const slide = deck.slides[current] ?? deck.slides[0];

  return (
    <div className="editor-page">
      <header className="editor-head">
        <button className="link" onClick={() => go({ view: "decks" })} title="All presentations">
          <Icon name="slides" /> Presentations
        </button>
        <input
          className="doc-title-input"
          value={title}
          aria-label="Title"
          onChange={(e) => {
            setTitle(e.target.value);
            titleRef.current = e.target.value;
            changed();
          }}
        />
        <span className={`save-status ${status}`} aria-live="polite">
          {STATUS[status]}
        </span>
        <span className="head-actions">
          <div className="segmented" role="group" aria-label="Slide theme">
            {(["dark", "light"] as const).map((t) => (
              <button key={t} className={deck.theme === t ? "active" : ""} onClick={() => update((d) => ({ ...d, theme: t }))}>
                {t === "dark" ? "Dark" : "Light"}
              </button>
            ))}
          </div>
          <ExportMenu api={api} id={id} onError={onError} beforeExport={save} />
          <button className={`secondary ${panel ? "active" : ""}`} onClick={() => setPanel((p) => !p)} title="Version history">
            <Icon name="history" /> History
          </button>
          <button className="primary" onClick={() => setPresenting(current)}>
            <Icon name="play" /> Present
          </button>
        </span>
      </header>
      {conflict && (
        <div className="banner-row warn-row">
          <span>
            {whoDid(conflict.updated_by)} changed this presentation while you were editing.
          </span>
          <button className="secondary" onClick={() => show(conflict)}>
            Use theirs
          </button>
          <button className="secondary" onClick={() => void keepMine()}>
            Keep mine
          </button>
          <span className="muted small">Either way, the other version stays in History.</span>
        </div>
      )}
      {deleted && (
        <div className="banner-row warn-row">
          <span>This presentation was moved to the trash.</span>
          <button className="secondary" onClick={() => go({ view: "trash" })}>
            Open the trash
          </button>
        </div>
      )}
      {notice && <div className="banner-row info-row">{notice}</div>}

      <div className="deck-body">
        <ol className="slide-rail" aria-label="Slides">
          {deck.slides.map((s, i) => (
            <li
              key={s.id}
              className={`rail-item ${i === current ? "current" : ""} ${dragging === i ? "dragging" : ""}`}
              draggable
              onDragStart={(e) => {
                setDragging(i);
                e.dataTransfer.effectAllowed = "move";
              }}
              onDragOver={(e) => {
                if (dragging === null) return;
                e.preventDefault();
                if (dragging !== i) {
                  move(dragging, i);
                  setDragging(i);
                }
              }}
              onDragEnd={() => setDragging(null)}
            >
              <span className="rail-number readout">{i + 1}</span>
              <button className="rail-thumb" onClick={() => setCurrent(i)} aria-label={`Slide ${i + 1}: ${s.title || s.quote || LAYOUT_NAMES[s.layout]}`}>
                <SlideFrame>
                  <SlideView slide={s} theme={deck.theme} />
                </SlideFrame>
              </button>
            </li>
          ))}
          <li className="rail-add">
            <AddSlide onAdd={addSlide} />
          </li>
        </ol>

        <main
          className="stage"
          onDragOver={(e) => {
            if (dragging === null && e.dataTransfer.types.includes("Files")) e.preventDefault();
          }}
          onDrop={(e) => {
            const files = imagesIn(e.dataTransfer.files);
            if (!files.length) return;
            e.preventDefault();
            void putImage(files);
          }}
        >
          <div className="stage-tools">
            <select
              value={slide.layout}
              aria-label="Layout"
              onChange={(e) => setSlide(current, { layout: e.target.value as Layout })}
            >
              {LAYOUTS.map((l) => (
                <option key={l} value={l}>
                  {LAYOUT_NAMES[l]}
                </option>
              ))}
            </select>
            <span className="muted small">
              Slide {current + 1} of {deck.slides.length}
            </span>
            <span className="tool-group">
              <button className="tool" title="Move up" aria-label="Move slide up" disabled={current === 0} onClick={() => move(current, current - 1)}>
                <Icon name="up" />
              </button>
              <button
                className="tool"
                title="Move down"
                aria-label="Move slide down"
                disabled={current === deck.slides.length - 1}
                onClick={() => move(current, current + 1)}
              >
                <Icon name="down" />
              </button>
              <button className="tool" title="Duplicate" aria-label="Duplicate slide" onClick={() => duplicate(current)}>
                <Icon name="copy" />
              </button>
              <button className="tool" title="Image" aria-label="Add or replace image" onClick={() => picker.current?.click()}>
                <Icon name="image" />
              </button>
              <button
                className="tool danger"
                title="Delete slide"
                aria-label="Delete slide"
                disabled={deck.slides.length === 1}
                onClick={() => remove(current)}
              >
                <Icon name="trash" />
              </button>
            </span>
            {slide.layout === "image" && slide.image && (
              <button className="link small" onClick={() => setSlide(current, { image: undefined })}>
                Remove image
              </button>
            )}
            <input
              ref={picker}
              type="file"
              hidden
              accept={IMAGE_TYPES.join(",")}
              onChange={(e) => {
                void putImage(imagesIn(e.target.files));
                e.target.value = "";
              }}
            />
          </div>
          <div className="stage-slide">
            <SlideFrame>
              <SlideView
                key={slide.id}
                slide={slide}
                theme={deck.theme}
                edit={{
                  onChange: (field: TextField, value: string) => setSlide(current, { [field]: value }),
                  onPickImage: () => picker.current?.click(),
                }}
              />
            </SlideFrame>
          </div>
          <label className="notes">
            <span className="label">Speaker notes</span>
            <textarea
              value={slide.notes ?? ""}
              placeholder="What to say on this slide (only you see these)"
              onChange={(e) => setSlide(current, { notes: e.target.value })}
            />
          </label>
        </main>

        {panel && (
          <Revisions
            api={api}
            id={id}
            version={doc.version}
            onRestored={(d) => show(d)}
            onClose={() => setPanel(false)}
            onError={onError}
          />
        )}
      </div>

      {/* What printing (or saving as PDF) gives: every slide, one per page. */}
      <div className="print-deck" aria-hidden>
        {deck.slides.map((s) => (
          <div key={s.id} className="print-page">
            <SlideView slide={s} theme={deck.theme} />
          </div>
        ))}
      </div>

      {presenting !== null && <Present deck={deck} start={presenting} onClose={endPresenting} />}
    </div>
  );
}

function AddSlide({ onAdd }: { onAdd: (layout: Layout) => void }) {
  const ref = useRef<HTMLDetailsElement>(null);
  return (
    <details className="menu" ref={ref}>
      <summary className="button secondary">
        <Icon name="plus" /> Slide
      </summary>
      <div className="menu-items left">
        {LAYOUTS.map((l) => (
          <button
            key={l}
            className="link"
            onClick={() => {
              ref.current?.removeAttribute("open");
              onAdd(l);
            }}
          >
            {LAYOUT_NAMES[l]}
          </button>
        ))}
      </div>
    </details>
  );
}

function ExportMenu({ api, id, onError, beforeExport }: { api: Api; id: string; onError: (e: unknown) => void; beforeExport: () => Promise<void> }) {
  const ref = useRef<HTMLDetailsElement>(null);
  async function run(action: () => Promise<void> | void) {
    ref.current?.removeAttribute("open");
    try {
      await beforeExport();
      await action();
    } catch (e) {
      onError(e);
    }
  }
  return (
    <details className="menu" ref={ref}>
      <summary className="button secondary">
        <Icon name="download" /> Export
      </summary>
      <div className="menu-items">
        <button className="link" onClick={() => void run(() => api.download(id))}>
          PowerPoint (.pptx)
        </button>
        <button className="link" onClick={() => void run(() => window.print())}>
          Print or save as PDF
        </button>
      </div>
    </details>
  );
}
