import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Building2, FileSignature, Wallet, AlertTriangle, Wrench, HardHat, Truck, BedDouble, TrendingUp, Landmark, ArrowRight, CheckCircle2, ClipboardCheck, CalendarDays, Plus } from "lucide-react";
import { api, money } from "../api";
import { useApp } from "../auth";
import { useScope } from "../scope";
import Atmosphere from "../Atmosphere";
import { AreaChart, Donut, GroupedBars, HBars, Meter, Ring } from "../charts";
import { Badge, Card, EmptyState, ErrorBox, Skeleton, STATUS_COLOR, STATUS_TONE, Stat, pretty, useLoad, fmtDate } from "../ui";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const iso = (d: Date) => d.toISOString().slice(0, 10);
const PERIODS = ["month", "quarter", "ytd", "12m"];
function range(p: string) {
  const t = new Date(), y = t.getFullYear(), m = t.getMonth();
  if (p === "month") return [iso(new Date(Date.UTC(y, m, 1))), iso(t)];
  if (p === "quarter") return [iso(new Date(Date.UTC(y, Math.floor(m / 3) * 3, 1))), iso(t)];
  if (p === "12m") return [iso(new Date(Date.UTC(y - 1, m + 1, 1))), iso(t)];
  return [iso(new Date(Date.UTC(y, 0, 1))), iso(t)];
}
const Section = ({ title, icon: I, children, right }: any) => (
  <section className="space-y-3"><div className="flex items-center justify-between"><h2 className="section-title flex items-center gap-2">{I && <I size={14} className="text-accent" />}{title}</h2>{right}</div>{children}</section>);

export default function Dashboard() {
  const { t, user, has } = useApp();
  const { buildingId } = useScope();
  const [period, setPeriod] = useState("ytd");
  const [start, end] = range(period);
  const sum = useLoad(() => api("/dashboard/summary/"), []);
  const ins = useLoad(() => api(`/dashboard/insights/?start=${start}&end=${end}${buildingId ? `&building=${buildingId}` : ""}`), [start, end, buildingId]);
  const d = sum.data, I = ins.data;
  const cur = d?.currency || "ETB";
  const fm = (n: number) => `${cur} ${money(n)}`;
  const hour = new Date().getHours();
  const hello = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  const alerts = useMemo(() => {
    if (!d) return [];
    const a: { tone: "red" | "amber"; icon: any; text: string; to: string }[] = [];
    const B = d.billing, L = d.leasing, M = d.maintenance, PR = d.procurement, H = d.hotel, C = d.construction;
    if (B && Number(B.overdue) > 0) a.push({ tone: "red", icon: Wallet, text: `${fm(Number(B.overdue))} of rent is overdue`, to: "/receivables" });
    if (L && L.expiring_90_days > 0) a.push({ tone: "amber", icon: FileSignature, text: `${L.expiring_90_days} lease(s) end within 90 days`, to: "/leases" });
    if (M && M.urgent > 0) a.push({ tone: "red", icon: Wrench, text: `${M.urgent} urgent work order(s)`, to: "/maintenance" });
    if (PR && Number(PR.payables_overdue) > 0) a.push({ tone: "amber", icon: Truck, text: `${fm(Number(PR.payables_overdue))} owed to suppliers is overdue`, to: "/procurement/bills" });
    if (H && H.dirty > 0) a.push({ tone: "amber", icon: BedDouble, text: `${H.dirty} room(s) waiting to be cleaned`, to: "/hotel/housekeeping" });
    if (C && Number(C.budget) > 0 && Number(C.spent) / Number(C.budget) > 0.9) a.push({ tone: "amber", icon: HardHat, text: "Active construction has used over 90% of its budget", to: "/construction" });
    return a;
  }, [d]);  // eslint-disable-line

  if (sum.loading && !d) return <div className="space-y-4"><Skeleton h="h-44" /><div className="grid gap-4 grid-cols-2 lg:grid-cols-4"><Skeleton /><Skeleton /><Skeleton /><Skeleton /></div><Skeleton h="h-64" /></div>;
  if (sum.error) return <ErrorBox msg={sum.error} />;
  const p = d.property, f = d.finance, B = d.billing, H = d.hotel, M = d.maintenance, C = d.construction, PR = d.procurement;
  const units = p ? Object.entries(p.units_by_status as Record<string, number>) : [];
  const R = I?.receivables, bp: any[] = I?.by_building || [];
  const ranked = [...bp].sort((a, b) => Number(b.revenue || 0) - Number(a.revenue || 0));
  const filterBtns = (
    <div className="flex flex-wrap gap-1.5" role="group" aria-label="Period">{PERIODS.map((k) => (
      <button key={k} onClick={() => setPeriod(k)} aria-pressed={period === k} className={`px-3 py-1 rounded-full text-xs border transition ${period === k ? "bg-primary/20 border-primary/50 text-primary font-medium" : "border-line text-muted hover:text-fg hover:bg-surface2"}`}>{t("per." + k)}</button>))}</div>);

  return (
    <div className="space-y-7">
      {/* A. Hero */}
      <section className="relative overflow-hidden rounded-3xl tv-card card-shadow">
        <Atmosphere particles={26} />
        <div className="relative z-10 p-6 md:p-9 grid gap-6 lg:grid-cols-[1.5fr_1fr] items-center">
          <div>
            <div className="text-xs uppercase tracking-[.25em] text-accent">{new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" })}</div>
            <h1 className="mt-3 text-3xl md:text-4xl font-semibold tracking-tight leading-tight">{hello},<br /><span className="text-gradient">{user?.username}</span></h1>
            <p className="mt-2 text-muted">{user?.organization_name} · {buildingId ? bp.find((x) => String(x.id) === buildingId)?.name || "Selected building" : t("dash.portfolio")}</p>
            <div className="mt-5 flex flex-wrap gap-2.5">
              {has("billing") && <Link to="/payments?new=1" className="btn-primary text-primary-fg rounded-xl px-4 py-2 text-sm font-medium flex items-center gap-2 hover:brightness-110 active:scale-[.97] transition"><Plus size={15} />Receive payment</Link>}
              {has("leasing") && <Link to="/leases?new=1" className="glass rounded-xl px-4 py-2 text-sm flex items-center gap-2 hover:bg-surface2 transition"><FileSignature size={15} />New lease</Link>}
              {has("maintenance") && <Link to="/maintenance?new=1" className="glass rounded-xl px-4 py-2 text-sm flex items-center gap-2 hover:bg-surface2 transition"><Wrench size={15} />Work order</Link>}
            </div>
          </div>
          <div className="glass rounded-2xl p-4">
            <div className="flex items-center gap-2 text-sm font-medium mb-2"><AlertTriangle size={15} className={alerts.length ? "text-warning" : "text-success"} />{t("dash.attention")}</div>
            {alerts.length ? <ul className="space-y-1">{alerts.slice(0, 5).map((a, i) => (
              <li key={i}><Link to={a.to} className="group flex items-center gap-2.5 text-sm rounded-lg px-2 py-1.5 hover:bg-surface2 transition"><a.icon size={15} className={a.tone === "red" ? "text-danger" : "text-warning"} /><span className="flex-1">{a.text}</span>
                <ArrowRight size={14} className="opacity-0 -translate-x-1 group-hover:opacity-70 group-hover:translate-x-0 transition" /></Link></li>))}</ul>
              : <div className="flex items-center gap-2 text-sm text-muted py-2"><CheckCircle2 size={16} className="text-success" />{t("dash.nothing")}</div>}
          </div>
        </div>
      </section>

      {/* A2. Executive KPI strip: every tile opens the module that owns the figure */}
      <section aria-label="Key figures" className="grid gap-3 grid-cols-2 md:grid-cols-3 xl:grid-cols-6">
        {([
          p && ["Properties", String(p.properties), `${p.buildings} buildings · ${p.floors} floors`, Building2, "/structure", "from-sky-500/25"],
          p && ["Units & shops", String(p.units), `${p.occupied} let · ${p.vacant} vacant`, Building2, "/stacking", "from-indigo-500/25"],
          p && ["Occupancy", `${p.occupancy_rate}%`, "of rentable units", CheckCircle2, "/stacking", "from-emerald-500/25"],
          d.leasing && ["Active tenants", String(d.leasing.tenants), `${d.leasing.active_leases} active leases`, FileSignature, "/tenants", "from-cyan-500/25"],
          R && ["Billed this month", fm(Number(R.billed_this_month)), "rent & charges", Wallet, "/invoices", "from-blue-500/25"],
          R && ["Receivables", fm(Number(R.outstanding)), `${fm(Number(R.overdue))} overdue`, AlertTriangle, "/receivables", "from-amber-500/25"],
          R && ["Collection rate", R.collection_rate == null ? "—" : `${R.collection_rate}%`, "collected ÷ billed", TrendingUp, "/receivables", "from-teal-500/25"],
          C && ["Construction spend", fm(Number(C.spent)), `${C.active} active · budget ${fm(Number(C.budget))}`, HardHat, "/construction", "from-orange-500/25"],
          H && ["Hotel occupancy", `${H.occupancy_mtd}%`, `${H.occupied}/${H.rooms} rooms now`, BedDouble, "/hotel/board", "from-violet-500/25"],
          H && ["Hotel revenue (MTD)", fm(Number(H.room_revenue_mtd)), `ADR ${money(H.adr_mtd)} · RevPAR ${money(H.revpar_mtd)}`, BedDouble, "/hotel/board", "from-fuchsia-500/25"],
          f && ["Net income YTD", fm(Number(f.net_income_ytd)), `cash ${fm(Number(f.cash_position))}`, Landmark, "/accounting/income-statement", "from-lime-500/25"],
        ].filter(Boolean) as any[]).map(([label, value, sub, Icon, to, tint]) => (
          <Link key={label} to={to} className={`kpi group relative overflow-hidden rounded-2xl p-4 bg-gradient-to-br ${tint} to-transparent`}>
            <div className="flex items-center justify-between"><span className="text-[11px] uppercase tracking-wider text-muted font-semibold">{label}</span>
              <span className="w-8 h-8 rounded-xl grid place-items-center bg-white/10 text-accent group-hover:scale-110 transition"><Icon size={16} /></span></div>
            <div className="mt-2 text-2xl font-bold num truncate">{value}</div>
            <div className="text-xs text-muted truncate mt-0.5">{sub}</div>
            <ArrowRight size={14} className="absolute right-3 bottom-3 opacity-0 group-hover:opacity-60 -translate-x-1 group-hover:translate-x-0 transition" />
          </Link>))}
      </section>

      {/* B. Portfolio intelligence */}
      {p && <Section title={t("dash.portfolio")} icon={Building2} right={filterBtns}>
        <div className="grid gap-4 lg:grid-cols-[1.1fr_1fr_1fr]">
          <Card className="p-5 flex items-center gap-5 bg-gradient-to-br from-primary/15 to-transparent">
            <Ring value={Number(p.occupancy_rate)} label="occ" sub={t("dash.occupancy")} />
            <div className="space-y-1 text-sm"><div className="text-2xl font-semibold num">{p.occupied}<span className="text-muted text-sm font-normal"> / {p.units} units let</span></div>
              <div className="text-muted">{p.vacant} vacant · {p.buildings} {t("dash.buildings")} · {p.floors} {t("dash.floors")}</div></div>
          </Card>
          <Card className="p-5 flex items-center gap-5">
            <Ring value={R?.collection_rate ?? null} label="col" sub={t("dash.collection")} tone="var(--c-cyan)" />
            <div className="text-sm space-y-1"><div className="text-muted text-xs">Collected ÷ billed, invoices issued in the period</div>
              <div className="num">{R ? `${fm(Number(R.collected))} of ${fm(Number(R.billed))}` : "—"}</div></div>
          </Card>
          <div className="grid gap-4 grid-cols-2 lg:grid-cols-1">
            <Stat icon={Wallet} label="Billed this month" value={R ? fm(Number(R.billed_this_month)) : "—"} />
            <Stat icon={AlertTriangle} label="Outstanding receivables" value={R ? fm(Number(R.outstanding)) : B ? fm(Number(B.outstanding)) : "—"} sub={R ? `${fm(Number(R.overdue))} overdue` : undefined} tone={R && Number(R.overdue) > 0 ? "text-warning" : ""} />
          </div>
        </div>
      </Section>}

      {/* C. Financial intelligence */}
      <Section title={t("dash.fin")} icon={TrendingUp}>
        {ins.error && <ErrorBox msg={ins.error} />}
        <div className="grid gap-4 lg:grid-cols-3">
          <Card className="p-5 lg:col-span-2"><div className="flex justify-between items-center mb-3"><h3 className="font-medium">{t("dash.billedvs")}</h3>
            <div className="flex gap-3 text-xs text-muted"><span><i className="inline-block w-2.5 h-2.5 rounded-sm bg-primary mr-1" />Billed</span><span><i className="inline-block w-2.5 h-2.5 rounded-sm mr-1" style={{ background: "var(--c-cyan)" }} />Collected</span></div></div>
            {ins.loading && !I ? <Skeleton h="h-48" /> : I?.collection_trend?.length ? <div key={`${period}${buildingId}`} className="fade-in"><GroupedBars labels={I.collection_trend.map((x: any) => x.month)} format={(n) => fm(n)} series={[
              { name: "Billed", color: "var(--c-primary)", values: I.collection_trend.map((x: any) => Number(x.billed)) }, { name: "Collected", color: "var(--c-cyan)", values: I.collection_trend.map((x: any) => Number(x.collected)) }]} /></div>
              : <EmptyState title="No invoices in this period" />}</Card>
          <Card className="p-5"><h3 className="font-medium mb-3">{t("dash.profit")}</h3>
            {I?.profit ? <div className="space-y-3"><div className={`text-3xl font-semibold num ${Number(I.profit.net) >= 0 ? "text-success" : "text-danger"}`}>{fm(Number(I.profit.net))}</div>
              <Meter label="Revenue" right={fm(Number(I.profit.revenue))} value={Number(I.profit.revenue)} max={Math.max(Number(I.profit.revenue), Number(I.profit.expenses), 1)} />
              <Meter label="Expenses" right={fm(Number(I.profit.expenses))} value={Number(I.profit.expenses)} max={Math.max(Number(I.profit.revenue), Number(I.profit.expenses), 1)} tone="var(--c-warning)" /></div> : <Skeleton />}</Card>
          {f && <Card className="p-5 lg:col-span-2"><div className="flex justify-between items-center mb-3"><h3 className="font-medium">{t("dash.trend")} · {f.year}</h3><span className="text-xs text-muted">all properties</span></div>
            <AreaChart labels={MONTHS} format={fm} series={[{ name: t("acc.revenue"), color: "var(--c-primary)", values: f.monthly.map((m: any) => Number(m.revenue)) }, { name: t("acc.expenses"), color: "var(--c-warning)", values: f.monthly.map((m: any) => Number(m.expenses)) }]} /></Card>}
          <Card className="p-5"><h3 className="font-medium mb-3">Where the money goes</h3>
            {I?.expense_mix?.length ? <div className="flex items-center gap-4"><Donut size={130} center="" sub="" slices={I.expense_mix.map((e: any, i: number) => ({ label: e.name, value: Number(e.amount), color: ["#3978f6", "#35c8dc", "#8b5cf6", "#fbbf24", "#34d399", "#f87171", "#94a3b8", "#fb923c"][i % 8] }))} />
              <ul className="text-xs space-y-1.5 flex-1 min-w-0">{I.expense_mix.map((e: any, i: number) => <li key={e.name} className="flex gap-2 justify-between"><span className="flex items-center gap-1.5 truncate"><i className="w-2 h-2 rounded-sm shrink-0" style={{ background: ["#3978f6", "#35c8dc", "#8b5cf6", "#fbbf24", "#34d399", "#f87171", "#94a3b8", "#fb923c"][i % 8] }} />{e.name}</span><b className="num">{money(e.amount)}</b></li>)}</ul></div>
              : <p className="text-sm text-muted">No expenses posted in this period.</p>}</Card>
        </div>
      </Section>

      {/* D. Building performance */}
      {bp.length > 0 && <Section title={t("dash.perf")} icon={Landmark}>
        <div className="grid gap-4 lg:grid-cols-3">
          <Card className="p-5"><h3 className="font-medium mb-3">{t("dash.revbyprop")}</h3><HBars rows={ranked.map((r) => ({ label: r.name, value: Number(r.revenue || 0) }))} format={fm} /></Card>
          <Card className="p-5"><h3 className="font-medium mb-3">{t("dash.occbyprop")}</h3><HBars color="var(--c-cyan)" rows={[...bp].sort((a, b) => b.occupancy_rate - a.occupancy_rate).map((r) => ({ label: r.name, value: r.occupancy_rate, sub: `${r.occupied}/${r.units}` }))} format={(n) => `${n}%`} /></Card>
          <Card className="p-5"><h3 className="font-medium mb-3">Vacant units</h3>
            {p && <div className="flex items-center gap-4"><Donut size={120} center={String(p.vacant)} sub="vacant" slices={units.map(([k, v]) => ({ label: pretty(k), value: v, color: STATUS_COLOR[k] || "#94a3b8" }))} />
              <ul className="space-y-1 text-xs flex-1">{units.map(([k, v]) => <li key={k} className="flex justify-between gap-2"><span className="flex items-center gap-1.5"><i className="w-2 h-2 rounded-sm" style={{ background: STATUS_COLOR[k] || "#94a3b8" }} />{pretty(k)}</span><b className="num">{v}</b></li>)}</ul></div>}</Card>
        </div>
        {I?.expiring_leases?.length > 0 && <Card className="p-5"><h3 className="font-medium mb-2 flex items-center gap-2"><FileSignature size={15} className="text-warning" />{t("dash.expiring")}</h3>
          <ul className="divide-y divide-line text-sm">{I.expiring_leases.map((l: any) => <li key={l.id} className="py-2 flex items-center gap-3"><span className="flex-1 truncate">{l.tenant}<span className="text-muted"> · {l.unit}</span></span>
            <span className="num text-muted hidden sm:block">{fmtDate(l.end_date)}</span><Badge tone={l.days <= 30 ? "red" : "amber"}>{l.days} days</Badge><b className="num w-28 text-right">{money(l.monthly_rent)}</b></li>)}</ul></Card>}
      </Section>}

      {/* E. Operational intelligence */}
      <Section title={t("dash.ops")} icon={ClipboardCheck}>
        <div className="grid gap-4 lg:grid-cols-3">
          {I?.approvals && <Card className="p-5 hover-lift"><div className="flex items-center gap-2 font-medium mb-3"><ClipboardCheck size={16} className="text-primary" />{t("dash.approvals")}</div>
            <ul className="space-y-2.5 text-sm">{[["Tenants awaiting approval", I.approvals.tenants_pending, "/tenants"], ["Draft leases", I.approvals.leases_draft, "/leases"], ["Purchase orders to approve", I.approvals.orders_draft, "/procurement/orders"]].filter(([, n]) => n !== undefined).map(([l, n, to]: any) => (
              <li key={l}><Link to={to} className="flex justify-between hover:text-primary transition"><span className="text-muted">{l}</span><b className={`num ${n ? "text-warning" : ""}`}>{n}</b></Link></li>))}</ul></Card>}
          {I?.tasks && <Card className="p-5 hover-lift"><div className="flex items-center gap-2 font-medium mb-3"><Wrench size={16} className="text-primary" />{t("dash.maint")}</div>
            {I.tasks.length ? <ul className="space-y-2 text-sm">{I.tasks.map((x: any) => <li key={x.id} className="flex items-center gap-2"><Badge tone={x.priority === "urgent" ? "red" : x.priority === "high" ? "amber" : "gray"}>{pretty(x.priority)}</Badge><span className="truncate flex-1">{x.title}</span></li>)}</ul> : <p className="text-sm text-muted">No open work orders.</p>}
            <Link to="/maintenance" className="inline-flex items-center gap-1 mt-3 text-sm text-primary hover:underline">All work orders <ArrowRight size={14} /></Link></Card>}
          {I?.milestones && <Card className="p-5 hover-lift"><div className="flex items-center gap-2 font-medium mb-3"><HardHat size={16} className="text-primary" />{t("dash.milestones")}</div>
            {I.milestones.length ? <ul className="space-y-2 text-sm">{I.milestones.map((m: any) => <li key={m.id} className="flex items-center gap-2"><Badge tone={m.late ? "red" : "blue"}>{m.late ? "Overdue" : fmtDate(m.due)}</Badge><span className="truncate flex-1">{m.project} · {m.name}</span></li>)}</ul> : <p className="text-sm text-muted">No milestones due in the next 60 days.</p>}</Card>}
          {C && <Card className="p-5 hover-lift"><div className="flex items-center gap-2 font-medium mb-3"><HardHat size={16} className="text-primary" />Construction budget</div>
            <div className="text-2xl font-semibold num">{C.active}<span className="text-sm text-muted font-normal"> active project(s)</span></div>
            <div className="mt-3"><Meter label="Budget used" right={`${money(C.spent)} / ${money(C.budget)}`} value={Number(C.spent)} max={Number(C.budget) || 1} tone={Number(C.spent) > Number(C.budget) ? "var(--c-danger)" : "var(--c-primary)"} /></div></Card>}
          {H && <Card className="p-5 hover-lift"><div className="flex items-center gap-2 font-medium mb-3"><BedDouble size={16} className="text-primary" />Hotel</div>
            <Meter label="Occupancy (month)" right={`${H.occupancy_mtd}%`} value={Number(H.occupancy_mtd)} tone="var(--c-cyan)" />
            <div className="grid grid-cols-2 gap-3 mt-4 text-sm"><div><div className="text-muted text-xs">ADR / RevPAR</div><b className="num">{money(H.adr_mtd)} / {money(H.revpar_mtd)}</b></div><div><div className="text-muted text-xs">Arrivals / departures today</div><b className="num">{H.arrivals_today} / {H.departures_today}</b></div></div>
            {I?.upcoming_reservations?.length > 0 && <ul className="mt-3 pt-3 border-t border-line text-xs space-y-1">{I.upcoming_reservations.slice(0, 4).map((r: any) => <li key={r.id} className="flex justify-between gap-2"><span className="truncate">{r.guest}</span><span className="num text-muted">{fmtDate(r.check_in)} · {r.nights}n</span></li>)}</ul>}</Card>}
          {PR && <Card className="p-5 hover-lift"><div className="flex items-center gap-2 font-medium mb-3"><Truck size={16} className="text-primary" />Procurement</div>
            <ul className="space-y-2 text-sm"><li className="flex justify-between"><span className="text-muted">Payables</span><b className="num">{fm(Number(PR.payables))}</b></li>
              <li className="flex justify-between"><span className="text-muted">Overdue</span><b className={`num ${Number(PR.payables_overdue) > 0 ? "text-warning" : ""}`}>{fm(Number(PR.payables_overdue))}</b></li>
              <li className="flex justify-between"><span className="text-muted">Open orders · stock value</span><b className="num">{PR.orders_open} · {money(PR.stock_value)}</b></li></ul></Card>}
          {M && <Card className="p-5 hover-lift"><div className="flex items-center gap-2 font-medium mb-3"><CalendarDays size={16} className="text-primary" />Work orders</div>
            <div className="grid grid-cols-3 gap-2 text-center"><div><div className="text-2xl font-semibold num">{M.open}</div><div className="text-xs text-muted">open</div></div><div><div className={`text-2xl font-semibold num ${M.urgent ? "text-danger" : ""}`}>{M.urgent}</div><div className="text-xs text-muted">urgent</div></div><div><div className="text-2xl font-semibold num text-success">{M.completed_30d}</div><div className="text-xs text-muted">done / 30d</div></div></div></Card>}
        </div>
        {f && <Card className="p-5"><h3 className="font-medium mb-3">{t("dash.recent")}</h3>
          {f.recent_journals.length ? <ul className="divide-y divide-line text-sm">{f.recent_journals.map((j: any) => (
            <li key={j.id} className="py-2.5 flex items-center gap-3"><span className="num text-muted w-28 shrink-0">{j.number}</span><span className="flex-1 truncate">{j.memo}</span><span className="text-muted num hidden sm:block">{fmtDate(j.date)}</span>
              <Badge tone={STATUS_TONE[j.status]}>{pretty(j.status)}</Badge></li>))}</ul> : <EmptyState title={t("common.none")} hint="Postings appear here as invoices, payments and bills are recorded." />}</Card>}
      </Section>
    </div>
  );
}
