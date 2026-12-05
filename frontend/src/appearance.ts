/** Platform-wide appearance. The platform owner edits it (System Administration → Appearance); everyone sees it, including the sign-in page.
 *  Only colours that differ from the standard are stored. They are applied as CSS variables on top of the standard theme (index.css). */
export type Mode = "light" | "dark";
export type Colors = Record<string, string>;
export type StyleCfg = { intensity?: number; weight?: string; font?: string; size?: string; side_alpha?: number; side_blur?: number; side_shape?: string; card_alpha?: number; label_alpha?: number };
export type AppearanceConfig = { preset?: string; light?: Colors; dark?: Colors; style?: StyleCfg };

/** Text and colour strength. Only what differs from these standards is stored. */
export const STYLE_DEFAULT = { intensity: 100, weight: "normal", font: "standard", size: "normal", side_alpha: 0, side_blur: 18, side_shape: "classic", card_alpha: 0, label_alpha: 85 };
/** Sidebar shape: the floating glass panel or the classic bar (default) flush with the window. */
export const SIDE_SHAPES: [string, string][] = [["floating", "Floating glass panel"], ["classic", "Classic full-height bar"]];
export const WEIGHTS: [string, string, number][] = [["normal", "Normal", 400], ["medium", "Medium", 500], ["bold", "Bold", 600]];
export const SIZES: [string, string, number][] = [["small", "Small", 0.92], ["normal", "Normal", 1], ["large", "Large", 1.12]];
/** Safe font stacks that every computer already has (nothing is downloaded), each with fall-backs that show Ethiopic letters. */
const ETH = '"Noto Sans Ethiopic", "Nyala", "Abyssinica SIL"';
export const FONTS: { key: string; label: string; stack: string; display?: string }[] = [
  { key: "standard", label: "Standard (clean sans, serif titles)", stack: "" },
  { key: "clean", label: "Clean sans", stack: `"Segoe UI Variable", "Segoe UI", system-ui, Roboto, "Helvetica Neue", Arial, ${ETH}, sans-serif` },
  { key: "humanist", label: "Friendly humanist", stack: `"Gill Sans", "Gill Sans MT", Calibri, "Trebuchet MS", ${ETH}, sans-serif` },
  { key: "rounded", label: "Soft and rounded", stack: `"Trebuchet MS", "Varela Round", Verdana, ${ETH}, sans-serif` },
  { key: "serif", label: "Classic serif", stack: `Georgia, "Iowan Old Style", "Times New Roman", "Noto Serif Ethiopic", ${ETH}, serif` },
  { key: "mono", label: "Typewriter (monospace)", stack: `ui-monospace, "Cascadia Mono", Consolas, "Courier New", ${ETH}, monospace` },
];
export const styleOf = (s?: StyleCfg) => ({ ...STYLE_DEFAULT, ...(s || {}) });
/** Only the settings that differ from the standard (what is stored) */
export const styleDiff = (s?: StyleCfg): StyleCfg => Object.fromEntries(Object.entries(styleOf(s)).filter(([k, v]) => v !== (STYLE_DEFAULT as any)[k]));

/** Colour intensity: 100 = as chosen, less = calmer (greyer), more = bolder (more saturated). Greys stay grey. */
export function strength(hex: string, pct: number) {
  if (!isHex(hex) || !pct || pct === 100) return hex;
  const n = parseInt(hex.slice(1), 16), r = ((n >> 16) & 255) / 255, g = ((n >> 8) & 255) / 255, b = (n & 255) / 255;
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2, d = mx - mn;
  if (d === 0) return hex;
  let h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; h *= 60; if (h < 0) h += 360;
  const sat = Math.max(0, Math.min(1, (d / (1 - Math.abs(2 * l - 1))) * (pct / 100)));
  const c = (1 - Math.abs(2 * l - 1)) * sat, x = c * (1 - Math.abs(((h / 60) % 2) - 1)), m = l - c / 2;
  const [R, G, B] = h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0] : h < 180 ? [0, c, x] : h < 240 ? [0, x, c] : h < 300 ? [x, 0, c] : [c, 0, x];
  return "#" + [R, G, B].map((v) => Math.round((v + m) * 255).toString(16).padStart(2, "0")).join("");
}
export const strengthAll = (c: Colors, pct: number): Colors => Object.fromEntries(Object.entries(c).map(([k, v]) => [k, strength(v, pct)]));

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

function styleRules(st: ReturnType<typeof styleOf>) {
  const v: string[] = [];
  const f = FONTS.find((x) => x.key === st.font);
  if (f?.stack) { v.push(`--font-sans:${f.stack}`, `--font-display:${f.stack}`); }
  const w = WEIGHTS.find((x) => x[0] === st.weight);
  if (w && w[2] !== 400) v.push(`--text-weight:${w[2]}`);
  const z = SIZES.find((x) => x[0] === st.size);
  if (z && z[2] !== 1) v.push(`--text-base:${(14 * z[2]).toFixed(1)}px`, `--text-sm:${(13 * z[2]).toFixed(1)}px`, `--text-xs:${(11 * z[2]).toFixed(1)}px`);
  if (st.side_alpha > 0) v.push(`--side-op:${100 - Math.min(90, st.side_alpha)}`, `--side-blur:${st.side_blur}px`);     // transparent sidebar: the page and the glows show through
  if (st.label_alpha !== 85) v.push(`--label-op:${Math.max(40, Math.min(100, st.label_alpha))}`);                    // strength of the menu label text
  if (st.card_alpha > 0) v.push(`--card-op:${100 - Math.min(60, st.card_alpha)}`, `--card-blur:${Math.max(6, Math.round(st.side_blur / 2))}px`);
  const classic = st.side_shape === "floating" ? ".side-wrap{padding:10px 0 10px 10px!important}.shell-side{border-radius:20px!important;border-width:1px!important;box-shadow:0 28px 60px -28px rgba(0,0,0,.6),inset 0 1px 0 rgba(255,255,255,.12)!important}" : "";
  const html = z && z[2] !== 1 ? `html{font-size:${Math.round(z[2] * 100)}%}` : "";
  return (v.length ? `:root:root{${v.join(";")}}` : "") + (classic ? "\n" + classic : "") + (html ? "\n" + html : "");
}

export function buildCss(cfg: AppearanceConfig | null | undefined) {
  if (!cfg) return "";
  const st = styleOf(cfg.style);
  const col = (m: Mode) => (st.intensity !== 100 ? strengthAll(full(m, cfg[m]), st.intensity) : cfg[m] || {});   // a changed intensity needs every colour, not only the changed ones
  return [rules("light", col("light")), rules("dark", col("dark")), styleRules(st)].filter(Boolean).join("\n");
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
