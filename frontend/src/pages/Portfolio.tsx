import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Building2, Search, X } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useScope } from "../scope";
import BuildingArt from "../BuildingArt";
import { Badge, EmptyState, ErrorBox, PageHeader, STATUS_COLOR, STATUS_TONE, Skeleton, fmtDate, pretty, useLoad } from "../ui";
import { tr } from "../i18n";

const colorOf = (s: string) => STATUS_COLOR[s] || "#8b9186";

/** Property portfolio explorer. Every building, floor, unit, tenant and lease shown here is read from the application's records. */
export default function Portfolio() {
  const { buildingId } = useScope();
  const [sp, setSp] = useSearchParams();
  const blds = useLoad(() => fetchAll("/buildings/"), []);
  const props = useLoad(() => fetchAll("/properties/").catch(() => []), []);
  const floors = useLoad(() => fetchAll("/floors/"), []);
  const units = useLoad(() => fetchAll("/units/"), []);
  const leases = useLoad(() => fetchAll("/leasing/leases/").catch(() => []), []);
  const aging = useLoad(() => api("/billing/aging/").catch(() => null), []);
  const [fid, setFid] = useState<number | null>(null); const [uid, setUid] = useState<number | null>(null);
  const [only, setOnly] = useState(""); const [q, setQ] = useState("");
  const loading = blds.loading || floors.loading || units.loading;

  const list: any[] = (blds.data || []).filter((b: any) => !buildingId || String(b.id) === buildingId);
  const bid = Number(sp.get("building")) || list[0]?.id || 0;
  const b = list.find((x: any) => x.id === bid) || list[0];

  const stats = useMemo(() => {
    const fByB = new Map<number, any[]>(); (floors.data || []).forEach((f: any) => (fByB.get(f.building) || fByB.set(f.building, []).get(f.building)!).push(f));
    const uByF = new Map<number, any[]>(); (units.data || []).forEach((u: any) => (uByF.get(u.floor) || uByF.set(u.floor, []).get(u.floor)!).push(u));
    const out = new Map<number, { floors: any[]; units: any[]; occ: number; rate: number; area: number; counts: Record<string, number> }>();
    list.forEach((bb: any) => {
      const fl = (fByB.get(bb.id) || []).sort((x: any, y: any) => y.level - x.level).map((f: any) => ({ ...f, units: (uByF.get(f.id) || []).sort((x: any, y: any) => String(x.code).localeCompare(String(y.code), undefined, { numeric: true })) }));
      const us = fl.flatMap((f: any) => f.units), counts: Record<string, number> = {}; us.forEach((u: any) => { counts[u.status] = (counts[u.status] || 0) + 1; });
      const rentable = us.length - (counts.under_construction || 0) - (counts.closed || 0);
      out.set(bb.id, { floors: fl, units: us, occ: counts.occupied || 0, rate: rentable ? Math.round(((counts.occupied || 0) * 100) / rentable) : 0, area: us.reduce((s: number, u: any) => s + Number(u.area_sqm || 0), 0), counts });
    });
    return out;
  }, [list.length, blds.data, floors.data, units.data, buildingId]);  // eslint-disable-line

  const cur = b ? stats.get(b.id) : undefined;
  useEffect(() => { if (cur?.floors.length && !cur.floors.some((f: any) => f.id === fid)) { setFid(cur.floors[0].id); setUid(null); } }, [b?.id, cur?.floors.length]);  // eslint-disable-line
  const floor = cur?.floors.find((f: any) => f.id === fid);
  const leaseOf = (u: any) => (leases.data || []).find((l: any) => l.unit === u.id && l.status === "active");
  const owes = (tid: number) => Number((aging.data?.rows || []).find((r: any) => r.tenant_id === tid)?.total || 0);
  const unit = cur?.units.find((u: any) => u.id === uid);
  const lease = unit ? leaseOf(unit) : null;
  const ql = q.trim().toLowerCase();
  const shown = (floor?.units || []).filter((u: any) => (!only || u.status === only) && (!ql || String(u.code).toLowerCase().includes(ql) || (leaseOf(u)?.tenant_name || "").toLowerCase().includes(ql)));
  const totalUnits = [...stats.values()].reduce((s, x) => s + x.units.length, 0), totalOcc = [...stats.values()].reduce((s, x) => s + x.occ, 0);

  return (
    <div className="space-y-4 max-w-[1700px] mx-auto">
      <PageHeader title={tr("Property portfolio")}>
        <div className="text-sm text-muted">{tr("{0} properties · {1} buildings · {2} units ·", props.data?.length || 0, list.length, totalUnits)}{" "}<b className="text-fg">{totalUnits ? Math.round((totalOcc * 100) / totalUnits) : 0}%</b> occupied</div>
      </PageHeader>
      <ErrorBox msg={blds.error || floors.error || units.error} />
      {loading && <Skeleton h="h-72" />}
      {!loading && !b && <div className="tv-card rounded-2xl border border-line"><EmptyState title={tr("No buildings yet")} hint={tr("Create a property, building, floors and units first.")}><Link className="text-primary hover:underline" to="/structure">{tr("Open Company structure")}</Link></EmptyState></div>}

      {!loading && b && cur && <>
        {/* building cards */}
        <div className="flex gap-3 overflow-x-auto pb-1" role="tablist" aria-label={tr("Buildings")}>{list.map((bb: any) => {
          const s = stats.get(bb.id)!, on = bb.id === b.id;
          return (<button key={bb.id} role="tab" aria-selected={on} onClick={() => { setSp({ building: String(bb.id) }); setFid(null); setUid(null); }}
            className={`tv-card shrink-0 w-[250px] rounded-2xl border p-3 text-left flex gap-3 transition hover:-translate-y-0.5 ${on ? "border-accent ring-2 ring-accent/30" : "border-line"}`}>
            <div className="w-[70px] grid place-items-end"><BuildingArt floors={s.floors.map((f: any) => ({ id: f.id, level: f.level, units: f.units.map((u: any) => ({ id: u.id, status: u.status })) }))} height={96} /></div>
            <div className="min-w-0 flex-1 flex flex-col"><div className="font-semibold truncate">{tr(bb.name)}</div><div className="text-[11px] text-muted">{tr("{0} · {1} floors · {2} units", bb.code, s.floors.length, s.units.length)}</div>
              <div className="mt-auto"><div className="flex justify-between text-[11px]"><span className="text-muted">{tr("Occupied")}</span><b className="num">{tr(s.rate)}%</b></div>
                <div className="h-1.5 rounded-full bg-surface2 overflow-hidden mt-1"><div className="h-full bg-primary" style={{ width: `${s.rate}%` }} /></div></div></div>
          </button>);
        })}</div>

        <div className="grid gap-4 xl:grid-cols-[250px_minmax(0,1fr)_330px]">
          {/* floor navigator */}
          <section className="tv-card rounded-2xl border border-line p-4">
            <h2 className="text-[13px] font-semibold flex items-center gap-2 mb-3"><Building2 size={15} className="text-accent" />{tr(b.name)}</h2>
            <div className="flex justify-center mb-3"><BuildingArt height={170} selected={fid} onFloor={(id) => { setFid(id); setUid(null); }}
              floors={cur.floors.map((f: any) => ({ id: f.id, level: f.level, units: f.units.map((u: any) => ({ id: u.id, status: u.status })) }))} /></div>
            <ul className="space-y-1" aria-label={tr("Floors")}>{cur.floors.map((f: any) => {
              const o = f.units.filter((u: any) => u.status === "occupied").length, n = f.units.length, on = f.id === fid;
              return (<li key={f.id}><button onClick={() => { setFid(f.id); setUid(null); }} aria-pressed={on} className={`w-full text-left rounded-lg px-2.5 py-1.5 transition border ${on ? "bg-primary/12 border-primary/40" : "border-transparent hover:bg-surface2"}`}>
                <div className="flex justify-between text-[13px]"><span className="font-medium">{f.name || tr("Level {0}", f.level)}</span><span className="num text-muted text-xs">{tr(o)}/{n}</span></div>
                <div className="h-1 rounded-full bg-surface2 mt-1 overflow-hidden"><div className="h-full bg-primary" style={{ width: n ? `${(o / n) * 100}%` : "0%" }} /></div></button></li>);
            })}</ul>
          </section>

          {/* floor plan */}
          <section className="tv-card rounded-2xl border border-line p-4 min-w-0">
            <div className="flex flex-wrap items-center gap-2 mb-3">
              <h2 className="text-[13px] font-semibold mr-auto">{floor ? (floor.name || tr("Level {0}", floor.level)) : tr("Floor")} <span className="text-muted font-normal">· {pretty(floor?.usage || floor?.intended_usage || "")}</span></h2>
              <label className="relative"><Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-muted" /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder={tr("Find unit or tenant…")} aria-label={tr("Find unit or tenant")} className="tv-input pl-8 !py-1.5 text-sm w-48" /></label>
            </div>
            <div className="flex flex-wrap gap-1.5 mb-3">{Object.entries(cur.counts).map(([k, v]) => (
              <button key={k} onClick={() => setOnly(only === k ? "" : k)} aria-pressed={only === k} className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition ${only === k ? "border-primary bg-primary/15" : "border-line hover:bg-surface2"}`}>
                <i className="w-2.5 h-2.5 rounded-sm" style={{ background: colorOf(k) }} />{pretty(k)} <b className="num">{tr(v)}</b></button>))}
              {only && <button onClick={() => setOnly("")} className="text-xs text-muted hover:text-fg flex items-center gap-1"><X size={12} />clear</button>}</div>
            {floor?.units.length ? (shown.length ? <div className="grid gap-2" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(132px, 1fr))" }}>{shown.map((u: any) => {
              const l = u.status === "occupied" ? leaseOf(u) : null, on = u.id === uid;
              return (<button key={u.id} onClick={() => setUid(u.id)} aria-pressed={on} aria-label={`${u.code}, ${pretty(u.status)}${l ? ", " + l.tenant_name : ""}`}
                className={`text-left rounded-xl border px-3 py-2.5 transition hover:-translate-y-0.5 ${on ? "ring-2 ring-accent" : ""}`}
                style={{ background: `color-mix(in srgb, ${colorOf(u.status)} 13%, var(--c-surface))`, borderColor: `color-mix(in srgb, ${colorOf(u.status)} 55%, transparent)`, borderStyle: u.status === "occupied" ? "solid" : "dashed" }}>
                <div className="flex justify-between items-baseline"><b className="num text-sm">{tr(u.code)}</b><span className="text-[11px] text-muted num">{tr(u.area_sqm)} m²</span></div>
                <div className="text-[11px] mt-1 truncate" style={{ color: colorOf(u.status) }}>{l ? l.tenant_name : pretty(u.status)}</div>
                {l && <div className="text-[10.5px] text-muted num mt-0.5">{tr("ends {0}", fmtDate(l.end_date))}</div>}
              </button>);
            })}</div> : <p className="text-sm text-muted py-8 text-center">{tr("No units match.")}</p>) : <EmptyState title={tr("No units on this floor")} />}
          </section>

          {/* unit panel */}
          <aside className="tv-card rounded-2xl border border-line p-4 xl:sticky xl:top-2 self-start" aria-live="polite">
            {!unit ? <div className="text-sm text-muted py-10 text-center">{tr("Select a unit to see its tenant, lease and balance.")}</div> : <div className="space-y-3 fade-in" key={unit.id}>
              <div className="flex items-start justify-between gap-2"><div><div className="text-xs text-muted">{tr(b.name)} · {floor?.name || tr("Level {0}", floor?.level)}</div><h2 className="text-xl">{tr(unit.code)}</h2></div><Badge tone={STATUS_TONE[unit.status]}>{pretty(unit.status)}</Badge></div>
              <dl className="grid grid-cols-2 gap-2 text-sm">
                <div className="rounded-lg bg-surface2/60 p-2"><dt className="text-[10.5px] uppercase tracking-wider text-muted">{tr("Area")}</dt><dd className="num font-semibold">{tr(unit.area_sqm)} m²</dd></div>
                {unit.base_rate_per_sqm !== undefined && <div className="rounded-lg bg-surface2/60 p-2"><dt className="text-[10.5px] uppercase tracking-wider text-muted">{tr("Base rate / m²")}</dt><dd className="num font-semibold">{money(unit.base_rate_per_sqm)}</dd></div>}
              </dl>
              {lease ? <div className="rounded-xl border border-line p-3 text-sm space-y-1.5">
                <div className="section-title">{tr("Tenant & lease")}</div>
                <Link to={`/tenants/${lease.tenant}`} className="font-semibold text-primary hover:underline block truncate">{tr(lease.tenant_name)}</Link>
                <div className="flex justify-between"><span className="text-muted">{tr("Contract")}</span><span className="num">{tr(lease.contract_no)}</span></div>
                <div className="flex justify-between"><span className="text-muted">{tr("Term")}</span><span className="num text-xs">{fmtDate(lease.start_date)} → {fmtDate(lease.end_date)}</span></div>
                <div className="flex justify-between"><span className="text-muted">{tr("Monthly rent")}</span><b className="num">{money(lease.monthly_rent)}</b></div>
                {aging.data && <div className="flex justify-between"><span className="text-muted">{tr("Owes now")}</span><b className={`num ${owes(lease.tenant) > 0 ? "text-warning" : "text-success"}`}>{money(owes(lease.tenant))}</b></div>}
                <div className="flex gap-3 pt-1 text-xs"><Link to="/leases" className="text-primary hover:underline">{tr("Leases")}</Link><Link to="/receivables" className="text-primary hover:underline">{tr("Receivables")}</Link><Link to={`/payments?new=1`} className="text-primary hover:underline">{tr("Receive payment")}</Link></div>
              </div> : <div className="rounded-xl border border-dashed border-line p-3 text-sm text-muted">{unit.status === "occupied" ? tr("No active lease record was found for this unit.") : tr("No active lease.")}
                {unit.status === "available" && <div className="mt-2"><Link to="/leases?new=1" className="text-primary hover:underline">{tr("Create a lease for this unit")}</Link></div>}</div>}
            </div>}
          </aside>
        </div>
      </>}
    </div>
  );
}
