import { useEffect, useRef, useState } from "react";
import type { Api, Deck } from "../api";
import { SlideFrame, SlideView } from "../slide";
import { Icon } from "@amy-workspaice/suite/icons";
import { openPresentWindow, usePresenting } from "../present-sync";

/**
 * The audience screen: one slide at a time. Arrows, space, Page Up/Down (and clickers),
 * Home/End move; a number then Enter jumps; B or . blacks the screen, W or , whitens it;
 * S opens the presenter view; a click goes forward; Esc ends.
 *
 * Inside the editor it goes full screen at once and ends when full screen does. In its own
 * window (opened next to a presenter view) full screen waits for a click, since a browser only
 * allows it after one.
 */
export function Present({
  api,
  deckId,
  session,
  deck,
  start,
  onClose,
  standalone = false,
}: {
  api: Api;
  deckId: string;
  session: string;
  deck: Deck;
  start: number;
  onClose: (at: number) => void;
  standalone?: boolean;
}) {
  const root = useRef<HTMLDivElement>(null);
  const [hint, setHint] = useState(true);
  const [full, setFull] = useState(false);
  const n = deck.slides.length;
  const atRef = useRef(start);
  const p = usePresenting({ api, deck: deckId, session, count: n, start, onEnd: () => onClose(atRef.current) });
  atRef.current = p.at;

  useEffect(() => {
    const el = root.current;
    el?.focus();
    if (!standalone) el?.requestFullscreen?.().catch(() => {});
    const onFs = () => {
      setFull(!!document.fullscreenElement);
      if (!document.fullscreenElement && !standalone) onClose(atRef.current);
    };
    document.addEventListener("fullscreenchange", onFs);
    return () => {
      document.removeEventListener("fullscreenchange", onFs);
      if (document.fullscreenElement) void document.exitFullscreen().catch(() => {});
    };
  }, [onClose, standalone]);

  useEffect(() => {
    if (!hint) return;
    const t = setTimeout(() => setHint(false), 2500);
    return () => clearTimeout(t);
  }, [hint]);

  const presenter = () => openPresentWindow(deckId, "presenter", session, p.at);

  function onKey(e: React.KeyboardEvent) {
    if (e.key === "Escape") p.end();
    else if ((e.key === "s" || e.key === "S") && !e.ctrlKey && !e.metaKey) presenter();
    else if (!p.key(e)) return;
    e.preventDefault();
  }

  function onClick() {
    if (standalone && !full && root.current?.requestFullscreen) {
      void root.current.requestFullscreen().catch(() => {});
      return;
    }
    p.go(p.at + 1);
  }

  const slide = deck.slides[p.at];
  return (
    <div
      ref={root}
      className={`present ${standalone ? "standalone" : ""}`}
      tabIndex={-1}
      onKeyDown={onKey}
      onClick={onClick}
      onMouseMove={() => setHint(true)}
      role="dialog"
      aria-label="Presenting"
    >
      {slide && (
        <SlideFrame fit="contain">
          <SlideView slide={slide} look={deck} />
        </SlideFrame>
      )}
      {p.blank && <div className={`present-blank ${p.blank}`} aria-label={`${p.blank} screen`} />}
      {standalone && !full && hint && <div className="present-full-hint">Click anywhere to go full screen</div>}
      <div className={`present-bar ${hint ? "show" : ""}`} onClick={(e) => e.stopPropagation()}>
        <button className="link" onClick={() => p.go(p.at - 1)} disabled={p.at === 0} aria-label="Previous slide">
          <Icon name="chevronLeft" />
        </button>
        <span className="readout">
          {p.at + 1} / {n}
        </span>
        <button className="link" onClick={() => p.go(p.at + 1)} disabled={p.at === n - 1} aria-label="Next slide">
          <Icon name="chevronRight" />
        </button>
        <button className="link" onClick={presenter} title="Presenter view with notes and a timer (S)">
          <Icon name="note" /> Presenter view
        </button>
        <button className="link" onClick={() => p.end()}>
          End (Esc)
        </button>
      </div>
    </div>
  );
}
