import type { ColorRole, FontKey, Look, Theme } from "./api";

/** Each theme's colors by role, mirrored from the backend's deck.PALETTES (the .pptx export
 * uses those): background, text, muted text, accent, second accent. */
export const PALETTES: Record<Theme, Record<ColorRole, string>> = {
  dark: { bg: "0A0612", ink: "F5F0FF", muted: "B9ABDB", accent: "FF2E97", accent2: "22E4FF" },
  light: { bg: "FFFFFF", ink: "170C2B", muted: "5B4D78", accent: "C2006A", accent2: "006A80" },
  paper: { bg: "F7F3EA", ink: "2B2118", muted: "6B5B4B", accent: "B4441E", accent2: "2F6B5E" },
  ocean: { bg: "0B1D33", ink: "EAF2FB", muted: "9DB4CC", accent: "4FC3F7", accent2: "FFB547" },
  forest: { bg: "12261C", ink: "EEF5EC", muted: "A7C0A9", accent: "8FD16A", accent2: "F2C14E" },
  mono: { bg: "FFFFFF", ink: "111111", muted: "555555", accent: "111111", accent2: "666666" },
};

export const THEME_NAMES: Record<Theme, string> = {
  dark: "Dark",
  light: "Light",
  paper: "Paper",
  ocean: "Ocean",
  forest: "Forest",
  mono: "Mono",
};

export const ROLE_NAMES: Record<ColorRole, string> = {
  bg: "Background",
  ink: "Text",
  muted: "Muted text",
  accent: "Accent",
  accent2: "Accent 2",
};

/** The fonts a deck can use: how the browser draws each, and its PowerPoint name. All but
 * Amy's own font are standard Office fonts, so the export looks the same. */
export const FONTS: Record<FontKey, { label: string; stack: string; pptx: string }> = {
  amy: { label: "Amy (Chakra Petch)", stack: '"Chakra Petch", system-ui, sans-serif', pptx: "Arial" },
  arial: { label: "Arial", stack: 'Arial, "Helvetica Neue", Helvetica, "Liberation Sans", sans-serif', pptx: "Arial" },
  calibri: { label: "Calibri", stack: 'Calibri, Carlito, "Segoe UI", sans-serif', pptx: "Calibri" },
  verdana: { label: "Verdana", stack: 'Verdana, "DejaVu Sans", sans-serif', pptx: "Verdana" },
  trebuchet: { label: "Trebuchet MS", stack: '"Trebuchet MS", "Segoe UI", sans-serif', pptx: "Trebuchet MS" },
  georgia: { label: "Georgia", stack: 'Georgia, Gelasio, "Times New Roman", serif', pptx: "Georgia" },
  times: { label: "Times New Roman", stack: '"Times New Roman", Times, "Liberation Serif", serif', pptx: "Times New Roman" },
  courier: { label: "Courier New", stack: '"Courier New", Courier, "Liberation Mono", monospace', pptx: "Courier New" },
};

/** A deck's colors by role (hex without #): its theme's, then its own. */
export function colorsOf(look: Look): Record<ColorRole, string> {
  return { ...(PALETTES[look.theme] ?? PALETTES.dark), ...(look.style?.colors ?? {}) };
}

/** The CSS variables a slide draws with. */
export function lookVars(look: Look): React.CSSProperties {
  const c = colorsOf(look);
  const vars: Record<string, string> = {
    "--s-bg": `#${c.bg}`,
    "--s-ink": `#${c.ink}`,
    "--s-muted": `#${c.muted}`,
    "--s-accent": `#${c.accent}`,
    "--s-accent2": `#${c.accent2}`,
    "--s-line": `color-mix(in srgb, #${c.ink} 25%, transparent)`,
    "--s-font-heading": FONTS[look.style?.heading_font ?? "amy"].stack,
    "--s-font-body": FONTS[look.style?.body_font ?? "amy"].stack,
  };
  return vars as React.CSSProperties;
}

/** WCAG contrast ratio of two hex colors. */
export function contrast(a: string, b: string): number {
  const lum = (h: string) => {
    const ch = (i: number) => {
      const c = parseInt(h.slice(i, i + 2), 16) / 255;
      return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    };
    return 0.2126 * ch(0) + 0.7152 * ch(2) + 0.0722 * ch(4);
  };
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}
