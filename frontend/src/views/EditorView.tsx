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
  type Look,
  type Slide,
  type SlideElement,
  type TextField,
} from "../api";
import { ThemeMenu } from "../ThemeMenu";
import { AiMenu, ProposalDialog, type Proposal } from "../ai";
import { follow } from "../events";
import { mergeDeck, pick } from "../deckmerge";
import { FreeCanvas, FreeTools, newElement, type ChangeElements } from "../free";
import { useDrag } from "@amy-workspaice/suite/drag";
import { Icon } from "@amy-workspaice/suite/icons";
import { ShareButton } from "@amy-workspaice/suite/share";
import { SlideFrame, SlideView } from "../slide";
import { Present } from "./Present";
import { newSession, openPresentWindow } from "../present-sync";
import { Revisions } from "./Revisions";
import { useFeature } from "@amy-workspaice/suite/theme";
import { confirmDialog } from "@amy-workspaice/suite/dialog";

type Props = { api: Api; id: string; onError: (e: unknown) => void; go: (r: Route) => void };
type Status = "saved" | "unsaved" | "saving" | "error" | "conflict";
type Snapshot = { deck: Deck; title: string; current: number };
const HISTORY = 200;
const MERGE_MS = 2000;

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
 * notes under it. Saves as you type. When Amy (or another tab) changes the deck it reloads; with
 * unsaved changes here, their changes are merged into yours (see deckmerge), and only where you
 * both changed the same thing does it ask which to keep.
 *
 * Undo (Ctrl+Z) and redo (Ctrl+Shift+Z or Ctrl+Y) cover every edit in this tab: text, notes,
 * the title, layouts, the deck's look, adding, moving and deleting slides, and everything on a
 * free slide. One continuing edit (a drag, typing in one field) is one step. Changes from
 * elsewhere start a fresh history; History (the panel) keeps every saved version.
 */
export function EditorView({ api, id, onError, go }: Props) {
  const [doc, setDoc] = useState<DeckDoc | null>(null);
  const [deck, setDeck] = useState<Deck | null>(null);
  const [title, setTitle] = useState("");
  const [current, setCurrent] = useState(0);
  const [status, setStatus] = useState<Status>("saved");
  const [conflict, setConflict] = useState<{ theirs: DeckDoc; places: number } | null>(null);
  const [notice, setNotice] = useState("");
  const [deleted, setDeleted] = useState(false);
  const [panel, setPanel] = useState(false);
  const [presenting, setPresenting] = useState<number | null>(null);
  const [session, setSession] = useState("");
  const drag = useDrag<string>({
    onMove: (id, target) => {
      if (!target) return;
      const from = deckRef.current!.slides.findIndex((x) => x.id === id);
      const to = Number(target.id);
      if (from >= 0 && from !== to) move(from, to);
    },
    onDrop: () => {},
  });
  const dragging = drag.dragging === null ? null : deck?.slides.findIndex((x) => x.id === drag.dragging) ?? null;
  const [selected, setSelected] = useState<string[]>([]);
  const past = useRef<Snapshot[]>([]);
  const future = useRef<Snapshot[]>([]);
  const lastEdit = useRef<{ key: string; at: number } | null>(null);
  const [, setSteps] = useState(0);
  const currentRef = useRef(0);
  currentRef.current = current;
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [aiReady, setAiOn] = useState(false);
  const aiOn = useFeature("ai") && aiReady;
  const [accounts, setAccounts] = useState(false);
  const viewOnly = useRef(false);

  const version = useRef(0);
  const dirty = useRef(false);
  const edits = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const saving = useRef(false);
  const again = useRef(false);
  const deckRef = useRef<Deck | null>(null);
  const titleRef = useRef("");
  const base = useRef<{ deck: Deck; title: string } | null>(null);
  const picker = useRef<HTMLInputElement>(null);

  const show = useCallback((d: DeckDoc) => {
    viewOnly.current = d.role === "viewer";
    setDoc(d);
    setDeck(d.deck);
    setTitle(d.title);
    deckRef.current = d.deck;
    titleRef.current = d.title;
    base.current = { deck: d.deck, title: d.title };
    version.current = d.version;
    dirty.current = false;
    past.current = [];
    future.current = [];
    lastEdit.current = null;
    setSteps((n) => n + 1);
    setStatus("saved");
    setConflict(null);
    setCurrent((c) => Math.min(c, Math.max(0, d.deck.slides.length - 1)));
  }, []);

  useEffect(() => {
    api.deck(id).then(show).catch(onError);
    api
      .system()
      .then((info) => {
        setAiOn(info.ai);
        setAccounts(!!info.accounts);
      })
      .catch(() => {});
  }, [api, id, show, onError]);

  /** Bring a newer save from elsewhere into the unsaved edits here, keeping both. */
  const mergeIn = useCallback((theirs: DeckDoc) => {
    if (!deckRef.current || theirs.version <= version.current) return;
    const from = base.current ?? { deck: theirs.deck, title: theirs.title };
    const merged = mergeDeck(from.deck, theirs.deck, deckRef.current);
    const title = pick(from.title, theirs.title, titleRef.current);
    const places = merged.conflicts + (title.conflict ? 1 : 0);
    deckRef.current = merged.deck;
    titleRef.current = title.value;
    base.current = { deck: theirs.deck, title: theirs.title };
    version.current = theirs.version;
    dirty.current = true;
    past.current = [];
    future.current = [];
    lastEdit.current = null;
    setSteps((n) => n + 1);
    setDoc({ ...theirs, deck: merged.deck, title: title.value });
    setDeck(merged.deck);
    setTitle(title.value);
    setCurrent((c) => Math.min(c, Math.max(0, merged.deck.slides.length - 1)));
    setStatus("unsaved");
    if (places) setConflict({ theirs, places });
    else {
      setNotice(`${whoDid(theirs.updated_by)} changed this presentation too. Their changes are merged with yours.`);
      setTimeout(() => setNotice(""), 6000);
    }
  }, []);

  const save = useCallback(async () => {
    if (timer.current) clearTimeout(timer.current);
    if (!dirty.current || !deckRef.current) return;
    if (saving.current) {
      again.current = true;
      return;
    }
    saving.current = true;
    const started = edits.current;
    const sent = { deck: deckRef.current, title: titleRef.current };
    setStatus("saving");
    try {
      const saved = await api.save(id, { ...sent, base_version: version.current });
      version.current = saved.version;
      base.current = sent;
      setDoc((d) => (d ? { ...d, ...saved } : d));
      if (edits.current === started) {
        dirty.current = false;
        setStatus("saved");
      } else again.current = true;
    } catch (e) {
      if (e instanceof ConflictError) {
        mergeIn(e.current);
        again.current = true;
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
  }, [api, id, onError, mergeIn]);

  const changed = useCallback(() => {
    if (viewOnly.current) {
      setNotice("You can only view this deck, so changes aren't saved. Ask its owner (Share shows who) if you need to change it.");
      return;
    }
    dirty.current = true;
    edits.current += 1;
    setStatus((s) => (s === "conflict" ? s : "unsaved"));
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => void save(), 800);
  }, [save]);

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

  useEffect(
    () =>
      follow(api, id, (ev) => {
        if (ev.type === "deleted") setDeleted(true);
        if (ev.type === "created") setDeleted(false);
        if (ev.type !== "changed" || (ev.version ?? 0) <= version.current) return;
        if (dirty.current && saving.current) return;
        api
          .deck(id)
          .then((next) => {
            if (next.version <= version.current || saving.current) return;
            if (dirty.current) {
              mergeIn(next);
              void save();
              return;
            }
            show(next);
            setNotice(`${whoDid(next.updated_by)} just updated this presentation.`);
            setTimeout(() => setNotice(""), 5000);
          })
          .catch(() => {});
      }),
    [api, id, show, mergeIn, save],
  );

  /** Keep the state before an edit for undo; edits with the same key in a row are one step. */
  function remember(key?: string) {
    const now = Date.now();
    const last = lastEdit.current;
    if (key && last?.key === key && now - last.at < MERGE_MS) {
      last.at = now;
      return;
    }
    past.current.push({ deck: deckRef.current!, title: titleRef.current, current: currentRef.current });
    if (past.current.length > HISTORY) past.current.shift();
    future.current = [];
    lastEdit.current = key ? { key, at: now } : null;
    setSteps((n) => n + 1);
  }

  function restore(from: React.MutableRefObject<Snapshot[]>, to: React.MutableRefObject<Snapshot[]>) {
    const snap = from.current.pop();
    if (!snap || viewOnly.current) return;
    to.current.push({ deck: deckRef.current!, title: titleRef.current, current: currentRef.current });
    deckRef.current = snap.deck;
    titleRef.current = snap.title;
    setDeck(snap.deck);
    setTitle(snap.title);
    setCurrent(Math.min(snap.current, snap.deck.slides.length - 1));
    setSelected([]);
    lastEdit.current = null;
    setSteps((n) => n + 1);
    changed();
  }
  const undo = () => restore(past, future);
  const redo = () => restore(future, past);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || presenting !== null) return;
      const k = e.key.toLowerCase();
      if (k !== "z" && k !== "y") return;
      const t = e.target as HTMLElement | null;
      if (t && (/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || t.isContentEditable)) return;
      e.preventDefault();
      if (k === "y" || e.shiftKey) redo();
      else undo();
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  });

  function update(fn: (d: Deck) => Deck, key?: string) {
    if (!viewOnly.current) remember(key);
    const next = fn(deckRef.current!);
    deckRef.current = next;
    setDeck(next);
    changed();
  }

  function setSlide(i: number, patch: Partial<Slide>, key?: string) {
    update((d) => ({ ...d, slides: d.slides.map((s, j) => (j === i ? { ...s, ...patch } : s)) }), key);
  }

  function setElements(i: number, elements: SlideElement[], key?: string) {
    setSlide(i, { elements }, key && `${deckRef.current!.slides[i]?.id}-${key}`);
  }

  function setLook(look: Partial<Look>, key?: string) {
    update((d) => ({ ...d, ...look }), key && `look-${key}`);
  }

  function replaceSlide(i: number, next: Slide) {
    update((d) => ({ ...d, slides: d.slides.map((s, j) => (j === i ? next : s)) }));
  }

  /** Switching to the free layout places the slide's text where it was; switching back to a
   * layout starts that layout from the slide's words. */
  async function changeLayout(i: number, layout: Layout) {
    const s = deckRef.current!.slides[i];
    if (layout === s.layout) return;
    if (layout === "free") {
      try {
        replaceSlide(i, await api.convertFree(s));
      } catch (e) {
        onError(e);
      }
      return;
    }
    if (s.layout === "free") {
      if (!(await confirmDialog({ title: "Use a layout for this slide?", text: "Its boxes are replaced by the layout's fields (the version before stays in History).", ok: "Use the layout" }))) return;
      const words = (s.elements ?? []).filter((e) => e.text).sort((a, b) => a.y - b.y || a.x - b.x);
      replaceSlide(i, {
        id: s.id,
        layout,
        notes: s.notes,
        title: words[0]?.text?.split("\n")[0] ?? "",
        body: words.slice(1).map((e) => e.text).join("\n"),
      });
      setSelected([]);
      return;
    }
    setSlide(i, { layout });
  }

  function acceptProposal(p: Proposal) {
    if (p.kind === "slide") {
      const i = deckRef.current!.slides.findIndex((s) => s.id === p.before.id);
      if (i >= 0) replaceSlide(i, { ...p.after, id: p.before.id });
    } else if (p.kind === "notes") {
      update((d) => ({
        ...d,
        slides: d.slides.map((s) => {
          const k = p.slides.findIndex((x) => x.id === s.id);
          return k >= 0 && p.notes[k] ? { ...s, notes: p.notes[k] } : s;
        }),
      }));
    } else {
      const i = deckRef.current!.slides.findIndex((s) => s.id === p.before.id);
      if (i >= 0) {
        const fresh = p.slides.map((s, k) => ({ ...s, id: k === 0 ? p.before.id : newId() }));
        update((d) => ({ ...d, slides: [...d.slides.slice(0, i), ...fresh, ...d.slides.slice(i + 1)] }));
      }
    }
    setProposal(null);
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
      if (s.layout === "free") {
        let w = 640;
        let h = 480;
        try {
          const bmp = await createImageBitmap(files[0]);
          const k = Math.min(640 / bmp.width, 480 / bmp.height, 1);
          w = Math.round(bmp.width * k);
          h = Math.round(bmp.height * k);
        } catch {}
        const els = s.elements ?? [];
        const el = newElement("image", els.length, { src, w, h, x: Math.round((1280 - w) / 2), y: Math.round((720 - h) / 2) });
        setElements(at, [...els, el]);
        setSelected([el.id]);
      } else setSlide(at, s.layout === "image" ? { image: src } : { layout: "image", image: src });
      setNotice("");
    } catch (e) {
      setNotice("");
      onError(e);
    }
  }

  function takeTheirs() {
    if (!conflict || viewOnly.current) return;
    remember();
    deckRef.current = conflict.theirs.deck;
    titleRef.current = conflict.theirs.title;
    setDeck(conflict.theirs.deck);
    setTitle(conflict.theirs.title);
    setCurrent((c) => Math.min(c, Math.max(0, conflict.theirs.deck.slides.length - 1)));
    setConflict(null);
    changed();
  }

  async function presenterView() {
    const s = newSession();
    openPresentWindow(id, "present", s, current);
    try {
      await save();
    } catch (e) {
      onError(e);
    }
    go({ view: "presenter", id, session: s, at: current });
  }

  const endPresenting = useCallback((at: number) => {
    setPresenting(null);
    setCurrent(at);
  }, []);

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
            if (!viewOnly.current) remember("title");
            setTitle(e.target.value);
            titleRef.current = e.target.value;
            changed();
          }}
        />
        <span className={`save-status ${status}`} aria-live="polite">
          {STATUS[status]}
        </span>
        <span className="head-actions">
          <ThemeMenu look={deck} onChange={setLook} />
          {doc?.role === "viewer" && <span className="chip-view">View only</span>}
          {accounts && (
            <ShareButton
              api={api}
              id={id}
              noun="deck"
              appName="Slides"
              onError={onError}
              onRole={(role) => {
                viewOnly.current = role === "viewer";
                setDoc((d) => (d ? { ...d, role: role as DeckDoc["role"] } : d));
              }}
            />
          )}
          <ExportMenu api={api} id={id} onError={onError} beforeExport={save} />
          <button className={`secondary ${panel ? "active" : ""}`} onClick={() => setPanel((p) => !p)} title="Version history">
            <Icon name="history" /> History
          </button>
          <button
            className="secondary"
            onClick={() => void presenterView()}
            title="Present with your notes, a timer and the next slide on this screen; the audience screen opens in its own window"
          >
            <Icon name="note" /> Presenter view
          </button>
          <button
            className="primary"
            onClick={() => {
              setSession(newSession());
              setPresenting(current);
            }}
          >
            <Icon name="play" /> Present
          </button>
        </span>
      </header>
      {conflict && (
        <div className="banner-row warn-row">
          <span>
            {whoDid(conflict.theirs.updated_by)} changed this presentation while you were editing. Their changes are merged with
            yours, except {conflict.places === 1 ? "one place" : `${conflict.places} places`} you both changed, where yours is kept.
          </span>
          <button className="secondary" onClick={takeTheirs}>
            Use theirs instead
          </button>
          <button className="secondary" onClick={() => setConflict(null)}>
            Keep this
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
              {...drag.source(s.id)}
              data-drop={i}
            >
              <span className="rail-number readout">{i + 1}</span>
              <button
                className="rail-thumb"
                onClick={() => {
                  setCurrent(i);
                  setSelected([]);
                }}
                aria-label={`Slide ${i + 1}: ${s.title || s.quote || LAYOUT_NAMES[s.layout]}`}
              >
                <SlideFrame>
                  <SlideView slide={s} look={deck} />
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
              onChange={(e) => void changeLayout(current, e.target.value as Layout)}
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
              <button className="tool" title="Undo (Ctrl+Z)" aria-label="Undo" disabled={!past.current.length} onClick={undo}>
                <Icon name="undo" />
              </button>
              <button className="tool" title="Redo (Ctrl+Shift+Z)" aria-label="Redo" disabled={!future.current.length} onClick={redo}>
                <Icon name="redo" />
              </button>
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
            {aiOn && <AiMenu api={api} title={title} deck={deck} current={current} onProposal={setProposal} onError={onError} />}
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
          {slide.layout === "free" && (
            <FreeTools
              slide={slide}
              selected={selected}
              onSelect={setSelected}
              onChange={((els, key) => setElements(current, els, key)) as ChangeElements}
              onAddImage={() => picker.current?.click()}
            />
          )}
          <div className="stage-slide">
            <SlideFrame>
              {slide.layout === "free" ? (
                <FreeCanvas
                  key={slide.id}
                  slide={slide}
                  look={deck}
                  selected={selected}
                  onSelect={setSelected}
                  onChange={(els, key) => setElements(current, els, key)}
                />
              ) : (
              <SlideView
                key={slide.id}
                slide={slide}
                look={deck}
                edit={{
                  onChange: (field: TextField, value: string) => setSlide(current, { [field]: value }, `${slide.id}-${field}`),
                  onPickImage: () => picker.current?.click(),
                }}
              />
              )}
            </SlideFrame>
          </div>
          <label className="notes">
            <span className="label">Speaker notes</span>
            <textarea
              value={slide.notes ?? ""}
              placeholder="What to say on this slide (only you see these)"
              onChange={(e) => setSlide(current, { notes: e.target.value }, `${slide.id}-notes`)}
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

      <div className="print-deck" aria-hidden>
        {deck.slides.map((s) => (
          <div key={s.id} className="print-page">
            <SlideView slide={s} look={deck} />
            {s.notes?.trim() && <div className="print-notes">{s.notes.trim()}</div>}
          </div>
        ))}
      </div>

      {proposal && <ProposalDialog proposal={proposal} look={deck} onAccept={() => acceptProposal(proposal)} onClose={() => setProposal(null)} />}
      {presenting !== null && <Present api={api} deckId={id} session={session} deck={deck} start={presenting} onClose={endPresenting} />}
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
        <button
          className="link"
          onClick={() =>
            void run(() => {
              document.body.classList.add("print-with-notes");
              const done = () => {
                document.body.classList.remove("print-with-notes");
                removeEventListener("afterprint", done);
              };
              addEventListener("afterprint", done);
              window.print();
            })
          }
        >
          Print with speaker notes
        </button>
      </div>
    </details>
  );
}
