import { useEffect, useRef, useState } from "react";
import type { Api, Deck } from "../api";
import { SlideFrame, SlideView } from "../slide";
import { Icon } from "@amy-workspaice/suite/icons";
import { openPresentWindow, presentUrl, usePresenting } from "../present-sync";

const NOTE_SIZES = [14, 16, 18, 22, 26, 32, 40];

function clock(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(s / 3600);
  const mm = String(Math.floor((s % 3600) / 60)).padStart(h ? 2 : 1, "0");
  const ss = String(s % 60).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

type Timer = { started: number; pausedAt: number | null };

/** The talk's timer, kept per session so reloading the presenter view doesn't reset it. */
function useTimer(session: string) {
  const store = `slides-timer:${session}`;
  const [timer, setTimer] = useState<Timer>(() => {
    try {
      const saved = JSON.parse(sessionStorage.getItem(store) ?? "null") as Timer | null;
      if (saved && typeof saved.started === "number") return saved;
    } catch {}
    return { started: Date.now(), pausedAt: null };
  });
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(t);
  }, []);
  useEffect(() => {
    sessionStorage.setItem(store, JSON.stringify(timer));
  }, [store, timer]);
  const elapsed = (timer.pausedAt ?? now) - timer.started;
  const toggle = () =>
    setTimer((t) => (t.pausedAt === null ? { ...t, pausedAt: Date.now() } : { started: t.started + Date.now() - t.pausedAt, pausedAt: null }));
  const reset = () => setTimer((t) => ({ started: Date.now(), pausedAt: t.pausedAt === null ? null : Date.now() }));
  return { elapsed, paused: timer.pausedAt !== null, toggle, reset, now };
}

async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {}
  const area = document.createElement("textarea");
  area.value = text;
  area.style.position = "fixed";
  area.style.opacity = "0";
  document.body.appendChild(area);
  area.select();
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch {}
  area.remove();
  return ok;
}

/**
 * The presenter's screen: the current slide, the next one, speaker notes, a timer and the time,
 * with controls that move the audience screen. The same page on a phone is a remote: big
 * buttons, swipe on the slide, notes to read.
 */
export function PresenterView({
  api,
  deckId,
  title,
  session,
  deck,
  start,
  onLeave,
}: {
  api: Api;
  deckId: string;
  title: string;
  session: string;
  deck: Deck;
  start: number;
  onLeave: () => void;
}) {
  const n = deck.slides.length;
  const [ended, setEnded] = useState(false);
  const p = usePresenting({ api, deck: deckId, session, count: n, start, onEnd: () => setEnded(true) });
  const t = useTimer(session);
  const [slideSince, setSlideSince] = useState(Date.now());
  const [noteSize, setNoteSize] = useState(() => Number(localStorage.getItem("slides-note-size")) || 22);
  const [remote, setRemote] = useState(false);
  const [copied, setCopied] = useState("");
  const [blocked, setBlocked] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const touch = useRef<number | null>(null);

  useEffect(() => setSlideSince(Date.now()), [p.at]);
  useEffect(() => localStorage.setItem("slides-note-size", String(noteSize)), [noteSize]);
  useEffect(() => root.current?.focus(), []);
  useEffect(() => {
    document.title = `Presenter view · ${title}`;
  }, [title]);

  const audience = () => setBlocked(!openPresentWindow(deckId, "present", session, p.at));
  const remoteUrl = `${location.origin}${presentUrl(deckId, "presenter", session, p.at)}`;

  function onKey(e: React.KeyboardEvent) {
    const target = e.target as HTMLElement;
    if (/^(INPUT|TEXTAREA|BUTTON)$/.test(target.tagName) && (e.key === " " || e.key === "Enter")) return;
    if (e.key === "Escape") {
      if (remote) setRemote(false);
      return;
    }
    if (!p.key(e)) return;
    e.preventDefault();
  }

  function size(step: number) {
    const i = NOTE_SIZES.findIndex((s) => s >= noteSize);
    setNoteSize(NOTE_SIZES[Math.max(0, Math.min(NOTE_SIZES.length - 1, (i < 0 ? NOTE_SIZES.length - 1 : i) + step))]);
  }

  if (ended) {
    return (
      <div className="presenter ended">
        <p>The presentation has ended.</p>
        <button className="primary" onClick={onLeave}>
          Back to the presentation
        </button>
      </div>
    );
  }

  const slide = deck.slides[p.at];
  const next = deck.slides[p.at + 1];
  const notes = (slide?.notes ?? "").trim();
  const time = new Date(t.now).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

  return (
    <div ref={root} className="presenter" tabIndex={-1} onKeyDown={onKey} aria-label="Presenter view">
      <header className="presenter-top">
        <div className="presenter-timer" aria-live="off">
          <span className={`presenter-elapsed ${t.paused ? "paused" : ""}`} title="Time since you started">
            {clock(t.elapsed)}
          </span>
          <button className="link" onClick={t.toggle} aria-label={t.paused ? "Resume timer" : "Pause timer"} title={t.paused ? "Resume" : "Pause"}>
            <Icon name={t.paused ? "play" : "stop"} />
          </button>
          <button className="link" onClick={t.reset} aria-label="Restart timer" title="Restart timer">
            <Icon name="restart" />
          </button>
        </div>
        <span className="presenter-meta">
          <span className="presenter-clock" title="Time now">
            {time}
          </span>
          <span className="readout">
            Slide {p.at + 1} of {n}
          </span>
          <span className="muted" title="Time on this slide">
            <Icon name="timer" /> {clock(t.now - slideSince)}
          </span>
        </span>
        <span className="presenter-actions">
          <button className="secondary" onClick={audience} title="Open the audience screen in its own window">
            <Icon name="present" /> Audience window
          </button>
          <button className={`secondary ${remote ? "active" : ""}`} onClick={() => setRemote((r) => !r)} title="Use a phone as a remote">
            <Icon name="link" /> Phone remote
          </button>
          <button
            className="primary"
            onClick={() => {
              p.end();
              onLeave();
            }}
          >
            End
          </button>
        </span>
      </header>

      {blocked && (
        <p className="banner-row warn-row presenter-banner">
          The browser blocked the audience window. Allow pop-ups for Slides, or click Audience window again.
        </p>
      )}

      {remote && (
        <div className="presenter-remote" role="dialog" aria-label="Phone remote">
          <p>
            Open this address on your phone (signed in to Slides) to move the slides and read your notes from it:
          </p>
          <div className="presenter-remote-row">
            <input readOnly value={remoteUrl} onFocus={(e) => e.currentTarget.select()} aria-label="Remote address" />
            <button
              className="secondary"
              onClick={async () => {
                setCopied((await copyText(remoteUrl)) ? "Copied" : "Select the address and copy it");
                setTimeout(() => setCopied(""), 2500);
              }}
            >
              <Icon name="copy" /> Copy
            </button>
          </div>
          {copied && <p className="muted">{copied}</p>}
          <p className="muted">Anyone with this address and access to this presentation can move its slides until you end it.</p>
        </div>
      )}

      <main className="presenter-main">
        <section
          className="presenter-current"
          aria-label={`Current slide, ${p.at + 1}`}
          onTouchStart={(e) => (touch.current = e.touches[0].clientX)}
          onTouchEnd={(e) => {
            if (touch.current === null) return;
            const dx = e.changedTouches[0].clientX - touch.current;
            touch.current = null;
            if (Math.abs(dx) > 50) p.go(p.at + (dx < 0 ? 1 : -1));
          }}
        >
          {slide && (
            <SlideFrame fit="contain">
              <SlideView slide={slide} look={deck} />
            </SlideFrame>
          )}
          {p.blank && <span className="presenter-blank-note">The audience sees a {p.blank} screen</span>}
        </section>
        <aside className="presenter-side">
          <div className="presenter-next">
            <h2 className="readout">Next</h2>
            {next ? (
              <SlideFrame fit="contain">
                <SlideView slide={next} look={deck} />
              </SlideFrame>
            ) : (
              <p className="muted presenter-last">End of the presentation</p>
            )}
          </div>
          <div className="presenter-notes">
            <div className="presenter-notes-head">
              <h2 className="readout">Notes</h2>
              <button className="link" onClick={() => size(-1)} aria-label="Smaller notes" title="Smaller notes">
                A-
              </button>
              <button className="link" onClick={() => size(1)} aria-label="Larger notes" title="Larger notes">
                A+
              </button>
            </div>
            <div className="presenter-notes-text" style={{ fontSize: noteSize }}>
              {notes || <span className="muted">No notes for this slide.</span>}
            </div>
          </div>
        </aside>
      </main>

      <footer className="presenter-controls">
        <button className="secondary big" onClick={() => p.go(p.at - 1)} disabled={p.at === 0} aria-label="Previous slide">
          <Icon name="chevronLeft" size={22} /> Back
        </button>
        <button className={`secondary ${p.blank === "black" ? "active" : ""}`} onClick={() => p.setBlank("black")} title="Black screen (B)">
          Black
        </button>
        <button className={`secondary ${p.blank === "white" ? "active" : ""}`} onClick={() => p.setBlank("white")} title="White screen (W)">
          White
        </button>
        <button className="primary big" onClick={() => p.go(p.at + 1)} disabled={p.at === n - 1} aria-label="Next slide">
          Next <Icon name="chevronRight" size={22} />
        </button>
      </footer>
    </div>
  );
}
