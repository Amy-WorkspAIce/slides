import { useCallback, useEffect, useMemo, useState } from "react";
import { Api, AuthError, getApiKey, setApiKey } from "./api";
import { DialogHost } from "@amy-workspaice/suite/dialog";
import { useSuiteTheme } from "@amy-workspaice/suite/theme";
import { Icon } from "@amy-workspaice/suite/icons";
import { DecksView } from "./views/DecksView";
import { EditorView } from "./views/EditorView";
import { SettingsView } from "./views/SettingsView";
import { PresentPage } from "./views/PresentPage";
import { newSession, presentUrl } from "./present-sync";

export type Route =
  | { view: "decks" }
  | { view: "trash" }
  | { view: "deck"; id: string }
  | { view: "settings" }
  | { view: "present" | "presenter"; id: string; session: string; at: number };

/** Routes are real paths (/d/<id>), so a deck's address can be bookmarked or shared. */
function parse(path: string, search = ""): Route {
  const showing = /^\/d\/([\w-]+)\/(present|presenter)\/?$/.exec(path);
  if (showing) {
    const q = new URLSearchParams(search);
    const s = q.get("s") ?? "";
    return {
      view: showing[2] as "present" | "presenter",
      id: showing[1],
      session: /^[\w-]{8,64}$/.test(s) ? s : newSession(),
      at: Math.max(0, (parseInt(q.get("at") ?? "1", 10) || 1) - 1),
    };
  }
  const doc = /^\/d\/([\w-]+)/.exec(path);
  if (doc) return { view: "deck", id: doc[1] };
  if (path.startsWith("/trash")) return { view: "trash" };
  if (path.startsWith("/settings")) return { view: "settings" };
  return { view: "decks" };
}

function pathOf(r: Route): string {
  if (r.view === "present" || r.view === "presenter") return presentUrl(r.id, r.view, r.session, r.at);
  return r.view === "deck" ? `/d/${r.id}` : r.view === "decks" ? "/" : `/${r.view}`;
}

export function App({ signInError = "" }: { signInError?: string }) {
  const [key, setKey] = useState(getApiKey);
  const api = useMemo(() => new Api(key), [key]);
  const [route, setRoute] = useState<Route>(() => parse(location.pathname, location.search));
  const [error, setError] = useState(signInError);
  const [version, setVersion] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    fetch("/health")
      .then((r) => r.json())
      .then((h) => setVersion(h.version ?? ""))
      .catch(() => {});
    const onPop = () => setRoute(parse(location.pathname, location.search));
    addEventListener("popstate", onPop);
    return () => removeEventListener("popstate", onPop);
  }, []);

  const logout = useCallback(() => {
    setApiKey("");
    setKey("");
  }, []);

  const onError = useCallback(
    (e: unknown) => {
      if (e instanceof AuthError) logout();
      setError(e instanceof Error ? e.message : String(e));
    },
    [logout],
  );

  const go = useCallback((r: Route, replace = false) => {
    if (replace) history.replaceState(null, "", pathOf(r));
    else history.pushState(null, "", pathOf(r));
    setRoute(r);
    setMenuOpen(false);
    setError("");
  }, []);

  if (!key) {
    return (
      <KeyPrompt
        error={error}
        onSubmit={(k) => {
          setError("");
          setApiKey(k);
          setKey(k);
        }}
      />
    );
  }

  if (route.view === "present" || route.view === "presenter") {
    return (
      <>
        <DialogHost />
        {error && (
          <p className="error banner present-error" onClick={() => setError("")}>
            {error}
          </p>
        )}
        <PresentPage
          api={api}
          id={route.id}
          view={route.view}
          session={route.session}
          at={route.at}
          onError={onError}
          toDeck={() => go({ view: "deck", id: route.id })}
        />
      </>
    );
  }

  const nav = (r: Route, icon: Parameters<typeof Icon>[0]["name"], label: string) => (
    <button className={route.view === r.view ? "active" : ""} onClick={() => go(r)}>
      <Icon name={icon} /> {label}
    </button>
  );

  return (
    <div className="shell">
      <DialogHost />
      <aside className={`sidebar ${menuOpen ? "open" : ""}`}>
        <div className="brand">
          <Logo />
          {version && <span className="version">v{version}</span>}
        </div>
        <p className="readout product">Slides</p>
        <nav>
          {nav({ view: "decks" }, "slides", "Presentations")}
          {nav({ view: "trash" }, "trash", "Trash")}
          {nav({ view: "settings" }, "settings", "Settings")}
        </nav>
      </aside>
      {menuOpen && <div className="scrim" onClick={() => setMenuOpen(false)} />}
      <div className="main">
        <button className="menu-toggle" aria-label="Menu" onClick={() => setMenuOpen((o) => !o)}>
          <Icon name="menu" size={20} />
        </button>
        {error && (
          <p className="error banner" onClick={() => setError("")}>
            {error}
          </p>
        )}
        {route.view === "decks" && <DecksView api={api} onError={onError} go={go} />}
        {route.view === "trash" && <DecksView api={api} onError={onError} go={go} trash />}
        {route.view === "deck" && <EditorView key={route.id} api={api} id={route.id} onError={onError} go={go} />}
        {route.view === "settings" && <SettingsView api={api} onSignOut={logout} />}
      </div>
    </div>
  );
}

function KeyPrompt({ error, onSubmit }: { error: string; onSubmit: (key: string) => void }) {
  const [value, setValue] = useState("");
  return (
    <form
      className="key-prompt"
      onSubmit={(e) => {
        e.preventDefault();
        if (value.trim()) onSubmit(value.trim());
      }}
    >
      <div className="brand big">
        <Logo />
        <p className="readout product">Slides</p>
      </div>
      <p className="muted">
        Installed from the hub? Use its <strong>Open</strong> button and you're signed in automatically. Otherwise enter Slides' API key:
        it's printed in the container logs on first start and saved to <code>/data/secrets/api_key</code>.
      </p>
      <input type="password" autoFocus placeholder="amy-..." value={value} onChange={(e) => setValue(e.target.value)} />
      <button type="submit" className="primary">
        Continue
      </button>
      {error && <p className="error">{error}</p>}
    </form>
  );
}

function Logo() {
  const suite = useSuiteTheme();
  if (suite?.brand.logo || suite?.brand.name) {
    return (
      <span className="brand-custom">
        {suite.brand.logo && <img className="brand-logo custom" src={suite.brand.logo} alt={suite.brand.name ?? "Logo"} />}
        {suite.brand.name && !suite.brand.logo && <span className="brand-name">{suite.brand.name}</span>}
      </span>
    );
  }
  return (
    <>
      <img className="brand-logo on-dark" src="/brand/amy-workspaice-lockup.svg" alt="Amy-WorkspAIce" />
      <img className="brand-logo on-light" src="/brand/amy-workspaice-lockup-light.svg" alt="Amy-WorkspAIce" />
    </>
  );
}
