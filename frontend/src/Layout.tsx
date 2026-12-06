import { useEffect, useMemo, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { LayoutDashboard, Building2, Layers, DoorOpen, BookOpen, ListTree, Scale, TrendingUp, FileSpreadsheet,
  Users, FileSignature, Receipt, Wallet, Clock, ConciergeBell, CalendarCheck, BedDouble, SprayCan, UserRound, BarChart3, Settings as Cog, Network, UserCog, Landmark, Gauge, Wrench, HardHat, Truck, Package, ShoppingCart, FileText, AlertTriangle, MessageSquare, KeyRound,
  Type as TextSize, Menu, LogOut, ShieldCheck, Search, ChevronsLeft, ChevronsRight, ChevronDown, ChevronRight, Sun, Moon, Monitor, Languages, LayoutGrid, CornerDownLeft, Bell, Plus, Building, Settings2, Briefcase, BedDouble as Bed, Wrench as Wr, Hammer, ClipboardList, Utensils, Palette as PaletteIcon, ArrowLeftRight, Crown, UserCheck, Home, CalendarDays } from "lucide-react";
import { FooterBar, ReadOnlyCtx, ToastHost, useLoad } from "./ui";
import Atmosphere from "./Atmosphere";
import { api, fetchAll, setCompany, stopImpersonation } from "./api";
import { useScope } from "./scope";
import { useApp } from "./auth";
import { LANGS, tr } from "./i18n";

export const Logo = ({ compact }: { compact?: boolean }) => (
  <div className="flex items-center gap-2.5">
    <svg height="30" viewBox="70 55 430 250" aria-label={tr("Triple Vox")} role="img" style={{ width: 52, flex: "none" }}>
<path d="M95 68H182C228 70 252 100 250 140L218 290H128L170 172C158 146 120 138 80 136C78 100 84 74 95 68Z" fill="#1b7fd0"/>
<path d="M190 68L358 65L344 130H258C238 110 214 92 190 68Z" fill="#22b24c"/>
<path d="M232 148H268L282 232L298 148H316L292 290H262Z" fill="currentColor"/>
<path fillRule="evenodd" d="M356 143a74 74 0 1 0 .1 0ZM356 183a34 34 0 1 1-.1 0Z" fill="currentColor"/>
<path d="M404 146H440L455 190L470 146H486L462 215L488 290H450L433 248L416 290H382L418 216Z" fill="currentColor"/>
    </svg>
    {!compact && <div className="leading-tight">
      <div className="text-[9px] text-muted uppercase tracking-wider">{tr("Property & Hospitality")}</div>
    </div>}
  </div>
);

type Item = { to: string; label: string; icon: any; module: string };
try { localStorage.removeItem("tv_nav_opened"); } catch { /* menu groups are no longer remembered between visits: they always start closed */ }

export function ThemeSwitch({ theme, setTheme, t }: { theme: string; setTheme: (x: string) => void; t: (k: string) => string }) {
  const opts: [string, any][] = [["blue_dark", Moon], ["white_light", Sun], ["system", Monitor]];
  const idx = Math.max(0, opts.findIndex(([k]) => k === theme));
  return (
    <div role="radiogroup" aria-label={t("common.theme")} className="relative flex items-center rounded-full pill p-0.5">
      <span aria-hidden className="absolute top-0.5 bottom-0.5 w-7 rounded-full bg-primary/20 border border-primary/40 transition-transform duration-300" style={{ transform: `translateX(${idx * 28}px)`, transitionTimingFunction: "var(--ease)" }} />
      {opts.map(([k, I]) => (
        <button key={k} role="radio" aria-checked={theme === k} title={t("theme." + k)} aria-label={t("theme." + k)} onClick={() => setTheme(k)}
          className={`relative z-10 w-7 h-7 grid place-items-center rounded-full transition-colors ${theme === k ? "text-primary" : "text-muted hover:text-fg"}`}>
          <I size={14} className={theme === k ? "rotate-0" : ""} /></button>))}
    </div>);
}

function Palette({ items, onClose }: { items: Item[]; onClose: () => void }) {
  const { t } = useApp();
  const [q, setQ] = useState(""); const [sel, setSel] = useState(0); const nav = useNavigate();
  const list = items.filter((i) => i.label.toLowerCase().includes(q.trim().toLowerCase())).slice(0, 12);
  const go = (it?: Item) => { if (it) { nav(it.to); onClose(); } };
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center pt-[12vh] px-4 bg-black/55 backdrop-blur-[3px] backdrop-in" onMouseDown={onClose}>
      <div role="dialog" aria-modal="true" aria-label={tr("Go to page")} onMouseDown={(e) => e.stopPropagation()} className="w-full max-w-lg glass rounded-2xl card-shadow overflow-hidden modal-in">
        <div className="flex items-center gap-2 px-4 border-b border-line"><Search size={16} className="text-muted" />
          <input autoFocus value={q} onChange={(e) => { setQ(e.target.value); setSel(0); }} placeholder={t("shell.goto")} aria-label={tr("Go to a page")}
            onKeyDown={(e) => { if (e.key === "Escape") onClose(); if (e.key === "ArrowDown") { e.preventDefault(); setSel((x) => Math.min(list.length - 1, x + 1)); } if (e.key === "ArrowUp") { e.preventDefault(); setSel((x) => Math.max(0, x - 1)); } if (e.key === "Enter") go(list[sel]); }}
            className="flex-1 bg-transparent py-3.5 outline-none text-sm" /></div>
        <ul className="max-h-80 overflow-auto p-1.5" role="listbox">
          {list.map((it, i) => (<li key={it.to} role="option" aria-selected={i === sel}><button onMouseEnter={() => setSel(i)} onClick={() => go(it)}
            className={`w-full flex items-center gap-3 px-3 py-2 rounded-lg text-sm text-left ${i === sel ? "bg-primary/15 text-primary" : ""}`}><it.icon size={16} />{tr(it.label)}
            {i === sel && <CornerDownLeft size={14} className="ml-auto opacity-60" />}</button></li>))}
          {!list.length && <li className="px-3 py-6 text-center text-sm text-muted">{tr("Nothing matches “{0}”.", q)}</li>}
        </ul></div></div>);
}

const SEV: Record<string, string> = { high: "text-danger", medium: "text-warning", low: "text-muted", info: "text-primary" };

function Bell_({ nav, side }: { nav: (to: string) => void; side?: boolean }) {
  const { t, has } = useApp();
  const [open, setOpen] = useState(false); const ref = useRef<HTMLDivElement>(null);
  const n = useLoad(() => api("/notifications/"), []);
  const [seen, setSeen] = useState<Record<string, number>>(() => { try { return JSON.parse(localStorage.getItem("tv_notif_seen") || "{}"); } catch { return {}; } });
  useEffect(() => { const t = setInterval(() => { if (!document.hidden) n.reload(); }, 120000); return () => clearInterval(t); }, []);  // eslint-disable-line
  useEffect(() => { const c = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); }; document.addEventListener("mousedown", c); return () => document.removeEventListener("mousedown", c); }, []);
  const items: any[] = n.data?.items || [];
  const unread = items.filter((i) => seen[i.id] !== i.count);
  const markAll = () => { const s = Object.fromEntries(items.map((i) => [i.id, i.count])); localStorage.setItem("tv_notif_seen", JSON.stringify(s)); setSeen(s); };
  return (
    <div className="relative" ref={ref}>
      <button onClick={() => { setOpen(!open); if (!open) n.reload(); }} aria-label={tr("Notifications{0}", unread.length ? `, ${unread.length} new` : "")} aria-haspopup="menu" aria-expanded={open}
        title={tr("Notifications{0}", "")} className={side ? "side-ico-btn relative" : "relative h-9 w-9 grid place-items-center rounded-xl hover:bg-surface2/60 transition"}><Bell size={side ? 17 : 18} />
        {unread.length > 0 && <span className="absolute -top-0.5 -right-0.5 min-w-4 h-4 px-1 rounded-full bg-danger text-white text-[10px] grid place-items-center pulse-dot">{tr(unread.length)}</span>}</button>
      {open && <div role="menu" className={`pop-in absolute w-80 glass rounded-xl card-shadow z-50 overflow-hidden text-fg ${side ? "side-pop left-full bottom-0 ml-3" : "right-0 mt-2"}`}>
        <div className="flex items-center justify-between px-4 py-3 border-b border-line"><b className="text-sm">{t("shell.notifications")}</b>
          {unread.length > 0 && <button onClick={markAll} className="text-xs text-primary hover:underline">{t("shell.allread")}</button>}</div>
        <div className="px-2 py-2 border-b border-line"><div className="px-2 pb-1 text-[11px] uppercase tracking-wide text-muted">{tr("Routine work")}</div>
          {([["/approvals", "Approvals", ShieldCheck, ""], ["/penalties", "Penalties", AlertTriangle, "billing"], ["/sms", "SMS messages", MessageSquare, "sms"], ["/portal-accounts", "Portal logins", KeyRound, "portals"]] as [string, string, any, string][])
            .filter((r) => !r[3] || has(r[3])).map(([to, label, Ic]) => <button key={to} role="menuitem" onClick={() => { nav(to); setOpen(false); }}
              className="w-full flex items-center gap-2.5 px-2 py-2 rounded-lg text-sm hover:bg-surface2 text-left"><Ic size={15} className="text-muted" />{tr(label)}</button>)}</div>
        <ul className="max-h-80 overflow-auto">{items.map((i) => (
          <li key={i.id}><button role="menuitem" onClick={() => { nav(i.to); setOpen(false); }} className="w-full text-left px-4 py-3 hover:bg-surface2 flex gap-3 items-start transition">
            <span className={`mt-1 w-2 h-2 rounded-full bg-current ${SEV[i.severity]} ${seen[i.id] === i.count ? "opacity-30" : ""}`} aria-hidden />
            <span className="flex-1 text-sm"><span className={seen[i.id] === i.count ? "text-muted" : "font-medium"}>{tr(i.title)}</span>
              <span className="block text-xs text-muted">{i.detail || ""}</span></span><b className="num text-sm">{tr(i.count)}</b></button></li>))}
          {!items.length && <li className="px-4 py-8 text-center text-sm text-muted">{n.loading ? tr("Loading…") : t("shell.caughtup")}</li>}</ul>
        <div className="px-4 py-2 text-[11px] text-muted border-t border-line">{tr("Alerts are calculated from your live data; they clear when the cause is fixed.")}</div></div>}
    </div>);
}

function LangMenu({ lang, setLang, label }: { lang: string; setLang: (l: string) => void; label: string }) {
  const [open, setOpen] = useState(false); const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { const c = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); }; document.addEventListener("mousedown", c); return () => document.removeEventListener("mousedown", c); }, []);
  return (<div className="relative" ref={ref}>
    <button onClick={() => setOpen(!open)} aria-haspopup="menu" aria-expanded={open} aria-label={tr(label)} title={tr(label)} className="pill rounded-xl h-9 px-2.5 flex items-center gap-1.5 text-sm">
      <Languages size={16} className="text-muted" /><span className="hidden xl:inline font-medium uppercase">{tr(lang)}</span></button>
    {open && <div role="menu" className="pop-in absolute right-0 mt-2 w-48 glass rounded-xl card-shadow p-1.5 z-50">{LANGS.map((l) => (
      <button key={l.code} role="menuitemradio" aria-checked={lang === l.code} onClick={() => { setLang(l.code); setOpen(false); }}
        className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-sm text-left hover:bg-surface2 ${lang === l.code ? "text-primary font-medium" : ""}`}>{tr(l.label)}{lang === l.code && <span aria-hidden>✓</span>}</button>))}</div>}
  </div>);
}

function QuickCreate({ has, nav }: { has: (m: string) => boolean; nav: (to: string) => void }) {
  const { t } = useApp();
  const [open, setOpen] = useState(false); const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { const c = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); }; document.addEventListener("mousedown", c); return () => document.removeEventListener("mousedown", c); }, []);
  const all: [string, string, any, string][] = [["billing", "Receive payment", Plus, "/payments?new=1"], ["leasing", "New tenant", Plus, "/tenants?new=1"], ["leasing", "New lease", Plus, "/leases?new=1"],
    ["maintenance", "New work order", Wr, "/maintenance?new=1"], ["hotel", "New reservation", Bed, "/hotel/reservations?new=1"], ["construction", "New project", Hammer, "/construction?new=1"],
    ["procurement", "New purchase order", Plus, "/procurement/orders?new=1"]];
  const items = all.filter(([m]) => has(m));
  if (!items.length) return null;
  return (
    <div className="relative" ref={ref}>
      <button onClick={() => setOpen(!open)} aria-haspopup="menu" aria-expanded={open} aria-label={tr("Create")} className="btn-primary text-primary-fg rounded-xl h-9 min-w-9 px-2.5 xl:px-3.5 text-sm font-medium flex items-center justify-center gap-1.5 active:scale-[.97] transition hover:brightness-110"><Plus size={15} /><span className="hidden xl:inline">{t("shell.create")}</span></button>
      {open && <div role="menu" className="pop-in absolute right-0 mt-2 w-56 glass rounded-xl card-shadow p-1.5 z-50">{items.map(([, l, I, to]) => (
        <button key={to} role="menuitem" onClick={() => { nav(to); setOpen(false); }} className="w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm hover:bg-surface2 text-left"><I size={15} className="text-primary" />{tr(l)}</button>))}</div>}
    </div>);
}

/** Live clock: re-renders every second (the minute is what matters; the seconds make the card feel alive). */
function useNow() { const [n, setN] = useState(new Date()); useEffect(() => { const id = setInterval(() => setN(new Date()), 1000); return () => clearInterval(id); }, []); return n; }

/** Brand card at the top of the sidebar: logo tile, name with a gradient, tagline and a gold accent line. */
function SideBrand({ collapsed }: { collapsed: boolean }) {
  return (
    <div className={`side-brand ${collapsed ? "is-mini" : ""}`}>
      <span className="side-logo-tile"><svg viewBox="70 55 430 250" aria-label={tr("Triple Vox")} role="img" className="side-logo-svg">
        <path d="M95 68H182C228 70 252 100 250 140L218 290H128L170 172C158 146 120 138 80 136C78 100 84 74 95 68Z" fill="#1b7fd0" /><path d="M190 68L358 65L344 130H258C238 110 214 92 190 68Z" fill="#22b24c" />
        <path d="M232 148H268L282 232L298 148H316L292 290H262Z" fill="currentColor" /><path fillRule="evenodd" d="M356 143a74 74 0 1 0 .1 0ZM356 183a34 34 0 1 1-.1 0Z" fill="currentColor" />
        <path d="M404 146H440L455 190L470 146H486L462 215L488 290H450L433 248L416 290H382L418 216Z" fill="currentColor" /></svg></span>
      {!collapsed && <div className="min-w-0 leading-none">
        <div className="side-name">{tr("Triple Vox")}</div>
        <div className="side-tag">{tr("Property & Hospitality")}</div>
        <div className="side-spark" aria-hidden><i /><i /><i /></div>
      </div>}
    </div>);
}

/** Who is signed in, and the quick icons, directly under the brand. */
function SideUser({ roomy, toggleRoomy, collapsed, user, theme, setTheme, go, logout, search, bell }: { collapsed: boolean; user: any; roomy?: boolean; toggleRoomy?: () => void; theme: string; setTheme: (t: string) => void; go: (to: string) => void; logout: () => void; search: () => void; bell: boolean }) {
  const name = `${user?.first_name || ""} ${user?.last_name || ""}`.trim() || user?.username || "";
  const role = user?.is_platform_owner ? tr("Platform owner") : (user?.role || "").replace(/_/g, " ");
  // two themes only: an "automatic" setting counts as whichever the computer is showing now
  const dark = theme === "blue_dark" || (theme !== "white_light" && typeof window !== "undefined" && !!window.matchMedia?.("(prefers-color-scheme: dark)").matches);
  const ThemeIco = dark ? Moon : Sun;
  const nextTheme = () => setTheme(dark ? "white_light" : "blue_dark");
  const themeLabel = dark ? tr("Dark") : tr("Light");
  const Btn = ({ ico: I, label, on, danger }: { ico: any; label: string; on: () => void; danger?: boolean }) => (
    <button onClick={on} aria-label={label} title={label} className={`side-ico-btn ${danger ? "is-danger" : ""}`}><I size={17} /></button>);
  const avatar = user?.organization_logo
    ? <img src={user.organization_logo} alt="" className="h-8 w-8 rounded-full object-contain bg-white" />
    : <span className="h-8 w-8 rounded-full grid place-items-center text-sm font-semibold side-avatar">{(name || "?")[0].toUpperCase()}</span>;
  if (collapsed) return (
    <div className="flex flex-col items-center gap-2 mt-2.5">
      <button onClick={() => go("/account")} aria-label={name} title={`${name} · ${role}`} className="side-avatar-wrap">{avatar}<i className="side-online" /></button>
      <div className="side-icons is-col"><Btn ico={Home} label={tr("Dashboard")} on={() => go("/")} /><Btn ico={Search} label={tr("Search pages")} on={search} /><Btn ico={ThemeIco} label={`${tr("Theme")}: ${themeLabel}`} on={nextTheme} />{bell && <Bell_ nav={go} side />}<Btn ico={LogOut} label={tr("Sign out")} on={logout} danger /></div>
    </div>);
  return (
    <div className="mt-2 space-y-2">
      <div className="flex items-center gap-2.5 px-1">
        <button onClick={() => go("/account")} className="side-avatar-wrap shrink-0" aria-label={tr("Account")}>{avatar}<i className="side-online" /></button>
        <div className="min-w-0 flex-1 leading-tight"><div className="text-[10.5px] text-muted">{tr("Hello,")}</div><div className="truncate text-[13px] font-bold" title={name}>{tr(name)}</div><div className="truncate text-[10.5px] side-role capitalize">{role}</div></div>
      </div>
      <div className="side-icons">
        <Btn ico={Home} label={tr("Dashboard")} on={() => go("/")} /><Btn ico={Search} label={tr("Search pages")} on={search} />
        <Btn ico={ThemeIco} label={`${tr("Theme")}: ${themeLabel}`} on={nextTheme} />{toggleRoomy && <Btn ico={TextSize} label={roomy ? tr("Compact labels") : tr("Large labels")} on={toggleRoomy} />}{bell && <Bell_ nav={go} side />}
        <Btn ico={LogOut} label={tr("Sign out")} on={logout} danger />
      </div>
    </div>);
}

/** Date and time for the top bar: time, short date and the Ethiopian date. */
function HeadClock({ lang }: { lang: string }) {
  const now = useNow();
  const loc = lang === "am" ? "am-ET" : lang === "om" ? "om-ET" : lang === "ti" ? "ti-ET" : lang === "so" ? "so-SO" : "en-GB";
  const safe = (f: () => string) => { try { return f(); } catch { return ""; } };
  const time = safe(() => now.toLocaleTimeString(loc, { hour: "2-digit", minute: "2-digit" })) || now.toTimeString().slice(0, 5);
  const date = safe(() => now.toLocaleDateString(loc, { weekday: "short", day: "numeric", month: "short", year: "numeric" })) || now.toDateString();
  const ec = safe(() => { const p = new Intl.DateTimeFormat(lang === "am" ? "am-ET-u-ca-ethiopic" : "en-u-ca-ethiopic", { day: "numeric", month: "long", year: "numeric" }).formatToParts(now).filter((x) => x.type !== "era");
    const g = (t: string) => p.find((x) => x.type === t)?.value || ""; return `${g("day")} ${g("month")} ${g("year")}`.trim(); });
  return (
    <div className="hidden md:flex items-center gap-2.5 pill rounded-xl h-9 px-3 text-xs shrink-0" title={`${date}${ec ? " · " + ec + " E.C." : ""}`}>
      <CalendarDays size={14} className="text-primary shrink-0" />
      <span className="num font-semibold text-sm">{time}</span>
      <span className="num text-muted hidden xl:inline">{date}</span>
      {ec && <span className="num text-muted hidden 2xl:inline">· {ec} <i className="not-italic opacity-70">E.C.</i></span>}
    </div>);
}

export default function Layout() {
  const { user, t, lang, setLang, theme, setTheme, logout, has } = useApp();
  const [collapsed, setCollapsed] = useState(localStorage.getItem("tv_nav_collapsed") === "1");
  const [roomy, setRoomy] = useState(localStorage.getItem("tv_nav_roomy") === "1");           // big labels for people who prefer them
  const toggleRoomy = () => setRoomy((r) => { localStorage.setItem("tv_nav_roomy", r ? "0" : "1"); return !r; });
  const [open, setOpen] = useState(false);
  const [opened, setOpened] = useState<Record<string, boolean>>({});
  const [pal, setPal] = useState(false); const [menu, setMenu] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const loc = useLocation(); const navigate = useNavigate(); const { buildingId, setBuildingId } = useScope();
  // the platform owner with no company open sees only the platform console (companies, administrators, appearance)
  const platformMode = !!user?.is_platform_owner && !user?.acting_company;
  const blds = useLoad(() => (platformMode ? Promise.resolve([]) : fetchAll("/buildings/")), [platformMode]);
  // a remembered building that no longer exists (new database, other company) must not silently hide every record
  useEffect(() => { if (buildingId && blds.data && !blds.data.some((b: any) => String(b.id) === buildingId)) setBuildingId(""); }, [blds.data, buildingId]);  // eslint-disable-line

  useEffect(() => {
    const k = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPal(true); } };
    const c = (e: MouseEvent) => { if (menuRef.current && !menuRef.current.contains(e.target as Node)) setMenu(false); };
    window.addEventListener("keydown", k); document.addEventListener("mousedown", c);
    return () => { window.removeEventListener("keydown", k); document.removeEventListener("mousedown", c); };
  }, []);
  useEffect(() => { setOpen(false); }, [loc.pathname]);
  const defaultOpen = (user?.settings?.["ui.sidebar_default"] || "collapsed") === "expanded";
  // accordion: opening a group closes every other group, so only one is expanded at a time
  const toggleGroup = (title: string, isOpen: boolean) => setOpened(() => {
    if (isOpen) return { [title]: false };
    const next: Record<string, boolean> = {};
    groups.forEach((g) => { if (g.title) next[g.title] = false; });
    next[title] = true;
    return next;
  });
  const toggleCollapsed = () => setCollapsed((c) => { localStorage.setItem("tv_nav_collapsed", c ? "0" : "1"); return !c; });

  const groups = useMemo(() => {
    const platform: { title: string; icon?: any; items: Item[] } = { title: tr("Platform"), icon: Crown, items: [
      { to: platformMode ? "/" : "/platform", label: tr("Platform home"), icon: Crown, module: "" },
      { to: "/companies", label: tr("Companies"), icon: Building2, module: "" },
      { to: "/users", label: tr("Company administrators"), icon: UserCog, module: "" },
      { to: "/appearance", label: tr("Appearance"), icon: PaletteIcon, module: "" },
      { to: "/account", label: tr("My account"), icon: KeyRound, module: "" }] };
    if (platformMode) return [platform];
    const g: { title: string; icon?: any; items: Item[] }[] = [
      { title: "", items: [{ to: "/", label: t("nav.dashboard"), icon: LayoutDashboard, module: "" }] },
      { title: t("nav.company"), icon: Building2, items: [
        ...(user?.role === "company_admin" ? [{ to: "/company", label: tr("Company profile"), icon: Building, module: "" }] : []),
        { to: "/portfolio", label: tr("Property portfolio"), icon: Building2, module: "properties" },
        { to: "/structure", label: t("nav.structure"), icon: Network, module: "properties" },
        { to: "/buildings", label: t("nav.buildings"), icon: Layers, module: "properties" },
        { to: "/units", label: t("nav.units"), icon: DoorOpen, module: "properties" },
        { to: "/stacking", label: t("nav.stacking"), icon: LayoutGrid, module: "properties" }] },
      { title: t("nav.leasing"), icon: FileSignature, items: [
        { to: "/tenants", label: t("nav.tenants"), icon: Users, module: "leasing" },
        { to: "/leases", label: t("nav.leases"), icon: FileSignature, module: "leasing" }] },
      { title: t("nav.billing"), icon: Receipt, items: [
        { to: "/invoices", label: t("nav.invoices"), icon: Receipt, module: "billing" },
        { to: "/payments", label: t("nav.payments"), icon: Wallet, module: "billing" },
        { to: "/receivables", label: t("nav.receivables"), icon: Clock, module: "billing" }] },
      { title: t("nav.hotel"), icon: ConciergeBell, items: [
        { to: "/hotel/board", label: t("nav.hotelboard"), icon: LayoutGrid, module: "hotel" },
        { to: "/hotel/frontdesk", label: t("nav.frontdesk"), icon: ConciergeBell, module: "hotel" },
        { to: "/hotel/reservations", label: t("nav.reservations"), icon: CalendarCheck, module: "hotel" },
        { to: "/hotel/rooms", label: t("nav.rooms"), icon: BedDouble, module: "hotel" },
        { to: "/hotel/housekeeping", label: t("nav.housekeeping"), icon: SprayCan, module: "hotel" },
        { to: "/hotel/guests", label: t("nav.guests"), icon: UserRound, module: "hotel" },
        { to: "/fnb", label: tr("Cafes & restaurants"), icon: Utensils, module: "hotel" },
        { to: "/hotel/reports", label: t("nav.hotelreports"), icon: BarChart3, module: "hotel" },
        { to: "/hotel/setup", label: tr("Hotel setup"), icon: Settings2, module: "hotel" }] },
      { title: t("nav.operations"), icon: Wrench, items: [
        { to: "/requests", label: tr("Requests"), icon: ClipboardList, module: "" },
        { to: "/utilities", label: t("nav.utilities"), icon: Gauge, module: "utilities" },
        { to: "/maintenance", label: t("nav.workorders"), icon: Wrench, module: "maintenance" },
        { to: "/construction", label: t("nav.projects"), icon: HardHat, module: "construction" }] },
      { title: tr("People & payroll"), icon: Briefcase, items: [
        { to: "/hr", label: tr("Human resources"), icon: Briefcase, module: "hr" }] },
      { title: t("nav.procurement"), icon: ShoppingCart, items: [
        { to: "/procurement/suppliers", label: t("nav.suppliers"), icon: Truck, module: "procurement" },
        { to: "/procurement/orders", label: t("nav.orders"), icon: ShoppingCart, module: "procurement" },
        { to: "/procurement/bills", label: t("nav.bills"), icon: FileText, module: "procurement" }] },
      { title: tr("Stock & assets"), icon: Package, items: [
        { to: "/procurement/stores", label: tr("Items & units"), icon: Package, module: "procurement" },
        { to: "/sites", label: t("nav.sites"), icon: Building, module: "procurement" },
        { to: "/stock/entry", label: tr("Stock entry (GRN / GRIV)"), icon: Plus, module: "procurement" },
        { to: "/stock-operations", label: t("nav.stockops"), icon: Package, module: "procurement" },
        { to: "/accounting/assets", label: t("nav.assets"), icon: Landmark, module: "finance" },
        { to: "/accounting/depreciation-setup", label: tr("Depreciation setup"), icon: Landmark, module: "finance" }] },
      { title: t("nav.accounting"), icon: Landmark, items: [
        { to: "/construction-costing", label: t("nav.costing"), icon: Hammer, module: "construction" },
        { to: "/accounting/cash", label: t("nav.cash"), icon: BookOpen, module: "accounting" },
        { to: "/accounting/setup", label: t("nav.setup"), icon: Settings2, module: "finance" },
        { to: "/accounting/chart", label: t("nav.chart"), icon: ListTree, module: "accounting" },
        { to: "/accounting/journals", label: t("nav.journals"), icon: BookOpen, module: "finance" },
        { to: "/accounting/trial-balance", label: t("nav.trial"), icon: Scale, module: "finance" },
        { to: "/accounting/income-statement", label: t("nav.pl"), icon: TrendingUp, module: "finance" },
        { to: "/accounting/balance-sheet", label: t("nav.bs"), icon: FileSpreadsheet, module: "finance" }] },
      { title: tr("Communication"), icon: MessageSquare, items: [
        { to: "/approvals", label: tr("Approvals"), icon: ShieldCheck, module: "" },
        { to: "/penalties", label: t("nav.penalties"), icon: AlertTriangle, module: "billing" },
        { to: "/sms", label: t("nav.sms"), icon: MessageSquare, module: "sms" },
        { to: "/portal-accounts", label: t("nav.portals"), icon: KeyRound, module: "portals" }] },
      { title: t("nav.system"), icon: Cog, items: [
        ...(user?.role === "company_admin" ? [{ to: "/admin", label: t("nav.admin"), icon: ShieldCheck, module: "" }, { to: "/users", label: t("nav.users"), icon: UserCog, module: "" }] : []),
        { to: "/settings", label: t("nav.settings"), icon: Cog, module: "" }] },
    ];
    if (user?.is_platform_owner) g.push({ ...platform, items: platform.items.filter((i) => i.to !== "/platform" && i.to !== "/users") });
    return g.map((x) => ({ ...x, items: x.items.filter((i) => !i.module || (i.module === "finance" ? has("accounting") && user?.finance_read !== false : has(i.module))) })).filter((x) => x.items.length);
  }, [t, has, user, platformMode]);

  const flat = groups.flatMap((g) => g.items.map((i) => ({ ...i, group: g.title })));
  const here = flat.find((i) => (i.to === "/" ? loc.pathname === "/" : loc.pathname.startsWith(i.to)));
  const mod = here?.module === "finance" ? "accounting" : here?.module;
  const readOnlyHere = !!mod && user?.role !== "company_admin" && !user?.is_platform_owner && user?.access?.[mod] === "read";   // this role may only VIEW this module: write buttons are not drawn

  const sidebar = (
    <div className="side-shell relative h-full">
    <aside className={`h-full shell-side ${roomy ? "side-roomy" : ""} flex flex-col transition-[width] duration-300 ${collapsed ? "w-[64px]" : "w-[220px]"}`} style={{ transitionTimingFunction: "var(--ease)" }} aria-label={tr("Main navigation")}>
      <div className="side-glow" aria-hidden />
      <div className={collapsed ? "px-1.5 pt-2" : "px-2.5 pt-2"}><SideBrand collapsed={collapsed} /></div>
      <div className="side-rule mx-4 mt-2" />
      <nav className="side-nav flex-1 overflow-y-auto overflow-x-hidden px-2 pt-2 pb-6 space-y-0">
        {groups.map((g, i) => {
          // groups start closed (company setting); the group that holds the current page opens by itself, and a click always wins
          const hasHere = g.items.some((it) => it.to === here?.to);
          const isOpen = opened[g.title] !== undefined ? opened[g.title] : defaultOpen;
          const shut = !!g.title && !collapsed && !isOpen;
          const GI = (g as any).icon;
          return (
            <div key={i}>
              {g.title && !collapsed && (
                <button onClick={() => toggleGroup(g.title, !shut)} aria-expanded={!shut} className={`side-parent group w-full flex items-center gap-2 px-1.5 py-1 rounded-lg text-left ${hasHere ? "has-here" : ""} ${shut ? "is-shut" : ""}`}>
                  <span className="side-parent-ico">{GI ? <GI size={16} /> : null}</span>
                  <span className="flex-1 text-left leading-tight text-[11px] font-semibold tracking-[.05em] uppercase truncate">{tr(g.title)}</span>
                  <ChevronRight size={14} className={`shrink-0 transition-transform duration-200 ${shut ? "" : "rotate-90"}`} /></button>)}
              {g.title && collapsed && <div className="side-rule mx-3 my-2" />}
              {!shut && <div className={`space-y-0 mt-0 ${g.title && !collapsed ? "side-children" : ""}`}>
                {g.items.map((it) => (
                  <NavLink key={it.to} to={it.to} end={it.to === "/"} aria-label={tr(it.label)}
                    className={({ isActive }) => `nav-item group relative flex items-center gap-2.5 px-1.5 py-[2px] rounded-lg text-[12px] ${collapsed ? "justify-center" : ""} ${isActive ? "is-active font-semibold" : "text-fg/85 hover:text-fg"}`}>
                    {({ isActive }) => (<>
                      {isActive && <span className="nav-bar absolute -left-2.5 top-2 bottom-2 w-[4px] rounded-r" />}
                      <span className="nav-ico"><it.icon size={16} className="shrink-0" /></span>{!collapsed && <span className="truncate">{tr(it.label)}</span>}
                      {collapsed && <span role="tooltip" className="pointer-events-none absolute left-full ml-3 z-50 whitespace-nowrap rounded-md glass px-2 py-1 text-xs opacity-0 -translate-x-1 group-hover:opacity-100 group-hover:translate-x-0 group-focus-visible:opacity-100 transition duration-150">{tr(it.label)}</span>}
                    </>)}
                  </NavLink>))}
              </div>}
            </div>);
        })}
      </nav>
      <div className="side-rule mx-4 mt-2" />
      <div className={collapsed ? "px-1.5 pb-2.5 pt-2.5" : "px-2.5 pb-2.5 pt-2.5"}><SideUser roomy={roomy} toggleRoomy={toggleRoomy} collapsed={collapsed} user={user} theme={theme} setTheme={setTheme} go={navigate} logout={logout} search={() => setPal(true)} bell={!platformMode} /></div>
    </aside>
    <button onClick={toggleCollapsed} className="side-edge hidden md:grid" aria-label={collapsed ? tr("Expand sidebar") : tr("Collapse sidebar")} title={collapsed ? tr("Expand sidebar") : tr("Collapse sidebar")}>
      {collapsed ? <ChevronsRight size={15} /> : <ChevronsLeft size={15} />}</button>
    </div>
  );

  return (
    <div className="h-full flex relative isolate">
      <div className="fixed inset-0 -z-10"><Atmosphere subtle particles={0} grid={false} /></div>
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-[70] focus:top-2 focus:left-2 focus:bg-surface focus:px-3 focus:py-2 focus:rounded-lg">{tr("Skip to content")}</a>
      <div className="hidden md:block h-full side-wrap">{tr(sidebar)}</div>
      {open && <div className="md:hidden fixed inset-0 z-40 flex backdrop-blur-[2px]"><div className="h-full modal-in max-w-[85vw] side-wrap [&>aside]:max-w-[85vw]">{tr(sidebar)}</div>
        <div className="flex-1 bg-black/55 backdrop-in" onClick={() => setOpen(false)} /></div>}
      <div className="flex-1 min-w-0 flex flex-col">
        {user?.impersonator && <div role="alert" className="shrink-0 bg-amber-500 text-black text-sm px-3 py-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 justify-center z-40">
          <UserCheck size={15} /><span><b>{tr("You are impersonating {0}", `${`${user.first_name || ""} ${user.last_name || ""}`.trim() || user.username} (${user.username})`)}</b> · {tr("signed in as {0}; everything you do is recorded under both names.", user.impersonator.username)}</span>
          <button onClick={async () => { await stopImpersonation(); window.location.href = "/"; }} className="rounded-md bg-black/85 text-white px-3 py-0.5 text-xs font-medium hover:bg-black">{tr("Return to my account")}</button></div>}
        <header className="shell-head h-14 sm:h-16 shrink-0 flex items-center gap-1.5 sm:gap-2 px-2 sm:px-3 md:px-6 relative z-30 pt-[env(safe-area-inset-top)]">
          <button className="md:hidden p-2.5 rounded-xl hover:bg-surface2 shrink-0" onClick={() => setOpen(true)} aria-label={tr("Menu")}><Menu size={20} /></button>
          <nav aria-label={tr("Breadcrumb")} className="flex-1 min-w-0 flex items-center gap-1.5 text-sm text-muted">
            <span className="hidden 2xl:inline truncate max-w-[12rem]">{platformMode ? tr("Platform") : user?.organization_name}</span>
            {here?.group && <><ChevronRight size={13} className="hidden 2xl:inline shrink-0" /><span className="hidden xl:inline truncate max-w-[10rem]">{tr(here.group)}</span></>}
            {here && <><ChevronRight size={13} className="hidden xl:inline shrink-0" /><span className="text-fg font-semibold text-base truncate" aria-current="page">{tr(here.label)}</span></>}
          </nav>
          <div className="shrink-0 flex items-center gap-1 sm:gap-1.5">
            {user?.is_platform_owner && (user?.acting_company
              ? <button onClick={() => { setCompany(null); window.location.href = "/"; }} title={tr("Leave this company and return to the platform console")} className="pill rounded-xl h-9 px-2.5 flex items-center gap-1.5 text-sm text-primary font-medium">
                  <ArrowLeftRight size={15} /><span className="hidden md:inline truncate max-w-[10rem]">{tr("Working in {0}", user.organization_name)}</span><span className="hidden sm:inline md:hidden">{tr("Platform")}</span></button>
              : <span className="pill rounded-xl h-9 px-2.5 hidden md:flex items-center gap-1.5 text-sm text-muted"><Crown size={14} className="text-primary" />{tr("Platform owner")}</span>)}
            {has("properties") && (blds.data?.length || 0) > 1 && <label className="hidden xl:flex items-center gap-1.5 text-sm pill rounded-xl h-9 px-2.5"><Building size={15} className="text-muted shrink-0" />
              <select aria-label={tr("Building")} value={buildingId} onChange={(e) => setBuildingId(e.target.value)} className="bg-transparent outline-none cursor-pointer w-28 truncate">
                <option value="" className="text-black">{t("shell.allbuildings")}</option>{blds.data?.map((p: any) => <option key={p.id} value={p.id} className="text-black">{tr(p.name)}</option>)}</select></label>}
            <HeadClock lang={lang} />
            <QuickCreate has={has} nav={navigate} />
            <div className="hidden sm:block"><LangMenu lang={lang} setLang={setLang} label={t("common.language")} /></div>
            <div className="relative md:hidden" ref={menuRef}>
              <button onClick={() => setMenu(!menu)} aria-haspopup="menu" aria-expanded={menu} aria-label={tr("Account")} className="flex items-center gap-1 rounded-full hover:bg-surface2/60 transition p-0.5">
                <span className="w-9 h-9 rounded-full bg-gradient-to-br from-accent to-primary text-white grid place-items-center text-sm font-semibold">{(user?.username || "?")[0].toUpperCase()}</span>
                <ChevronDown size={14} className="text-muted hidden xl:block mr-1" /></button>
              {menu && <div role="menu" className="pop-in absolute right-0 mt-2 w-56 glass rounded-xl card-shadow p-1.5 z-50">
                <div className="sm:hidden px-3 py-2 border-b border-line mb-1 space-y-2">
                  {user?.organization_name && <div className="text-xs text-muted flex items-center gap-1.5"><Building size={13} /><b className="text-fg truncate">{tr(user.organization_name)}</b></div>}
                  <label className="flex items-center gap-2 text-xs text-muted"><Languages size={14} /><select aria-label={t("common.language")} value={lang} onChange={(e) => setLang(e.target.value)} className="flex-1 bg-surface2 border border-line rounded-lg px-2 py-1.5 text-base text-fg">{LANGS.map((l) => <option key={l.code} value={l.code}>{tr(l.label)}</option>)}</select></label>
                  <ThemeSwitch theme={theme} setTheme={setTheme} t={t} /></div>
                <div className="px-3 py-2 border-b border-line mb-1"><div className="font-medium text-sm">{tr(user?.username)}</div><div className="text-xs text-muted capitalize">{user?.is_platform_owner ? tr("Platform owner") : (user?.role || "").replace(/_/g, " ")}</div></div>
                <button role="menuitem" onClick={() => { navigate("/account"); setMenu(false); }} className="w-full flex items-center gap-2 px-3 py-2 rounded-lg text-sm hover:bg-surface2 text-left"><KeyRound size={15} />{tr("Change password")}</button>
                <button role="menuitem" onClick={logout} className="w-full flex items-center gap-2 px-3 py-2 rounded-lg text-sm hover:bg-surface2 text-left"><LogOut size={15} />{t("common.logout")}</button></div>}
            </div>
          </div>
        </header>
        <div className="relative flex-1 min-h-0 flex flex-col">
          <main id="main" className="flex-1 overflow-auto overscroll-contain p-3 pb-16 sm:p-4 sm:pb-16 md:p-6 md:pb-16"><div key={loc.pathname} className="page-in"><ReadOnlyCtx.Provider value={readOnlyHere}>{readOnlyHere && <div className="mb-3 rounded-lg border border-line bg-surface2 px-3 py-2 text-xs text-muted">{tr("You can view this section but not change it.")}</div>}<Outlet /></ReadOnlyCtx.Provider></div></main>
          {/* which company this screen belongs to: bottom right, above the footer */}
          {!platformMode && user?.organization_name && (
            <div className="hidden md:block pointer-events-none absolute bottom-3 right-4 z-20 print:hidden" aria-label={tr("Company")}>
              <div className="flex items-center gap-2 rounded-2xl border border-line bg-surface/95 backdrop-blur px-3 py-2 shadow-lg max-w-[16rem]">
                {user.organization_logo
                  ? <img src={user.organization_logo} alt="" className="h-7 w-7 shrink-0 rounded-full object-contain bg-white" />
                  : <span className="h-7 w-7 shrink-0 grid place-items-center rounded-full bg-primary/15 text-primary"><Building size={15} /></span>}
                <span className="truncate text-sm font-semibold text-primary" title={tr(user.organization_name)}>{tr(user.organization_name)}</span>
              </div>
            </div>)}
        </div>
        <FooterBar s={user?.settings || {}} />
      </div>
      {pal && <Palette items={flat} onClose={() => setPal(false)} />}
      <ToastHost />
    </div>
  );
}
