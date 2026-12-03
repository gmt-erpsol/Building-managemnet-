/** Platform-wide appearance. The platform owner edits it (System Administration → Appearance); everyone sees it, including the sign-in page.
 *  Only colours that differ from the standard are stored. They are applied as CSS variables on top of the standard theme (index.css). */
export type Mode = "light" | "dark";
export type Colors = Record<string, string>;
export type AppearanceConfig = { preset?: string; light?: Colors; dark?: Colors };

export const MODE_THEME: Record<Mode, string> = { light: "white_light", dark: "blue_dark" };   // theme keys are kept so saved user preferences keep working

/** key, label, hint. `optional` colours fall back to the page background when empty. */
export const COLOR_FIELDS: { group: string; items: { k: string; label: string; hint?: string; optional?: boolean }[] }[] = [
  { group: "Page", items: [
    { k: "bg", label: "Page background" }, { k: "surface", label: "Cards & panels" },
    { k: "text", label: "Text" }, { k: "muted", label: "Secondary text" }] },
  { group: "Brand", items: [
    { k: "primary", label: "Main colour", hint: "Buttons, links, charts" }, { k: "accent", label: "Accent", hint: "Small highlights" }] },
  { group: "Sidebar", items: [
    { k: "side_bg", label: "Sidebar background" }, { k: "side_text", label: "Sidebar text" }, { k: "side_active", label: "Active menu item" }] },
  { group: "Top bar & footer", items: [
    { k: "head_bg", label: "Top bar background", optional: true, hint: "Empty = same as page" },
    { k: "foot_bg", label: "Footer background", optional: true, hint: "Empty = same as page" },
    { k: "foot_text", label: "Footer text" }] },
];

export const DEFAULTS: Record<Mode, Colors> = {
  light: { bg: "#f5f6f4", surface: "#ffffff", text: "#263238", muted: "#5e6b64", primary: "#247c72", accent: "#8a6a2f",
    side_bg: "#173b3a", side_text: "#e6eeec", side_active: "#d9b56f", head_bg: "", foot_bg: "", foot_text: "#5e6b64" },
  dark: { bg: "#14181a", surface: "#1b2124", text: "#e8ecea", muted: "#9aa6a1", primary: "#3aa597", accent: "#d4b06a",
    side_bg: "#173b3a", side_text: "#e6eeec", side_active: "#d9b56f", head_bg: "", foot_bg: "", foot_text: "#9aa6a1" },
};

export const PRESETS: { name: string; note: string; light: Colors; dark: Colors }[] = [
  { name: "Platinum & Deep Teal", note: "The standard look", light: {}, dark: {} },
  { name: "Midnight Blue", note: "Navy sidebar, cobalt actions",
    light: { bg: "#f3f5f9", surface: "#ffffff", text: "#1c2433", muted: "#566379", primary: "#2f5fd0", accent: "#a9741b", side_bg: "#14213d", side_text: "#e7ecf6", side_active: "#f0b84f", foot_text: "#566379" },
    dark: { bg: "#0e1320", surface: "#151c2e", text: "#e6ebf5", muted: "#93a0b8", primary: "#5b8cff", accent: "#e0b25a", side_bg: "#0a1020", side_text: "#e6ebf5", side_active: "#e0b25a", foot_text: "#93a0b8" } },
  { name: "Forest & Brass", note: "Deep green with brass details",
    light: { bg: "#f4f5f0", surface: "#ffffff", text: "#1f2a24", muted: "#566559", primary: "#2f6b3f", accent: "#8f6f22", side_bg: "#1d3b2a", side_text: "#e8efe8", side_active: "#d8b45f", foot_text: "#566559" },
    dark: { bg: "#121713", surface: "#1a211c", text: "#e7eee8", muted: "#98a79c", primary: "#4fae6b", accent: "#d8b45f", side_bg: "#14261b", side_text: "#e7eee8", side_active: "#d8b45f", foot_text: "#98a79c" } },
  { name: "Slate & Copper", note: "Graphite sidebar, copper actions",
    light: { bg: "#f5f5f6", surface: "#ffffff", text: "#25272b", muted: "#5f636a", primary: "#b04a22", accent: "#7a5a2c", side_bg: "#2b2f36", side_text: "#e9eaec", side_active: "#e39a6b", foot_text: "#5f636a" },
    dark: { bg: "#141517", surface: "#1c1e21", text: "#ebecee", muted: "#9a9ea6", primary: "#e0763f", accent: "#e39a6b", side_bg: "#1f2227", side_text: "#ebecee", side_active: "#e39a6b", foot_text: "#9a9ea6" } },
  { name: "Paper (light sidebar)", note: "Bright, airy, white sidebar",
    light: { bg: "#f7f7f5", surface: "#ffffff", text: "#222a2d", muted: "#5d6669", primary: "#1f6f78", accent: "#8f6c25", side_bg: "#ffffff", side_text: "#2a3338", side_active: "#1f6f78", head_bg: "#ffffff", foot_bg: "#ffffff", foot_text: "#5d6669" },
    dark: { side_bg: "#1b2124", side_text: "#e8ecea", side_active: "#3aa597", head_bg: "#1b2124", foot_bg: "#1b2124" } },
];

const HEX = /^#[0-9a-f]{6}$/i;
export const isHex = (v: any) => typeof v === "string" && HEX.test(v);

function lum(hex: string) {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4)));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}
export function contrast(a: string, b: string) {
  if (!isHex(a) || !isHex(b)) return 21;
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}
/** readable text colour on top of a background colour */
export const onColor = (bg: string) => (contrast(bg, "#ffffff") >= contrast(bg, "#0b1a19") ? "#ffffff" : "#0b1a19");

/** Full colour set of a mode: standard + overrides */
export const full = (mode: Mode, over?: Colors): Colors => ({ ...DEFAULTS[mode], ...Object.fromEntries(Object.entries(over || {}).filter(([, v]) => isHex(v))) });
/** Only what differs from the standard (this is what is stored) */
export const diff = (mode: Mode, c: Colors): Colors => Object.fromEntries(Object.entries(c).filter(([k, v]) => isHex(v) && v.toLowerCase() !== (DEFAULTS[mode][k] || "").toLowerCase()));

function rules(mode: Mode, o: Colors) {
  const v: string[] = [];
  const set = (n: string, x: string) => v.push(`${n}:${x}`);
  const c = (k: string) => (isHex(o[k]) ? o[k] : "");
  if (c("bg")) set("--c-bg", c("bg"));
  if (c("surface")) { set("--c-surface", c("surface")); set("--c-surface2", `color-mix(in srgb, ${c("surface")} 92%, ${c("text") || DEFAULTS[mode].text} 8%)`); }
  if (c("text")) { set("--c-fg", c("text")); set("--c-line", `color-mix(in srgb, ${c("text")} 14%, transparent)`); }
  if (c("muted")) set("--c-muted", c("muted"));
  if (c("primary")) { set("--c-primary", c("primary")); set("--c-primary-fg", onColor(c("primary"))); set("--chart-1", c("primary")); }
  if (c("accent")) { set("--c-accent", c("accent")); set("--champagne", c("accent")); set("--chart-2", c("accent")); }
  if (c("side_bg")) set("--side-bg", c("side_bg"));
  if (c("side_text")) set("--side-fg", c("side_text"));
  if (c("side_bg") || c("side_text")) set("--side-muted", `color-mix(in srgb, ${c("side_text") || DEFAULTS[mode].side_text} 66%, ${c("side_bg") || DEFAULTS[mode].side_bg})`);
  if (c("side_active")) { set("--side-active", c("side_active")); set("--side-active-fg", onColor(c("side_active"))); }
  if (c("head_bg")) { set("--head-bg", c("head_bg")); set("--head-line", "var(--c-line)"); }
  if (c("foot_bg")) { set("--foot-bg", c("foot_bg")); set("--foot-line", "var(--c-line)"); }
  if (c("foot_text")) set("--foot-fg", c("foot_text"));
  return v.length ? `:root:root[data-theme="${MODE_THEME[mode]}"]{${v.join(";")}}` : "";
}

export function buildCss(cfg: AppearanceConfig | null | undefined) {
  if (!cfg) return "";
  return [rules("light", cfg.light || {}), rules("dark", cfg.dark || {})].filter(Boolean).join("\n");
}

export function applyAppearance(cfg: AppearanceConfig | null | undefined) {
  let el = document.getElementById("tv-appearance") as HTMLStyleElement | null;
  if (!el) { el = document.createElement("style"); el.id = "tv-appearance"; document.head.appendChild(el); }
  el.textContent = buildCss(cfg);
}

/** `company` = the company whose look to show (its own colours laid over the common look). */
export async function fetchAppearance(company?: string | number | null): Promise<AppearanceConfig | null> {
  try {
    const r = await fetch("/api/v1/platform/appearance/" + (company ? `?company=${company}` : ""));
    if (!r.ok) return null;
    const d = JSON.parse(await r.text());
    return d?.config || null;
  } catch { return null; }
}
