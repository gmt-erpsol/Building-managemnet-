import { Attachments, DocPicker, uploadPending, type Pending } from "./Attachments";
import { Children, ReactElement, ReactNode, cloneElement, createContext, isValidElement, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { X, FileSpreadsheet, FileText, CheckCircle2, AlertCircle, Info, Inbox, Search, Columns3, ArrowUp, ArrowDown, ArrowUpDown, Trash2 } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { createPortal } from "react-dom";
import { useApp } from "./auth";
import { api, downloadFile } from "./api";
import { srcOf, tr, trMsg } from "./i18n";
export { fmtDate } from "./calendar";

export function useLoad<T = any>(fn: () => Promise<T>, deps: any[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    setLoading(true);
    fn().then((d) => live && (setData(d), setError("")))
      .catch((e) => live && setError(e.message || tr("Error")))
      .finally(() => live && setLoading(false));
    return () => { live = false; };
    // eslint-disable-next-line
  }, [...deps, tick]);
  const reload = useCallback(() => setTick((x) => x + 1), []);
  return { data, error, loading, reload };
}

export const Card = ({ children, className = "" }: { children: ReactNode; className?: string }) => (
  <div className={`tv-card border border-line rounded-2xl card-shadow fade-in ${className}`}>{children}</div>
);

export const PageHeader = ({ title, children }: { title: string; children?: ReactNode }) => {
  const { user } = useApp();
  return (
  <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
    <div><h1 className="tv-title text-xl md:text-2xl font-bold tracking-tight">{tr(title)}</h1>{user?.organization_name && <div className="text-xs text-muted">{tr(user.organization_name)}</div>}</div>
    <div className="flex flex-wrap gap-2 items-center">{children}</div>
  </div>
  );
};

type BtnProps = { children: ReactNode; onClick?: () => void; variant?: "primary" | "ghost" | "danger"; type?: "button" | "submit"; disabled?: boolean; small?: boolean };
/** True inside a screen whose module this person may only VIEW: buttons that change data are not drawn at all. */
export const ReadOnlyCtx = createContext(false);
export const useReadOnly = () => useContext(ReadOnlyCtx);
const labelText = (n: ReactNode): string => Array.isArray(n) ? n.map(labelText).join(" ") : (typeof n === "string" || typeof n === "number") ? String(n) : (n && typeof n === "object" && "props" in (n as any)) ? labelText((n as any).props?.children) : "";
const SAFE_LABEL = /^(view|print|export|download|search|filter|refresh|reload|close|cancel|back|open|details?|show|hide|clear|reset|next|previous|prev|more|apply|today|preview|expand|collapse|copy|see|report|list|ok|done|go|find|statement|history|year|month|week|day|all|yes|no)\b/i;
export const Button = ({ children, onClick, variant = "primary", type = "button", disabled, small }: BtnProps) => {
  const ro = useReadOnly();
  const label = srcOf(labelText(children).replace(/\s+/g, " ").trim());
  if (ro && !SAFE_LABEL.test(label.replace(/^[+\s]+/, ""))) return null;
  const base = "inline-flex items-center justify-center gap-2 rounded-lg font-medium transition duration-150 active:scale-[.97] disabled:opacity-50 disabled:cursor-not-allowed disabled:active:scale-100 ";
  const size = small ? "px-2.5 py-1.5 sm:py-1 text-xs " : "px-4 py-2.5 sm:py-2 text-sm ";
  const v = variant === "primary" ? "btn-primary text-primary-fg hover:brightness-110"
    : variant === "danger" ? "bg-danger/15 text-danger hover:bg-danger/25" : "border border-line hover:bg-surface2";
  return <button type={type} disabled={disabled} onClick={onClick} className={base + size + v}>{children}</button>;
};

const field = "w-full rounded-lg bg-surface2 border border-line px-3 py-2.5 sm:py-2 text-base sm:text-sm outline-none transition duration-150 placeholder:text-muted/60 hover:border-muted/40 focus:border-primary focus:ring-4 focus:ring-primary/20 invalid:border-danger/60";
const Req = ({ on }: { on?: boolean }) => (on ? <span className="text-danger ml-0.5" aria-hidden>*</span> : null);
export const Input = ({ label, ...p }: any) => (
  <label className="block text-sm"><span className="fld-label">{tr(label)}<Req on={p.required} /></span>
    <input {...p} className={field + " mt-1 " + (p.className || "")} /></label>
);
export const Select = ({ label, children, ...p }: any) => (
  <label className="block text-sm"><span className="fld-label">{tr(label)}<Req on={p.required} /></span>
    <select {...p} className={field + " mt-1"}>{children}</select></label>
);
/** A long pick-list shown in groups (e.g. cost codes by type) with a box to filter it by typing. */
export function GroupedSelect({ label, options, groups, value, onChange, required, disabled }: { label: string; options: [string, string][]; groups: Record<string, string>; value: any; onChange: (v: string) => void; required?: boolean; disabled?: boolean }) {
  const [q, setQ] = useState("");
  const [g, setG] = useState("");
  const names = Array.from(new Set(options.map(([a]) => groups[a] || "")));
  const shown = options.filter(([a, b]) => (!g || (groups[a] || "") === g) && (!q.trim() || b.toLowerCase().includes(q.trim().toLowerCase()) || a === String(value)));
  const by: Record<string, [string, string][]> = {};
  shown.forEach((o) => { (by[groups[o[0]] || ""] ||= []).push(o); });
  return <label className="block text-sm"><span className="fld-label">{tr(label)}<Req on={required} /></span>
    {options.length > 12 && <div className="mt-1 flex gap-2">
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={tr("Type to filter…")} className={field + " flex-1"} />
      <select value={g} onChange={(e) => setG(e.target.value)} className={field + " w-44"}><option value="">{tr("All groups")}</option>{names.map((n) => <option key={n} value={n}>{n || tr("Other")}</option>)}</select></div>}
    <select value={value ?? ""} required={required} disabled={disabled} onChange={(e) => onChange(e.target.value)} className={field + " mt-1"}>
      <option value="">—</option>
      {Object.entries(by).map(([n, os]) => <optgroup key={n} label={n || tr("Other")}>{os.map(([a, b]) => <option key={a} value={a}>{b}</option>)}</optgroup>)}
    </select>{options.length > 12 && <div className="text-[11px] text-muted mt-0.5">{tr("{0} of {1} shown", shown.length, options.length)}</div>}</label>;
}
export const TextArea = ({ label, ...p }: any) => (
  <label className="block text-sm"><span className="fld-label">{tr(label)}<Req on={p.required} /></span>
    <textarea {...p} rows={3} className={field + " mt-1"} /></label>
);

const tones: Record<string, string> = {
  green: "bg-success/15 text-success", amber: "bg-warning/15 text-warning", red: "bg-danger/15 text-danger",
  blue: "bg-primary/15 text-primary", gray: "bg-surface2 text-muted",
};
export const Badge = ({ children, tone = "gray" }: { children: ReactNode; tone?: string }) => (
  <span className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs font-medium whitespace-nowrap transition-colors duration-300 ${tones[tone] || tones.gray}`}><i className="w-1.5 h-1.5 rounded-full bg-current opacity-80" aria-hidden />{children}</span>
);

export const STATUS_TONE: Record<string, string> = {
  available: "green", occupied: "blue", under_negotiation: "amber", under_construction: "gray",
  under_renovation: "amber", under_maintenance: "amber", unavailable: "red", closed: "red",
  posted: "green", draft: "amber", reversed: "gray", planned: "gray", operational: "green",
  approved: "green", pending: "amber", suspended: "red", active: "green", terminated: "red", expired: "gray",
  open: "amber", paid: "green", reserved: "blue", checked_in: "green", checked_out: "gray", cancelled: "red", no_show: "red",
  dirty: "amber", cleaning: "blue", inspected: "green", out_of_order: "red", blocked: "red", in_progress: "blue", done: "green",
};
export const STATUS_COLOR: Record<string, string> = {
  occupied: "#247c72", available: "#c49a55", reserved: "#7d8fa3", under_negotiation: "#d49b35",
  under_construction: "#8a9490", under_renovation: "#c9763f", under_maintenance: "#c9763f", unavailable: "#c74f4f", closed: "#9b3a3a",
};
export const pretty = (s: string) => tr((s || "").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()));

export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h); return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-end sm:items-center justify-center p-0 sm:p-4 tv-backdrop backdrop-in" onMouseDown={onClose}>
      <div role="dialog" aria-modal="true" aria-label={tr(title)} onMouseDown={(e) => e.stopPropagation()}
        className={`tv-modal rounded-t-2xl sm:rounded-2xl w-full ${wide ? "max-w-3xl" : "max-w-lg"} max-h-[92dvh] sm:max-h-[90dvh] flex flex-col overflow-hidden modal-in`}>
        <div className="tv-modal-head flex items-center justify-between px-5 py-3.5 shrink-0">
          <h2 className="font-semibold tracking-tight flex items-center gap-2"><span className="tv-modal-dot" aria-hidden />{tr(title)}</h2>
          <button aria-label={tr("Close")} onClick={onClose} className="p-2.5 sm:p-1.5 -m-1 sm:m-0 rounded-lg hover:bg-surface2 transition"><X size={18} /></button>
        </div>
        <div className="p-5 pb-[max(1.25rem,env(safe-area-inset-bottom))] overflow-y-auto overscroll-contain min-h-0 flex-1">{children}</div>
      </div>
    </div>, document.body);
}

export const ErrorBox = ({ msg }: { msg: string }) =>
  msg ? <div className="rounded-lg bg-danger/10 text-danger text-sm px-3 py-2 border border-danger/30">{trMsg(msg)}</div> : null;

export const Skeleton = ({ h = "h-24" }: { h?: string }) => <div className={`shimmer ${h} rounded-xl`} role="status" aria-label={tr("Loading")} />;

export function EmptyState({ title, hint, children }: { title: string; hint?: string; children?: ReactNode }) {
  return (<div className="py-10 text-center fade-in"><div className="mx-auto w-12 h-12 rounded-2xl bg-primary/10 text-primary grid place-items-center mb-3"><Inbox size={22} /></div>
    <div className="font-medium">{tr(title)}</div>{hint && <div className="text-sm text-muted mt-1 max-w-sm mx-auto">{tr(hint)}</div>}{children && <div className="mt-4">{children}</div>}</div>);
}

/* ---------- Table: every table gets sorting, search, pagination, column control and row selection automatically ---------- */
const textOf = (n: any): string => n == null || typeof n === "boolean" ? "" : typeof n === "string" || typeof n === "number" ? String(n)
  : Array.isArray(n) ? n.map(textOf).join(" ") : isValidElement(n) ? textOf((n.props as any).children) : "";
const numOf = (t: string): number | null => { const m = /^[^\d-]*(-?[\d,]*\.?\d+)\s*%?$/.exec(t.trim()); return m ? parseFloat(m[1].replace(/,/g, "")) : null; };
const cmp = (a: string, b: string) => { const x = numOf(a), y = numOf(b); return x !== null && y !== null ? x - y : a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" }); };
const PAGE_SIZES = [10, 25, 50, 100];

export function Table({ head, children, empty, plain, name }: { head: string[]; children: ReactNode; empty?: string; plain?: boolean; name?: string }) {
  const { t } = useApp();
  const rows = Children.toArray(children).filter(isValidElement) as ReactElement<any>[];
  const key = "tv_cols_" + (name || head.join("|"));
  const [hidden, setHidden] = useState<number[]>(() => { try { return JSON.parse(localStorage.getItem(key) || "[]"); } catch { return []; } });
  const [sort, setSort] = useState<{ col: number; dir: 1 | -1 } | null>(null);
  const [q, setQ] = useState(""); const [page, setPage] = useState(0); const [sel, setSel] = useState<Set<any>>(new Set()); const [menu, setMenu] = useState(false); const [fmenu, setFmenu] = useState(false);
  const [colf, setColf] = useState<Record<number, string>>({});
  const [size, setSize] = useState<number>(() => { const n = Number(localStorage.getItem("tv_page_size")); return PAGE_SIZES.includes(n) ? n : 25; });
  const cells = rows.map((r) => Children.toArray(r.props.children).filter(isValidElement) as ReactElement<any>[]);
  // a table is "smart" (search, sort, filters, columns, selection) when every row is a <tr>; rows that do not line up with the header (totals, detail rows) stay below the table, outside search and paging
  const allTr = !plain && rows.length > 0 && rows.every((r) => r.type === "tr");
  const normal = (i: number) => cells[i].length === head.length && cells[i].every((c) => !(c.props as any).colSpan || (c.props as any).colSpan === 1);
  const smart = allTr && rows.some((_, i) => normal(i));
  const data = useMemo(() => rows.map((r, i) => ({ r, c: cells[i], ok: smart && normal(i), t: smart ? cells[i].map((x) => textOf(x)) : [] })).filter((x) => x.ok), [children, smart]);  // eslint-disable-line
  const pinned = useMemo(() => (smart ? rows.filter((_, i) => !normal(i)) : []), [children, smart]);  // eslint-disable-line
  // columns that make a good filter: a short list of repeating values (status, type, unit ...)
  const filterCols = useMemo(() => {
    if (!smart || data.length < 6) return [] as { i: number; vals: string[] }[];
    const out: { i: number; vals: string[] }[] = [];
    head.forEach((h, i) => {
      if (!h) return;
      const vals = Array.from(new Set(data.map((x) => x.t[i]).filter((v) => v && v !== "—")));
      const numeric = vals.filter((v) => numOf(v) !== null).length > vals.length / 2;
      if (vals.length >= 2 && vals.length <= 12 && !numeric && vals.every((v) => v.length <= 30)) out.push({ i, vals: vals.sort((a, b) => a.localeCompare(b)) });
    });
    return out.slice(0, 6);
  }, [data, smart]);  // eslint-disable-line
  // date filter: any column whose cells are dates (2026-12-05 …) can be limited to a From / To range
  const dateCols = useMemo(() => !smart ? [] as number[] : head.map((h, i) => i).filter((i) => {
    const vals = data.map((x) => x.t[i]).filter((v) => v && v !== "—");
    return vals.length >= 2 && vals.filter((v) => /^\d{4}-\d{2}-\d{2}/.test(v)).length >= vals.length * 0.6;
  }), [data, smart]);  // eslint-disable-line
  const [dcol, setDcol] = useState<number | null>(null); const [dfrom, setDfrom] = useState(""); const [dto, setDto] = useState("");
  const dc = dcol !== null && dateCols.includes(dcol) ? dcol : dateCols[0];
  const activeF = Object.values(colf).filter(Boolean).length;
  const shown = useMemo(() => {
    if (!smart) return data;
    const needle = q.trim().toLowerCase();
    let d = needle ? data.filter((x) => x.t.some((t) => t.toLowerCase().includes(needle))) : data;
    Object.entries(colf).forEach(([c, v]) => { if (v) d = d.filter((x) => x.t[Number(c)] === v); });
    if (dc !== undefined && (dfrom || dto)) d = d.filter((x) => { const v = (x.t[dc] || "").slice(0, 10); return /^\d{4}-\d{2}-\d{2}$/.test(v) && (!dfrom || v >= dfrom) && (!dto || v <= dto); });
    if (sort) d = [...d].sort((a, b) => sort.dir * cmp(a.t[sort.col] || "", b.t[sort.col] || ""));
    return d;
  }, [data, q, sort, smart, colf, dc, dfrom, dto]);
  useEffect(() => { setPage(0); }, [q, sort, colf, size, dfrom, dto, dc]);
  const changeSize = (n: number) => { setSize(n); localStorage.setItem("tv_page_size", String(n)); };
  const pager = (total: number, pg: number, pages: number) => total > 0 && (pages > 1 || total > 10) ? (
    <div className="tv-pager flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs text-muted border-t border-line">
      <span>{tr("Showing {0}–{1} of {2}", Math.min(total, pg * size + 1), Math.min(total, pg * size + size), total)}</span>
      <span className="flex items-center gap-1.5">
        <label className="flex items-center gap-1">{tr("Rows per page")}<select value={size} onChange={(e) => changeSize(Number(e.target.value))} className="tv-mini-select" aria-label={tr("Rows per page")}>{PAGE_SIZES.map((n) => <option key={n} value={n}>{n}</option>)}</select></label>
        <Button small variant="ghost" disabled={pg === 0} onClick={() => setPage(0)}>«</Button>
        <Button small variant="ghost" disabled={pg === 0} onClick={() => setPage(pg - 1)}>{t("ui.prev")}</Button>
        <span className="px-1">{t("ui.page")} <b className="text-fg">{pg + 1}</b> {t("ui.of")} {tr(pages)}</span>
        <Button small variant="ghost" disabled={pg >= pages - 1} onClick={() => setPage(pg + 1)}>{t("ui.next")}</Button>
        <Button small variant="ghost" disabled={pg >= pages - 1} onClick={() => setPage(pages - 1)}>»</Button></span></div>) : null;
  if (!smart) {
    // rows that are not plain table rows: no search or sort, but still paged so a long list never becomes one endless page
    const pages = Math.max(1, Math.ceil(rows.length / size)); const pg = Math.min(page, pages - 1);
    return (<div><div className="overflow-x-auto"><table className="tv-table w-full text-sm"><thead><tr className="text-left text-muted border-b border-line">
      {head.map((h, i) => <th key={i} className="py-2.5 px-3 font-medium whitespace-nowrap text-[11px] uppercase tracking-wider">{tr(h)}</th>)}</tr></thead>
      <tbody className="divide-y divide-line">{rows.length > size ? rows.slice(pg * size, pg * size + size) : children}</tbody></table>{empty && !rows.length && <EmptyState title={tr(empty)} />}</div>{pager(rows.length, pg, pages)}</div>);
  }
  const pages = Math.max(1, Math.ceil(shown.length / size)); const pg = Math.min(page, pages - 1);
  const slice = shown.slice(pg * size, pg * size + size);
  const vis = head.map((_, i) => i).filter((i) => !hidden.includes(i));
  const rid = (x: any) => x.r.key ?? x.t.join("|");
  const allOn = slice.length > 0 && slice.every((x) => sel.has(rid(x)));
  const toggleCol = (i: number) => setHidden((h) => { const n = h.includes(i) ? h.filter((x) => x !== i) : [...h, i]; localStorage.setItem(key, JSON.stringify(n)); return n; });
  const csv = (list: typeof data) => downloadCsv(`${(name || head[0] || "table").toLowerCase().replace(/\W+/g, "-")}.csv`, [vis.filter((i) => head[i]).map((i) => head[i]), ...list.map((x) => vis.filter((i) => head[i]).map((i) => x.t[i]))]);
  /** Tapping the empty part of a row opens the record: the first link in the row, or its "Open" button. (Phones show each row as a card; the small link alone is hard to hit.) */
  const openRow = (e: any) => {
    const el = e.target as HTMLElement;
    if (el.closest("a,button,input,select,textarea,label,summary")) return;
    const row = e.currentTarget as HTMLElement;
    const go = row.querySelector("a[href]") as HTMLElement | null
      || (Array.from(row.querySelectorAll("button")).find((b) => (b.textContent || "").trim() === tr("Open")) as HTMLElement | undefined) || null;
    go?.click();
  };
  const tools = data.length > 6 || sel.size > 0 || activeF > 0 || !!q || !!dfrom || !!dto;
  const sortVal = sort ? `${sort.col}:${sort.dir}` : "";
  return (
    <div className="tv-tablewrap">
      {tools && <div className="flex flex-wrap items-center gap-2 px-3 pt-2.5 pb-2">
        <div className="relative w-full sm:w-auto"><Search size={14} className="absolute left-2.5 top-3 sm:top-2.5 text-muted" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("ui.filter")} aria-label={tr("Filter rows")} className="pl-8 pr-3 py-2 sm:py-1.5 rounded-lg bg-surface2 border border-line text-base sm:text-sm outline-none focus:border-primary w-full sm:w-52" /></div>
        <select value={sortVal} onChange={(e) => { const [c, d] = e.target.value.split(":"); setSort(e.target.value ? { col: Number(c), dir: Number(d) as 1 | -1 } : null); }} className="tv-mini-select" aria-label={tr("Sort by")}>
          <option value="">{tr("Sort: original order")}</option>
          {vis.filter((i) => head[i]).flatMap((i) => [<option key={i + "a"} value={`${i}:1`}>{tr(head[i])} ↑</option>, <option key={i + "d"} value={`${i}:-1`}>{tr(head[i])} ↓</option>])}</select>
        {dc !== undefined && <span className="flex flex-wrap items-center gap-1.5 text-xs text-muted">
          {dateCols.length > 1 ? <select value={dc} onChange={(e) => setDcol(Number(e.target.value))} className="tv-mini-select" aria-label={tr("Date column")}>{dateCols.map((i) => <option key={i} value={i}>{tr(head[i])}</option>)}</select> : <span>{tr(head[dc])}</span>}
          <input type="date" value={dfrom} max={dto || undefined} onChange={(e) => setDfrom(e.target.value)} className="tv-mini-select" aria-label={tr("From date")} title={tr("From date")} />
          <span>–</span>
          <input type="date" value={dto} min={dfrom || undefined} onChange={(e) => setDto(e.target.value)} className="tv-mini-select" aria-label={tr("To date")} title={tr("To date")} />
          {(dfrom || dto) && <Button small variant="ghost" onClick={() => { setDfrom(""); setDto(""); }}>{tr("Clear dates")}</Button>}</span>}
        {filterCols.length > 0 && <div className="relative"><Button small variant="ghost" onClick={() => setFmenu(!fmenu)}>{tr("Filters")}{activeF ? ` (${activeF})` : ""}</Button>
          {fmenu && <div className="pop-in absolute left-0 top-9 z-20 glass rounded-xl card-shadow p-3 w-64 space-y-2">
            {filterCols.map(({ i, vals }) => <label key={i} className="block text-xs text-muted">{tr(head[i])}
              <select value={colf[i] || ""} onChange={(e) => setColf((f) => ({ ...f, [i]: e.target.value }))} className="tv-mini-select w-full mt-0.5"><option value="">{tr("All")}</option>{vals.map((v) => <option key={v} value={v}>{v}</option>)}</select></label>)}
            <div className="flex justify-between pt-1"><Button small variant="ghost" onClick={() => setColf({})}>{tr("Clear filters")}</Button><Button small onClick={() => setFmenu(false)}>{tr("Close")}</Button></div></div>}</div>}
        <span className="text-xs text-muted">{tr(shown.length)} {t("ui.of")} {tr(data.length)}</span>
        {sel.size > 0 && <span className="flex items-center gap-2 text-xs"><b>{tr(sel.size)} {t("ui.selected")}</b>
          <Button small variant="ghost" onClick={() => csv(data.filter((x) => sel.has(rid(x))))}>{t("ui.exportSel")}</Button>
          <Button small variant="ghost" onClick={() => setSel(new Set())}>{t("ui.clear")}</Button></span>}
        <div className="ml-auto flex items-center gap-1.5 relative">
          <Button small variant="ghost" onClick={() => csv(shown)}><FileSpreadsheet size={13} />{tr("CSV")}</Button>
          <Button small variant="ghost" onClick={() => setMenu(!menu)}><Columns3 size={13} />{t("ui.columns")}</Button>
          {menu && <div className="pop-in absolute right-0 top-9 z-20 glass rounded-xl card-shadow p-2 min-w-44" onMouseLeave={() => setMenu(false)}>
            {head.map((h, i) => h && <label key={i} className="flex items-center gap-2 px-2 py-1 text-sm rounded hover:bg-surface2 cursor-pointer"><input type="checkbox" checked={!hidden.includes(i)} onChange={() => toggleCol(i)} disabled={!hidden.includes(i) && vis.length <= 1} />{tr(h)}</label>)}</div>}
        </div></div>}
      <div className="overflow-x-auto tv-scroll">
        <table className="tv-table w-full text-sm tv-stack">
          <thead><tr className="text-left text-muted border-b border-line">
            <th className="w-8 px-3 tv-sel"><input type="checkbox" aria-label={tr("Select all rows on this page")} checked={allOn} onChange={() => setSel((s) => { const n = new Set(s); slice.forEach((x) => (allOn ? n.delete(rid(x)) : n.add(rid(x)))); return n; })} /></th>
            {vis.map((i) => <th key={i} aria-sort={sort?.col === i ? (sort.dir === 1 ? "ascending" : "descending") : "none"} className="py-2.5 px-3 font-medium whitespace-nowrap text-[11px] uppercase tracking-wider">
              {head[i] ? <button className="inline-flex items-center gap-1 hover:text-fg transition" onClick={() => setSort(sort?.col === i ? (sort.dir === 1 ? { col: i, dir: -1 } : null) : { col: i, dir: 1 })}>
                {tr(head[i])}{sort?.col === i ? (sort.dir === 1 ? <ArrowUp size={12} /> : <ArrowDown size={12} />) : <ArrowUpDown size={11} className="opacity-30" />}</button> : null}</th>)}</tr></thead>
          <tbody className="divide-y divide-line">
            {slice.map((x) => cloneElement(x.r, { className: `${x.r.props.className || ""} ${sel.has(rid(x)) ? "bg-primary/10" : ""}`, onClick: (e: any) => { if (x.r.props.onClick) x.r.props.onClick(e); else openRow(e); } },
              <td key="sel" className="px-3 w-8 tv-sel"><input type="checkbox" aria-label={tr("Select row")} checked={sel.has(rid(x))} onChange={() => setSel((s) => { const n = new Set(s); n.has(rid(x)) ? n.delete(rid(x)) : n.add(rid(x)); return n; })} /></td>,
              ...vis.map((i) => cloneElement(x.c[i], { key: i, "data-label": head[i] || "" }))))}
            {pinned}
          </tbody></table></div>
      {!shown.length && <EmptyState title={data.length ? t("ui.nomatch") : empty || tr("Nothing here yet")} />}
      {pager(shown.length, pg, pages)}
    </div>
  );
}
/** Bulk-entry sheets: Enter moves to the next input down the column (like a spreadsheet) instead of submitting. */
export const sheetKeys = (e: any) => {
  if (e.key !== "Enter" || e.target.tagName !== "INPUT") return;
  e.preventDefault();
  const col = e.target.closest("td")?.cellIndex; const row = e.target.closest("tr")?.nextElementSibling;
  (row?.children[col]?.querySelector("input") as HTMLInputElement | null)?.focus();
};
/** Progress strip above a bulk sheet: how many of the rows have a value. */
export const SheetProgress = ({ done, total, label }: { done: number; total: number; label: string }) => (
  <div className="sheet-progress"><div className="flex justify-between text-xs"><b>{label}</b><span className="text-muted">{tr(done)} / {tr(total)}</span></div>
    <div className="sheet-bar"><span style={{ width: `${total ? Math.round((done / total) * 100) : 0}%` }} /></div></div>);

export const Td = ({ children, right, className = "", colSpan, ...rest }: any) =>
  <td colSpan={colSpan} data-label={rest["data-label"]} className={`py-2 px-3 ${right ? "text-right num" : ""} ${className}`}>{children}</td>;

export function downloadCsv(name: string, rows: (string | number)[][]) {
  const csv = rows.map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(",")).join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8" }));
  a.download = name; a.click();
}

export const isoLocal = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
/** Today in the user's own time zone (toISOString would give the UTC date, which is yesterday for the first hours of the day east of Greenwich, e.g. Addis Ababa). */
export const today = () => isoLocal(new Date());
export const addDays = (iso: string, n: number) => { const d = new Date(iso + "T00:00:00"); d.setDate(d.getDate() + n); return isoLocal(d); };

/** Counts the first number in a text up from zero (600 ms). Plain text under reduced motion. */
export function CountUp({ value }: { value: string }) {
  const m = /^([^\d-]*)(-?[\d,]*\.?\d+)(.*)$/.exec(value);
  const target = m ? parseFloat(m[2].replace(/,/g, "")) : NaN;
  const [v, setV] = useState(0);
  useEffect(() => {
    if (!m || window.matchMedia("(prefers-reduced-motion: reduce)").matches) { setV(target); return; }
    let raf = 0; const t0 = performance.now();
    const step = (t: number) => { const p = Math.min(1, (t - t0) / 600); setV(target * (1 - Math.pow(1 - p, 3))); if (p < 1) raf = requestAnimationFrame(step); };
    raf = requestAnimationFrame(step); return () => cancelAnimationFrame(raf);
  }, [value]);  // eslint-disable-line
  if (!m) return <>{tr(value)}</>;
  const dec = (m[2].split(".")[1] || "").length; const grouped = m[2].includes(",");
  const txt = v.toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec, useGrouping: grouped });
  return <>{tr(m[1])}{tr(txt)}{tr(m[3])}</>;
}

export const Stat = ({ label, value, sub, tone, icon: Icon }: { label: string; value: string; sub?: string; tone?: string; icon?: any }) => (
  <Card className="p-3.5 hover-lift"><div className="flex items-start justify-between gap-2"><div className="text-[11px] uppercase tracking-wide text-muted">{tr(label)}</div>
    {Icon && <span className="w-7 h-7 rounded-lg bg-primary/10 text-primary grid place-items-center shrink-0"><Icon size={15} /></span>}</div>
    <div className={`mt-1 text-xl font-semibold num ${tone || ""}`}><CountUp value={value} /></div>
    {sub && <div className="text-xs text-muted mt-0.5">{tr(sub)}</div>}</Card>
);

export function Tabs({ tabs, value, onChange }: { tabs: [string, string][]; value: string; onChange: (v: string) => void }) {
  return (<div className="flex gap-1 mb-4 border-b border-line overflow-x-auto">
    {tabs.map(([k, l]) => <button key={k} onClick={() => onChange(k)}
      role="tab" aria-selected={value === k} className={`px-3 py-2 text-sm whitespace-nowrap border-b-2 -mb-px transition duration-200 ${value === k ? "border-primary text-primary font-medium" : "border-transparent text-muted hover:text-fg"}`}>{tr(l)}</button>)}
  </div>);
}

/** Run an API action, show errors in an alert (kept simple for front-desk style one-click operations). */
export async function act(fn: () => Promise<any>, then?: () => void) {
  try { await fn(); then && then(); } catch (e: any) { toast(e.message || tr("Something went wrong"), "error"); }
}

/* ---------- Toasts (module-level so any code, including act(), can raise one) ---------- */
type ToastItem = { id: number; msg: string; kind: "success" | "error" | "info" };
let toastSeq = 0; const toastSubs = new Set<(t: ToastItem) => void>();
export function toast(msg: string, kind: ToastItem["kind"] = "info") { const t = { id: ++toastSeq, msg, kind }; toastSubs.forEach((f) => f(t)); }
export function ToastHost() {
  const [items, setItems] = useState<ToastItem[]>([]);
  useEffect(() => {
    const f = (t: ToastItem) => { setItems((x) => [...x.slice(-3), t]); setTimeout(() => setItems((x) => x.filter((y) => y.id !== t.id)), t.kind === "error" ? 7000 : 3500); };
    toastSubs.add(f); return () => { toastSubs.delete(f); };
  }, []);
  const Ico = { success: CheckCircle2, error: AlertCircle, info: Info };
  const col = { success: "text-success", error: "text-danger", info: "text-primary" };
  return (<div className="fixed bottom-4 right-4 z-[60] flex flex-col gap-2 w-[min(92vw,360px)]" role="region" aria-live="polite" aria-label={tr("Notifications")}>
    {items.map((t) => { const I = Ico[t.kind]; return (
      <div key={t.id} role={t.kind === "error" ? "alert" : "status"} className="toast-in glass rounded-xl px-3.5 py-3 flex gap-2.5 items-start card-shadow">
        <I size={18} className={`${col[t.kind]} shrink-0 mt-0.5`} /><div className="text-sm flex-1">{trMsg(t.msg)}</div>
        <button aria-label={tr("Dismiss")} className="text-muted hover:text-fg" onClick={() => setItems((x) => x.filter((y) => y.id !== t.id))}><X size={14} /></button></div>); })}
  </div>);
}

export type Field = { showIf?: (v: any) => boolean; optionsFor?: (v: any) => [string, string][]; k: string; label: string; type?: "text" | "number" | "date" | "select" | "textarea" | "email" | "checkbox"; options?: [string, string][]; required?: boolean; step?: string; def?: any; hint?: string; disabled?: boolean;
  /** Pick-list the company may extend with "Add new" (see backend core/options.py), e.g. "unit_type", "payment_frequency". */ addable?: string;
  /** For long pick-lists: option value → group heading. The list is shown grouped, with a type-to-filter box. */ groups?: Record<string, string> };

/** A drop-down whose list the company can extend: the last entry is "Add new...", which asks for a name (and, for billing frequency, the months one period lasts). */
export function OptionSelect({ group, label, value, onChange, required, fallback, hint }: { group: string; label: string; value: any; onChange: (v: string) => void; required?: boolean; fallback?: [string, string][]; hint?: string }) {
  const [opts, setOpts] = useState<any[] | null>(null);
  const [adding, setAdding] = useState(false); const [name, setName] = useState(""); const [months, setMonths] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const load = useCallback(() => api(`/options/?group=${group}`).then(setOpts).catch(() => setOpts([])), [group]);
  useEffect(() => { load(); }, [load]);
  const list: [string, string][] = opts && opts.length ? opts.map((o) => [o.value, o.label] as [string, string]) : fallback || [];
  const values = new Set(list.map(([a]) => a));
  const needMonths = group === "payment_frequency";
  const add = async () => {
    setBusy(true); setErr("");
    try { const r = await api("/options/", { method: "POST", body: { group, label: name, ...(needMonths ? { months } : {}) } }); await load(); onChange(r.value); setAdding(false); setName(""); setMonths(""); toast(tr("Added to the list."), "success"); }
    catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  };
  return (<div>
    <Select label={tr(label)} required={required} value={adding ? "__new__" : value ?? ""} onChange={(e: any) => { if (e.target.value === "__new__") setAdding(true); else { setAdding(false); onChange(e.target.value); } }}>
      <option value="">—</option>{list.map(([a, b]) => <option key={a} value={a}>{tr(b)}</option>)}
      {value && !values.has(value) && !adding && <option value={value}>{tr(value)}</option>}
      <option value="__new__">{tr("➕ Add new…")}</option></Select>
    {hint && <div className="text-[11px] text-muted mt-0.5">{tr(hint)}</div>}
    {adding && <div className="mt-2 rounded-lg border border-line p-2 space-y-2">
      <Input label={tr("Name of the new choice")} value={name} onChange={(e: any) => setName(e.target.value)} />
      {needMonths && <Input label={tr("Months in one billing period")} type="number" min="1" max="120" value={months} onChange={(e: any) => setMonths(e.target.value)} />}
      {err && <div className="text-xs text-danger">{tr(err)}</div>}
      <div className="flex gap-2 justify-end"><Button type="button" small variant="ghost" onClick={() => { setAdding(false); setErr(""); }}>{tr("Cancel")}</Button><Button type="button" small onClick={add} disabled={busy || !name.trim()}>{tr("Add")}</Button></div></div>}
  </div>);
}

export function FormModal({ title, fields, initial, onSubmit, onClose, wide, docs, onValues }:
  { title: string; fields: Field[]; initial?: any; onSubmit: (v: any) => Promise<any>; onClose: () => void; wide?: boolean; docs?: string; onValues?: (v: any) => void }) {
  const [pend, setPend] = useState<Pending[]>([]);
  const [v, setV] = useState<any>(() => { const o: any = { ...(initial || {}) }; fields.forEach((f) => { if (o[f.k] === undefined && f.def !== undefined) o[f.k] = f.def; }); return o; });
  const { t, user } = useApp();
  useEffect(() => { onValues?.(v); }, [v.check_in, v.check_out, v.room_type]);   // lets a screen react to values typed in the form (e.g. list free rooms)
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const submit = async (e: any) => {
    e.preventDefault(); setErr(""); setBusy(true);
    try {
      const rec = await onSubmit(v);
      if (docs && pend.length && rec?.id) { const bad = await uploadPending(docs, rec.id, pend); if (bad) toast(tr("{0} document(s) could not be attached. Open the record and use the paperclip to retry.", bad), "error"); }
      toast(t("ui.saved"), "success"); onClose(); } catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  };
  return (
    <Modal title={tr(title)} onClose={onClose} wide={wide}>
      <form onSubmit={submit} className="space-y-4 tv-form">
        {(initial?.company_name || user?.organization_name) && <div className="text-xs text-muted">{tr("Company:")}{" "}<b className="text-fg">{initial?.company_name || user?.organization_name}</b></div>}
        <div className="grid gap-x-4 gap-y-3.5 sm:grid-cols-2 tv-form-grid">
          {fields.filter((f) => !f.showIf || f.showIf(v)).map((f) => {
            const p: any = { label: f.label, value: v[f.k] ?? "", required: f.required, disabled: f.disabled, onChange: (e: any) => setV({ ...v, [f.k]: f.type === "checkbox" ? e.target.checked : e.target.value }) };
            const cls = f.type === "textarea" ? "sm:col-span-2" : "";
            return <div key={f.k} className={cls}>
              {f.type === "select" && f.addable ? <OptionSelect group={f.addable} label={tr(f.label)} required={f.required} value={v[f.k]} fallback={f.options} onChange={(x) => setV((o: any) => ({ ...o, [f.k]: x }))} />
                : f.type === "select" && f.groups ? <GroupedSelect label={f.label} options={(f.optionsFor ? f.optionsFor(v) : f.options) || []} groups={f.groups} value={v[f.k]} required={f.required} disabled={f.disabled} onChange={(x) => setV((o: any) => ({ ...o, [f.k]: x }))} />
                : f.type === "select" ? <Select {...p}><option value="">—</option>{(f.optionsFor ? f.optionsFor(v) : f.options)?.map(([a, b]) => <option key={a} value={a}>{tr(b)}</option>)}</Select>
                : f.type === "textarea" ? <TextArea {...p} />
                : f.type === "checkbox" ? <label className="tv-check flex items-center gap-2 text-sm mt-5"><input type="checkbox" checked={!!v[f.k]} onChange={p.onChange} />{tr(f.label)}</label>
                : <Input {...p} type={f.type || "text"} step={f.step} />}
              {f.hint && <div className="text-[11px] text-muted mt-0.5">{tr(f.hint)}</div>}</div>;
          })}
        </div>
        {docs && (initial?.id ? <div className="rounded-xl border border-line p-3"><div className="text-sm font-medium mb-2">{tr("Documents")}</div><Attachments target={docs} id={initial.id} /></div> : <DocPicker target={docs} items={pend} setItems={setPend} />)}
        <ErrorBox msg={err} />
        <div className="flex justify-end gap-2 tv-form-actions"><Button variant="ghost" onClick={onClose}>{t("common.cancel")}</Button><Button type="submit" disabled={busy}>{busy ? t("ui.saving") : t("common.save")}</Button></div>
      </form>
    </Modal>
  );
}

/** The company's own bank accounts, for the "Paid from / Received into" pick on payment forms. `bankField(banks)` is a ready form field:
 * it shows only when the company has set up two or more bank accounts and the method is not cash; blank = the default account. */
export function useBanks() { const [rows, setRows] = useState<any[]>([]); useEffect(() => { api("/accounting/bank-accounts/?is_active=true").then((d: any) => setRows(Array.isArray(d) ? d : d?.results || [])).catch(() => setRows([])); }, []); return rows; }
export function bankField(banks: any[], methodKey = "method"): Field {
  return { k: "bank_account", label: "Bank account", type: "select", options: banks.map((b: any) => [String(b.id), `${b.name}${b.is_default ? " (default)" : ""}`] as [string, string]),
    hint: "Which of your bank accounts this money goes through. Blank = the default account.", showIf: (v: any) => banks.length > 1 && !!v[methodKey] && v[methodKey] !== "cash" };
}

/** Excel + PDF download buttons for a report. `kind` is the export name; `params` are added to the query (as_of, start, end, tenant). */
export function ExportButtons({ kind, params = {} }: { kind: string; params?: Record<string, string | number | undefined | null> }) {
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const go = async (fmt: "xlsx" | "pdf") => {
    setBusy(fmt); setErr("");
    try {
      const q = new URLSearchParams({ fmt });
      Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "") q.set(k, String(v)); });
      await downloadFile(`/export/${kind}/?${q}`, `${kind}.${fmt}`);
    } catch (e: any) { setErr(e.message || tr("Export failed")); }
    setBusy("");
  };
  return (
    <span className="inline-flex items-center gap-2">
      <Button variant="ghost" small disabled={!!busy} onClick={() => go("xlsx")}><FileSpreadsheet size={14} className="inline mr-1" />{busy === "xlsx" ? "…" : tr("Excel")}</Button>
      <Button variant="ghost" small disabled={!!busy} onClick={() => go("pdf")}><FileText size={14} className="inline mr-1" />{busy === "pdf" ? "…" : tr("PDF")}</Button>
      {err && <span className="text-xs text-red-400">{tr(err)}</span>}
    </span>
  );
}

/** Quick-create support: a link such as /payments?new=1 opens that page's create dialog once. */
export function useQuickNew(open: () => void) {
  const [sp, setSp] = useSearchParams();
  useEffect(() => {
    if (sp.get("new")) { open(); const n = new URLSearchParams(sp); n.delete("new"); setSp(n, { replace: true }); }
  }, [sp]);  // eslint-disable-line
}

/* ---------- Footer (text comes from System Administration → Settings) ---------- */
export const FOOTER_DEFAULTS: Record<string, any> = { "brand.footer_enabled": true, "brand.footer_left": "© {year}, Powered by TRIPLEVOX ENGINEERING PLC", "brand.footer_right": "TripleVox Engineering PLC", "brand.footer_link": "", "brand.footer_color": "#0f9d58" };
export function FooterBar({ s: given }: { s: Record<string, any> }) {
  const s = { ...FOOTER_DEFAULTS, ...Object.fromEntries(Object.entries(given || {}).filter(([, v]) => v !== undefined)) };
  if (s["brand.footer_enabled"] === false) return null;
  const year = String(new Date().getFullYear());
  const fix = (x: any) => String(x ?? "").replace("{year}", year);
  const left = fix(s["brand.footer_left"]); const right = fix(s["brand.footer_right"]); const link = s["brand.footer_link"];
  const hl = s["brand.footer_color"] || "var(--c-primary)";
  const m = /^(.*?)(Powered by )(.*)$/i.exec(left);
  return (<footer className="shrink-0 px-4 md:px-8 py-3 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-xs text-muted" role="contentinfo">
    <span>{m ? <>{tr(m[1])}{tr(m[2])}<b className="tracking-wide" style={{ color: hl }}>{tr(m[3])}</b></> : left}</span>
    {right && (link ? <a href={link} target="_blank" rel="noopener noreferrer" className="font-semibold hover:underline" style={{ color: hl }}>{tr(right)}</a> : <span className="font-semibold" style={{ color: hl }}>{tr(right)}</span>)}
  </footer>);
}



/** Delete button for records nothing else depends on. The server refuses (with a plain reason) when the record is in use. */
export function DeleteBtn({ path, what, onDone }: { path: string; what: string; onDone: () => void }) {
  if (useReadOnly()) return null;
  return <Button small variant="ghost" onClick={() => { if (!window.confirm(tr("Delete {0}? This cannot be undone.", what))) return; act(() => api(path, { method: "DELETE" }), () => { toast(tr("Deleted"), "success"); onDone(); }); }}><Trash2 size={13} />{tr("Delete")}</Button>;
}
