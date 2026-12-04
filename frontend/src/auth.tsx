import { Fragment, createContext, useContext, useEffect, useState, ReactNode } from "react";
import { api, clearTokens, getToken, login as loginRequest } from "./api";
import { activateLang, onLangLoaded, translate } from "./i18n";
import { AppearanceConfig, applyAppearance, fetchAppearance } from "./appearance";

const cachedAppearance = (): AppearanceConfig | null => { try { return JSON.parse(localStorage.getItem("tv_appearance") || "null"); } catch { return null; } };
applyAppearance(cachedAppearance());       // no flash of the standard colours while the saved look loads

type Ctx = any;
const C = createContext<Ctx>(null);
export const useApp = () => useContext(C);

function resolveTheme(theme: string) {
  if (theme === "system") return window.matchMedia("(prefers-color-scheme: dark)").matches ? "blue_dark" : "white_light";
  return theme;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<any>(null);
  const [ready, setReady] = useState(false);
  const [lang, setLangState] = useState(localStorage.getItem("tv_lang") || "en");
  const [theme, setThemeState] = useState(localStorage.getItem("tv_theme") || "system");
  const [appearance, setAppearance] = useState<AppearanceConfig | null>(cachedAppearance());
  const reloadAppearance = async (company?: string | number | null) => {
    const c = await fetchAppearance(company === undefined ? (user?.organization || localStorage.getItem("tv_company")) : company);
    setAppearance(c); applyAppearance(c);
    try { c ? localStorage.setItem("tv_appearance", JSON.stringify(c)) : localStorage.removeItem("tv_appearance"); } catch { /* private mode */ }
  };
  useEffect(() => { reloadAppearance(); }, [user?.organization, user?.acting_company]);  // eslint-disable-line   (each company gets its own look)

  useEffect(() => {
    const apply = () => (document.documentElement.dataset.theme = resolveTheme(theme));
    apply();
    if (theme === "system") {
      const mq = window.matchMedia("(prefers-color-scheme: dark)");
      mq.addEventListener("change", apply);
      return () => mq.removeEventListener("change", apply);
    }
  }, [theme]);
  const [langTick, setLangTick] = useState(0);
  useEffect(() => { document.documentElement.lang = lang; }, [lang]);
  // load the sentence file for the chosen language, then redraw every screen in it
  useEffect(() => { const off = onLangLoaded(() => setLangTick((n) => n + 1)); activateLang(lang); return off; }, [lang]);
  // company brand colour (System Administration → Settings)
  const brand = user?.settings?.["brand.primary_color"];
  useEffect(() => {
    const r = document.documentElement.style;
    if (brand) { r.setProperty("--c-primary", brand); r.setProperty("--c-accent", brand); } else { r.removeProperty("--c-primary"); r.removeProperty("--c-accent"); }
  }, [brand]);
  // automatic sign-out after a period of no activity (0 = off)
  const idle = Number(user?.settings?.["security.idle_timeout_minutes"] || 0);
  useEffect(() => {
    if (!user || !idle) return;
    let last = Date.now();
    const bump = () => { last = Date.now(); };
    const evs = ["mousemove", "keydown", "click", "scroll", "touchstart"];
    evs.forEach((e) => window.addEventListener(e, bump, { passive: true }));
    const iv = setInterval(() => { if (Date.now() - last > idle * 60000) { clearTokens(); setUser(null); } }, 15000);
    return () => { evs.forEach((e) => window.removeEventListener(e, bump)); clearInterval(iv); };
  }, [user, idle]);

  const hydrate = (me: any) => {
    setUser(me);
    if (me.language) { setLangState(me.language); localStorage.setItem("tv_lang", me.language); }
    if (me.theme) { setThemeState(me.theme); localStorage.setItem("tv_theme", me.theme); }
  };

  useEffect(() => {
    if (!getToken()) { setReady(true); return; }
    api("/me/").then(hydrate).catch(() => clearTokens()).finally(() => setReady(true));
  }, []);

  const login = async (u: string, p: string) => { await loginRequest(u, p); hydrate(await api("/me/")); };
  const logout = () => { clearTokens(); setUser(null); };
  const setLang = (l: string) => {
    setLangState(l); localStorage.setItem("tv_lang", l);
    if (user) api("/me/", { method: "PATCH", body: { language: l } }).catch(() => {});
  };
  const setTheme = (th: string) => {
    setThemeState(th); localStorage.setItem("tv_theme", th);
    if (user) api("/me/", { method: "PATCH", body: { theme: th } }).catch(() => {});
  };
  const t = (key: string) => translate(lang, key);
  const has = (m: string) => !!user?.modules?.includes(m) && user?.access?.[m] !== "none" && !user?.no_read?.includes(m);

  return <C.Provider value={{ user, ready, lang, theme, login, logout, setLang, setTheme, t, has, appearance, reloadAppearance }}><Fragment key={langTick}>{children}</Fragment></C.Provider>;
}
