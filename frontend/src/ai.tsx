import { useRef, useState } from "react";
import { THEMES, type Api, type Deck, type Look, type RewriteMode, type Slide, type Theme } from "./api";
import { THEME_NAMES } from "./look";
import { Icon } from "@amy-workspaice/suite/icons";
import { SlideFrame, SlideView } from "./slide";
import { promptDialog } from "@amy-workspaice/suite/dialog";

/** What an AI job proposes, shown before anything changes. */
export type Proposal =
  | { kind: "slide"; before: Slide; after: Slide }
  | { kind: "notes"; slides: Slide[]; notes: string[]; from: number }
  | { kind: "split"; before: Slide; slides: Slide[] };

/** The editor's AI menu: rewrite the slide, write notes, split it. Results come back as a
 * proposal to accept or discard. */
export function AiMenu({
  api,
  title,
  deck,
  current,
  onProposal,
  onError,
}: {
  api: Api;
  title: string;
  deck: Deck;
  current: number;
  onProposal: (p: Proposal) => void;
  onError: (e: unknown) => void;
}) {
  const ref = useRef<HTMLDetailsElement>(null);
  const [busy, setBusy] = useState("");
  const slide = deck.slides[current];

  async function run(label: string, job: () => Promise<Proposal>) {
    ref.current?.removeAttribute("open");
    setBusy(label);
    try {
      onProposal(await job());
    } catch (e) {
      onError(e);
    } finally {
      setBusy("");
    }
  }

  const rewrite = async (mode: RewriteMode, label: string) => {
    let instruction = "";
    if (mode === "custom") {
      instruction = (await promptDialog({ title: "Rewrite this slide", label: "How should Amy rewrite it?", ok: "Rewrite" })) ?? "";
      if (!instruction.trim()) return;
    }
    void run(label, async () => ({ kind: "slide", before: slide, after: (await api.aiRewrite(slide, mode, instruction)).slide }));
  };

  return (
    <details className="menu" ref={ref}>
      <summary className={`button secondary ${busy ? "busy" : ""}`} aria-busy={!!busy}>
        <Icon name="orbit" /> {busy ? `${busy}…` : "AI"}
      </summary>
      <div className="menu-items left">
        <span className="menu-label">This slide</span>
        <button className="link" onClick={() => rewrite("shorter", "Shortening")}>
          Make it shorter
        </button>
        <button className="link" onClick={() => rewrite("punchier", "Rewriting")}>
          Make it punchier
        </button>
        <button className="link" onClick={() => rewrite("detail", "Adding detail")}>
          Add more detail
        </button>
        <button className="link" onClick={() => rewrite("custom", "Rewriting")}>
          Rewrite it my way…
        </button>
        <button className="link" onClick={() => void run("Splitting", async () => ({ kind: "split", before: slide, slides: (await api.aiSplit(slide)).slides }))}>
          Split into 2–3 slides
        </button>
        <span className="menu-label">Speaker notes</span>
        <button
          className="link"
          onClick={() => void run("Writing notes", async () => ({ kind: "notes", slides: [slide], notes: (await api.aiNotes(title, [slide])).notes, from: current }))}
        >
          Write notes for this slide
        </button>
        <button
          className="link"
          onClick={() => void run("Writing notes", async () => ({ kind: "notes", slides: deck.slides, notes: (await api.aiNotes(title, deck.slides)).notes, from: 0 }))}
        >
          Write notes for every slide
        </button>
      </div>
    </details>
  );
}

function Thumb({ slide, look }: { slide: Slide; look: Look }) {
  return (
    <div className="ai-thumb">
      <SlideFrame>
        <SlideView slide={slide} look={look} />
      </SlideFrame>
    </div>
  );
}

/** A proposal side by side with what it replaces; Accept applies it. */
export function ProposalDialog({ proposal, look, onAccept, onClose }: { proposal: Proposal; look: Look; onAccept: () => void; onClose: () => void }) {
  return (
    <div className="dialog-scrim" onClick={onClose}>
      <div className="dialog wide" role="dialog" aria-label="AI suggestion" onClick={(e) => e.stopPropagation()}>
        <h2>{proposal.kind === "notes" ? "Suggested speaker notes" : proposal.kind === "split" ? "Split into slides" : "Suggested rewrite"}</h2>
        {proposal.kind === "slide" && (
          <div className="ai-compare">
            <figure>
              <figcaption className="label">Now</figcaption>
              <Thumb slide={proposal.before} look={look} />
            </figure>
            <figure>
              <figcaption className="label">Suggested</figcaption>
              <Thumb slide={proposal.after} look={look} />
            </figure>
          </div>
        )}
        {proposal.kind === "split" && (
          <div className="ai-grid">
            {proposal.slides.map((s) => (
              <Thumb key={s.id} slide={s} look={look} />
            ))}
          </div>
        )}
        {proposal.kind === "notes" && (
          <ol className="ai-notes" start={proposal.from + 1}>
            {proposal.slides.map((s, i) => (
              <li key={s.id}>
                <strong>{s.title || s.quote || "Slide"}</strong>
                <p>{proposal.notes[i] || <span className="muted">(no notes)</span>}</p>
              </li>
            ))}
          </ol>
        )}
        <p className="muted small">Accepting changes the deck; the version before stays in History.</p>
        <div className="dialog-actions">
          <button className="secondary" onClick={onClose}>
            Discard
          </button>
          <button className="primary" onClick={onAccept}>
            <Icon name="check" /> Accept
          </button>
        </div>
      </div>
    </div>
  );
}

/** "New from a prompt": Amy drafts a deck, you look it over, then it's created. */
export function DraftDialog({ api, onCreate, onClose, onError }: { api: Api; onCreate: (title: string, deck: Deck) => void; onClose: () => void; onError: (e: unknown) => void }) {
  const [text, setText] = useState("");
  const [count, setCount] = useState(8);
  const [theme, setTheme] = useState<Theme>("dark");
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState<{ title: string; deck: Deck } | null>(null);

  async function generate() {
    setBusy(true);
    try {
      setDraft(await api.aiDeck(text.trim(), count, theme));
    } catch (e) {
      onError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="dialog-scrim" onClick={onClose}>
      <div className="dialog wide" role="dialog" aria-label="Draft a presentation" onClick={(e) => e.stopPropagation()}>
        <h2>Draft a presentation with AI</h2>
        {!draft ? (
          <>
            <label className="field">
              <span className="field-label">What is it about?</span>
              <textarea
                autoFocus
                rows={5}
                value={text}
                placeholder="A 10-minute update for the team on Q3: revenue up 18%, two new customers, hiring is behind. End with next quarter's goals."
                onChange={(e) => setText(e.target.value)}
              />
            </label>
            <div className="dialog-row">
              <label className="field">
                <span className="field-label">About how many slides</span>
                <input type="number" min={2} max={30} value={count} onChange={(e) => setCount(Math.max(2, Math.min(30, Number(e.target.value) || 8)))} />
              </label>
              <label className="field">
                <span className="field-label">Theme</span>
                <select value={theme} onChange={(e) => setTheme(e.target.value as Theme)}>
                  {THEMES.map((t) => (
                    <option key={t} value={t}>
                      {THEME_NAMES[t]}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="dialog-actions">
              <button className="secondary" onClick={onClose}>
                Cancel
              </button>
              <button className="primary" disabled={busy || text.trim().length < 3} onClick={() => void generate()}>
                <Icon name="orbit" /> {busy ? "Drafting… (this can take a minute)" : "Draft it"}
              </button>
            </div>
          </>
        ) : (
          <>
            <p>
              <strong>{draft.title}</strong> · {draft.deck.slides.length} slides
            </p>
            <div className="ai-grid">
              {draft.deck.slides.map((s) => (
                <Thumb key={s.id} slide={s} look={draft.deck} />
              ))}
            </div>
            <div className="dialog-actions">
              <button className="secondary" onClick={() => setDraft(null)}>
                Back
              </button>
              <button className="secondary" disabled={busy} onClick={() => void generate()}>
                {busy ? "Drafting…" : "Try again"}
              </button>
              <button className="primary" onClick={() => onCreate(draft.title, draft.deck)}>
                <Icon name="check" /> Create presentation
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
