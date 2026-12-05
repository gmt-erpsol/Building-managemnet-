import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Pencil } from "lucide-react";
import { DocsBtn } from "../Attachments";
import { useState } from "react";
import { Plus, HardHat, CalendarRange, AlertTriangle, Layers, Building2, Flag } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import Gantt from "../gantt";
import { HBars, Meter, Ring } from "../charts";
import { Badge, Button, Card, ErrorBox, Field, FormModal, Modal, PageHeader, STATUS_TONE, Stat, Table, Tabs, Td, EmptyState, act, fmtDate, pretty, today, useLoad, useQuickNew, useBanks, bankField } from "../ui";
import { DocOpen } from "../DocOpen";
import { tr } from "../i18n";

const PTONE: any = { planned: "gray", active: "blue", completed: "amber", capitalized: "green", cancelled: "red" };

function ProjectDetail({ id, onClose, onChange }: { id: number; onClose: () => void; onChange: () => void }) {
  const banks = useBanks();
  const { t } = useApp();
  const p = useLoad(() => api(`/construction/projects/${id}/`), [id]);
  const costs = useLoad(() => api(`/construction/projects/${id}/cost/`), [id]);
  const prog = useLoad(() => api(`/construction/projects/${id}/progress/`), [id]);
  const tl = useLoad(() => api(`/construction/projects/${id}/timeline/`), [id]);
  const [tab, setTab] = useState("overview"); const [form, setForm] = useState<string | null>(null); const [target, setTarget] = useState<any>(null); const [costView, setCostView] = useState<any>(null);
  const d = p.data; const s = d?.summary;
  const refresh = () => { p.reload(); costs.reload(); prog.reload(); tl.reload(); onChange(); };
  const call = (path: string, body?: any) => act(() => api(`/construction/projects/${id}/${path}/`, { method: "POST", body }), refresh);
  return (
    <div className="space-y-4 fade-in">
      <div className="flex items-center gap-3 flex-wrap">
        <button onClick={onClose} className="pill rounded-xl h-9 px-3 flex items-center gap-1.5 text-sm hover:text-primary"><ArrowLeft size={15} />{tr("Projects")}</button>
        <h1 className="tv-title text-xl md:text-2xl font-bold tracking-tight">{d ? `${d.code} · ${d.name}` : tr("Project")}</h1>
      </div>
      <div className="tv-card border border-line rounded-2xl card-shadow p-4 md:p-6">
      <ErrorBox msg={p.error} />
      {d && <>
        <div className="flex flex-wrap gap-2 items-center mb-3"><Badge tone={PTONE[d.status]}>{pretty(d.status)}</Badge><span className="text-sm text-muted">{pretty(d.kind)} · {tr(d.property_name)}</span></div>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-3"><Stat label={tr("Budget")} value={money(s.budget)} /><Stat label={tr("Spent")} value={money(s.spent)} sub={tr("{0}% of budget", s.percent_budget_used)} tone={s.over_budget ? "text-danger" : ""} />
          <Stat label={tr("Remaining")} value={money(s.remaining)} /><Stat label={tr("Progress")} value={`${d.percent_complete}%`} tone="text-primary" /></div>
        {(Number(s.payable_outstanding) > 0 || Number(s.retention_held) > 0) && <div className="grid grid-cols-2 gap-3 mb-3"><Stat label={tr("Owed to contractors (unpaid)")} value={money(s.payable_outstanding)} tone="text-warning" /><Stat label={tr("Retention held back")} value={money(s.retention_held)} /></div>}
        <div className="h-2 rounded-full bg-surface2 overflow-hidden mb-4"><div className="h-full bg-primary" style={{ width: `${d.percent_complete}%` }} /></div>
        <div className="flex flex-wrap gap-2 mb-3">
          {d.status === "planned" && <Button small onClick={() => call("start")}>{tr("Start project")}</Button>}
          {!["capitalized", "cancelled"].includes(d.status) && <Button small variant="ghost" onClick={() => setForm("edit")}><Pencil size={13} />{tr("Edit details")}</Button>}
          {(d.status === "planned" || d.status === "active") && <Button small variant="ghost" onClick={() => setForm("budget")}>{tr("Revise budget")}</Button>}
          {(d.status === "planned" || d.status === "active") && <Button small variant="danger" onClick={() => setForm("cancel")}>{tr("Cancel project")}</Button>}
          {d.status === "active" && <><Button small variant="ghost" onClick={() => setForm("cost")}>{tr("Add cost")}</Button><Button small variant="ghost" onClick={() => setForm("progress")}>{tr("Update progress")}</Button>
            <Button small onClick={() => confirm(tr("Mark this project as completed? Costs can no longer be added.")) && call("complete")} disabled={d.percent_complete < 100}>{tr("Complete")}</Button></>}
          {d.status === "completed" && <><Button small onClick={() => confirm(tr("Move {0} from Work in Progress to Property & Equipment?", money(s.capital_costs))) && call("capitalize", { date: today() })}>{tr("Capitalize cost")}</Button>
            <Button small variant="ghost" onClick={() => setForm("handover")}>{tr("Hand over floor / units")}</Button></>}
          {d.status === "capitalized" && <Button small variant="ghost" onClick={() => setForm("handover")}>{tr("Hand over floor / units")}</Button>}<DocsBtn target="construction.Project" id={d.id} /></div>
        <Tabs tabs={[["overview", t("cx.command")], ["plan", t("cx.timeline")], ["costs", "Costs"], ["progress", "Progress log"]]} value={tab} onChange={setTab} />
        {tab === "overview" && tl.data && <div className="space-y-4 fade-in">
          {tl.data.alerts.length > 0 && <div className="rounded-xl border border-warning/40 bg-warning/10 px-4 py-3 text-sm space-y-1">{tl.data.alerts.map((a: string) => <div key={a} className="flex items-center gap-2"><AlertTriangle size={14} className="text-warning" />{tr(a)}</div>)}</div>}
          <div className="grid gap-4 md:grid-cols-3">
            <div className="rounded-xl border border-line p-4 flex items-center gap-4"><Ring value={d.percent_complete} label="proj" sub="complete" /><div className="text-sm text-muted">{tr("{0}/{1} milestones", tr(tl.data.milestones.filter((m: any) => m.achieved_on).length), tl.data.milestones.length)}<br />{tr("{0}/{1} work packages done", tr(tl.data.packages.filter((x: any) => x.percent === 100).length), tl.data.packages.length)}</div></div>
            <div className="rounded-xl border border-line p-4 md:col-span-2"><div className="font-medium text-sm mb-3">{tr("Budget vs actual")}</div>
              <Meter label={tr("Spent")} right={`${money(s.spent)} of ${money(s.budget)} (${s.percent_budget_used}%)`} value={Number(s.spent)} max={Number(s.budget) || 1} tone={s.over_budget ? "var(--c-danger)" : "var(--c-primary)"} />
              <div className="mt-3"><Meter label={tr("Work complete")} right={`${d.percent_complete}%`} value={d.percent_complete} tone="var(--c-cyan)" /></div>
              <div className="mt-2 text-xs text-muted">{s.percent_budget_used > d.percent_complete + 15 ? tr("Spending is running ahead of progress.") : tr("Spending is in line with progress.")}</div></div></div>
          <div className="grid gap-4 md:grid-cols-2">
            <div className="rounded-xl border border-line p-4"><div className="font-medium text-sm mb-3 flex items-center gap-2"><Layers size={14} className="text-primary" />{tr("Cost by type")}</div>
              <HBars rows={Object.entries(s.by_category || {}).map(([k, v]: any) => ({ label: pretty(k), value: Number(v) })).sort((a, b) => b.value - a.value)} format={money} /></div>
            <div className="rounded-xl border border-line p-4"><div className="font-medium text-sm mb-3 flex items-center gap-2"><HardHat size={14} className="text-primary" />{tr("Contractor & supplier activity")}</div>
              <HBars color="var(--c-cyan)" rows={tl.data.by_supplier.slice(0, 6).map((x: any) => ({ label: x.supplier, value: Number(x.amount) }))} format={money} /></div></div>
          <div className="rounded-xl border border-line p-4 flex items-start gap-3 text-sm"><Building2 size={18} className="text-primary mt-0.5" /><div><b>{tr("From site to rentable space")}</b><div className="text-muted mt-0.5">{d.status === "capitalized" ? tr("The cost is capitalized. Use “Hand over floor / units” to open the new space for leasing or hotel use.") : d.status === "completed" ? tr("Construction is complete. Capitalize the cost, then hand over the new floor and units.") : tr("{0}% complete. When it reaches 100% and the project is completed, the new floor and its units can be handed over and become rentable.", d.percent_complete)}</div></div></div>
        </div>}
        {tab === "plan" && tl.data && <div className="space-y-4 fade-in">
          {["planned", "active"].includes(d.status) && <div className="flex flex-wrap gap-2"><Button small variant="ghost" onClick={() => setForm("package")}><Plus size={13} />{tr("Work package")}</Button><Button small variant="ghost" onClick={() => setForm("milestone")}><Flag size={13} />{tr("Milestone")}</Button></div>}
          <div className="rounded-xl border border-line p-3"><Gantt packages={tl.data.packages} milestones={tl.data.milestones} start={tl.data.project.start} end={tl.data.project.planned_end} /></div>
          <Table head={[tr("Work package"), tr("Contractor"), tr("Start"), tr("End"), tr("Progress"), ""]} empty={!tl.data.packages.length ? tr("No work packages yet") : ""} plain>
            {tl.data.packages.map((x: any) => <tr key={x.id}><Td>{tr(x.name)}{x.late && <span className="ml-2"><Badge tone="red">late</Badge></span>}</Td><Td>{x.contractor || "—"}</Td><Td className="num">{fmtDate(x.start)}</Td><Td className="num">{fmtDate(x.end)}</Td><Td right>{tr(x.percent)}%</Td>
              <Td>{["planned", "active"].includes(d.status) && <div className="flex gap-1.5 justify-end"><Button small variant="ghost" onClick={() => { setTarget(x); setForm("editpkg"); }}>{tr("Edit")}</Button><Button small variant="ghost" onClick={() => { setTarget(x); setForm("pkgprogress"); }}>{tr("Update %")}</Button></div>}</Td></tr>)}</Table>
          <Table head={[tr("Milestone"), tr("Due"), tr("Status"), ""]} empty={!tl.data.milestones.length ? tr("No milestones yet") : ""} plain>
            {tl.data.milestones.map((m: any) => <tr key={m.id}><Td>{tr(m.name)}</Td><Td className="num">{fmtDate(m.due)}</Td><Td><Badge tone={m.achieved_on ? "green" : m.late ? "red" : "blue"}>{m.achieved_on ? tr("Achieved {0}", fmtDate(m.achieved_on)) : m.late ? tr("Overdue") : tr("Upcoming")}</Badge></Td>
              <Td>{!m.achieved_on && ["planned", "active"].includes(d.status) && <div className="flex gap-1.5 justify-end"><Button small variant="ghost" onClick={() => { setTarget(m); setForm("editms"); }}>{tr("Edit")}</Button><Button small variant="ghost" onClick={() => call("achieve-milestone", { milestone: m.id, date: today() })}>{tr("Mark achieved")}</Button></div>}</Td></tr>)}</Table>
        </div>}
        {tab === "costs" && <Table head={[tr("Date"), tr("Description"), tr("Type"), tr("Amount"), tr("Retention"), tr("Still owed"), tr("Retention held"), tr("Source"), ""]} empty={!costs.data?.length ? tr("No costs yet") : ""}>
          {costs.data?.map((c: any) => <tr key={c.id}><Td className="num">{fmtDate(c.date)}</Td><Td>{tr(c.description)}{!c.capitalizable && <span className="ml-2"><Badge tone="amber">expensed</Badge></span>}</Td><Td>{pretty(c.category)}</Td>
            <Td right>{money(c.amount)}</Td><Td right>{Number(c.retention_percent) ? `${c.retention_percent}%` : "—"}</Td>
            <Td right>{Number(c.outstanding) ? money(c.outstanding) : "—"}</Td><Td right>{Number(c.retention_held) ? money(c.retention_held) : "—"}</Td><Td>{pretty(c.source)}</Td>
            <Td><div className="flex gap-1.5 justify-end"><Button small variant="ghost" onClick={() => setCostView(c)}>{tr("Open")}</Button>{Number(c.outstanding) > 0 && <Button small variant="ghost" onClick={() => { setTarget(c); setForm("pay"); }}>{tr("Pay")}</Button>}
              {Number(c.retention_held) > 0 && <Button small variant="ghost" onClick={() => { setTarget(c); setForm("release"); }}>{tr("Release retention")}</Button>}</div><DocsBtn target="construction.CostEntry" id={c.id} /></Td></tr>)}</Table>}
        {costView && <DocOpen title={tr("Cost {0}", costView.description)} onClose={() => setCostView(null)} docs={{ target: "construction.CostEntry", id: costView.id }}
          editHint={tr("A recorded cost is in the books. To correct it, reverse it from Accounting → Journals and enter it again.")}
          fields={[[tr("Date"), fmtDate(costView.date)], [tr("Type"), pretty(costView.category)], [tr("Source"), pretty(costView.source)], [tr("Contractor / supplier"), costView.supplier],
            [tr("Retention"), Number(costView.retention_percent) ? `${costView.retention_percent}%` : "—"], [tr("Treatment"), costView.capitalizable ? tr("Capital") : tr("Expense")]]}
          totals={[[tr("Amount"), money(costView.amount)], [tr("Still owed"), money(costView.outstanding)], [tr("Retention held"), money(costView.retention_held)]]} />}
        {tab === "progress" && <Table head={[tr("Date"), tr("Progress"), tr("Note")]} empty={!prog.data?.length ? tr("No updates") : ""}>
          {prog.data?.map((x: any) => <tr key={x.id}><Td className="num">{fmtDate(x.date)}</Td><Td right>{tr(x.percent)}%</Td><Td>{tr(x.note)}</Td></tr>)}</Table>}
      </>}
      {form === "cost" && <FormModal title={tr("Add project cost")} onClose={() => setForm(null)} fields={[
        { k: "date", label: tr("Date"), type: "date", def: today() }, { k: "description", label: tr("Description"), required: true },
        { k: "amount", label: tr("Amount"), type: "number", step: "0.01", required: true }, { k: "category", label: tr("Type"), type: "select", def: "contractor", options: ["materials", "labour", "contractor", "equipment", "professional", "other"].map((x) => [x, pretty(x)] as [string, string]) },
        { k: "settled_by", label: tr("Paid how"), type: "select", def: "payable", options: [["payable", "Owed to contractor/supplier"], ["bank", "Paid from bank"], ["cash", "Paid in cash"]] },
        { k: "retention_percent", label: tr("Retention % held back"), type: "number", step: "0.01", def: 0, hint: tr("Only for amounts owed to a contractor") },
        { k: "capitalizable", label: tr("Capital cost (adds to the building value)"), type: "checkbox", def: true }, { k: "supplier", label: tr("Supplier / contractor") }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/cost/`, { method: "POST", body: { ...v, capitalizable: !!v.capitalizable } }); refresh(); }} />}
      {form === "package" && <FormModal title={tr("Add work package")} onClose={() => setForm(null)} fields={[{ k: "name", label: tr("Name"), required: true }, { k: "contractor", label: tr("Contractor") },
        { k: "start_date", label: tr("Start"), type: "date", required: true, def: today() }, { k: "end_date", label: tr("End"), type: "date", required: true }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/add-package/`, { method: "POST", body: v }); refresh(); }} />}
      {form === "editpkg" && target && <FormModal title={tr("Edit work package")} onClose={() => setForm(null)} initial={{ name: target.name, contractor: target.contractor || "", start_date: target.start, end_date: target.end }}
        fields={[{ k: "name", label: tr("Name"), required: true }, { k: "contractor", label: tr("Contractor") }, { k: "start_date", label: tr("Start"), type: "date", required: true }, { k: "end_date", label: tr("End"), type: "date", required: true }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/update-package/`, { method: "POST", body: { ...v, package: target.id } }); refresh(); }} />}
      {form === "editms" && target && <FormModal title={tr("Edit milestone")} onClose={() => setForm(null)} initial={{ name: target.name, due_date: target.due }}
        fields={[{ k: "name", label: tr("Name"), required: true }, { k: "due_date", label: tr("Due date"), type: "date", required: true }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/update-milestone/`, { method: "POST", body: { ...v, milestone: target.id } }); refresh(); }} />}
      {form === "pkgprogress" && target && <FormModal title={tr("Progress · {0}", target.name)} onClose={() => setForm(null)} fields={[{ k: "percent", label: tr("Percent complete"), type: "number", required: true, def: target.percent }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/package-progress/`, { method: "POST", body: { package: target.id, percent: Number(v.percent) } }); refresh(); }} />}
      {form === "milestone" && <FormModal title={tr("Add milestone")} onClose={() => setForm(null)} fields={[{ k: "name", label: tr("Name"), required: true }, { k: "due_date", label: tr("Due date"), type: "date", required: true }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/add-milestone/`, { method: "POST", body: v }); refresh(); }} />}
      {form === "pay" && target && <FormModal title={tr("Pay contractor · {0}", target.description)} onClose={() => setForm(null)} fields={[
        { k: "amount", label: tr("Amount"), type: "number", step: "0.01", required: true, def: target.outstanding, hint: `Still owed: ${money(target.outstanding)}` },
        { k: "method", label: tr("Paid from"), type: "select", def: "bank_transfer", options: [["cash", "Cash"], ["bank_transfer", "Bank"], ["cheque", "Cheque"]] }, bankField(banks),
        { k: "date", label: tr("Date"), type: "date", def: today() }, { k: "reference", label: tr("Reference") }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/pay-cost/`, { method: "POST", body: { ...v, cost: target.id } }); refresh(); }} />}
      {form === "release" && target && <FormModal title={tr("Release retention · {0}", target.description)} onClose={() => setForm(null)} fields={[
        { k: "amount", label: tr("Amount to release"), type: "number", step: "0.01", required: true, def: target.retention_held, hint: `Retention held: ${money(target.retention_held)}` },
        { k: "method", label: tr("Paid from"), type: "select", def: "bank_transfer", options: [["cash", "Cash"], ["bank_transfer", "Bank"], ["cheque", "Cheque"]] }, bankField(banks),
        { k: "date", label: tr("Date"), type: "date", def: today() }, { k: "reference", label: tr("Reference") }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/release-retention/`, { method: "POST", body: { ...v, cost: target.id } }); refresh(); }} />}
      {form === "edit" && d && <FormModal title={tr("Edit project")} initial={d} onClose={() => setForm(null)} fields={[
        { k: "name", label: tr("Name"), required: true }, { k: "code", label: tr("Code"), required: true, hint: tr("Must be unique in your company.") },
        { k: "start_date", label: tr("Start date"), type: "date" }, { k: "planned_end", label: tr("Planned end date"), type: "date" },
        { k: "notes", label: tr("Notes"), type: "textarea" }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/`, { method: "PATCH", body: { name: v.name, code: v.code, start_date: v.start_date || null, planned_end: v.planned_end || null, notes: v.notes || "" } }); refresh(); }} />}
      {form === "budget" && <FormModal title={tr("Revise budget")} onClose={() => setForm(null)} fields={[
        { k: "budget", label: tr("New budget"), type: "number", step: "0.01", required: true, def: d?.budget, hint: `Cannot be lower than the amount already spent (${money(s?.spent || 0)}).` },
        { k: "reason", label: tr("Reason (kept in the project notes)"), type: "textarea", required: true }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/revise-budget/`, { method: "POST", body: v }); refresh(); }} />}
      {form === "cancel" && <FormModal title={tr("Cancel project")} onClose={() => setForm(null)} fields={[
        { k: "reason", label: tr("Reason"), type: "textarea", required: true, hint: tr("Only possible while no costs are recorded.") }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/cancel/`, { method: "POST", body: v }); refresh(); }} />}
      {form === "progress" && <FormModal title={tr("Update progress")} onClose={() => setForm(null)} fields={[
        { k: "date", label: tr("Date"), type: "date", def: today() }, { k: "percent", label: tr("Percent complete (cannot go down)"), type: "number", required: true }, { k: "note", label: tr("Note") }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/progress/`, { method: "POST", body: { ...v, percent: Number(v.percent) } }); refresh(); }} />}
      {form === "handover" && <FormModal title={tr("Hand over new space")} wide onClose={() => setForm(null)} fields={[
        { k: "level", label: tr("Floor level"), type: "number", required: true }, { k: "name", label: tr("Floor name") },
        { k: "usage", label: tr("Usage"), type: "select", def: "retail", options: ["retail", "office", "hotel", "restaurant", "parking", "warehouse", "mixed"].map((x) => [x, pretty(x)] as [string, string]) },
        { k: "units_text", label: tr("Units – one per line: code, area m², rate per m² (optional)"), type: "textarea", required: true, hint: tr("Example: F3-01, 45, 500") }]}
        onSubmit={async (v) => {
          const units = String(v.units_text).split("\n").map((l) => l.trim()).filter(Boolean).map((l) => { const [code, area, rate] = l.split(",").map((x) => x.trim()); return { code, area_sqm: area, base_rate_per_sqm: rate || 0 }; });
          await api(`/construction/projects/${id}/handover/`, { method: "POST", body: { level: Number(v.level), name: v.name, usage: v.usage, units } }); refresh(); }} />}
      </div>
    </div>
  );
}

export function ProjectPage() {
  const { id } = useParams(); const nav = useNavigate();
  return <ProjectDetail id={Number(id)} onClose={() => nav("/construction")} onChange={() => {}} />;
}

export function Projects() {
  useQuickNew(() => setForm(true));
  const { t } = useApp();
  const list = useLoad(() => fetchAll("/construction/projects/"), []);
  const blds = useLoad(() => fetchAll("/buildings/"), []);
  const [form, setForm] = useState(false); const nav = useNavigate();
  const floorsQ = useLoad(() => fetchAll("/floors/"), []);
  return (
    <div>
      <PageHeader title={t("nav.projects")}><Button onClick={() => setForm(true)}><Plus size={15} />{tr("New project")}</Button></PageHeader>
      <ErrorBox msg={list.error} />
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {list.data?.map((p: any) => (
          <button key={p.id} onClick={() => nav(`/construction/${p.id}`)} className="hover-lift text-left rounded-2xl border border-line bg-surface card-shadow p-5 fade-in" aria-label={tr("Open project {0} {1}", p.code, p.name)}>
            <div className="flex items-start justify-between gap-3"><div className="min-w-0"><div className="text-xs text-muted num">{tr(p.code)} · {pretty(p.kind)}</div><div className="font-semibold truncate">{tr(p.name)}</div><div className="text-xs text-muted truncate">{tr(p.property_name)}</div></div>
              <Badge tone={PTONE[p.status]}>{pretty(p.status)}</Badge></div>
            <div className="mt-4 flex items-center gap-4"><Ring value={p.percent_complete} size={84} label={`p${p.id}`} sub="complete" />
              <div className="flex-1 space-y-2"><Meter label={tr("Budget used")} right={`${p.summary.percent_budget_used}%`} value={Number(p.summary.spent)} max={Number(p.budget) || 1} tone={p.summary.over_budget ? "var(--c-danger)" : "var(--c-primary)"} />
                <div className="text-xs text-muted num">{tr("{0} of {1}", money(p.summary.spent), money(p.budget))}</div></div></div>
            {p.planned_end && <div className="mt-3 text-xs text-muted flex items-center gap-1.5"><CalendarRange size={13} />{tr("Planned end {0}", fmtDate(p.planned_end))}</div>}
          </button>))}
      </div>
      {!list.loading && !list.data?.length && <Card><EmptyState title={t("common.none")} hint={tr("Create a project to plan work packages, milestones and costs.")} /></Card>}
      {form && <FormModal docs="construction.Project" title={tr("New project")} wide onClose={() => setForm(false)} fields={[
        { k: "code", label: tr("Code"), required: true }, { k: "name", label: tr("Name"), required: true },
        { k: "building", label: tr("Building (needed to hand over floors)"), type: "select", options: blds.data?.map((b: any) => [String(b.id), `${b.code} · ${b.name}`]) },
        { k: "floor", label: tr("Floor (if the project is for one floor)"), type: "select", options: floorsQ.data?.map((f: any) => [String(f.id), `${blds.data?.find((b: any) => b.id === f.building)?.code || ""} · ${f.name || f.level}`]) },
        { k: "kind", label: tr("Type"), type: "select", def: "vertical_expansion", options: [["vertical_expansion", "Vertical expansion (new floors)"], ["new_build", "New building"], ["renovation", "Renovation / fit-out"]] },
        { k: "budget", label: tr("Budget"), type: "number", step: "0.01", required: true }, { k: "start_date", label: tr("Start"), type: "date" }, { k: "planned_end", label: tr("Planned end"), type: "date" },
        { k: "allow_overrun", label: tr("Allow costs above budget"), type: "checkbox" }, { k: "notes", label: tr("Notes"), type: "textarea" }]}
        onSubmit={async (v) => { const rec = await api("/construction/projects/", { method: "POST", body: { ...v, building: v.building ? Number(v.building) : null, floor: v.floor ? Number(v.floor) : null, start_date: v.start_date || null, planned_end: v.planned_end || null, allow_overrun: !!v.allow_overrun } }); list.reload(); return rec; }} />}
    </div>
  );
}
