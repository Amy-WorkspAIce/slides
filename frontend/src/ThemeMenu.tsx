import { useRef } from "react";
import { Icon } from "@amy-workspaice/suite/icons";
import { THEMES, type ColorRole, type DeckStyle, type FontKey, type Look } from "./api";
import { FONTS, PALETTES, ROLE_NAMES, THEME_NAMES, colorsOf, contrast } from "./look";

const ROLES: ColorRole[] = ["bg", "ink", "muted", "accent", "accent2"];

/** Text below this contrast with the background is hard to read (WCAG AA for body text). */
const READABLE = 4.5;

/**
 * The deck's look: a theme, then any of its colors changed, and heading and body fonts.
 * Fonts other than Amy's are standard Office fonts, so PowerPoint shows them the same.
 */
export function ThemeMenu({ look, onChange }: { look: Look; onChange: (next: Partial<Look>, key?: string) => void }) {
  const ref = useRef<HTMLDetailsElement>(null);
  const style = look.style ?? {};
  const colors = colorsOf(look);
  const setStyle = (next: DeckStyle, key?: string) => {
    const clean: DeckStyle = { ...next };
    if (clean.colors && !Object.keys(clean.colors).length) delete clean.colors;
    if (!clean.heading_font || clean.heading_font === "amy") delete clean.heading_font;
    if (!clean.body_font || clean.body_font === "amy") delete clean.body_font;
    onChange({ style: Object.keys(clean).length ? clean : undefined }, key);
  };
  const setColor = (role: ColorRole, hex: string | null) => {
    const next = { ...(style.colors ?? {}) };
    if (hex === null || hex.toUpperCase() === PALETTES[look.theme][role]) delete next[role];
    else next[role] = hex.toUpperCase();
    setStyle({ ...style, colors: next }, hex === null ? undefined : `color-${role}`);
  };
  const warnings = [
    contrast(colors.ink, colors.bg) < READABLE && "Text and background are too close to read easily.",
    contrast(colors.muted, colors.bg) < 3 && "Muted text is hard to see on the background.",
  ].filter(Boolean);
  return (
    <details className="menu" ref={ref}>
      <summary className="button secondary" title="Theme, colors and fonts">
        <Icon name="palette" /> {THEME_NAMES[look.theme]}
        {style.colors || style.heading_font || style.body_font ? " (custom)" : ""}
      </summary>
      <div className="menu-items theme-menu">
        <div>
          <div className="menu-label">Theme</div>
          <div className="theme-swatches">
            {THEMES.map((t) => {
              const p = PALETTES[t];
              return (
                <button key={t} className={`theme-swatch ${look.theme === t ? "active" : ""}`} aria-pressed={look.theme === t} onClick={() => onChange({ theme: t })}>
                  <span className="chip" style={{ background: `#${p.bg}` }}>
                    <i style={{ background: `#${p.ink}` }} />
                    <i style={{ background: `#${p.accent}` }} />
                    <i style={{ background: `#${p.accent2}` }} />
                  </span>
                  {THEME_NAMES[t]}
                </button>
              );
            })}
          </div>
        </div>
        <div>
          <div className="menu-label">Colors</div>
          {ROLES.map((role) => (
            <label key={role} className="color-row">
              <span>{ROLE_NAMES[role]}</span>
              <input type="color" value={`#${colors[role]}`} onChange={(e) => setColor(role, e.target.value.slice(1))} />
              <button className="link small" disabled={!style.colors?.[role]} onClick={() => setColor(role, null)} title="Use the theme's color">
                Reset
              </button>
            </label>
          ))}
          {warnings.map((w) => (
            <p key={String(w)} className="warn-text" role="status">
              {w}
            </p>
          ))}
        </div>
        <div>
          <div className="menu-label">Fonts</div>
          {(["heading_font", "body_font"] as const).map((key) => (
            <label key={key} className="font-row">
              <span>{key === "heading_font" ? "Headings" : "Body text"}</span>
              <select value={style[key] ?? "amy"} onChange={(e) => setStyle({ ...style, [key]: e.target.value as FontKey })}>
                {(Object.keys(FONTS) as FontKey[]).map((f) => (
                  <option key={f} value={f} style={{ fontFamily: FONTS[f].stack }}>
                    {FONTS[f].label}
                  </option>
                ))}
              </select>
            </label>
          ))}
          {(style.heading_font ?? "amy") === "amy" || (style.body_font ?? "amy") === "amy" ? (
            <p className="muted small">Amy's font shows as Arial in PowerPoint; the others look the same there.</p>
          ) : null}
        </div>
      </div>
    </details>
  );
}
