import { useCallback, useEffect, useRef, useState } from "react";
import type { Api, Blank, PresentKind, PresentMove } from "./api";
import { follow } from "./events";

/**
 * Presenting across windows and devices. Every window showing one presentation (the audience
 * screen, a presenter view, a phone used as a remote) shares a session id. Moves go out two
 * ways: a BroadcastChannel, instant between windows of this browser, and the server's event
 * stream, so another device can drive or follow. Each sender numbers its moves, so a late copy
 * of an older move is ignored.
 */

function randomId(bytes: number): string {
  const raw = crypto.getRandomValues(new Uint8Array(bytes));
  return btoa(String.fromCharCode(...raw)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function newSession(): string {
  return randomId(12);
}

export type PresentView = "present" | "presenter";

export function presentUrl(deck: string, view: PresentView, session: string, at: number): string {
  return `/d/${deck}/${view}?s=${encodeURIComponent(session)}&at=${at + 1}`;
}

export function openPresentWindow(deck: string, view: PresentView, session: string, at: number): Window | null {
  const size = view === "presenter" ? "width=1200,height=800" : "width=1280,height=760";
  return window.open(presentUrl(deck, view, session, at), `slides-${view}-${deck}`, `popup,${size}`);
}

/** Leave a standalone presenting window: close it if Slides opened it, else go to the deck. */
export function leaveWindow(goToDeck: () => void) {
  if (window.opener && window.name.startsWith("slides-")) window.close();
  else goToDeck();
}

type Handlers = { state: (at: number, blank: Blank) => void; hello: () => void; end: () => void };

class PresentSync {
  private bc: BroadcastChannel | null = null;
  private stop: () => void;
  private me = randomId(9);
  private seq = 0;
  private seen = new Map<string, number>();

  constructor(
    private api: Api,
    private deck: string,
    private session: string,
    private on: Handlers,
  ) {
    if ("BroadcastChannel" in window) {
      this.bc = new BroadcastChannel(`slides-present:${deck}:${session}`);
      this.bc.onmessage = (e) => this.receive(e.data as PresentMove);
    }
    this.stop = follow(api, deck, (ev) => {
      if (ev.type === "present" && ev.session === session) this.receive(ev);
    });
  }

  private receive(m: PresentMove) {
    if (!m || m.sender === this.me) return;
    if ((this.seen.get(m.sender) ?? -1) >= m.seq) return;
    this.seen.set(m.sender, m.seq);
    if (m.kind === "hello") this.on.hello();
    else if (m.kind === "end") this.on.end();
    else this.on.state(m.at, m.blank);
  }

  send(kind: PresentKind, at: number, blank: Blank) {
    const move: PresentMove = { session: this.session, kind, at, blank, sender: this.me, seq: ++this.seq };
    this.bc?.postMessage(move);
    void this.api.present(this.deck, move).catch(() => {});
  }

  close() {
    this.stop();
    this.bc?.close();
  }
}

/**
 * Where a presentation is (slide, black or white screen), kept in step with its other windows.
 * Also takes a slide number typed on the keyboard, then Enter, like PowerPoint.
 */
export function usePresenting(opts: { api: Api; deck: string; session: string; count: number; start: number; onEnd: () => void }) {
  const { api, deck, session, count, start } = opts;
  const [at, setAt] = useState(() => Math.max(0, Math.min(count - 1, start)));
  const [blank, setBlankState] = useState<Blank>(null);
  const state = useRef({ at, blank });
  state.current = { at, blank };
  const onEnd = useRef(opts.onEnd);
  onEnd.current = opts.onEnd;
  const sync = useRef<PresentSync | null>(null);
  const typed = useRef("");

  useEffect(() => {
    const s = new PresentSync(api, deck, session, {
      state: (a, b) => {
        setAt(a);
        setBlankState(b);
      },
      hello: () => s.send("state", state.current.at, state.current.blank),
      end: () => onEnd.current(),
    });
    sync.current = s;
    s.send("hello", state.current.at, state.current.blank);
    return () => {
      s.close();
      sync.current = null;
    };
  }, [api, deck, session]);

  useEffect(() => {
    if (count > 0 && at > count - 1) setAt(count - 1);
  }, [at, count]);

  const go = useCallback(
    (i: number) => {
      const next = Math.max(0, Math.min(count - 1, i));
      setAt(next);
      setBlankState(null);
      sync.current?.send("state", next, null);
    },
    [count],
  );

  const setBlank = useCallback((b: Blank) => {
    const next = state.current.blank === b ? null : b;
    setBlankState(next);
    sync.current?.send("state", state.current.at, next);
  }, []);

  const end = useCallback(() => {
    sync.current?.send("end", state.current.at, null);
    onEnd.current();
  }, []);

  /** Handle a presenting key; returns false if the key isn't one. */
  const key = useCallback(
    (e: { key: string; ctrlKey: boolean; metaKey: boolean; altKey: boolean }): boolean => {
      if (e.ctrlKey || e.metaKey || e.altKey) return false;
      const k = e.key;
      const cur = state.current.at;
      if (/^[0-9]$/.test(k)) {
        typed.current = (typed.current + k).slice(-4);
        return true;
      }
      if (k === "Enter" && typed.current) {
        go(Number(typed.current) - 1);
        typed.current = "";
        return true;
      }
      typed.current = "";
      if (["ArrowRight", "ArrowDown", "PageDown", " ", "Enter", "n", "N"].includes(k)) go(cur + 1);
      else if (["ArrowLeft", "ArrowUp", "PageUp", "Backspace", "p", "P"].includes(k)) go(cur - 1);
      else if (k === "Home") go(0);
      else if (k === "End") go(count - 1);
      else if (k === "b" || k === "B" || k === ".") setBlank("black");
      else if (k === "w" || k === "W" || k === ",") setBlank("white");
      else return false;
      return true;
    },
    [count, go, setBlank],
  );

  return { at, blank, go, setBlank, end, key };
}
