import { useCallback, useEffect, useRef, useState } from "react";
import type { Route } from "../App";
import { DraftDialog } from "../ai";
import { ago, whoDid, type Api, type Deck, type DeckSummary } from "../api";
import { follow } from "../events";
import { Icon } from "@amy-workspaice/suite/icons";
import { SlideFrame, SlideView } from "../slide";
import { useFeature } from "@amy-workspaice/suite/theme";
import { confirmDialog } from "@amy-workspaice/suite/dialog";
import { SortControl, sortParams, useListSort, type ListSort } from "@amy-workspaice/suite/sort";

const SORTS: ListSort[] = ["updated", "name", "updated_by"];

type Props = { api: Api; onError: (e: unknown) => void; go: (r: Route) => void; trash?: boolean };

/** All decks (or the trash), with their first slide: search, sort and create. Updates live when Amy
 * changes one. */
export function DecksView({ api, onError, go, trash = false }: Props) {
  const [decks, setDecks] = useState<DeckSummary[] | null>(null);
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [order, setOrder] = useListSort("slides:list-sort", SORTS);
  const [aiReady, setAiOn] = useState(false);
  const aiOn = useFeature("ai") && aiReady;
  const [drafting, setDrafting] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api
      .system()
      .then((i) => setAiOn(i.ai))
      .catch(() => {});
  }, [api]);

  async function importFiles(files: FileList | null) {
    if (!files?.length) return;
    setBusy(true);
    try {
      let last = null;
      for (const f of Array.from(files)) last = await api.importFile(f);
      if (files.length === 1 && last) go({ view: "deck", id: last.id });
      else load();
    } catch (e) {
      onError(e);
    } finally {
      setBusy(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  async function createFrom(title: string, deck: Deck) {
    try {
      const d = await api.create(title, deck);
      go({ view: "deck", id: d.id });
    } catch (e) {
      onError(e);
    }
  }

  const load = useCallback(() => {
    api.decks(query, trash, sortParams(order)).then(setDecks).catch(onError);
  }, [api, query, trash, order, onError]);

  useEffect(() => {
    const t = setTimeout(load, query ? 200 : 0);
    return () => clearTimeout(t);
  }, [load, query]);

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
          <div className="head-actions">
            <input ref={fileInput} type="file" hidden multiple accept=".pptx" onChange={(e) => void importFiles(e.target.files)} />
            <button className="secondary" disabled={busy} onClick={() => fileInput.current?.click()} title="PowerPoint files (.pptx)">
              <Icon name="upload" /> Import
            </button>
            {aiOn && (
              <button className="secondary" disabled={busy} onClick={() => setDrafting(true)} title="Describe it; Amy drafts the slides">
                <Icon name="orbit" /> Draft with AI
              </button>
            )}
            <button className="primary" disabled={busy} onClick={() => void create()}>
              <Icon name="plus" /> New presentation
            </button>
          </div>
        )}
        {drafting && (
          <DraftDialog
            api={api}
            onError={onError}
            onClose={() => setDrafting(false)}
            onCreate={(t, d) => {
              setDrafting(false);
              void createFrom(t, d);
            }}
          />
        )}
      </div>
      {trash ? (
        <p className="muted small">Deleted presentations stay here for 30 days, then they're gone for good.</p>
      ) : (
        <div className="list-tools">
          <label className="search">
            <Icon name="search" />
            <input type="search" placeholder="Search titles and slides" value={query} onChange={(e) => setQuery(e.target.value)} />
          </label>
          <SortControl value={order} onChange={setOrder} choices={SORTS} />
        </div>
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
                      <SlideView slide={d.cover.slide} look={d.cover} />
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
                  {trash ? `deleted ${ago(d.deleted_at ?? d.updated_at)}` : `${whoDid(d.updated_by)} · ${ago(d.updated_at)}${d.role && d.role !== "owner" ? ` · shared with you${d.role === "viewer" ? " (view only)" : ""}` : ""}`}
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
                      onClick={async () => (await confirmDialog({ title: `Delete "${d.title}" for good?`, text: "It can't be brought back.", ok: "Delete forever", danger: true })) && void act(() => api.purge(d.id))}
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
