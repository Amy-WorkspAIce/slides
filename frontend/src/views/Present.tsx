import { useEffect, useRef, useState } from "react";
import type { Deck } from "../api";
import { SlideFrame, SlideView } from "../slide";

/**
 * Present mode: full screen, one slide at a time. Arrows, space, Page Up/Down, Home/End move;
 * a click goes forward; Esc (or leaving full screen) ends it.
 */
export function Present({ deck, start, onClose }: { deck: Deck; start: number; onClose: (at: number) => void }) {
  const root = useRef<HTMLDivElement>(null);
  const [at, setAt] = useState(start);
  const [hint, setHint] = useState(true);
  const n = deck.slides.length;
  const atRef = useRef(at);
  atRef.current = at;

  useEffect(() => {
    const el = root.current;
    el?.focus();
    el?.requestFullscreen?.().catch(() => {});
    // Leaving full screen (Esc in most browsers) ends the presentation.
    const onFs = () => {
      if (!document.fullscreenElement) onClose(atRef.current);
    };
    document.addEventListener("fullscreenchange", onFs);
    return () => {
      document.removeEventListener("fullscreenchange", onFs);
      if (document.fullscreenElement) void document.exitFullscreen().catch(() => {});
    };
  }, [onClose]);

  // The controls show for a moment after the mouse moves.
  useEffect(() => {
    if (!hint) return;
    const t = setTimeout(() => setHint(false), 2500);
    return () => clearTimeout(t);
  }, [hint]);

  const go = (i: number) => setAt(Math.max(0, Math.min(n - 1, i)));

  function onKey(e: React.KeyboardEvent) {
    const k = e.key;
    if (["ArrowRight", "ArrowDown", "PageDown", " ", "Enter", "n"].includes(k)) go(at + 1);
    else if (["ArrowLeft", "ArrowUp", "PageUp", "Backspace", "p"].includes(k)) go(at - 1);
    else if (k === "Home") go(0);
    else if (k === "End") go(n - 1);
    else if (k === "Escape") onClose(at);
    else return;
    e.preventDefault();
  }

  const slide = deck.slides[at];
  return (
    <div
      ref={root}
      className={`present theme-${deck.theme}`}
      tabIndex={-1}
      onKeyDown={onKey}
      onClick={() => go(at + 1)}
      onMouseMove={() => setHint(true)}
      role="dialog"
      aria-label="Presenting"
    >
      {slide && (
        <SlideFrame fit="contain">
          <SlideView slide={slide} theme={deck.theme} />
        </SlideFrame>
      )}
      <div className={`present-bar ${hint ? "show" : ""}`} onClick={(e) => e.stopPropagation()}>
        <button className="link" onClick={() => go(at - 1)} disabled={at === 0} aria-label="Previous slide">
          ‹
        </button>
        <span className="readout">
          {at + 1} / {n}
        </span>
        <button className="link" onClick={() => go(at + 1)} disabled={at === n - 1} aria-label="Next slide">
          ›
        </button>
        <button className="link" onClick={() => onClose(at)}>
          End (Esc)
        </button>
      </div>
    </div>
  );
}
