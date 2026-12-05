import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { Check, Moon, RotateCcw, Sun, X } from "lucide-react";
import { api } from "../api";
import { useApp } from "../auth";
import { COLOR_FIELDS, Colors, DEFAULTS, FONTS, Mode, PRESETS, SIDE_SHAPES, SIZES, STYLE_DEFAULT, StyleCfg, WEIGHTS, contrast, diff, full, isHex, onColor, strengthAll, styleDiff, styleOf } from "../appearance";
import { Badge, Button, Card, act, toast } from "../ui";
import { tr } from "../i18n";

/** A miniature of the application drawn with the colours being edited, so both themes can be judged side by side before saving. */
function MiniApp({ c, style }: { c: Colors; style?: ReturnType<typeof styleOf> }) {
  const fam = FONTS.find((f) => f.key === style?.font)?.stack || undefined, wt = WEIGHTS.find((w) => w[0] === style?.weight)?.[2];
  const head = c.head_bg || c.bg, foot = c.foot_bg || c.bg;
  const line = `color-mix(in srgb, ${c.text} 14%, transparent)`;
  const card: CSSProperties = { background: c.surface, border: `1px solid ${line}`, borderRadius: 8, padding: 7 };
  const nav = ["Dashboard", "Portfolio", "Leasing", "Hotel", "Accounting"];
  return (
    <div aria-hidden style={{ position: "relative", background: c.bg, color: c.text, height: 262, display: "flex", flexDirection: "column", borderRadius: 12, overflow: "hidden", border: `1px solid ${line}`, fontSize: 9, fontFamily: fam, fontWeight: wt }}>
      <div style={{ display: "flex", flex: 1, minHeight: 0 }}>
        <span style={{ position: "absolute", left: 18, top: 70, width: 80, height: 80, borderRadius: 99, background: `radial-gradient(circle, ${c.accent}, transparent 70%)`, filter: "blur(6px)" }} />
        <div style={{ position: "relative", width: 96, padding: 8, margin: style?.side_shape === "classic" ? 0 : 4, borderRadius: style?.side_shape === "classic" ? 0 : 14, color: c.side_text, backdropFilter: "blur(6px)", background: `linear-gradient(180deg, color-mix(in srgb, ${c.side_bg} ${100 - (style?.side_alpha || 0)}%, transparent), color-mix(in srgb, color-mix(in srgb, ${c.side_bg} 84%, #000) ${100 - (style?.side_alpha || 0)}%, transparent))`, borderRight: `1px solid color-mix(in srgb, ${c.side_text} 14%, transparent)` }}>
          <div style={{ fontWeight: 700, letterSpacing: 1.2, marginBottom: 9, fontSize: 8.5 }}>{tr("TRIPLE VOX")}</div>
          {nav.map((n, i) => (
            <div key={n} style={{ display: "flex", alignItems: "center", gap: 5, padding: "4px 5px", borderRadius: 6, marginBottom: 2,
              background: i === 0 ? `color-mix(in srgb, ${c.side_active} 16%, transparent)` : "transparent", boxShadow: i === 0 ? `inset 0 0 0 1px color-mix(in srgb, ${c.side_active} 30%, transparent)` : "none", fontWeight: i === 0 ? 700 : 400 }}>
              <span style={{ width: 9, height: 9, borderRadius: 3, background: i === 0 ? c.side_active : `color-mix(in srgb, ${c.side_text} 14%, transparent)` }} />{n}</div>))}
        </div>
        <div style={{ flex: 1, display: "flex", flexDirection: "column", minWidth: 0 }}>
          <div style={{ background: head, borderBottom: c.head_bg ? `1px solid ${line}` : "none", padding: "7px 10px", display: "flex", alignItems: "center", gap: 6 }}>
            <b style={{ flex: 1, fontSize: 10 }}>{tr("Dashboard")}</b>
            <span style={{ ...card, padding: "2px 18px 2px 6px", color: c.muted }}>{tr("Search")}</span>
            <span style={{ width: 15, height: 15, borderRadius: 99, background: c.primary, display: "grid", placeItems: "center", color: onColor(c.primary), fontWeight: 700 }}>A</span>
          </div>
          <div style={{ flex: 1, padding: 9, display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gridTemplateRows: "auto 1fr", gap: 6, minHeight: 0 }}>
            {[["Occupancy", "92%"], ["Collected", "1.2M"], ["Overdue", "84k"]].map(([a, b]) => (
              <div key={a} style={card}><div style={{ color: c.muted }}>{tr(a)}</div><div style={{ fontSize: 14, fontWeight: 700 }}>{tr(b)}</div></div>))}
            <div style={{ ...card, gridColumn: "span 2", display: "flex", alignItems: "flex-end", gap: 4 }}>
              {[40, 62, 50, 78, 66, 90, 74].map((h, i) => <span key={i} style={{ flex: 1, height: `${h}%`, borderRadius: 3, background: i % 3 === 2 ? c.accent : c.primary }} />)}</div>
            <div style={{ ...card, display: "flex", flexDirection: "column", justifyContent: "space-between" }}>
              <span style={{ color: c.muted }}>{tr("Next step")}</span>
              <span style={{ background: c.primary, color: onColor(c.primary), borderRadius: 6, padding: "4px 6px", textAlign: "center", fontWeight: 600 }}>{tr("Receive payment")}</span></div>
          </div>
        </div>
      </div>
      <div style={{ background: foot, color: c.foot_text, borderTop: c.foot_bg ? `1px solid ${line}` : "none", padding: "4px 10px", display: "flex", justifyContent: "space-between" }}>
        <span>{tr("© {0}, Powered by TRIPLEVOX ENGINEERING PLC", new Date().getFullYear())}</span><span>{tr("TripleVox Engineering PLC")}</span></div>
    </div>);
}

function ColorRow({ f, value, std, set, bg }: { f: { k: string; label: string; hint?: string; optional?: boolean }; value: string; std: string; set: (v: string) => void; bg: string }) {
  const same = f.optional && !value;
  return (
    <div className="flex items-center gap-2 py-1.5">
      <input type="color" value={isHex(value) ? value : bg} disabled={same} aria-label={tr(f.label)} onChange={(e) => set(e.target.value)}
        className="h-8 w-10 rounded-md border border-line bg-transparent cursor-pointer disabled:opacity-30 p-0.5" />
      <div className="flex-1 min-w-0"><div className="text-sm leading-tight">{tr(f.label)}</div>{f.hint && <div className="text-[11px] text-muted leading-tight">{tr(f.hint)}</div>}</div>
      {f.optional
        ? <label className="flex items-center gap-1 text-[11px] text-muted whitespace-nowrap"><input type="checkbox" checked={!!same} onChange={(e) => set(e.target.checked ? "" : bg)} />{tr("same as page")}</label>
        : <input value={value} onChange={(e) => set(e.target.value)} aria-label={tr("{0} code", f.label)} spellCheck={false} maxLength={7} className={`tv-input !w-24 !py-1 text-xs font-mono ${isHex(value) ? "" : "!border-danger"}`} />}
      <button type="button" title={tr("Back to the standard colour")} aria-label={tr("Reset {0}", f.label)} disabled={(value || "").toLowerCase() === (std || "").toLowerCase()} onClick={() => set(std)}
        className="h-7 w-7 grid place-items-center rounded-md text-muted hover:text-fg hover:bg-surface2 disabled:opacity-25"><RotateCcw size={13} /></button>
    </div>);
}

function Checks({ c }: { c: Colors }) {
  const rows: [string, number][] = [["Text on page", contrast(c.text, c.bg)], ["Text on cards", contrast(c.text, c.surface)], ["Secondary text on page", contrast(c.muted, c.bg)],
    ["Sidebar text", contrast(c.side_text, c.side_bg)], ["Active menu item on sidebar", contrast(c.side_active, c.side_bg)], ["Footer text", contrast(c.foot_text, c.foot_bg || c.bg)], ["Main colour on page", contrast(c.primary, c.bg)]];
  const bad = rows.filter(([n, r]) => r < (n === "Active menu item on sidebar" || n === "Main colour on page" ? 3 : 4.5));
  return bad.length
    ? <div className="mt-2 text-xs text-warning" role="status">{tr("Hard to read: {0}. Aim for 4.5:1 for text.", bad.map(([n, r]) => `${n} (${r.toFixed(1)}:1)`).join(" · "))}</div>
    : <div className="mt-2 text-xs text-success flex items-center gap-1" role="status"><Check size={13} />{tr("Every text colour is easy to read.")}</div>;
}

export function AppearanceEditor() {
  const { reloadAppearance } = useApp();
  const [companies, setCompanies] = useState<any[]>([]);
  const [scope, setScope] = useState<string>("all");                       // "all" or a company id
  const [data, setData] = useState<any>(null);                             // what is stored: global_config and company_config
  const [draft, setDraft] = useState<Record<Mode, Colors>>({ light: full("light"), dark: full("dark") });
  const [preset, setPreset] = useState<string>("Platinum & Deep Teal");
  const [busy, setBusy] = useState(false);
  const [style, setStyle] = useState(styleOf());                          // colour intensity, text weight, font and size
  const [mine, setMine] = useState<{ name: string; note: string; light: Colors; dark: Colors }[]>([]);   // looks the owner saved
  const [lookName, setLookName] = useState("");
  const loadLooks = () => api("/platform/appearance/looks/").then(setMine).catch(() => {});
  const loadCompanies = () => api("/platform/appearance/companies/").then(setCompanies).catch(() => {});
  const load = async (sc: string) => {
    const d = await api(`/platform/appearance/edit/${sc === "all" ? "" : `?company=${sc}`}`);
    setData(d);
  };
  useEffect(() => { loadCompanies(); loadLooks(); }, []);
  useEffect(() => { load(scope); }, [scope]);  // eslint-disable-line
  const isCompany = scope !== "all";
  const common = data?.global_config || null;                              // the look of all companies
  const baseOf = (m: Mode) => full(m, common?.[m]);                         // colours a company starts from
  const own = isCompany ? data?.company_config : common;                   // what is stored for this scope
  const shown = (m: Mode): Colors => full(m, isCompany ? { ...(common?.[m] || {}), ...(own?.[m] || {}) } : own?.[m]);
  const start = () => ({ light: shown("light"), dark: shown("dark") });
  const shownStyle = () => styleOf({ ...(isCompany ? common?.style || {} : {}), ...(own?.style || {}) });
  // what gets stored: only what differs from the standard (all companies) or from the common look (one company)
  const styleStore = (st: typeof style): StyleCfg => (isCompany ? Object.fromEntries(Object.entries(st).filter(([k, v]) => v !== (styleOf(common?.style) as any)[k])) : styleDiff(st));
  const label = isCompany ? (companies.find((c) => String(c.id) === scope)?.name || "this company") : "all companies";
  useEffect(() => { if (data) { setDraft(start()); setStyle(shownStyle()); setPreset(own?.preset || (own ? "Custom" : common?.preset || "Platinum & Deep Teal")); } }, [data]);  // eslint-disable-line
  // what gets stored: for a company only the colours that differ from the common look; for all companies what differs from the standard
  const store = (m: Mode, c: Colors): Colors => (isCompany ? Object.fromEntries(Object.entries(c).filter(([k, v]) => isHex(v) && v.toLowerCase() !== (baseOf(m)[k] || "").toLowerCase())) : diff(m, c));
  const saved = useMemo(() => JSON.stringify({ l: store("light", shown("light")), d: store("dark", shown("dark")), s: styleStore(shownStyle()) }), [data, scope]);  // eslint-disable-line
  const now = JSON.stringify({ l: store("light", draft.light), d: store("dark", draft.dark), s: styleStore(style) });
  const dirty = saved !== now;
  const bad = (["light", "dark"] as Mode[]).some((m) => Object.entries(draft[m]).some(([k, v]) => v !== "" && !isHex(v)));
  const edit = (m: Mode, k: string, v: string) => { setDraft((d) => ({ ...d, [m]: { ...d[m], [k]: v } })); setPreset("Custom"); };
  const pick = (p: any) => { setDraft({ light: full("light", p.light), dark: full("dark", p.dark) }); if (p.style) setStyle(styleOf(p.style)); setPreset(p.name); };
  const saveLook = async () => {
    const name = lookName.trim();
    if (!name) { toast(tr("Type a name for the look first."), "error"); return; }
    if (PRESETS.some((p) => p.name.toLowerCase() === name.toLowerCase())) { toast(tr("A built-in look already has this name. Choose another name."), "error"); return; }
    if (mine.some((l) => l.name.toLowerCase() === name.toLowerCase()) && !window.confirm(tr("Replace your saved look “{0}” with the current colours?", name))) return;
    setBusy(true);
    await act(async () => { await api("/platform/appearance/looks/", { method: "POST", body: { name, light: draft.light, dark: draft.dark, style: styleDiff(style) } }); await loadLooks(); setPreset(name); setLookName(""); toast(tr("Saved “{0}” among the ready-made looks.", name), "success"); });
    setBusy(false);
  };
  const removeLook = async (name: string) => {
    if (!window.confirm(tr("Remove your saved look “{0}”? Companies already using it keep their colours.", name))) return;
    await act(async () => { await api(`/platform/appearance/looks/?name=${encodeURIComponent(name)}`, { method: "DELETE" }); await loadLooks(); toast(tr("Look removed."), "success"); });
  };
  const refresh = async () => { await load(scope); await loadCompanies(); await reloadAppearance(); };
  const save = async () => {
    setBusy(true);
    await act(async () => {
      await api("/platform/appearance/save/", { method: "PUT", body: { company: isCompany ? Number(scope) : null, preset, light: store("light", draft.light), dark: store("dark", draft.dark), style: styleStore(style) } });
      await refresh(); toast(tr("Appearance saved for {0}.", label), "success");
    });
    setBusy(false);
  };
  const reset = async () => {
    if (!window.confirm(isCompany ? tr("Remove the own look of {0}? It will follow the look of all companies again.", label) : tr("Put the standard colours back for all companies?"))) return;
    setBusy(true);
    await act(async () => { await api(`/platform/appearance/save/${isCompany ? `?company=${scope}` : ""}`, { method: "DELETE" }); await refresh(); toast(isCompany ? tr("This company follows the common look again.") : tr("Standard colours restored."), "success"); });
    setBusy(false);
  };
  const download = () => {
    const blob = new Blob([JSON.stringify({ preset, light: store("light", draft.light), dark: store("dark", draft.dark), style: styleStore(style) }, null, 2)], { type: "application/json" });
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = isCompany ? `appearance-company-${scope}.json` : "appearance-all-companies.json"; a.click(); URL.revokeObjectURL(a.href);
  };
  const upload = (f?: File | null) => {
    if (!f) return;
    f.text().then((t) => { try { const j = JSON.parse(t); setDraft({ light: full("light", { ...(isCompany ? common?.light : {}), ...(j.light || {}) }), dark: full("dark", { ...(isCompany ? common?.dark : {}), ...(j.dark || {}) }) }); setStyle(styleOf({ ...(isCompany ? common?.style || {} : {}), ...(j.style || {}) })); setPreset(j.preset || "Custom"); toast(tr("File loaded. Check the preview, then save."), "success"); } catch { toast(tr("This file is not a valid appearance file."), "error"); } });
  };
  return (
    <div className="space-y-4">
      <div className="text-sm text-muted max-w-3xl">{tr("Choose how the application looks. Pick")}{" "}<b>{tr("All companies")}</b>{" "}{tr("for the common look, or one company to give it its")}{" "}<b>{tr("own look")}</b>{" "}{tr("(only the colours you change are stored for it; everything else follows the common look). Light and dark are designed separately; each person still picks light or dark with the theme switch. Nothing changes until you press Save. Every saved look is also kept as a small file you can download and load again.")}</div>

      <Card className="p-4">
        <div className="flex flex-wrap items-center gap-3">
          <label className="text-sm font-semibold">{tr("Apply changes to")}</label>
          <select value={scope} onChange={(e) => setScope(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm">
            <option value="all">{tr("All companies (common look)")}</option>
            {companies.map((c) => <option key={c.id} value={String(c.id)}>{tr(c.name)}{c.own_look ? tr(" · has its own look") : ""}</option>)}</select>
          {isCompany && <Badge tone={own ? "blue" : "gray"}>{own ? tr("Own look: {0}", own.preset || "Custom") : tr("Follows the common look")}</Badge>}
          <div className="ml-auto flex gap-2"><Button variant="ghost" onClick={download}>{tr("Download as file")}</Button>
            <label className="inline-flex items-center rounded-lg border border-line px-3 py-1.5 text-sm cursor-pointer hover:border-primary">{tr("Load from file")}<input type="file" accept="application/json,.json" className="hidden" onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} /></label></div>
        </div>
      </Card>

      <Card className="p-4">
        <div className="text-sm font-semibold mb-2">{tr("Ready-made looks")}</div>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
          {[...PRESETS, ...mine.map((l) => ({ ...l, own: true }))].map((p: any) => {
            const l = full("light", p.light), d = full("dark", p.dark); const on = preset === p.name;
            return (<button key={p.name} type="button" onClick={() => pick(p)} aria-pressed={on}
              className={`text-left rounded-xl border p-2.5 transition hover:border-primary ${on ? "border-primary ring-2 ring-primary/30" : "border-line"}`}>
              <div className="flex h-7 rounded-md overflow-hidden mb-2 border border-line">
                {[l.side_bg, l.bg, l.primary, l.accent, d.bg, d.side_bg].map((x, i) => <span key={i} className="flex-1" style={{ background: x }} />)}</div>
              <div className="text-sm font-medium flex items-center gap-1">{p.own ? p.name : tr(p.name)}{on && <Check size={13} className="text-primary" />}</div>
              <div className="text-[11px] text-muted">{p.own ? tr("My look") : tr(p.note)}</div></button>);
          })}
        </div>
        {mine.length > 0 && <div className="mt-2 flex flex-wrap gap-2 text-xs text-muted">{tr("Your own looks")}: {mine.map((l) => <span key={l.name} className="inline-flex items-center gap-1 rounded-full border border-line px-2 py-0.5">{l.name}<button type="button" aria-label={tr("Remove")} title={tr("Remove")} onClick={() => removeLook(l.name)} className="hover:text-danger"><X size={12} /></button></span>)}</div>}
        <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3">
          <input value={lookName} onChange={(e) => setLookName(e.target.value)} maxLength={40} placeholder={tr("Name for the current colours")} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm w-64" />
          <Button variant="ghost" onClick={saveLook} disabled={busy || bad || !lookName.trim()}>{tr("Save current colours as a ready-made look")}</Button>
          <span className="text-xs text-muted">{tr("It appears here with the built-in looks and can be applied to all companies or to one company.")}</span>
        </div>
      </Card>


      <Card className="p-4">
        <div className="text-sm font-semibold mb-1">{tr("Colour strength and text style")}</div>
        <div className="text-xs text-muted mb-3">{tr("Applies to every theme. Colour strength makes all colours calmer (below 100%) or bolder (above 100%) without changing the colours you picked.")}</div>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <label className="block text-sm"><span className="text-muted">{tr("Colour strength")}: <b className="text-fg">{style.intensity}%</b></span>
            <input type="range" min={50} max={150} step={5} value={style.intensity} onChange={(e) => setStyle({ ...style, intensity: Number(e.target.value) })} className="w-full mt-2" aria-label={tr("Colour strength")} />
            <div className="flex justify-between text-[11px] text-muted"><span>{tr("Calm")}</span><span>{tr("Standard")}</span><span>{tr("Bold")}</span></div></label>
          <label className="block text-sm"><span className="text-muted">{tr("Text boldness")}</span>
            <select value={style.weight} onChange={(e) => setStyle({ ...style, weight: e.target.value })} className="mt-1 w-full rounded-lg bg-surface2 border border-line px-3 py-2 text-sm">{WEIGHTS.map(([k, l]) => <option key={k} value={k}>{tr(l)}</option>)}</select></label>
          <label className="block text-sm"><span className="text-muted">{tr("Text style (font)")}</span>
            <select value={style.font} onChange={(e) => setStyle({ ...style, font: e.target.value })} className="mt-1 w-full rounded-lg bg-surface2 border border-line px-3 py-2 text-sm">{FONTS.map((f) => <option key={f.key} value={f.key}>{tr(f.label)}</option>)}</select></label>
          <label className="block text-sm"><span className="text-muted">{tr("Text size")}</span>
            <select value={style.size} onChange={(e) => setStyle({ ...style, size: e.target.value })} className="mt-1 w-full rounded-lg bg-surface2 border border-line px-3 py-2 text-sm">{SIZES.map(([k, l]) => <option key={k} value={k}>{tr(l)}</option>)}</select></label>
        </div>
        <div className="text-sm font-semibold mt-5 mb-1">{tr("Transparency and sidebar shape")}</div>
        <div className="text-xs text-muted mb-3">{tr("Make the sidebar and the cards see-through (frosted glass) so the background shows through, and choose the shape of the sidebar. These work with every colour you pick.")}</div>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <label className="block text-sm"><span className="text-muted">{tr("Sidebar transparency")}: <b className="text-fg">{style.side_alpha}%</b></span>
            <input type="range" min={0} max={80} step={5} value={style.side_alpha} onChange={(e) => setStyle({ ...style, side_alpha: Number(e.target.value) })} className="w-full mt-2" aria-label={tr("Sidebar transparency")} />
            <div className="flex justify-between text-[11px] text-muted"><span>{tr("Solid")}</span><span>{tr("Glass")}</span></div></label>
          <label className="block text-sm"><span className="text-muted">{tr("Glass blur")}: <b className="text-fg">{style.side_blur}px</b></span>
            <input type="range" min={0} max={40} step={2} value={style.side_blur} onChange={(e) => setStyle({ ...style, side_blur: Number(e.target.value) })} className="w-full mt-2" aria-label={tr("Glass blur")} /></label>
          <label className="block text-sm"><span className="text-muted">{tr("Card transparency")}: <b className="text-fg">{style.card_alpha}%</b></span>
            <input type="range" min={0} max={50} step={5} value={style.card_alpha} onChange={(e) => setStyle({ ...style, card_alpha: Number(e.target.value) })} className="w-full mt-2" aria-label={tr("Card transparency")} />
            <div className="flex justify-between text-[11px] text-muted"><span>{tr("Solid")}</span><span>{tr("Glass")}</span></div></label>
          <label className="block text-sm"><span className="text-muted">{tr("Menu text intensity")}: <b className="text-fg">{style.label_alpha}%</b></span>
            <input type="range" min={40} max={100} step={5} value={style.label_alpha} onChange={(e) => setStyle({ ...style, label_alpha: Number(e.target.value) })} className="w-full mt-2" aria-label={tr("Menu text intensity")} />
            <div className="flex justify-between text-[11px] text-muted"><span>{tr("Soft")}</span><span>{tr("Strong")}</span></div></label>
          <label className="block text-sm"><span className="text-muted">{tr("Sidebar shape")}</span>
            <select value={style.side_shape} onChange={(e) => setStyle({ ...style, side_shape: e.target.value })} className="mt-1 w-full rounded-lg bg-surface2 border border-line px-3 py-2 text-sm">{SIDE_SHAPES.map(([k, l]) => <option key={k} value={k}>{tr(l)}</option>)}</select></label>
        </div>
        <div className="mt-3 rounded-xl border border-line p-3" style={{ fontFamily: FONTS.find((f) => f.key === style.font)?.stack || undefined, fontWeight: WEIGHTS.find((w) => w[0] === style.weight)?.[2], fontSize: 14 * (SIZES.find((z) => z[0] === style.size)?.[2] || 1) }}>
          <div className="font-semibold">{tr("Sample text")}: Triple Vox — ሰላም · Nagaan · Selam · Nabad</div>
          <div className="text-muted">{tr("Rent invoices, statements and payroll are shown with this text style.")}</div></div>
        <div className="mt-2"><Button variant="ghost" small onClick={() => setStyle(styleOf(STYLE_DEFAULT))} disabled={JSON.stringify(styleDiff(style)) === "{}"}>{tr("Back to standard text and colour strength")}</Button></div>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        {(["light", "dark"] as Mode[]).map((m) => (
          <Card key={m} className="p-4">
            <div className="flex items-center justify-between mb-3"><div className="flex items-center gap-2 font-semibold">{m === "light" ? <Sun size={16} /> : <Moon size={16} />}{m === "light" ? tr("Light theme") : tr("Dark theme")}</div>
              <Badge tone="gray">{tr("{0} changed", tr(Object.keys(store(m, draft[m])).length))}</Badge></div>
            <MiniApp c={strengthAll(draft[m], style.intensity)} style={style} />
            <Checks c={strengthAll(draft[m], style.intensity)} />
            <div className="mt-3 grid gap-x-6 md:grid-cols-2">
              {COLOR_FIELDS.map((g) => (
                <div key={g.group} className="mb-2"><div className="section-title mb-1">{tr(g.group)}</div>
                  {g.items.map((f) => <ColorRow key={f.k} f={f} value={draft[m][f.k] ?? ""} std={(isCompany ? baseOf(m) : DEFAULTS[m])[f.k]} bg={draft[m].bg} set={(v) => edit(m, f.k, v)} />)}</div>))}
            </div>
          </Card>))}
      </div>

      <div className="sticky bottom-0 -mx-1 px-1 py-3 flex flex-wrap items-center gap-2 bg-[color-mix(in_srgb,var(--c-bg)_92%,transparent)] backdrop-blur">
        <Button onClick={save} disabled={busy || !dirty || bad}>{tr("Save for {0}", isCompany ? label : tr("all companies"))}</Button>
        <Button variant="ghost" onClick={() => { setDraft(start()); setStyle(shownStyle()); setPreset(own?.preset || "Custom"); }} disabled={!dirty}>{tr("Discard changes")}</Button>
        <Button variant="danger" onClick={reset} disabled={busy || !own}>{isCompany ? tr("Remove this company's own look") : tr("Restore standard colours")}</Button>
        <span className="text-xs text-muted">{bad ? tr("A colour code is not valid (use six digits such as #1a2b3c).") : dirty ? tr("You have unsaved changes.") : own ? tr("Saved look: {0}", own.preset || "Custom") : isCompany ? tr("This company follows the common look.") : tr("Standard colours are in use.")}</span>
      </div>
    </div>);
}
