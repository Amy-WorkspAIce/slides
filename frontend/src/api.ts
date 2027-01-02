
const PREFIX = "amy.slides.";

function storageGet(key: string): string {
  try {
    return localStorage.getItem(key) ?? "";
  } catch {
    return "";
  }
}

function storageSet(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {}
}

export const getApiKey = () => storageGet(`${PREFIX}apiKey`);
export const setApiKey = (key: string) => storageSet(`${PREFIX}apiKey`, key);
export const getPref = (name: string) => storageGet(PREFIX + name);
export const setPref = (name: string, value: string) => storageSet(PREFIX + name, value);

/** The hub's Open button (or Home) signs you in after "#" (the part of a URL browsers never
 * send to the server): "amy-id=" a short-lived token naming you, exchanged here for a session,
 * or "amy-key=" the app's key (older hubs). Cleaned out of the address bar either way.
 * Returns an error to show, or "". */
export async function takeKeyFromUrl(): Promise<string> {
  const hash = window.location.hash;
  const id = hash.match(/amy-id=([^&]+)/);
  const key = hash.match(/amy-key=([^&]+)/);
  if (!id && !key) return "";
  history.replaceState(null, "", window.location.pathname + window.location.search);
  if (key) {
    setApiKey(decodeURIComponent(key[1]));
    return "";
  }
  try {
    const resp = await fetch("/api/auth/hub", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: decodeURIComponent(id![1]) }),
    });
    const body = await resp.json().catch(() => ({}));
    if (!resp.ok) return `Couldn't sign you in: ${body.detail ?? resp.statusText}. Open it again from Home.`;
    setApiKey(body.session);
    return "";
  } catch {
    return "Couldn't sign you in. Open it again from Home.";
  }
}

export class AuthError extends Error {}

/** Saving lost a race: the deck changed since the editor loaded it. */
export class ConflictError extends Error {
  constructor(public current: DeckDoc) {
    super("This deck changed since you opened it");
  }
}

export class Api {
  constructor(private key: string) {}

  authHeader() {
    return { Authorization: `Bearer ${this.key}` };
  }

  async raw(path: string, init: RequestInit = {}): Promise<Response> {
    const json = typeof init.body === "string";
    const resp = await fetch(path, {
      ...init,
      headers: { ...this.authHeader(), ...(json ? { "Content-Type": "application/json" } : {}), ...init.headers },
    });
    if (resp.status === 401) throw new AuthError("Invalid API key");
    if (!resp.ok) {
      let detail: unknown = await resp.text();
      try {
        const body = JSON.parse(detail as string);
        if (resp.status === 409 && body.current) throw new ConflictError(body.current);
        detail = body.detail ?? detail;
      } catch (e) {
        if (e instanceof ConflictError) throw e;
      }
      throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return resp;
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const resp = await this.raw(path, init);
    return (resp.status === 204 ? undefined : await resp.json()) as T;
  }

  system = () => this.request<SystemInfo>("/api/system");
  decks = (q = "", trash = false, order: Record<string, string> = {}) =>
    this.request<DeckSummary[]>(`/api/decks?${new URLSearchParams({ q, ...(trash ? { trash: "true" } : {}), ...order })}`);
  deck = (id: string) => this.request<DeckDoc>(`/api/decks/${id}`);
  present = (id: string, move: PresentMove) =>
    this.request<void>(`/api/decks/${id}/present`, { method: "POST", body: JSON.stringify(move) });
  create = (title = "Untitled", deck?: Deck) =>
    this.request<DeckDoc>("/api/decks", { method: "POST", body: JSON.stringify({ title, deck }) });
  save = (id: string, patch: { title?: string; deck?: Deck; base_version?: number }) =>
    this.request<Saved>(`/api/decks/${id}`, { method: "PUT", body: JSON.stringify(patch) });
  trash = (id: string) => this.request<void>(`/api/decks/${id}`, { method: "DELETE" });
  untrash = (id: string) => this.request<DeckDoc>(`/api/decks/${id}/restore`, { method: "POST" });
  purge = (id: string) => this.request<void>(`/api/decks/${id}?forever=true`, { method: "DELETE" });
  revisions = (id: string) => this.request<Revision[]>(`/api/decks/${id}/revisions`);
  revision = (id: string, rev: string) => this.request<Revision & { deck: Deck }>(`/api/decks/${id}/revisions/${rev}`);
  restoreRevision = (id: string, rev: string) =>
    this.request<DeckDoc>(`/api/decks/${id}/revisions/${rev}/restore`, { method: "POST" });
  /** Store an image; returns the src to put on a slide. */
  uploadImage = (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return this.request<{ src: string }>("/api/images", { method: "POST", body: form });
  };

  /** A layout slide as positioned elements, placed where the layout draws them. */
  convertFree = (slide: Slide) => this.request<Slide>("/api/convert-free", { method: "POST", body: JSON.stringify({ slide }) });
  importFile = (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return this.request<DeckDoc>("/api/import", { method: "POST", body: form });
  };

  settings = () => this.request<AppSettings>("/api/settings");
  saveSettings = (s: AppSettings) => this.request<AppSettings>("/api/settings", { method: "PUT", body: JSON.stringify(s) });
  aiModels = () => this.request<AiModels>("/api/ai/models");
  aiDeck = (prompt: string, slides: number, theme: Theme) =>
    this.request<{ title: string; deck: Deck }>("/api/ai/deck", { method: "POST", body: JSON.stringify({ prompt, slides, theme }) });
  aiRewrite = (slide: Slide, mode: RewriteMode, instruction = "") =>
    this.request<{ slide: Slide }>("/api/ai/rewrite", { method: "POST", body: JSON.stringify({ slide, mode, instruction }) });
  aiNotes = (title: string, slides: Slide[]) =>
    this.request<{ notes: string[] }>("/api/ai/notes", { method: "POST", body: JSON.stringify({ title, slides }) });
  aiSplit = (slide: Slide) => this.request<{ slides: Slide[] }>("/api/ai/split", { method: "POST", body: JSON.stringify({ slide }) });

  /** Download an export through fetch (it needs the key header), then save it. */
  async download(id: string) {
    const resp = await this.raw(`/api/decks/${id}/export?format=pptx`);
    const name = /filename="([^"]+)"/.exec(resp.headers.get("content-disposition") ?? "")?.[1] ?? "deck.pptx";
    const url = URL.createObjectURL(await resp.blob());
    const a = Object.assign(document.createElement("a"), { href: url, download: name });
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  }
}

export const LAYOUTS = ["title", "section", "bullets", "two_column", "comparison", "image", "image_text", "stat", "quote", "free"] as const;
export type Layout = (typeof LAYOUTS)[number];
export const LAYOUT_NAMES: Record<Layout, string> = {
  title: "Title",
  section: "Section",
  bullets: "Title and bullets",
  two_column: "Two columns",
  comparison: "Comparison",
  image: "Image",
  image_text: "Text and image",
  stat: "Big number",
  quote: "Quote",
  free: "Free layout",
};

export type TextField =
  | "title"
  | "subtitle"
  | "body"
  | "left"
  | "right"
  | "left_title"
  | "right_title"
  | "caption"
  | "quote"
  | "attribution"
  | "notes";

export type Role = "ink" | "muted" | "accent" | "accent2";
export type LineEnd = "none" | "arrow" | "dot";

export type ElementStyle = {
  size?: number;
  bold?: boolean;
  italic?: boolean;
  align?: "left" | "center" | "right";
  valign?: "top" | "middle" | "bottom";
  color?: Role;
  fill?: "none" | "accent" | "accent2" | "muted" | "ink" | "surface";
  font?: "heading" | "body";
  stroke?: Role;
  width?: number;
  dash?: "solid" | "dash" | "dot";
  start?: LineEnd;
  end?: LineEnd;
};

/** A positioned element on a free slide; x, y, w, h are in the 1280 x 720 slide. A line runs
 * across its box from the top left to the bottom right, unless flipped. Elements that share a
 * group move, align and copy as one. */
export type SlideElement = {
  id: string;
  kind: "text" | "image" | "shape" | "diagram" | "line";
  x: number;
  y: number;
  w: number;
  h: number;
  z: number;
  text?: string;
  src?: string;
  shape?: "rect" | "rounded" | "ellipse";
  group?: string;
  flip_h?: boolean;
  flip_v?: boolean;
  style?: ElementStyle;
};

export type Slide = { id: string; layout: Layout; image?: string; elements?: SlideElement[] } & Partial<Record<TextField, string>>;
export type RewriteMode = "shorter" | "punchier" | "detail" | "custom";
export type AppSettings = { ai_model: string | null };
export const THEMES = ["dark", "light", "paper", "ocean", "forest", "mono"] as const;
export type Theme = (typeof THEMES)[number];
export type ColorRole = "bg" | Role;
export type FontKey = "amy" | "arial" | "calibri" | "verdana" | "trebuchet" | "georgia" | "times" | "courier";
/** A deck's look beyond its theme: colors (hex without #, per role) and fonts. */
export type DeckStyle = { colors?: Partial<Record<ColorRole, string>>; heading_font?: FontKey; body_font?: FontKey };
export type Look = { theme: Theme; style?: DeckStyle };
export type Deck = Look & { slides: Slide[] };

export type SystemInfo = { version: string; ai: boolean; trash_days: number; accounts?: boolean; me?: string | null };

export type DeckSummary = {
  id: string;
  title: string;
  preview: string;
  slides: number;
  version: number;
  created_at: number;
  updated_at: number;
  updated_by: string;
  deleted_at: number | null;
  cover: (Look & { slide: Slide | null }) | null;
  role?: "owner" | "editor" | "viewer";
};

export type DeckDoc = Omit<DeckSummary, "preview" | "cover"> & { deck: Deck };

export type Saved = Pick<DeckDoc, "id" | "title" | "version" | "updated_at" | "updated_by">;

export type Revision = {
  id: string;
  version: number;
  title: string;
  author: "you" | "amy" | string;
  note: string;
  created_at: number;
  updated_at: number;
};

export type Blank = "black" | "white" | null;
export type PresentKind = "state" | "hello" | "end";
export type PresentMove = { session: string; kind: PresentKind; at: number; blank: Blank; sender: string; seq: number };
export type ChangeEvent =
  | { type: "created" | "changed" | "deleted"; deck: string; version?: number; by?: string }
  | ({ type: "present"; deck: string; by?: string } & PresentMove);

export function newId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(5));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export function whoDid(by: string): string {
  return by === "amy" ? "Amy" : by === "you" ? "You" : by;
}

export function ago(ts: number): string {
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 7 * 86400) return `${Math.floor(s / 86400)} days ago`;
  return new Date(ts * 1000).toLocaleDateString();
}

/** Installed models, and the suite's writing model chosen once in the AI Platform (AMY-269;
 * null from an older one). */
export type AiModels = {
  configured: boolean;
  models: string[];
  error: string | null;
  suite_default?: { model: string | null; name: string | null } | null;
};
