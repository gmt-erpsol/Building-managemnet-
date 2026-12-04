import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { useScope } from "../scope";
import { Meter } from "../charts";
import { Badge, Card, EmptyState, ErrorBox, Modal, PageHeader, STATUS_COLOR, STATUS_TONE, Skeleton, fmtDate, pretty, useLoad } from "../ui";
import { tr } from "../i18n";

/** Interactive building explorer. Isometric stack of the building's real floors; each slab is tiled with that floor's real units.
 *  Select a floor to get a unit map; select a unit to see its tenant and lease. This is a layout of records in the system, not architectural drawings. */
const W = 230, Hh = 120, T = 22, GAP = 10;
const colorOf = (s: string) => STATUS_COLOR[s] || "#94a3b8";

function grid(n: number) { const cols = Math.max(1, Math.ceil(Math.sqrt(n * 1.5))); return { cols, rows: Math.max(1, Math.ceil(n / cols)) }; }

function IsoBuilding({ rows, sel, onSel, hoverUnit, setHoverUnit }: { rows: any[]; sel: number | null; onSel: (id: number) => void; hoverUnit: any; setHoverUnit: (u: any) => void }) {
  const cx = 150, topPad = 40, step = T + GAP + 38;
  const height = topPad + rows.length * step + Hh + T;
  const P = (oy: number, u: number, v: number) => `${(cx + (u - v) * (W / 2)).toFixed(1)},${(oy + (u + v) * (Hh / 2)).toFixed(1)}`;
  return (
    <svg viewBox={`0 0 300 ${Math.max(220, height)}`} className="w-full h-auto max-h-[640px]" role="group" aria-label={tr("Building floors")}>
      <defs><linearGradient id="slabL" x1="0" x2="1"><stop offset="0" stopColor="var(--c-surface2)" /><stop offset="1" stopColor="var(--c-surface)" /></linearGradient></defs>
      {rows.map((f, i) => {
        const oy = topPad + i * step, on = sel === f.id, n = f.units.length, g = grid(n), occ = f.units.filter((u: any) => u.status === "occupied").length;
        return (
          <g key={f.id} onClick={() => onSel(f.id)} tabIndex={0} role="button" aria-label={tr("{0}, {1} of {2} units occupied", f.name || "Level " + f.level, occ, n)} aria-pressed={on}
            onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onSel(f.id)} style={{ cursor: "pointer", transition: "transform .35s var(--ease)", transform: on ? "translateY(-10px)" : "none", outline: "none" }} className="iso-floor">
            <polygon points={`${P(oy, 0, 1)} ${P(oy, 1, 1)} ${P(oy + T, 1, 1)} ${P(oy + T, 0, 1)}`} fill="var(--c-surface2)" stroke="var(--c-line)" />
            <polygon points={`${P(oy, 1, 0)} ${P(oy, 1, 1)} ${P(oy + T, 1, 1)} ${P(oy + T, 1, 0)}`} fill="color-mix(in srgb, var(--c-surface2) 70%, black)" stroke="var(--c-line)" />
            <polygon points={`${P(oy, 0, 0)} ${P(oy, 1, 0)} ${P(oy, 1, 1)} ${P(oy, 0, 1)}`} fill="var(--c-surface)" stroke={on ? "var(--c-accent)" : "var(--c-line)"} strokeWidth={on ? 2 : 1}
              style={{ filter: on ? "drop-shadow(0 0 10px color-mix(in srgb, var(--c-accent) 60%, transparent))" : "none" }} />
            {f.units.map((u: any, k: number) => {
              const c = k % g.cols, r = Math.floor(k / g.cols), u0 = (c + 0.1) / g.cols, u1 = (c + 0.9) / g.cols, v0 = (r + 0.1) / g.rows, v1 = (r + 0.9) / g.rows;
              return <polygon key={u.id} points={`${P(oy, u0, v0)} ${P(oy, u1, v0)} ${P(oy, u1, v1)} ${P(oy, u0, v1)}`} fill={colorOf(u.status)} opacity={hoverUnit?.id === u.id ? 1 : 0.78}
                stroke={u.status === "occupied" ? "none" : "var(--c-bg)"} strokeDasharray={u.status === "occupied" ? undefined : "2 2"}
                onMouseEnter={() => setHoverUnit(u)} onMouseLeave={() => setHoverUnit(null)}><title>{`${u.code} · ${pretty(u.status)}`}</title></polygon>;
            })}
            <text x={cx - W / 2 - 6} y={oy + Hh / 2 + 4} textAnchor="end" fontSize="11" fontWeight={on ? 700 : 500} fill={on ? "var(--c-accent)" : "var(--c-muted)"}>{f.name || `L${f.level}`}</text>
            <text x={cx + W / 2 + 6} y={oy + Hh / 2 + 4} fontSize="10" fill="var(--c-muted)">{n ? `${Math.round((occ / n) * 100)}%` : "—"}</text>
          </g>);
      })}
    </svg>);
}

export default function Stacking() {
  const { t } = useApp();
  const { buildingId } = useScope();
  const blds = useLoad(() => fetchAll("/buildings/"), []);
  const floors = useLoad(() => fetchAll("/floors/"), []);
  const units = useLoad(() => fetchAll("/units/"), []);
  const leases = useLoad(() => fetchAll("/leasing/leases/").catch(() => []), []);
  const aging = useLoad(() => api("/billing/aging/").catch(() => null), []);
  const [bid, setBid] = useState(""); const [fid, setFid] = useState<number | null>(null); const [sel, setSel] = useState<any>(null);
  const [only, setOnly] = useState(""); const [hover, setHover] = useState<any>(null);
  const loading = blds.loading || floors.loading || units.loading;
  const list = (blds.data || []).filter((b: any) => !buildingId || String(b.id) === buildingId);
  const b = list.find((x: any) => String(x.id) === bid) || list[0];
  const rows = useMemo(() => !b ? [] : (floors.data || []).filter((f: any) => f.building === b.id).sort((x: any, y: any) => y.level - x.level)
    .map((f: any) => ({ ...f, units: (units.data || []).filter((u: any) => u.floor === f.id).sort((x: any, y: any) => String(x.code).localeCompare(String(y.code), undefined, { numeric: true })) })), [b, floors.data, units.data]);
  useEffect(() => { if (rows.length && !rows.some((r: any) => r.id === fid)) setFid(rows[0].id); }, [rows]);  // eslint-disable-line
  const floor = rows.find((r: any) => r.id === fid);
  const all = rows.flatMap((r: any) => r.units);
  const counts: Record<string, number> = {}; all.forEach((u: any) => { counts[u.status] = (counts[u.status] || 0) + 1; });
  const leaseOf = (u: any) => (leases.data || []).find((l: any) => l.unit === u.id && l.status === "active");
  const owes = (tenantId: number) => Number((aging.data?.rows || []).find((r: any) => r.tenant_id === tenantId)?.total || 0);
  const lease = sel ? leaseOf(sel) : null;
  return (
    <div>
      <PageHeader title={t("nav.stacking")}>
        {list.length > 0 && <select aria-label={tr("Building")} value={b ? String(b.id) : ""} onChange={(e) => { setBid(e.target.value); setFid(null); }} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm">
          {list.map((x: any) => <option key={x.id} value={x.id}>{tr(x.code)} {tr(x.name)}</option>)}</select>}
      </PageHeader>
      <ErrorBox msg={blds.error || floors.error || units.error} />
      {loading && <Skeleton h="h-72" />}
      {!loading && !b && <Card><EmptyState title={tr("No buildings yet")} hint={tr("Create a building and its floors first; they appear here as a stack.")}><Link className="text-primary hover:underline" to="/structure">{tr("Open Structure")}</Link></EmptyState></Card>}
      {!loading && b && <>
        <div className="flex flex-wrap items-center gap-2 mb-4 text-sm">
          <span className="text-muted mr-1">{tr("{0} units · {1}% occupied", all.length, all.length ? Math.round(((counts.occupied || 0) / all.length) * 100) : 0)}</span>
          {Object.entries(counts).map(([k, v]) => (
            <button key={k} onClick={() => setOnly(only === k ? "" : k)} aria-pressed={only === k} className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition ${only === k ? "border-primary bg-primary/15" : "border-line hover:bg-surface2"}`}>
              <i className="w-2.5 h-2.5 rounded-sm" style={{ background: colorOf(k) }} />{pretty(k)} <b className="num">{tr(v)}</b></button>))}
        </div>
        {!rows.length ? <Card><EmptyState title={tr("This building has no floors yet")} /></Card> :
          <div className="grid gap-4 lg:grid-cols-[minmax(280px,380px)_1fr]">
            <Card className="p-3 relative bg-gradient-to-b from-primary/10 to-transparent"><IsoBuilding rows={rows} sel={fid} onSel={setFid} hoverUnit={hover} setHoverUnit={setHover} />
              {hover && <div className="absolute left-3 bottom-3 glass rounded-lg px-3 py-2 text-xs pointer-events-none"><b>{tr(hover.code)}</b> · {pretty(hover.status)} · {tr(hover.area_sqm)} m²</div>}</Card>
            <div className="space-y-4">
              {floor && <Card className="p-4 fade-in" key={floor.id}>
                <div className="flex flex-wrap items-center justify-between gap-2 mb-3"><div><h2 className="font-semibold">{floor.name || tr("Level {0}", floor.level)}</h2><div className="text-xs text-muted">{tr("{0} · level {1}", pretty(floor.usage || floor.intended_usage), floor.level)}</div></div>
                  <div className="w-48"><Meter label={tr("Occupied")} right={`${floor.units.filter((u: any) => u.status === "occupied").length}/${floor.units.length}`} value={floor.units.filter((u: any) => u.status === "occupied").length} max={floor.units.length || 1} /></div></div>
                {floor.units.length ? <div className="grid gap-2" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(116px, 1fr))" }}>{floor.units.map((u: any) => {
                  const l = u.status === "occupied" ? leaseOf(u) : null, dim = only && u.status !== only;
                  return (<button key={u.id} onClick={() => setSel(u)} aria-label={`${u.code}, ${pretty(u.status)}${l ? ", " + l.tenant_name : ""}`}
                    className={`hover-lift text-left rounded-xl border px-3 py-2 transition ${dim ? "opacity-25" : ""}`}
                    style={{ background: `color-mix(in srgb, ${colorOf(u.status)} 14%, var(--c-surface))`, borderColor: `color-mix(in srgb, ${colorOf(u.status)} 55%, transparent)`, borderStyle: u.status === "occupied" ? "solid" : "dashed" }}>
                    <div className="font-semibold num text-sm">{tr(u.code)}</div><div className="text-[11px] text-muted num">{tr(u.area_sqm)} m²</div>
                    <div className="text-[11px] mt-1 truncate" style={{ color: colorOf(u.status) }}>{l ? l.tenant_name : pretty(u.status)}</div></button>);
                })}</div> : <EmptyState title={tr("No units on this floor")} />}
              </Card>}
              <p className="text-xs text-muted">{tr("Solid border = occupied, dashed = not occupied. Built from the units in the system, not from architectural drawings.")}</p>
            </div>
          </div>}
      </>}
      {sel && <Modal title={tr("Unit {0}", sel.code)} onClose={() => setSel(null)}>
        <dl className="grid grid-cols-2 gap-3 text-sm">
          <div><dt className="text-muted text-xs">{tr("Status")}</dt><dd><Badge tone={STATUS_TONE[sel.status]}>{pretty(sel.status)}</Badge></dd></div>
          <div><dt className="text-muted text-xs">{tr("Area")}</dt><dd className="num">{tr(sel.area_sqm)} m²</dd></div>
          {sel.unit_type && <div><dt className="text-muted text-xs">{tr("Type")}</dt><dd>{pretty(sel.unit_type)}</dd></div>}
          {sel.base_rate_per_sqm !== undefined && <div><dt className="text-muted text-xs">{tr("Base rate / m²")}</dt><dd className="num">{money(sel.base_rate_per_sqm)}</dd></div>}</dl>
        {lease ? <div className="mt-4 rounded-xl border border-line p-3 text-sm space-y-1.5">
          <div className="section-title">{tr("Current lease")}</div>
          <div className="flex justify-between"><span className="text-muted">{tr("Tenant")}</span><b>{tr(lease.tenant_name)}</b></div>
          <div className="flex justify-between"><span className="text-muted">{tr("Contract")}</span><span className="num">{tr(lease.contract_no)}</span></div>
          <div className="flex justify-between"><span className="text-muted">{tr("Term")}</span><span className="num">{fmtDate(lease.start_date)} → {fmtDate(lease.end_date)}</span></div>
          <div className="flex justify-between"><span className="text-muted">{tr("Monthly rent")}</span><b className="num">{money(lease.monthly_rent)}</b></div>
          {aging.data && <div className="flex justify-between"><span className="text-muted">{tr("Tenant owes now")}</span><b className={`num ${owes(lease.tenant) > 0 ? "text-warning" : "text-success"}`}>{money(owes(lease.tenant))}</b></div>}
        </div> : <p className="mt-4 text-sm text-muted">{sel.status === "occupied" ? tr("No active lease record was found for this unit.") : tr("No active lease on this unit.")}</p>}
        <div className="mt-4 flex gap-3 text-sm"><Link to="/leases" className="text-primary hover:underline">{tr("Leases")}</Link><Link to="/tenants" className="text-primary hover:underline">{tr("Tenants")}</Link><Link to="/receivables" className="text-primary hover:underline">{tr("Receivables")}</Link></div></Modal>}
    </div>
  );
}
