import { DocsBtn } from "../Attachments";
import { ReadingImport, ReadingSheet } from "./Readings";
import { useState } from "react";
import { ClipboardList, FileUp, Pencil, Plus, Receipt } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, Field, FormModal, Modal, PageHeader, STATUS_TONE, Stat, Table, Tabs, Td, act, pretty, today, useLoad, fmtDate, useQuickNew, DeleteBtn } from "../ui";

const KINDS: [string, string][] = [["electricity", "Electricity"], ["water", "Water"], ["gas", "Gas"], ["other", "Other"]];

export function Meters() {
  const { t } = useApp();
  const [tab, setTab] = useState("meters");
  const meters = useLoad(() => fetchAll("/utilities/meters/"), []);
  const units = useLoad(() => fetchAll("/units/"), []);
  const charges = useLoad(() => fetchAll("/utilities/charges/?unbilled=1"), []);
  const pools = useLoad(() => fetchAll("/utilities/pools/"), []);
  const [form, setForm] = useState<string | null>(null); const [meter, setMeter] = useState<any>(null); const [hist, setHist] = useState<any>(null);
  const [shares, setShares] = useState<any>(null); const [msg, setMsg] = useState("");
  const uLabel = (id: number) => units.data?.find((u: any) => u.id === id)?.code || "—";
  const [edit, setEdit] = useState<any>(null);   // {k: "meter" | "pool", rec}
  const meterFields: Field[] = [
    { k: "unit", label: "Unit (empty = common-area meter, not billed)", type: "select", options: units.data?.map((u: any) => [String(u.id), u.code]) },
    { k: "code", label: "Meter number", required: true }, { k: "kind", label: "Type", type: "select", options: KINDS, def: "electricity", addable: "meter_kind" },
    { k: "uom", label: "Unit of measure", def: "kWh" }, { k: "rate_per_unit", label: "Tenant tariff per unit (before tax)", type: "number", step: "0.0001", def: 0 }];
  const poolFields: Field[] = [
    { k: "name", label: "What is being shared (e.g. Security – March)", required: true },
    { k: "period_start", label: "From", type: "date", required: true }, { k: "period_end", label: "To", type: "date", required: true },
    { k: "total_cost", label: "Total cost to recover", type: "number", step: "0.01", required: true },
    { k: "method", label: "Split", type: "select", options: [["area", "By leased area (pro-rated by days)"], ["equal", "Equal per day occupied (pro-rated by days)"], ["flat", "Same amount per lease (ignore days)"]], def: "area",
      hint: "A tenant who was in the building only part of the period pays a smaller share, except with \"Same amount per lease\"." }];
  return (
    <div>
      <PageHeader title={t("nav.utilities")}>
        <Button variant="ghost" onClick={() => act(async () => { const r = await api("/utilities/bill/", { method: "POST", body: { as_of: today() } }); setMsg(r.created ? `${r.created} recovery invoice(s) created. Open Billing → Invoices to send them and Billing → Payments to take payment.` : "Nothing to bill yet. Shared costs are billed after their period has ended, and utility charges need a meter reading for a unit with a lease."); }, () => { charges.reload(); pools.reload(); })}><Receipt size={15} />Bill utilities &amp; service charges</Button>
      </PageHeader>
      <div className="mb-3 text-xs text-muted">How billing works: readings create tenant charges; shared costs are split when you press Allocate. Press <b>Bill utilities &amp; service charges</b> to put them on one invoice per tenant (Billing → Invoices); receive the money in Billing → Payments. A shared cost is billed once its period has ended.</div>
      {msg && <div className="mb-3 text-sm rounded-lg bg-success/10 text-success px-3 py-2 border border-success/30">{msg}</div>}
      <Tabs tabs={[["meters", "Meters & readings"], ["pools", "Shared costs (service charge)"]]} value={tab} onChange={setTab} />
      {tab === "meters" && <>
        <div className="grid grid-cols-2 lg:grid-cols-3 gap-3 mb-4"><Stat label="Meters" value={String(meters.data?.length || 0)} />
          <Stat label="Unbilled tenant charges" value={String(charges.data?.length || 0)} sub={money(charges.data?.reduce((a: number, c: any) => a + Number(c.amount), 0) || 0)} /></div>
        <div className="mb-3 flex flex-wrap gap-2"><Button onClick={() => setForm("meter")}><Plus size={15} />New meter</Button><Button variant="ghost" onClick={() => setForm("sheet")}><ClipboardList size={15} />Enter all readings</Button><Button variant="ghost" onClick={() => setForm("import")}><FileUp size={15} />Import from Excel / CSV</Button></div>
        <ErrorBox msg={meters.error} />
        <Card><Table head={["Meter", "Type", "Unit", "Tariff", "", ""]} empty={!meters.loading && !meters.data?.length ? t("common.none") : ""}>
          {meters.data?.map((m: any) => <tr key={m.id} className="hover:bg-surface2/60"><Td className="font-medium num">{m.code}</Td><Td>{pretty(m.kind)} ({m.uom})</Td>
            <Td>{m.unit ? uLabel(m.unit) : <Badge>Common area</Badge>}</Td><Td right>{m.rate_per_unit}</Td>
            <Td><Button small onClick={() => setMeter(m)}>Add reading</Button> <Button small variant="ghost" onClick={() => setEdit({ k: "meter", rec: m })} aria-label={`Edit ${m.code}`}><Pencil size={13} />Edit</Button> <DeleteBtn path={`/utilities/meters/${m.id}/`} what={`meter ${m.code}`} onDone={meters.reload} /></Td>
            <Td><Button small variant="ghost" onClick={async () => setHist({ m, rows: await api(`/utilities/readings/?meter=${m.id}`) })}>History</Button></Td></tr>)}</Table></Card></>}
      {tab === "pools" && <>
        <div className="mb-3"><Button onClick={() => setForm("pool")}><Plus size={15} />New shared cost</Button></div>
        <Card><Table head={["Name", "Period", "Total", "Split", "Status", ""]} empty={!pools.loading && !pools.data?.length ? t("common.none") : ""}>
          {pools.data?.map((p: any) => <tr key={p.id} className="hover:bg-surface2/60"><Td className="font-medium">{p.name}</Td><Td className="num whitespace-nowrap">{fmtDate(p.period_start)} → {p.period_end}</Td>
            <Td right>{money(p.total_cost)}</Td><Td>{pretty(p.method)}</Td><Td><Badge tone={p.status === "allocated" ? "green" : "amber"}>{pretty(p.status)}</Badge></Td>
            <Td><div className="flex gap-1.5 justify-end">{p.status === "draft" && <Button small variant="ghost" onClick={() => setEdit({ k: "pool", rec: p })}><Pencil size={13} />Edit</Button>}{p.status === "draft" && <DeleteBtn path={`/utilities/pools/${p.id}/`} what="this shared cost" onDone={pools.reload} />}{p.status === "draft" && <Button small onClick={() => act(() => api(`/utilities/pools/${p.id}/allocate/`, { method: "POST" }), pools.reload)}>Allocate to tenants</Button>}
              {p.status === "allocated" && <Button small variant="ghost" onClick={async () => setShares({ p, rows: await api(`/utilities/pools/${p.id}/shares/`) })}>Shares</Button>}</div></Td></tr>)}</Table></Card></>}
      {form === "sheet" && <ReadingSheet onClose={() => setForm(null)} onDone={() => { charges.reload(); meters.reload(); }} />}
      {form === "import" && <ReadingImport onClose={() => setForm(null)} onDone={() => { charges.reload(); meters.reload(); }} />}
      {form === "meter" && <FormModal title="New meter" fields={meterFields} onClose={() => setForm(null)}
        onSubmit={async (v) => { await api("/utilities/meters/", { method: "POST", body: { ...v, unit: v.unit ? Number(v.unit) : null } }); meters.reload(); }} />}
      {edit?.k === "meter" && <FormModal title={`Edit meter ${edit.rec.code}`} fields={meterFields} initial={{ ...edit.rec, unit: edit.rec.unit ? String(edit.rec.unit) : "" }} onClose={() => setEdit(null)}
        onSubmit={async (v) => { await api(`/utilities/meters/${edit.rec.id}/`, { method: "PATCH", body: { code: v.code, kind: v.kind, uom: v.uom, rate_per_unit: v.rate_per_unit, unit: v.unit ? Number(v.unit) : null } }); meters.reload(); }} />}
      {edit?.k === "pool" && <FormModal title={`Edit shared cost ${edit.rec.name}`} fields={poolFields} initial={edit.rec} onClose={() => setEdit(null)}
        onSubmit={async (v) => { await api(`/utilities/pools/${edit.rec.id}/`, { method: "PATCH", body: { name: v.name, period_start: v.period_start, period_end: v.period_end, total_cost: v.total_cost, method: v.method } }); pools.reload(); }} />}
      {form === "pool" && <FormModal title="New shared cost" fields={poolFields} onClose={() => setForm(null)}
        onSubmit={async (v) => { await api("/utilities/pools/", { method: "POST", body: v }); pools.reload(); }} />}
      {meter && <FormModal title={`Reading · ${meter.code}`} onClose={() => setMeter(null)} fields={[
        { k: "date", label: "Reading date", type: "date", def: today(), required: true }, { k: "reading", label: `Meter reading (${meter.uom})`, type: "number", step: "0.001", required: true,
          hint: "Must be higher than the last reading. The first reading only sets the starting point." }]}
        onSubmit={async (v) => { await api("/utilities/readings/", { method: "POST", body: { ...v, meter: meter.id } }); charges.reload(); }} />}
      {hist && <Modal title={`Readings · ${hist.m.code}`} onClose={() => setHist(null)}><Table head={["Date", "Reading", "Used"]} empty={!hist.rows.results?.length ? "No readings" : ""}>
        {hist.rows.results?.map((r: any) => <tr key={r.id}><Td className="num">{fmtDate(r.date)}</Td><Td right>{r.reading}</Td><Td right>{r.consumption} {r.uom}</Td></tr>)}</Table></Modal>}
      {shares && <Modal title={`Shares · ${shares.p.name}`} onClose={() => setShares(null)}><Table head={["Tenant", "Amount", "Invoice"]}>
        {shares.rows.map((s: any) => <tr key={s.id}><Td>{s.tenant_name}</Td><Td right>{money(s.amount)}</Td><Td>{s.invoice_number ? <Badge tone="green">{s.invoice_number}</Badge> : <span className="text-muted">not billed</span>}</Td></tr>)}</Table></Modal>}
    </div>
  );
}

export function WorkOrders() {
  useQuickNew(() => setForm({}));
  const { t } = useApp();
  const [status, setStatus] = useState(""); const [q, setQ] = useState("");
  const list = useLoad(() => fetchAll(`/maintenance/work-orders/?search=${encodeURIComponent(q)}${status ? "&status=" + status : ""}`), [q, status]);
  const units = useLoad(() => fetchAll("/units/"), []);
  const techs = useLoad(() => api("/maintenance/technicians/"), []);
  const [form, setForm] = useState<any>(null); const [dlg, setDlg] = useState<any>(null);
  const open = list.data?.filter((w: any) => ["open", "assigned", "in_progress"].includes(w.status)) || [];
  const tone: any = { urgent: "red", high: "amber", normal: "blue", low: "gray" };
  const run = (path: string, body?: any) => act(() => api(path, { method: "POST", body }), list.reload);
  return (
    <div>
      <PageHeader title={t("nav.workorders")}>
        <input placeholder="Search number, title…" value={q} onChange={(e) => setQ(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm w-48" />
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm">
          <option value="">All</option>{["open", "assigned", "in_progress", "completed", "closed", "cancelled"].map((s) => <option key={s} value={s}>{pretty(s)}</option>)}</select>
        <Button onClick={() => setForm({})}><Plus size={15} />New work order</Button>
      </PageHeader>
      <div className="grid grid-cols-3 gap-3 mb-4"><Stat label="Open" value={String(open.length)} /><Stat label="Urgent" value={String(open.filter((w: any) => w.priority === "urgent").length)} tone="text-danger" />
        <Stat label="Completed cost" value={money(list.data?.filter((w: any) => ["completed", "closed"].includes(w.status)).reduce((a: number, w: any) => a + Number(w.total_cost), 0) || 0)} /></div>
      <ErrorBox msg={list.error} />
      <Card><Table head={["Number", "Title", "Where", "Priority", "Assigned", "Cost", "Status", ""]} empty={!list.loading && !list.data?.length ? t("common.none") : ""}>
        {list.data?.map((w: any) => (<tr key={w.id} className="hover:bg-surface2/60"><Td className="num font-medium">{w.number}</Td><Td>{w.title}<div className="text-xs text-muted">{pretty(w.category)}{w.channel === "portal" ? " · from tenant portal" : ""}</div></Td>
          <Td>{w.unit_code || "—"}</Td><Td><Badge tone={tone[w.priority]}>{pretty(w.priority)}</Badge></Td><Td>{w.assigned_name || "—"}</Td>
          <Td right>{Number(w.total_cost) ? money(w.total_cost) : "—"}</Td><Td><Badge tone={STATUS_TONE[w.status]}>{pretty(w.status)}</Badge></Td>
          <Td><div className="flex gap-1.5 justify-end whitespace-nowrap">
            {["open", "assigned"].includes(w.status) && <Button small variant="ghost" onClick={() => setDlg({ k: "assign", w })}>Assign</Button>}
            {["open", "assigned"].includes(w.status) && <Button small onClick={() => run(`/maintenance/work-orders/${w.id}/start/`)}>Start</Button>}
            {["open", "assigned", "in_progress"].includes(w.status) && <Button small onClick={() => setDlg({ k: "complete", w })}>Complete</Button>}
            {w.status === "completed" && <Button small variant="ghost" onClick={() => run(`/maintenance/work-orders/${w.id}/close/`)}>Close</Button>}
            {["open", "assigned", "in_progress"].includes(w.status) && <Button small variant="danger" onClick={() => confirm("Cancel this work order?") && run(`/maintenance/work-orders/${w.id}/cancel/`)}>Cancel</Button>}</div><DocsBtn target="maintenance.WorkOrder" id={w.id} /></Td></tr>))}</Table></Card>
      {form && <FormModal docs="maintenance.WorkOrder" title="New work order" wide onClose={() => setForm(null)} fields={[
            { k: "unit", label: "Unit (optional)", type: "select", options: units.data?.map((u: any) => [String(u.id), u.code]) },
        { k: "title", label: "Problem", required: true }, { k: "category", label: "Category", type: "select", def: "other", addable: "work_category", options: ["electrical", "plumbing", "hvac", "lift", "cleaning", "security", "structural", "other"].map((x) => [x, pretty(x)] as [string, string]) },
        { k: "priority", label: "Priority", type: "select", def: "normal", options: ["low", "normal", "high", "urgent"].map((x) => [x, pretty(x)] as [string, string]) }, { k: "due_date", label: "Due date", type: "date" },
        { k: "charge_tenant", label: "Re-bill the tenant of this unit", type: "checkbox" }, { k: "recharge_amount", label: "Amount to re-bill (before tax)", type: "number", step: "0.01" },
        { k: "description", label: "Details", type: "textarea" }]}
        onSubmit={async (v) => { const rec = await api("/maintenance/work-orders/", { method: "POST", body: { ...v, unit: v.unit ? Number(v.unit) : null, due_date: v.due_date || null, recharge_amount: v.recharge_amount || 0, charge_tenant: !!v.charge_tenant } }); list.reload(); return rec; }} />}
      {dlg?.k === "assign" && <FormModal title={`Assign ${dlg.w.number}`} onClose={() => setDlg(null)} fields={[{ k: "user", label: "Technician", type: "select", required: true, options: techs.data?.map((x: any) => [String(x.id), x.name]) }]}
        onSubmit={async (v) => { await api(`/maintenance/work-orders/${dlg.w.id}/assign/`, { method: "POST", body: { user: Number(v.user) } }); list.reload(); }} />}
      {dlg?.k === "complete" && <FormModal title={`Complete ${dlg.w.number}`} onClose={() => setDlg(null)} fields={[
        { k: "labor_cost", label: "Labour cost", type: "number", step: "0.01", def: 0 }, { k: "material_cost", label: "Materials cost", type: "number", step: "0.01", def: 0 },
        { k: "date", label: "Date done", type: "date", def: today() }, { k: "resolution", label: "What was done", type: "textarea" }]}
        onSubmit={async (v) => { await api(`/maintenance/work-orders/${dlg.w.id}/complete/`, { method: "POST", body: v }); list.reload(); }} />}
    </div>
  );
}
