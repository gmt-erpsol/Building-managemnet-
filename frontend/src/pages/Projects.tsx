import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Pencil } from "lucide-react";
import { DocsBtn } from "../Attachments";
import { useState } from "react";
import { Plus, HardHat, CalendarRange, AlertTriangle, Layers, Building2, Flag } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import Gantt from "../gantt";
import { HBars, Meter, Ring } from "../charts";
import { Badge, Button, Card, ErrorBox, Field, FormModal, Modal, PageHeader, STATUS_TONE, Stat, Table, Tabs, Td, EmptyState, act, fmtDate, pretty, today, useLoad, useQuickNew } from "../ui";

const PTONE: any = { planned: "gray", active: "blue", completed: "amber", capitalized: "green", cancelled: "red" };

function ProjectDetail({ id, onClose, onChange }: { id: number; onClose: () => void; onChange: () => void }) {
  const { t } = useApp();
  const p = useLoad(() => api(`/construction/projects/${id}/`), [id]);
  const costs = useLoad(() => api(`/construction/projects/${id}/cost/`), [id]);
  const prog = useLoad(() => api(`/construction/projects/${id}/progress/`), [id]);
  const tl = useLoad(() => api(`/construction/projects/${id}/timeline/`), [id]);
  const [tab, setTab] = useState("overview"); const [form, setForm] = useState<string | null>(null); const [target, setTarget] = useState<any>(null);
  const d = p.data; const s = d?.summary;
  const refresh = () => { p.reload(); costs.reload(); prog.reload(); tl.reload(); onChange(); };
  const call = (path: string, body?: any) => act(() => api(`/construction/projects/${id}/${path}/`, { method: "POST", body }), refresh);
  return (
    <div className="space-y-4 fade-in">
      <div className="flex items-center gap-3 flex-wrap">
        <button onClick={onClose} className="pill rounded-xl h-9 px-3 flex items-center gap-1.5 text-sm hover:text-primary"><ArrowLeft size={15} />Projects</button>
        <h1 className="tv-title text-xl md:text-2xl font-bold tracking-tight">{d ? `${d.code} · ${d.name}` : "Project"}</h1>
      </div>
      <div className="tv-card border border-line rounded-2xl card-shadow p-4 md:p-6">
      <ErrorBox msg={p.error} />
      {d && <>
        <div className="flex flex-wrap gap-2 items-center mb-3"><Badge tone={PTONE[d.status]}>{pretty(d.status)}</Badge><span className="text-sm text-muted">{pretty(d.kind)} · {d.property_name}</span></div>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-3"><Stat label="Budget" value={money(s.budget)} /><Stat label="Spent" value={money(s.spent)} sub={`${s.percent_budget_used}% of budget`} tone={s.over_budget ? "text-danger" : ""} />
          <Stat label="Remaining" value={money(s.remaining)} /><Stat label="Progress" value={`${d.percent_complete}%`} tone="text-primary" /></div>
        {(Number(s.payable_outstanding) > 0 || Number(s.retention_held) > 0) && <div className="grid grid-cols-2 gap-3 mb-3"><Stat label="Owed to contractors (unpaid)" value={money(s.payable_outstanding)} tone="text-warning" /><Stat label="Retention held back" value={money(s.retention_held)} /></div>}
        <div className="h-2 rounded-full bg-surface2 overflow-hidden mb-4"><div className="h-full bg-primary" style={{ width: `${d.percent_complete}%` }} /></div>
        <div className="flex flex-wrap gap-2 mb-3">
          {d.status === "planned" && <Button small onClick={() => call("start")}>Start project</Button>}
          {!["capitalized", "cancelled"].includes(d.status) && <Button small variant="ghost" onClick={() => setForm("edit")}><Pencil size={13} />Edit details</Button>}
          {(d.status === "planned" || d.status === "active") && <Button small variant="ghost" onClick={() => setForm("budget")}>Revise budget</Button>}
          {(d.status === "planned" || d.status === "active") && <Button small variant="danger" onClick={() => setForm("cancel")}>Cancel project</Button>}
          {d.status === "active" && <><Button small variant="ghost" onClick={() => setForm("cost")}>Add cost</Button><Button small variant="ghost" onClick={() => setForm("progress")}>Update progress</Button>
            <Button small onClick={() => confirm("Mark this project as completed? Costs can no longer be added.") && call("complete")} disabled={d.percent_complete < 100}>Complete</Button></>}
          {d.status === "completed" && <><Button small onClick={() => confirm(`Move ${money(s.capital_costs)} from Work in Progress to Property & Equipment?`) && call("capitalize", { date: today() })}>Capitalize cost</Button>
            <Button small variant="ghost" onClick={() => setForm("handover")}>Hand over floor / units</Button></>}
          {d.status === "capitalized" && <Button small variant="ghost" onClick={() => setForm("handover")}>Hand over floor / units</Button>}<DocsBtn target="construction.Project" id={d.id} /></div>
        <Tabs tabs={[["overview", t("cx.command")], ["plan", t("cx.timeline")], ["costs", "Costs"], ["progress", "Progress log"]]} value={tab} onChange={setTab} />
        {tab === "overview" && tl.data && <div className="space-y-4 fade-in">
          {tl.data.alerts.length > 0 && <div className="rounded-xl border border-warning/40 bg-warning/10 px-4 py-3 text-sm space-y-1">{tl.data.alerts.map((a: string) => <div key={a} className="flex items-center gap-2"><AlertTriangle size={14} className="text-warning" />{a}</div>)}</div>}
          <div className="grid gap-4 md:grid-cols-3">
            <div className="rounded-xl border border-line p-4 flex items-center gap-4"><Ring value={d.percent_complete} label="proj" sub="complete" /><div className="text-sm text-muted">{tl.data.milestones.filter((m: any) => m.achieved_on).length}/{tl.data.milestones.length} milestones<br />{tl.data.packages.filter((x: any) => x.percent === 100).length}/{tl.data.packages.length} work packages done</div></div>
            <div className="rounded-xl border border-line p-4 md:col-span-2"><div className="font-medium text-sm mb-3">Budget vs actual</div>
              <Meter label="Spent" right={`${money(s.spent)} of ${money(s.budget)} (${s.percent_budget_used}%)`} value={Number(s.spent)} max={Number(s.budget) || 1} tone={s.over_budget ? "var(--c-danger)" : "var(--c-primary)"} />
              <div className="mt-3"><Meter label="Work complete" right={`${d.percent_complete}%`} value={d.percent_complete} tone="var(--c-cyan)" /></div>
              <div className="mt-2 text-xs text-muted">{s.percent_budget_used > d.percent_complete + 15 ? "Spending is running ahead of progress." : "Spending is in line with progress."}</div></div></div>
          <div className="grid gap-4 md:grid-cols-2">
            <div className="rounded-xl border border-line p-4"><div className="font-medium text-sm mb-3 flex items-center gap-2"><Layers size={14} className="text-primary" />Cost by type</div>
              <HBars rows={Object.entries(s.by_category || {}).map(([k, v]: any) => ({ label: pretty(k), value: Number(v) })).sort((a, b) => b.value - a.value)} format={money} /></div>
            <div className="rounded-xl border border-line p-4"><div className="font-medium text-sm mb-3 flex items-center gap-2"><HardHat size={14} className="text-primary" />Contractor & supplier activity</div>
              <HBars color="var(--c-cyan)" rows={tl.data.by_supplier.slice(0, 6).map((x: any) => ({ label: x.supplier, value: Number(x.amount) }))} format={money} /></div></div>
          <div className="rounded-xl border border-line p-4 flex items-start gap-3 text-sm"><Building2 size={18} className="text-primary mt-0.5" /><div><b>From site to rentable space</b><div className="text-muted mt-0.5">{d.status === "capitalized" ? "The cost is capitalized. Use “Hand over floor / units” to open the new space for leasing or hotel use." : d.status === "completed" ? "Construction is complete. Capitalize the cost, then hand over the new floor and units." : `${d.percent_complete}% complete. When it reaches 100% and the project is completed, the new floor and its units can be handed over and become rentable.`}</div></div></div>
        </div>}
        {tab === "plan" && tl.data && <div className="space-y-4 fade-in">
          {["planned", "active"].includes(d.status) && <div className="flex flex-wrap gap-2"><Button small variant="ghost" onClick={() => setForm("package")}><Plus size={13} />Work package</Button><Button small variant="ghost" onClick={() => setForm("milestone")}><Flag size={13} />Milestone</Button></div>}
          <div className="rounded-xl border border-line p-3"><Gantt packages={tl.data.packages} milestones={tl.data.milestones} start={tl.data.project.start} end={tl.data.project.planned_end} /></div>
          <Table head={["Work package", "Contractor", "Start", "End", "Progress", ""]} empty={!tl.data.packages.length ? "No work packages yet" : ""} plain>
            {tl.data.packages.map((x: any) => <tr key={x.id}><Td>{x.name}{x.late && <span className="ml-2"><Badge tone="red">late</Badge></span>}</Td><Td>{x.contractor || "—"}</Td><Td className="num">{fmtDate(x.start)}</Td><Td className="num">{fmtDate(x.end)}</Td><Td right>{x.percent}%</Td>
              <Td>{["planned", "active"].includes(d.status) && <Button small variant="ghost" onClick={() => { setTarget(x); setForm("pkgprogress"); }}>Update %</Button>}</Td></tr>)}</Table>
          <Table head={["Milestone", "Due", "Status", ""]} empty={!tl.data.milestones.length ? "No milestones yet" : ""} plain>
            {tl.data.milestones.map((m: any) => <tr key={m.id}><Td>{m.name}</Td><Td className="num">{fmtDate(m.due)}</Td><Td><Badge tone={m.achieved_on ? "green" : m.late ? "red" : "blue"}>{m.achieved_on ? `Achieved ${fmtDate(m.achieved_on)}` : m.late ? "Overdue" : "Upcoming"}</Badge></Td>
              <Td>{!m.achieved_on && ["planned", "active"].includes(d.status) && <Button small variant="ghost" onClick={() => call("achieve-milestone", { milestone: m.id, date: today() })}>Mark achieved</Button>}</Td></tr>)}</Table>
        </div>}
        {tab === "costs" && <Table head={["Date", "Description", "Type", "Amount", "Retention", "Still owed", "Retention held", "Source", ""]} empty={!costs.data?.length ? "No costs yet" : ""}>
          {costs.data?.map((c: any) => <tr key={c.id}><Td className="num">{fmtDate(c.date)}</Td><Td>{c.description}{!c.capitalizable && <span className="ml-2"><Badge tone="amber">expensed</Badge></span>}</Td><Td>{pretty(c.category)}</Td>
            <Td right>{money(c.amount)}</Td><Td right>{Number(c.retention_percent) ? `${c.retention_percent}%` : "—"}</Td>
            <Td right>{Number(c.outstanding) ? money(c.outstanding) : "—"}</Td><Td right>{Number(c.retention_held) ? money(c.retention_held) : "—"}</Td><Td>{pretty(c.source)}</Td>
            <Td><div className="flex gap-1.5 justify-end">{Number(c.outstanding) > 0 && <Button small variant="ghost" onClick={() => { setTarget(c); setForm("pay"); }}>Pay</Button>}
              {Number(c.retention_held) > 0 && <Button small variant="ghost" onClick={() => { setTarget(c); setForm("release"); }}>Release retention</Button>}</div><DocsBtn target="construction.CostEntry" id={c.id} /></Td></tr>)}</Table>}
        {tab === "progress" && <Table head={["Date", "Progress", "Note"]} empty={!prog.data?.length ? "No updates" : ""}>
          {prog.data?.map((x: any) => <tr key={x.id}><Td className="num">{fmtDate(x.date)}</Td><Td right>{x.percent}%</Td><Td>{x.note}</Td></tr>)}</Table>}
      </>}
      {form === "cost" && <FormModal title="Add project cost" onClose={() => setForm(null)} fields={[
        { k: "date", label: "Date", type: "date", def: today() }, { k: "description", label: "Description", required: true },
        { k: "amount", label: "Amount", type: "number", step: "0.01", required: true }, { k: "category", label: "Type", type: "select", def: "contractor", options: ["materials", "labour", "contractor", "equipment", "professional", "other"].map((x) => [x, pretty(x)] as [string, string]) },
        { k: "settled_by", label: "Paid how", type: "select", def: "payable", options: [["payable", "Owed to contractor/supplier"], ["bank", "Paid from bank"], ["cash", "Paid in cash"]] },
        { k: "retention_percent", label: "Retention % held back", type: "number", step: "0.01", def: 0, hint: "Only for amounts owed to a contractor" },
        { k: "capitalizable", label: "Capital cost (adds to the building value)", type: "checkbox", def: true }, { k: "supplier", label: "Supplier / contractor" }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/cost/`, { method: "POST", body: { ...v, capitalizable: !!v.capitalizable } }); refresh(); }} />}
      {form === "package" && <FormModal title="Add work package" onClose={() => setForm(null)} fields={[{ k: "name", label: "Name", required: true }, { k: "contractor", label: "Contractor" },
        { k: "start_date", label: "Start", type: "date", required: true, def: today() }, { k: "end_date", label: "End", type: "date", required: true }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/add-package/`, { method: "POST", body: v }); refresh(); }} />}
      {form === "pkgprogress" && target && <FormModal title={`Progress · ${target.name}`} onClose={() => setForm(null)} fields={[{ k: "percent", label: "Percent complete", type: "number", required: true, def: target.percent }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/package-progress/`, { method: "POST", body: { package: target.id, percent: Number(v.percent) } }); refresh(); }} />}
      {form === "milestone" && <FormModal title="Add milestone" onClose={() => setForm(null)} fields={[{ k: "name", label: "Name", required: true }, { k: "due_date", label: "Due date", type: "date", required: true }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/add-milestone/`, { method: "POST", body: v }); refresh(); }} />}
      {form === "pay" && target && <FormModal title={`Pay contractor · ${target.description}`} onClose={() => setForm(null)} fields={[
        { k: "amount", label: "Amount", type: "number", step: "0.01", required: true, def: target.outstanding, hint: `Still owed: ${money(target.outstanding)}` },
        { k: "method", label: "Paid from", type: "select", def: "bank_transfer", options: [["cash", "Cash"], ["bank_transfer", "Bank"], ["cheque", "Cheque"]] },
        { k: "date", label: "Date", type: "date", def: today() }, { k: "reference", label: "Reference" }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/pay-cost/`, { method: "POST", body: { ...v, cost: target.id } }); refresh(); }} />}
      {form === "release" && target && <FormModal title={`Release retention · ${target.description}`} onClose={() => setForm(null)} fields={[
        { k: "amount", label: "Amount to release", type: "number", step: "0.01", required: true, def: target.retention_held, hint: `Retention held: ${money(target.retention_held)}` },
        { k: "method", label: "Paid from", type: "select", def: "bank_transfer", options: [["cash", "Cash"], ["bank_transfer", "Bank"], ["cheque", "Cheque"]] },
        { k: "date", label: "Date", type: "date", def: today() }, { k: "reference", label: "Reference" }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/release-retention/`, { method: "POST", body: { ...v, cost: target.id } }); refresh(); }} />}
      {form === "edit" && d && <FormModal title="Edit project" initial={d} onClose={() => setForm(null)} fields={[
        { k: "name", label: "Name", required: true }, { k: "code", label: "Code", required: true, hint: "Must be unique in your company." },
        { k: "start_date", label: "Start date", type: "date" }, { k: "planned_end", label: "Planned end date", type: "date" },
        { k: "notes", label: "Notes", type: "textarea" }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/`, { method: "PATCH", body: { name: v.name, code: v.code, start_date: v.start_date || null, planned_end: v.planned_end || null, notes: v.notes || "" } }); refresh(); }} />}
      {form === "budget" && <FormModal title="Revise budget" onClose={() => setForm(null)} fields={[
        { k: "budget", label: "New budget", type: "number", step: "0.01", required: true, def: d?.budget, hint: `Cannot be lower than the amount already spent (${money(s?.spent || 0)}).` },
        { k: "reason", label: "Reason (kept in the project notes)", type: "textarea", required: true }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/revise-budget/`, { method: "POST", body: v }); refresh(); }} />}
      {form === "cancel" && <FormModal title="Cancel project" onClose={() => setForm(null)} fields={[
        { k: "reason", label: "Reason", type: "textarea", required: true, hint: "Only possible while no costs are recorded." }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/cancel/`, { method: "POST", body: v }); refresh(); }} />}
      {form === "progress" && <FormModal title="Update progress" onClose={() => setForm(null)} fields={[
        { k: "date", label: "Date", type: "date", def: today() }, { k: "percent", label: "Percent complete (cannot go down)", type: "number", required: true }, { k: "note", label: "Note" }]}
        onSubmit={async (v) => { await api(`/construction/projects/${id}/progress/`, { method: "POST", body: { ...v, percent: Number(v.percent) } }); refresh(); }} />}
      {form === "handover" && <FormModal title="Hand over new space" wide onClose={() => setForm(null)} fields={[
        { k: "level", label: "Floor level", type: "number", required: true }, { k: "name", label: "Floor name" },
        { k: "usage", label: "Usage", type: "select", def: "retail", options: ["retail", "office", "hotel", "restaurant", "parking", "warehouse", "mixed"].map((x) => [x, pretty(x)] as [string, string]) },
        { k: "units_text", label: "Units – one per line: code, area m², rate per m² (optional)", type: "textarea", required: true, hint: "Example: F3-01, 45, 500" }]}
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
      <PageHeader title={t("nav.projects")}><Button onClick={() => setForm(true)}><Plus size={15} />New project</Button></PageHeader>
      <ErrorBox msg={list.error} />
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {list.data?.map((p: any) => (
          <button key={p.id} onClick={() => nav(`/construction/${p.id}`)} className="hover-lift text-left rounded-2xl border border-line bg-surface card-shadow p-5 fade-in" aria-label={`Open project ${p.code} ${p.name}`}>
            <div className="flex items-start justify-between gap-3"><div className="min-w-0"><div className="text-xs text-muted num">{p.code} · {pretty(p.kind)}</div><div className="font-semibold truncate">{p.name}</div><div className="text-xs text-muted truncate">{p.property_name}</div></div>
              <Badge tone={PTONE[p.status]}>{pretty(p.status)}</Badge></div>
            <div className="mt-4 flex items-center gap-4"><Ring value={p.percent_complete} size={84} label={`p${p.id}`} sub="complete" />
              <div className="flex-1 space-y-2"><Meter label="Budget used" right={`${p.summary.percent_budget_used}%`} value={Number(p.summary.spent)} max={Number(p.budget) || 1} tone={p.summary.over_budget ? "var(--c-danger)" : "var(--c-primary)"} />
                <div className="text-xs text-muted num">{money(p.summary.spent)} of {money(p.budget)}</div></div></div>
            {p.planned_end && <div className="mt-3 text-xs text-muted flex items-center gap-1.5"><CalendarRange size={13} />Planned end {fmtDate(p.planned_end)}</div>}
          </button>))}
      </div>
      {!list.loading && !list.data?.length && <Card><EmptyState title={t("common.none")} hint="Create a project to plan work packages, milestones and costs." /></Card>}
      {form && <FormModal docs="construction.Project" title="New project" wide onClose={() => setForm(false)} fields={[
        { k: "code", label: "Code", required: true }, { k: "name", label: "Name", required: true },
        { k: "building", label: "Building (needed to hand over floors)", type: "select", options: blds.data?.map((b: any) => [String(b.id), `${b.code} · ${b.name}`]) },
        { k: "floor", label: "Floor (if the project is for one floor)", type: "select", options: floorsQ.data?.map((f: any) => [String(f.id), `${blds.data?.find((b: any) => b.id === f.building)?.code || ""} · ${f.name || f.level}`]) },
        { k: "kind", label: "Type", type: "select", def: "vertical_expansion", options: [["vertical_expansion", "Vertical expansion (new floors)"], ["new_build", "New building"], ["renovation", "Renovation / fit-out"]] },
        { k: "budget", label: "Budget", type: "number", step: "0.01", required: true }, { k: "start_date", label: "Start", type: "date" }, { k: "planned_end", label: "Planned end", type: "date" },
        { k: "allow_overrun", label: "Allow costs above budget", type: "checkbox" }, { k: "notes", label: "Notes", type: "textarea" }]}
        onSubmit={async (v) => { const rec = await api("/construction/projects/", { method: "POST", body: { ...v, building: v.building ? Number(v.building) : null, floor: v.floor ? Number(v.floor) : null, start_date: v.start_date || null, planned_end: v.planned_end || null, allow_overrun: !!v.allow_overrun } }); list.reload(); return rec; }} />}
    </div>
  );
}
