import { useCallback, useEffect, useState } from "react";
import type { Route } from "../App";
import { ago, whoDid, type Api, type DeckSummary } from "../api";
import { follow } from "../events";
import { Icon } from "../icons";
import { SlideFrame, SlideView } from "../slide";

type Props = { api: Api; onError: (e: unknown) => void; go: (r: Route) => void; trash?: boolean };

/** All decks (or the trash), with their first slide: search and create. Updates live when Amy
 * changes one. */
export function DecksView({ api, onError, go, trash = false }: Props) {
  const [decks, setDecks] = useState<DeckSummary[] | null>(null);
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.decks(query, trash).then(setDecks).catch(onError);
  }, [api, query, trash, onError]);

  useEffect(() => {
    const t = setTimeout(load, query ? 200 : 0);
    return () => clearTimeout(t);
  }, [load, query]);

  // Amy (or another tab) created, changed or deleted something: refresh the list.
  useEffect(() => follow(api, null, () => load()), [api, load]);

  async function create() {
    setBusy(true);
    try {
      const deck = await api.create();
      go({ view: "deck", id: deck.id });
    } catch (e) {
      onError(e);
      setBusy(false);
    }
  }

  async function act(action: () => Promise<unknown>) {
    try {
      await action();
      load();
    } catch (e) {
      onError(e);
    }
  }

  return (
    <div className="page">
      <div className="section-head">
        <h1>{trash ? "Trash" : "Presentations"}</h1>
        {!trash && (
          <button className="primary" disabled={busy} onClick={() => void create()}>
            <Icon name="plus" /> New presentation
          </button>
        )}
      </div>
      {trash ? (
        <p className="muted small">Deleted presentations stay here for 30 days, then they're gone for good.</p>
      ) : (
        <label className="search">
          <Icon name="search" />
          <input type="search" placeholder="Search titles and slides" value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
      )}
      {decks === null ? (
        <p className="muted">Loading…</p>
      ) : decks.length === 0 ? (
        <div className="empty">
          {trash ? (
            <p className="muted">The trash is empty.</p>
          ) : query ? (
            <p className="muted">No presentations match "{query}".</p>
          ) : (
            <>
              <h2>No presentations yet</h2>
              <p className="muted">
                Start one here, or ask Amy in chat: "make a 6-slide deck about our Q3 results". Amy can build and edit everything
                here once Slides is connected to your AI Platform.
              </p>
            </>
          )}
        </div>
      ) : (
        <ul className="deck-grid">
          {decks.map((d) => (
            <li key={d.id} className="deck-card">
              <a
                className="deck-open"
                href={trash ? undefined : `/d/${d.id}`}
                onClick={(e) => {
                  if (trash || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
                  e.preventDefault();
                  go({ view: "deck", id: d.id });
                }}
              >
                <div className="deck-cover">
                  {d.cover?.slide ? (
                    <SlideFrame>
                      <SlideView slide={d.cover.slide} theme={d.cover.theme} />
                    </SlideFrame>
                  ) : (
                    <SlideFrame>
                      <div className="slide theme-dark" />
                    </SlideFrame>
                  )}
                </div>
                <span className="deck-title">{d.title}</span>
                <span className="muted small">
                  {d.slides} slide{d.slides === 1 ? "" : "s"} ·{" "}
                  {trash ? `deleted ${ago(d.deleted_at ?? d.updated_at)}` : `${whoDid(d.updated_by)} · ${ago(d.updated_at)}`}
                </span>
              </a>
              <span className="deck-actions">
                {trash ? (
                  <>
                    <button className="link small" onClick={() => void act(() => api.untrash(d.id))}>
                      Restore
                    </button>
                    <button
                      className="link small danger"
                      onClick={() => confirm(`Delete "${d.title}" for good?`) && void act(() => api.purge(d.id))}
                    >
                      Delete forever
                    </button>
                  </>
                ) : (
                  <button className="link small" title="Move to trash" aria-label={`Delete ${d.title}`} onClick={() => void act(() => api.trash(d.id))}>
                    <Icon name="trash" />
                  </button>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
