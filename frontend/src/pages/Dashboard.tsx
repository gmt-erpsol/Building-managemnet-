import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, ArrowRight, BedDouble, Building2, CalendarClock, CheckCircle2, ClipboardCheck, FileSignature, HardHat, Landmark, Plus, Truck, Wallet, Wrench } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { useScope } from "../scope";
import BuildingArt from "../BuildingArt";
import { AreaChart, Meter } from "../charts";
import { Badge, EmptyState, ErrorBox, STATUS_COLOR, STATUS_TONE, Skeleton, fmtDate, pretty, useLoad } from "../ui";
import { tr } from "../i18n";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const iso = (d: Date) => d.toISOString().slice(0, 10);
const PERIODS: [string, string][] = [["month", "Month"], ["quarter", "Quarter"], ["ytd", "Year to date"], ["12m", "12 months"]];
const BUCKETS: [string, string, string][] = [["current", "Not due", "var(--c-success)"], ["1_30", "1–30 d", "#d49b35"], ["31_60", "31–60 d", "#c9763f"], ["61_90", "61–90 d", "#c74f4f"], ["over_90", "90+ d", "#8f2f2f"]];
function range(p: string) {
  const t = new Date(), y = t.getFullYear(), m = t.getMonth();
  if (p === "month") return [iso(new Date(Date.UTC(y, m, 1))), iso(t)];
  if (p === "quarter") return [iso(new Date(Date.UTC(y, Math.floor(m / 3) * 3, 1))), iso(t)];
  if (p === "12m") return [iso(new Date(Date.UTC(y - 1, m + 1, 1))), iso(t)];
  return [iso(new Date(Date.UTC(y, 0, 1))), iso(t)];
}

/** Panel: a titled region. Dense by design: small header, no oversized padding. */
const Panel = ({ title, icon: I, to, right, children, className = "" }: any) => (
  <section className={`tv-card rounded-2xl border border-line p-4 flex flex-col min-w-0 ${className}`}>
    <header className="flex items-center justify-between gap-2 mb-3">
      <h2 className="flex items-center gap-2 text-[13px] font-semibold tracking-wide">{I && <I size={15} className="text-accent" />}{tr(title)}</h2>
      <div className="flex items-center gap-2">{tr(right)}{to && <Link to={to} className="text-xs text-primary hover:underline flex items-center gap-1">{tr("Open")}{" "}<ArrowRight size={12} /></Link>}</div>
    </header>
    {children}
  </section>);

function Spark({ values, color = "var(--c-primary)" }: { values: number[]; color?: string }) {
  if (values.length < 2) return null;
  const mx = Math.max(...values), mn = Math.min(...values), r = mx - mn || 1, w = 100, h = 28;
  const pts = values.map((v, i) => `${(i / (values.length - 1)) * w},${h - 3 - ((v - mn) / r) * (h - 6)}`).join(" ");
  return <svg viewBox={`0 0 ${w} ${h}`} className="w-full h-7" preserveAspectRatio="none" aria-hidden><polyline points={pts} fill="none" stroke={color} strokeWidth="2" vectorEffect="non-scaling-stroke" strokeLinejoin="round" /></svg>;
}

function Kpi({ label, value, sub, to, tone, spark, meter }: { label: string; value: string; sub?: string; to: string; tone?: string; spark?: number[]; meter?: number }) {
  return (
    <Link to={to} className="kpi group rounded-2xl p-3.5 flex flex-col gap-1 min-w-0">
      <div className="text-[10.5px] uppercase tracking-[.1em] text-muted font-semibold truncate">{tr(label)}</div>
      <div className={`text-[17px] sm:text-[22px] leading-none font-semibold num truncate ${tone || ""}`}>{tr(value)}</div>
      <div className="text-[11px] text-muted truncate">{tr(sub)}</div>
      {spark && <Spark values={spark} />}
      {meter !== undefined && <div className="h-1.5 rounded-full bg-surface2 overflow-hidden mt-1.5"><div className="h-full rounded-full bg-primary" style={{ width: `${Math.max(0, Math.min(100, meter))}%` }} /></div>}
    </Link>);
}

export default function Dashboard() {
  const { user, has } = useApp();
  const { buildingId } = useScope();
  const [period, setPeriod] = useState("ytd");
  const [start, end] = range(period);
  const sum = useLoad(() => api("/dashboard/summary/"), []);
  const ins = useLoad(() => api(`/dashboard/insights/?start=${start}&end=${end}${buildingId ? `&building=${buildingId}` : ""}`), [start, end, buildingId]);
  const flo = useLoad(() => has("properties") ? fetchAll("/floors/") : Promise.resolve([]), []);
  const uni = useLoad(() => has("properties") ? fetchAll("/units/") : Promise.resolve([]), []);
  const bld = useLoad(() => has("properties") ? fetchAll("/buildings/") : Promise.resolve([]), []);
  const aging = useLoad(() => has("billing") ? api("/billing/aging/").catch(() => null) : Promise.resolve(null), []);
  const proj = useLoad(() => has("construction") ? fetchAll("/construction/projects/").catch(() => []) : Promise.resolve([]), []);
  const d = sum.data, I = ins.data;
  const cur = d?.currency || "ETB";
  const fm = (n: number) => `${cur} ${money(n)}`;
  const hour = new Date().getHours();
  const hello = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";

  const art = useMemo(() => {
    const byFloor = new Map<number, any[]>();
    (uni.data || []).forEach((u: any) => { (byFloor.get(u.floor) || byFloor.set(u.floor, []).get(u.floor)!).push(u); });
    const byB = new Map<number, any[]>();
    (flo.data || []).forEach((f: any) => { (byB.get(f.building) || byB.set(f.building, []).get(f.building)!).push({ id: f.id, level: f.level, units: (byFloor.get(f.id) || []).map((u: any) => ({ id: u.id, status: u.status })) }); });
    return byB;
  }, [flo.data, uni.data]);

  const queue = useMemo(() => {
    if (!d) return [];
    const q: { tone: "red" | "amber"; icon: any; text: string; to: string }[] = [];
    const B = d.billing, L = d.leasing, M = d.maintenance, PR = d.procurement, H = d.hotel, C = d.construction;
    if (B && Number(B.overdue) > 0) q.push({ tone: "red", icon: Wallet, text: `${fm(Number(B.overdue))} of rent is overdue`, to: "/receivables" });
    if (M && M.urgent > 0) q.push({ tone: "red", icon: Wrench, text: `${M.urgent} urgent work order(s)`, to: "/maintenance" });
    if (L && L.expiring_90_days > 0) q.push({ tone: "amber", icon: FileSignature, text: `${L.expiring_90_days} lease(s) end within 90 days`, to: "/leases" });
    if (PR && Number(PR.payables_overdue) > 0) q.push({ tone: "amber", icon: Truck, text: `${fm(Number(PR.payables_overdue))} owed to suppliers is overdue`, to: "/procurement/bills" });
    if (H && H.dirty > 0) q.push({ tone: "amber", icon: BedDouble, text: `${H.dirty} hotel room(s) waiting to be cleaned`, to: "/hotel/housekeeping" });
    if (C && Number(C.budget) > 0 && Number(C.spent) / Number(C.budget) > 0.9) q.push({ tone: "amber", icon: HardHat, text: "Construction has used over 90% of its budget", to: "/construction" });
    const A = I?.approvals;
    if (A?.tenants_pending > 0) q.push({ tone: "amber", icon: ClipboardCheck, text: `${A.tenants_pending} tenant(s) awaiting approval`, to: "/tenants" });
    if (A?.orders_draft > 0) q.push({ tone: "amber", icon: ClipboardCheck, text: `${A.orders_draft} purchase order(s) to approve`, to: "/procurement/orders" });
    return q;
  }, [d, I]);  // eslint-disable-line

  if (sum.loading && !d) return <div className="space-y-4"><Skeleton h="h-16" /><div className="grid gap-3 grid-cols-2 xl:grid-cols-6"><Skeleton /><Skeleton /><Skeleton /><Skeleton /><Skeleton /><Skeleton /></div><Skeleton h="h-72" /></div>;
  if (sum.error) return <ErrorBox msg={sum.error} />;
  const p = d.property, f = d.finance, B = d.billing, H = d.hotel, M = d.maintenance, C = d.construction, PR = d.procurement, R = I?.receivables;
  const bp: any[] = (I?.by_building || []).filter((b: any) => !buildingId || String(b.id) === buildingId);
  const monthRev: number[] = f ? f.monthly.map((m: any) => Number(m.revenue)) : [];
  const monthNet: number[] = f ? f.monthly.map((m: any) => Number(m.revenue) - Number(m.expenses)) : [];
  const agingTotals = aging.data?.totals;
  const agingMax = agingTotals ? Math.max(1, Number(agingTotals.total)) : 1;
  const exp: any[] = I?.expiring_leases || [];
  const projects: any[] = (proj.data || []).filter((x: any) => ["active", "planned", "on_hold"].includes(x.status)).slice(0, 5);

  return (
    <div className="space-y-4 max-w-[1700px] mx-auto">
      {/* Command bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="text-[11px] uppercase tracking-[.2em] text-muted">{new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" })} · {tr(user?.organization_name)}</div>
          <h1 className="text-2xl md:text-3xl leading-tight">{tr(hello)}, <span className="text-gradient">{tr(user?.username)}</span></h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-xl border border-line overflow-hidden text-xs" role="group" aria-label={tr("Period")}>{PERIODS.map(([k, l]) => (
            <button key={k} onClick={() => setPeriod(k)} aria-pressed={period === k} className={`px-3 py-1.5 transition ${period === k ? "bg-primary text-primary-fg font-medium" : "hover:bg-surface2 text-muted"}`}>{tr(l)}</button>))}</div>
          {has("billing") && <Link to="/payments?new=1" className="btn-primary text-primary-fg rounded-xl px-3.5 py-2 text-sm font-medium flex items-center gap-1.5"><Plus size={14} />{tr("Receive payment")}</Link>}
          {has("leasing") && <Link to="/leases?new=1" className="pill rounded-xl px-3.5 py-2 text-sm flex items-center gap-1.5"><FileSignature size={14} />{tr("New lease")}</Link>}
          {has("maintenance") && <Link to="/maintenance?new=1" className="pill rounded-xl px-3.5 py-2 text-sm flex items-center gap-1.5"><Wrench size={14} />{tr("Work order")}</Link>}
        </div>
      </div>

      {/* KPI ribbon */}
      <div className="grid gap-3 grid-cols-2 md:grid-cols-3 xl:grid-cols-6" aria-label={tr("Key figures")}>
        {p && <Kpi label={tr("Occupancy")} value={`${p.occupancy_rate}%`} sub={tr("{0} of {1} units let · {2} vacant", p.occupied, p.units, p.vacant)} to="/portfolio" meter={Number(p.occupancy_rate)} />}
        {R && <Kpi label={tr("Collection rate")} value={R.collection_rate == null ? "—" : `${R.collection_rate}%`} sub={tr("{0} of {1}", fm(Number(R.collected)), fm(Number(R.billed)))} to="/receivables" meter={R.collection_rate ?? 0}
          spark={I?.collection_trend?.length > 1 ? I.collection_trend.map((x: any) => Number(x.collected)) : undefined} />}
        {R && <Kpi label={tr("Receivables")} value={fm(Number(R.outstanding))} sub={tr("{0} overdue", fm(Number(R.overdue)))} to="/receivables" tone={Number(R.overdue) > 0 ? "text-warning" : ""} />}
        {f && <Kpi label={tr("Net income YTD")} value={fm(Number(f.net_income_ytd))} sub={tr("cash & bank {0}", fm(Number(f.cash_position)))} to="/accounting/income-statement" tone={Number(f.net_income_ytd) < 0 ? "text-danger" : ""} spark={monthNet} />}
        {H && <Kpi label={tr("Hotel")} value={`${H.occupancy_mtd}%`} sub={tr("ADR {0} · RevPAR {1}", money(H.adr_mtd), money(H.revpar_mtd))} to="/hotel/board" meter={Number(H.occupancy_mtd)} />}
        {C && <Kpi label={tr("Construction")} value={fm(Number(C.spent))} sub={tr("{0} active · budget {1}", C.active, fm(Number(C.budget)))} to="/construction" meter={Number(C.budget) ? (Number(C.spent) / Number(C.budget)) * 100 : 0} />}
      </div>
      <ErrorBox msg={ins.error} />

      {/* Portfolio + action queue */}
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
        {has("properties") && <Panel title={tr("Property portfolio")} icon={Building2} to="/portfolio">
          {bp.length ? <div className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-3">{bp.map((b) => {
            const fl = art.get(b.id) || [];
            return (
              <Link key={b.id} to={`/portfolio?building=${b.id}`} className="group rounded-xl border border-line bg-surface2/40 hover:bg-surface2 hover:border-accent/50 transition p-3 flex gap-3 min-w-0">
                <div className="shrink-0 grid place-items-end w-[84px]"><BuildingArt floors={fl} height={112} /></div>
                <div className="min-w-0 flex-1 flex flex-col">
                  <div className="font-semibold truncate">{tr(b.name)}</div>
                  <div className="text-[11px] text-muted">{tr("{0} floors · {1} units", fl.length, b.units)}</div>
                  <div className="mt-auto pt-2">
                    <div className="flex justify-between text-[11px]"><span className="text-muted">{tr("Occupancy")}</span><b className="num">{tr(b.occupancy_rate)}%</b></div>
                    <div className="h-1.5 rounded-full bg-surface overflow-hidden mt-1"><div className="h-full bg-primary rounded-full" style={{ width: `${b.occupancy_rate}%` }} /></div>
                    {b.revenue !== undefined && <div className="flex justify-between text-[11px] mt-1.5"><span className="text-muted">{tr("Revenue")}</span><b className="num">{money(b.revenue)}</b></div>}
                    {b.net !== undefined && <div className="flex justify-between text-[11px]"><span className="text-muted">{tr("Net")}</span><b className={`num ${Number(b.net) < 0 ? "text-danger" : ""}`}>{money(b.net)}</b></div>}
                  </div>
                </div>
              </Link>);
          })}</div> : <EmptyState title={tr("No buildings yet")} hint={tr("Create a property, building, floors and units under Company structure.")} />}
          {p && <div className="flex flex-wrap gap-x-4 gap-y-1 mt-3 pt-3 border-t border-line text-[11px] text-muted">{Object.entries(p.units_by_status as Record<string, number>).map(([k, v]) => (
            <span key={k} className="flex items-center gap-1.5"><i className="w-2.5 h-2.5 rounded-sm" style={{ background: STATUS_COLOR[k] || "#8a9490" }} />{pretty(k)} <b className="text-fg num">{tr(v)}</b></span>))}</div>}
        </Panel>}
        <Panel title={tr("Needs attention")} icon={AlertTriangle} right={<Badge tone={queue.length ? "amber" : "green"}>{tr(queue.length)}</Badge>}>
          {queue.length ? <ul className="space-y-1">{queue.map((a, i) => (
            <li key={i}><Link to={a.to} className="group flex items-center gap-2.5 text-[13px] rounded-lg px-2 py-2 hover:bg-surface2 transition border-l-2" style={{ borderColor: a.tone === "red" ? "var(--c-danger)" : "var(--c-warning)" }}>
              <a.icon size={15} className={a.tone === "red" ? "text-danger" : "text-warning"} /><span className="flex-1">{tr(a.text)}</span><ArrowRight size={13} className="opacity-0 group-hover:opacity-60 transition" /></Link></li>))}</ul>
            : <div className="flex items-center gap-2 text-sm text-muted py-6 justify-center"><CheckCircle2 size={18} className="text-success" />{tr("Nothing needs attention.")}</div>}
        </Panel>
      </div>

      {/* Finance */}
      {(f || aging.data) && <div className="grid gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        {f && <Panel title={tr("Revenue and expenses · {0}", f.year)} icon={Landmark} to="/accounting/income-statement" right={I?.profit && <span className="text-xs text-muted">{tr("period net")}{" "}<b className={`num ${Number(I.profit.net) < 0 ? "text-danger" : "text-success"}`}>{fm(Number(I.profit.net))}</b></span>}>
          <AreaChart labels={MONTHS} format={fm} height={220} series={[{ name: "Revenue", color: "var(--c-primary)", values: monthRev }, { name: "Expenses", color: "var(--champagne)", values: f.monthly.map((m: any) => Number(m.expenses)) }]} />
        </Panel>}
        {aging.data && agingTotals && <Panel title={tr("Receivables aging")} icon={Wallet} to="/receivables" right={<b className="num text-sm">{fm(Number(agingTotals.total))}</b>}>
          <div className="flex h-5 rounded-lg overflow-hidden bg-surface2" role="img" aria-label={tr("Receivables by age")}>{BUCKETS.map(([k, , c]) => Number(agingTotals[k]) > 0 && <div key={k} style={{ width: `${(Number(agingTotals[k]) / agingMax) * 100}%`, background: c }} title={`${fm(Number(agingTotals[k]))}`} />)}</div>
          <ul className="mt-3 grid grid-cols-5 gap-1.5 text-[11px]">{BUCKETS.map(([k, l, c]) => <li key={k}><span className="flex items-center gap-1 text-muted"><i className="w-2 h-2 rounded-sm" style={{ background: c }} />{tr(l)}</span><b className="num text-[12px]">{money(agingTotals[k])}</b></li>)}</ul>
          <div className="mt-3 pt-3 border-t border-line text-[11px] uppercase tracking-wider text-muted mb-1.5">{tr("Largest balances")}</div>
          {aging.data.rows.length ? <ul className="space-y-1.5 text-[13px]">{aging.data.rows.slice(0, 5).map((r: any) => (
            <li key={r.tenant_id} className="flex items-center gap-2"><Link to={`/tenants/${r.tenant_id}`} className="flex-1 truncate hover:text-primary">{tr(r.tenant)}</Link>
              {Number(r.over_90) + Number(r["61_90"]) > 0 && <Badge tone="red">{tr("60+ days")}</Badge>}<b className="num">{money(r.total)}</b></li>))}</ul> : <p className="text-sm text-muted">{tr("No open invoices.")}</p>}
        </Panel>}
      </div>}

      {/* Leases, construction, hotel */}
      <div className="grid gap-4 lg:grid-cols-3">
        {has("leasing") && <Panel title={tr("Lease expirations")} icon={CalendarClock} to="/leases">
          {exp.length ? <ol className="relative space-y-3 pl-4 before:absolute before:left-[5px] before:top-1 before:bottom-1 before:w-px before:bg-line">{exp.slice(0, 6).map((l: any) => (
            <li key={l.id} className="relative"><i className="absolute -left-4 top-1.5 w-[11px] h-[11px] rounded-full border-2 border-surface" style={{ background: l.days <= 30 ? "var(--c-danger)" : "var(--c-warning)" }} />
              <div className="flex justify-between gap-2 text-[13px]"><span className="truncate font-medium">{tr(l.tenant)}</span><span className="num text-muted shrink-0">{fmtDate(l.end_date)}</span></div>
              <div className="flex justify-between gap-2 text-[11px] text-muted"><span>{tr("{0} · {1}/mo", l.unit, money(l.monthly_rent))}</span><b className={l.days <= 30 ? "text-danger" : "text-warning"}>{tr("{0} days", l.days)}</b></div></li>))}</ol>
            : <p className="text-sm text-muted py-6 text-center">{tr("No leases end in the next 90 days.")}</p>}
        </Panel>}
        {has("construction") && <Panel title={tr("Construction progress")} icon={HardHat} to="/construction">
          {projects.length ? <ul className="space-y-3.5">{projects.map((x: any) => {
            const s = x.summary || {}, used = Number(s.percent_budget_used || 0), done = Number(s.percent_complete ?? x.percent_complete ?? 0);
            return (<li key={x.id}><Link to={`/construction/${x.id}`} className="block group">
              <div className="flex justify-between gap-2 text-[13px]"><span className="truncate font-medium group-hover:text-primary">{tr(x.code)} · {tr(x.name)}</span><Badge tone={STATUS_TONE[x.status]}>{pretty(x.status)}</Badge></div>
              <div className="mt-1.5 space-y-1">
                <div className="flex items-center gap-2 text-[11px] text-muted"><span className="w-16">{tr("Progress")}</span><div className="flex-1 h-1.5 rounded-full bg-surface2 overflow-hidden"><div className="h-full bg-primary" style={{ width: `${Math.min(100, done)}%` }} /></div><b className="num text-fg w-10 text-right">{tr(done)}%</b></div>
                <div className="flex items-center gap-2 text-[11px] text-muted"><span className="w-16">{tr("Budget used")}</span><div className="flex-1 h-1.5 rounded-full bg-surface2 overflow-hidden"><div className="h-full" style={{ width: `${Math.min(100, used)}%`, background: used > 100 ? "var(--c-danger)" : used > done + 15 ? "var(--c-warning)" : "var(--c-accent)" }} /></div><b className="num text-fg w-10 text-right">{tr(used)}%</b></div>
              </div></Link></li>);
          })}</ul> : <p className="text-sm text-muted py-6 text-center">{tr("No active projects.")}</p>}
        </Panel>}
        {H && <Panel title={tr("Hotel today")} icon={BedDouble} to="/hotel/board">
          <div className="grid grid-cols-3 gap-2 text-center">{[["Occupied", `${H.occupied}/${H.rooms}`], ["Arrivals", H.arrivals_today], ["Departures", H.departures_today]].map(([l, v]) => (
            <div key={l as string} className="rounded-xl bg-surface2/60 py-2"><div className="text-xl font-semibold num">{tr(v)}</div><div className="text-[10.5px] uppercase tracking-wider text-muted">{tr(l)}</div></div>))}</div>
          <div className="mt-3 space-y-2"><Meter label={tr("Occupancy (month)")} right={`${H.occupancy_mtd}%`} value={Number(H.occupancy_mtd)} tone="var(--c-cyan)" />
            <div className="flex justify-between text-[12px]"><span className="text-muted">{tr("Room revenue (MTD)")}</span><b className="num">{fm(Number(H.room_revenue_mtd))}</b></div>
            <div className="flex justify-between text-[12px]"><span className="text-muted">{tr("Rooms to clean")}</span><b className={`num ${H.dirty ? "text-warning" : ""}`}>{tr(H.dirty)}</b></div></div>
          {I?.upcoming_reservations?.length > 0 && <ul className="mt-3 pt-3 border-t border-line text-[12px] space-y-1">{I.upcoming_reservations.slice(0, 4).map((r: any) => (
            <li key={r.id} className="flex justify-between gap-2"><span className="truncate">{tr(r.guest)}</span><span className="num text-muted shrink-0">{fmtDate(r.check_in)}</span></li>))}</ul>}
        </Panel>}
      </div>

      {/* Operations + activity */}
      <div className="grid gap-4 lg:grid-cols-3">
        {(M || PR) && <Panel title={tr("Operations")} icon={Wrench}>
          <div className="grid grid-cols-3 gap-2 text-center">{M && [["Open WOs", M.open, ""], ["Urgent", M.urgent, M.urgent ? "text-danger" : ""]].map(([l, v, c]) => (
            <Link to="/maintenance" key={l as string} className="rounded-xl bg-surface2/60 py-2 hover:bg-surface2"><div className={`text-xl font-semibold num ${c}`}>{tr(v)}</div><div className="text-[10.5px] uppercase tracking-wider text-muted">{tr(l)}</div></Link>))}
            {PR && <Link to="/procurement/orders" className="rounded-xl bg-surface2/60 py-2 hover:bg-surface2"><div className="text-xl font-semibold num">{tr(PR.orders_open)}</div><div className="text-[10.5px] uppercase tracking-wider text-muted">{tr("Open POs")}</div></Link>}</div>
          {PR && <div className="mt-3 space-y-1.5 text-[12px]"><div className="flex justify-between"><span className="text-muted">{tr("Payables")}</span><b className="num">{fm(Number(PR.payables))}</b></div>
            <div className="flex justify-between"><span className="text-muted">{tr("Overdue to suppliers")}</span><b className={`num ${Number(PR.payables_overdue) > 0 ? "text-warning" : ""}`}>{fm(Number(PR.payables_overdue))}</b></div>
            <div className="flex justify-between"><span className="text-muted">{tr("Stock value")}</span><b className="num">{fm(Number(PR.stock_value))}</b></div></div>}
          {I?.tasks?.length > 0 && <ul className="mt-3 pt-3 border-t border-line space-y-1.5 text-[12px]">{I.tasks.slice(0, 4).map((x: any) => <li key={x.id} className="flex items-center gap-2"><Badge tone={x.priority === "urgent" ? "red" : x.priority === "high" ? "amber" : "gray"}>{pretty(x.priority)}</Badge><span className="truncate">{tr(x.title)}</span></li>)}</ul>}
        </Panel>}
        {f && <Panel title={tr("Recent activity")} icon={ClipboardCheck} to="/accounting/journals" className="lg:col-span-2">
          {f.recent_journals.length ? <ul className="divide-y divide-line text-[13px]">{f.recent_journals.map((j: any) => (
            <li key={j.id} className="py-2 flex items-center gap-3"><span className="num text-muted w-28 shrink-0 text-xs">{tr(j.number)}</span><span className="flex-1 truncate">{tr(j.memo)}</span>
              <span className="text-muted num hidden sm:block text-xs">{fmtDate(j.date)}</span><Badge tone={STATUS_TONE[j.status]}>{pretty(j.status)}</Badge></li>))}</ul>
            : <EmptyState title={tr("No postings yet")} hint={tr("Entries appear as invoices, payments and bills are recorded.")} />}
        </Panel>}
      </div>
    </div>
  );
}
