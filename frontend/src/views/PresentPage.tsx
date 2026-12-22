import { useCallback, useEffect, useState } from "react";
import type { Api, DeckDoc } from "../api";
import { follow } from "../events";
import { leaveWindow } from "../present-sync";
import { Present } from "./Present";
import { PresenterView } from "./PresenterView";

/**
 * A presenting window of its own (/d/<id>/present or /d/<id>/presenter): loads the deck and
 * picks up edits made while presenting.
 */
export function PresentPage({
  api,
  id,
  view,
  session,
  at,
  onError,
  toDeck,
}: {
  api: Api;
  id: string;
  view: "present" | "presenter";
  session: string;
  at: number;
  onError: (e: unknown) => void;
  toDeck: () => void;
}) {
  const [doc, setDoc] = useState<DeckDoc | null>(null);

  useEffect(() => {
    let live = true;
    const load = () =>
      api.deck(id).then(
        (d) => live && setDoc(d),
        (e) => live && onError(e),
      );
    void load();
    const stop = follow(api, id, (ev) => {
      if (ev.type === "changed") void load();
    });
    return () => {
      live = false;
      stop();
    };
  }, [api, id, onError]);

  const leave = useCallback(() => leaveWindow(toDeck), [toDeck]);

  if (!doc) return <div className="page muted">Loading…</div>;
  if (!doc.deck.slides.length) {
    return (
      <div className="presenter ended">
        <p>This presentation has no slides yet.</p>
        <button className="primary" onClick={leave}>
          Back to the presentation
        </button>
      </div>
    );
  }
  if (view === "present") {
    return <Present api={api} deckId={id} session={session} deck={doc.deck} start={at} onClose={leave} standalone />;
  }
  return <PresenterView api={api} deckId={id} title={doc.title} session={session} deck={doc.deck} start={at} onLeave={leave} />;
}
