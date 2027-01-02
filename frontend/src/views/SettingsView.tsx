import { useEffect, useState } from "react";
import { getPref, setPref, type AiModels, type Api, type SystemInfo } from "../api";
import { SuiteThemeNote, useSuiteTheme } from "@amy-workspaice/suite/theme";

function AiModel({ api }: { api: Api }) {
  const [models, setModels] = useState<AiModels | null>(null);
  const [chosen, setChosen] = useState("");
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    api.aiModels().then(setModels).catch(() => {});
    api
      .settings()
      .then((s) => setChosen(s.ai_model ?? ""))
      .catch(() => {});
  }, [api]);
  if (!models) return <p className="muted small">Checking the AI Platform…</p>;
  if (!models.configured)
    return <p className="muted small">No AI Platform is connected. Install Slides from the hub next to the AI Platform (it connects them), or set AMY_AI_URL and AMY_AI_KEY.</p>;
  return (
    <>
      <p className="muted small">
        Used for drafting decks, rewriting slides, splitting them and writing speaker notes. Larger models write better slides; small ones are
        faster.
      </p>
      {models.error && <p className="error small">{models.error}</p>}
      <label className="field">
        <span className="field-label">Model</span>
        <select
          value={chosen}
          onChange={async (e) => {
            setChosen(e.target.value);
            await api.saveSettings({ ai_model: e.target.value || null });
            setSaved(true);
            setTimeout(() => setSaved(false), 2000);
          }}
        >
          <option value="">
            {models.suite_default
              ? `Suite default (${models.suite_default.name ?? models.suite_default.model ?? "none installed"})`
              : "Automatic (the first chat model)"}
          </option>
          {chosen && !models.models.includes(chosen) && (
            <option value={chosen}>{chosen} (not available{models.suite_default ? ", using the suite default" : ""})</option>
          )}
          {models.models.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </select>
      </label>
      <p className="muted small">The suite default is the writing model chosen once in the AI Platform's Settings, for every app.</p>
      {saved && <p className="ok small">Saved.</p>}
    </>
  );
}

type Theme = "dark" | "light" | "system";

function applyTheme(theme: Theme) {
  if (theme === "system") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.setAttribute("data-theme", theme);
}

export function SettingsView({ api, onSignOut }: { api: Api; onSignOut: () => void }) {
  const [info, setInfo] = useState<SystemInfo | null>(null);
  const [theme, setTheme] = useState<Theme>(((getPref("theme") as Theme) || "dark"));
  const suite = useSuiteTheme();

  useEffect(() => {
    api.system().then(setInfo).catch(() => {});
  }, [api]);

  return (
    <div className="page settings">
      <h1>Settings</h1>

      <section className="card setting">
        <h2>Amy</h2>
        <p className="muted small">
          Amy can build, read and edit your presentations from chat ("make a 6-slide deck about our Q3 results", "add a chart
          of revenue by quarter after slide 2"). Installed from the hub next to the AI Platform, Slides connects by itself: it's
          listed under <strong>Connected apps</strong> in the AI Platform's Settings. Every change Amy makes is saved in the
          deck's History, so you can undo it.
        </p>
        <p className="muted small">
          Any other MCP client can use Slides too: the endpoint is <code>{location.origin}/mcp</code>, with Slides' API key as a
          bearer token.
        </p>
      </section>

      <section className="card setting">
        <h2>AI in the editor</h2>
        <AiModel api={api} />
      </section>

      <section className="card setting">
        <h2>Appearance</h2>
        {suite ? (
          <SuiteThemeNote suite={suite} />
        ) : (
          <div className="segmented" role="group" aria-label="Theme">
            {(["dark", "light", "system"] as Theme[]).map((t) => (
              <button
                key={t}
                className={theme === t ? "active" : ""}
                onClick={() => {
                  setTheme(t);
                  setPref("theme", t);
                  applyTheme(t);
                }}
              >
                {t === "system" ? "Match system" : t[0].toUpperCase() + t.slice(1)}
              </button>
            ))}
          </div>
        )}
      </section>

      <section className="card setting">
        <h2>API key</h2>
        <p className="muted small">
          This browser remembers the key you signed in with. Scripts and other apps use the same key (see{" "}
          <code>/data/secrets/api_key</code>, or the hub's <strong>Copy API key</strong>).
        </p>
        <div>
          <button className="secondary" onClick={onSignOut}>
            Sign out of this browser
          </button>
        </div>
      </section>

      <section className="card setting">
        <h2>About</h2>
        <p className="muted small">
          Amy-WorkspAIce Slides {info ? `v${info.version}` : ""}
          {info && ` · deleted presentations are kept ${info.trash_days} days`}
        </p>
      </section>
    </div>
  );
}
