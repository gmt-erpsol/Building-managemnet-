import { useState } from "react";
import { Pencil, Plus } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { Badge, Button, Card, DeleteBtn, ErrorBox, FormModal, Input, Modal, PageHeader, Select, Stat, Table, Tabs, Td, act, fmtDate, pretty, today, toast, useLoad, addDays } from "../ui";
import { tr } from "../i18n";
import { Kitchen, Pos } from "./FnbPos";

const OP: [string, string][] = [["owner", "Run by the company"], ["tenant", "Run by a tenant"], ["concession", "Concession (landlord supplies, operator runs)"]];
const RENT: [string, string][] = [["fixed", "Fixed rent"], ["percent", "Percentage of turnover"], ["greater", "Greater of fixed rent and percentage"]];

/** Cafes and restaurants: who runs each outlet, menus and tables, the touch POS, the kitchen screen, shifts, reports, and the landlord's agreement with tenant operators. */
export default function Fnb() {
  const [tab, setTab] = useState("pos");
  const outlets = useLoad(() => fetchAll("/hotel/outlets/"), []);
  const [outlet, setOutlet] = useState("");
  const list = outlets.data || [];
  const fnbOutlets = list.filter((o: any) => o.fnb_enabled);
  const cur = outlet || String((fnbOutlets[0] || list[0] || {}).id || "");
  const o = list.find((x: any) => String(x.id) === cur);
  const tabs: [string, string][] = [["pos", tr("Point of sale")], ["kitchen", tr("Kitchen & bar")], ["shifts", tr("Shifts & cash")], ["menu", tr("Menu")], ["tables", tr("Tables")],
    ["reports", tr("Reports")], ["outlets", tr("Outlets & operators")], ["tenants", tr("Tenant sales")]];
  return (<div>
    <PageHeader title={tr("Cafes & restaurants")}>
      {tab !== "outlets" && tab !== "tenants" && <Select label="" value={cur} onChange={(e: any) => setOutlet(e.target.value)}>{(tab === "pos" || tab === "kitchen" || tab === "shifts" ? fnbOutlets : list).map((x: any) => <option key={x.id} value={x.id}>{x.name}</option>)}</Select>}
    </PageHeader>
    <SampleData onDone={outlets.reload} />
    <Tabs value={tab} onChange={setTab} tabs={tabs} />
    <ErrorBox msg={outlets.error} />
    {tab === "outlets" && <Outlets list={list} reload={outlets.reload} />}
    {tab === "tenants" && <TenantSales />}
    {tab !== "outlets" && tab !== "tenants" && !o && <Card><div className="p-6 text-sm text-muted">{tr("No outlet is set up for ordering yet. Open Outlets & operators and switch on ordering for a cafe or restaurant.")}</div></Card>}
    {o && tab === "pos" && <Pos outlet={o} />}
    {o && tab === "kitchen" && <Kitchen outlet={o} />}
    {o && tab === "shifts" && <Shifts outlet={o} />}
    {o && tab === "menu" && <Menu outlet={o} />}
    {o && tab === "tables" && <Tables outlet={o} />}
    {o && tab === "reports" && <Report outlet={o} />}
  </div>);
}

/* ---------- outlets and who runs them ---------- */
function Outlets({ list, reload }: { list: any[]; reload: () => void }) {
  const [form, setForm] = useState<any>(null); const [terms, setTerms] = useState<any>(null);
  const leases = useLoad(() => fetchAll("/leasing/leases/").catch(() => []), []);
  const whs = useLoad(() => fetchAll("/procurement/warehouses/").catch(() => []), []);
  const alerts = useLoad(() => api("/fnb/terms/alerts/").catch(() => []), []);
  const openTerms = async (o: any) => { const t = (await fetchAll(`/fnb/terms/?outlet=${o.id}`))[0]; setTerms(t ? t : { outlet: o.id, _new: true, rent_model: "fixed", reporting: "monthly", data_owner: "operator", termination_notice_days: 30 }); };
  return (<div className="space-y-4">
    {(alerts.data || []).length > 0 && <Card><div className="p-3 space-y-1">{(alerts.data || []).map((a: any, i: number) => (
      <div key={i} className="text-sm flex items-center gap-2"><Badge tone={a.expired ? "red" : "amber"}>{a.expired ? tr("Expired") : `${a.days} ${tr("days")}`}</Badge>{a.outlet}: {tr(a.what)} {fmtDate(a.date)}</div>))}</div></Card>}
    <Card><Table head={[tr("Code"), tr("Name"), tr("Run by"), tr("Ordering"), tr("Service charge"), tr("Hours"), ""]}>
      {list.map((o: any) => (<tr key={o.id}><Td className="num">{o.code}</Td><Td className="font-medium">{o.name}</Td><Td>{tr((OP.find((x) => x[0] === o.operator_type) || [])[1] || o.operator_type)}</Td>
        <Td>{o.fnb_enabled ? <Badge tone="green">{tr("On")}</Badge> : <Badge>{tr("Off")}</Badge>}</Td><Td right>{Number(o.service_charge_pct)}%</Td><Td>{o.opening_hours || "—"}</Td>
        <Td><div className="flex gap-1"><Button small variant="ghost" onClick={() => setForm({ ...o, lease: o.lease ? String(o.lease) : "", warehouse: o.warehouse ? String(o.warehouse) : "" })}><Pencil size={13} />{tr("Edit")}</Button>
          {o.operator_type !== "owner" && <Button small variant="ghost" onClick={() => openTerms(o)}>{tr("Agreement")}</Button>}</div></Td></tr>))}</Table></Card>
    {form && <FormModal title={`${tr("Outlet")} · ${form.name}`} initial={form} onClose={() => setForm(null)}
      fields={[{ k: "operator_type", label: "Who runs this outlet", type: "select", options: OP },
        { k: "lease", label: "Lease of the operator", type: "select", showIf: (v: any) => v.operator_type !== "owner", options: (leases.data || []).map((l: any) => [String(l.id), `${l.contract_no} · ${l.tenant_name || ""}`]) },
        { k: "warehouse", label: "Store the kitchen takes ingredients from", type: "select", showIf: (v: any) => v.operator_type === "owner", options: (whs.data || []).map((w: any) => [String(w.id), w.name]) },
        { k: "fnb_enabled", label: "Use menus, tables, orders and kitchen screens", type: "checkbox" },
        { k: "service_charge_pct", label: "Service charge %", type: "number", step: "0.01" }, { k: "opening_hours", label: "Opening hours" },
        { k: "fiscal_mode", label: "Receipts", type: "select", options: [["none", "Plain receipt"], ["manual", "Fiscal machine receipt number is required"]], hint: "With a fiscal machine, the cashier types the number it prints before an order can be closed." }]}
      onSubmit={async (v) => { await api(`/hotel/outlets/${form.id}/`, { method: "PATCH", body: { operator_type: v.operator_type, lease: v.operator_type !== "owner" && v.lease ? Number(v.lease) : null,
        warehouse: v.operator_type === "owner" && v.warehouse ? Number(v.warehouse) : null, fnb_enabled: !!v.fnb_enabled, service_charge_pct: v.service_charge_pct || 0, opening_hours: v.opening_hours || "", fiscal_mode: v.fiscal_mode || "none" } }); reload(); }} />}
    {terms && <FormModal title={tr("Lease annex: food & beverage terms")} initial={terms} onClose={() => setTerms(null)} wide
      fields={[{ k: "permitted_use", label: "Permitted use (what may be sold)" },
        { k: "rent_model", label: "How rent is worked out", type: "select", options: RENT },
        { k: "percent_rate", label: "Percentage of turnover %", type: "number", step: "0.01", showIf: (v: any) => v.rent_model !== "fixed" },
        { k: "min_guarantee", label: "Minimum rent per month", type: "number", step: "0.01", showIf: (v: any) => v.rent_model !== "fixed" },
        { k: "reporting", label: "Sales reporting", type: "select", options: [["daily", "Daily"], ["weekly", "Weekly"], ["monthly", "Monthly"]] },
        { k: "licence_no", label: "Business licence no." }, { k: "licence_expiry", label: "Licence expires", type: "date" }, { k: "insurance_expiry", label: "Insurance expires", type: "date" },
        { k: "fitout_deposit", label: "Fit-out deposit", type: "number", step: "0.01" }, { k: "utilities_note", label: "Utilities (who pays what)" },
        { k: "software_fee", label: "Software fee per month", type: "number", step: "0.01" }, { k: "revenue_share_pct", label: "Revenue share to the landlord %", type: "number", step: "0.01" },
        { k: "data_owner", label: "Who owns the sales data", type: "select", options: [["operator", "The operator"], ["landlord", "The landlord"]] },
        { k: "termination_notice_days", label: "Notice to end (days)", type: "number" }, { k: "notes", label: "Other terms", type: "textarea" }]}
      onSubmit={async (v) => { const b = { ...v, outlet: terms.outlet, licence_expiry: v.licence_expiry || null, insurance_expiry: v.insurance_expiry || null };
        await api(terms.id ? `/fnb/terms/${terms.id}/` : "/fnb/terms/", { method: terms.id ? "PATCH" : "POST", body: b }); reload(); toast(tr("Saved."), "success"); }} />}
  </div>);
}

/* ---------- menu, recipes, tables ---------- */
function Menu({ outlet }: { outlet: any }) {
  const cats = useLoad(() => fetchAll(`/fnb/categories/?outlet=${outlet.id}`), [outlet.id]);
  const items = useLoad(() => fetchAll(`/fnb/menu/?outlet=${outlet.id}`), [outlet.id]);
  const [form, setForm] = useState<any>(null); const [cat, setCat] = useState<any>(null); const [rec, setRec] = useState<any>(null);
  return (<div className="space-y-3">
    <div className="flex gap-2"><Button onClick={() => setForm({ available: true, guest_orderable: true })}><Plus size={14} />{tr("Menu item")}</Button><Button variant="ghost" onClick={() => setCat({ station: "kitchen" })}>{tr("Category")}</Button></div>
    <ErrorBox msg={items.error} />
    <div className="flex flex-wrap gap-2">{(cats.data || []).map((c: any) => <Badge key={c.id} tone="blue"><button onClick={() => setCat(c)}>{c.name} · {tr(pretty(c.station))}</button></Badge>)}</div>
    <Card><Table head={[tr("Item"), tr("Category"), tr("Price"), tr("On menu"), tr("Guests can order"), tr("Recipe"), ""]}>
      {(items.data || []).map((i: any) => (<tr key={i.id}><Td className="font-medium">{i.name}</Td><Td>{i.category_name || "—"}</Td><Td right>{money(i.price)}</Td>
        <Td>{i.available ? tr("Yes") : tr("No")}</Td><Td>{i.guest_orderable ? tr("Yes") : tr("No")}</Td>
        <Td>{outlet.operator_type === "owner" ? <Button small variant="ghost" onClick={async () => setRec({ item: i, ...(await api(`/fnb/menu/${i.id}/recipe/`)) })}>{i.has_recipe ? tr("Edit recipe") : tr("Add recipe")}</Button> : "—"}</Td>
        <Td><div className="flex gap-1"><Button small variant="ghost" onClick={() => setForm({ ...i, category: i.category ? String(i.category) : "" })}><Pencil size={13} /></Button>
          <DeleteBtn path={`/fnb/menu/${i.id}/`} what={i.name || i.code} onDone={items.reload} /></div></Td></tr>))}</Table></Card>
    {form && <FormModal title={tr("Menu item")} initial={form} onClose={() => setForm(null)}
      fields={[{ k: "name", label: "Name", required: true }, { k: "category", label: "Category", type: "select", options: (cats.data || []).map((c: any) => [String(c.id), c.name]) },
        { k: "price", label: "Price", type: "number", step: "0.01", required: true }, { k: "description", label: "Description" },
        { k: "available", label: "On the menu now", type: "checkbox" }, { k: "guest_orderable", label: "Hotel guests can order it from their phone", type: "checkbox" }]}
      onSubmit={async (v) => { await api(form.id ? `/fnb/menu/${form.id}/` : "/fnb/menu/", { method: form.id ? "PATCH" : "POST", body: { ...v, outlet: outlet.id, category: v.category ? Number(v.category) : null } }); items.reload(); }} />}
    {cat && <FormModal title={tr("Category")} initial={cat} onClose={() => setCat(null)}
      fields={[{ k: "name", label: "Name", required: true }, { k: "station", label: "Made at", type: "select", options: [["kitchen", "Kitchen"], ["bar", "Bar"]] }, { k: "sort", label: "Order on screen", type: "number" }]}
      onSubmit={async (v) => { await api(cat.id ? `/fnb/categories/${cat.id}/` : "/fnb/categories/", { method: cat.id ? "PATCH" : "POST", body: { ...v, outlet: outlet.id } }); cats.reload(); }} />}
    {rec && <RecipeEditor rec={rec} onClose={() => setRec(null)} onSaved={() => { setRec(null); items.reload(); }} />}
  </div>);
}

function RecipeEditor({ rec, onClose, onSaved }: { rec: any; onClose: () => void; onSaved: () => void }) {
  const stock = useLoad(() => fetchAll("/procurement/items/"), []);
  const [lines, setLines] = useState<any[]>((rec.lines || []).map((l: any) => ({ stock_item: String(l.stock_item), qty: l.qty }))); const [portions, setPortions] = useState(rec.portions || 1); const [err, setErr] = useState("");
  return (<Modal title={`${tr("Recipe")} · ${rec.item.name}`} onClose={onClose}>
    <div className="space-y-3"><p className="text-sm text-muted">{tr("What one portion uses from the store. Selling the dish takes these quantities out of stock and charges their cost to cost of goods sold.")}</p>
      <Input label="Portions this recipe makes" type="number" min="1" value={portions} onChange={(e: any) => setPortions(e.target.value)} />
      {lines.map((l, i) => (<div key={i} className="grid grid-cols-12 gap-2 items-end"><div className="col-span-7"><Select label={i === 0 ? "Ingredient" : ""} value={l.stock_item} onChange={(e: any) => setLines(lines.map((x, j) => j === i ? { ...x, stock_item: e.target.value } : x))}>
        <option value="">—</option>{(stock.data || []).map((s: any) => <option key={s.id} value={s.id}>{s.name} ({s.uom})</option>)}</Select></div>
        <div className="col-span-4"><Input label={i === 0 ? "Quantity" : ""} type="number" min="0" step="0.0001" value={l.qty} onChange={(e: any) => setLines(lines.map((x, j) => j === i ? { ...x, qty: e.target.value } : x))} /></div>
        <div className="col-span-1"><Button small variant="ghost" onClick={() => setLines(lines.filter((_, j) => j !== i))}>×</Button></div></div>))}
      <Button small variant="ghost" onClick={() => setLines([...lines, { stock_item: "", qty: 1 }])}><Plus size={13} />{tr("Add ingredient")}</Button>
      <ErrorBox msg={err} /><div className="flex justify-end gap-2"><Button variant="ghost" onClick={onClose}>{tr("Cancel")}</Button>
        <Button onClick={async () => { try { await api(`/fnb/menu/${rec.item.id}/recipe/`, { method: "PUT", body: { portions, lines: lines.filter((l) => l.stock_item).map((l) => ({ stock_item: Number(l.stock_item), qty: l.qty })) } }); onSaved(); } catch (e: any) { setErr(e.message); } }}>{tr("Save")}</Button></div></div></Modal>);
}

function Tables({ outlet }: { outlet: any }) {
  const t = useLoad(() => fetchAll(`/fnb/tables/?outlet=${outlet.id}`), [outlet.id]); const [form, setForm] = useState<any>(null);
  return (<div className="space-y-3"><Button onClick={() => setForm({ seats: 4, is_active: true })}><Plus size={14} />{tr("Table")}</Button>
    <Card><Table head={[tr("Table"), tr("Seats"), tr("Active"), ""]}>{(t.data || []).map((x: any) => (<tr key={x.id}><Td className="font-medium">{x.code}</Td><Td right>{x.seats}</Td><Td>{x.is_active ? tr("Yes") : tr("No")}</Td>
      <Td><div className="flex gap-1"><Button small variant="ghost" onClick={() => setForm(x)}><Pencil size={13} /></Button><DeleteBtn path={`/fnb/tables/${x.id}/`} what={x.name || x.code} onDone={t.reload} /></div></Td></tr>))}</Table></Card>
    {form && <FormModal title={tr("Table")} initial={form} onClose={() => setForm(null)} fields={[{ k: "code", label: "Table name or number", required: true }, { k: "seats", label: "Seats", type: "number" }, { k: "is_active", label: "In use", type: "checkbox" }]}
      onSubmit={async (v) => { await api(form.id ? `/fnb/tables/${form.id}/` : "/fnb/tables/", { method: form.id ? "PATCH" : "POST", body: { ...v, outlet: outlet.id } }); t.reload(); }} />}</div>);
}

/* ---------- shifts and cash close ---------- */
function Shifts({ outlet }: { outlet: any }) {
  const cur = useLoad(() => api(`/fnb/shifts/current/?outlet=${outlet.id}`), [outlet.id]);
  const all = useLoad(() => fetchAll(`/fnb/shifts/?outlet=${outlet.id}`), [outlet.id]);
  const [counted, setCounted] = useState(""); const [flt, setFlt] = useState("0"); const [res, setRes] = useState<any>(null);
  const s = cur.data;
  const reload = () => { cur.reload(); all.reload(); };
  return (<div className="space-y-3">
    <Card><div className="p-4 space-y-3">{s ? (<>
      <div className="flex flex-wrap gap-3"><Stat label="Opening float" value={money(s.opening_float)} /><Stat label="Orders" value={String(s.orders)} /><Stat label="Expected cash" value={money(s.expected_cash)} />
        <Stat label="Tips" value={money(s.tips)} /></div>
      <div className="flex items-end gap-2"><Input label="Cash counted in the drawer" type="number" min="0" step="0.01" value={counted} onChange={(e: any) => setCounted(e.target.value)} />
        <Button onClick={() => act(async () => setRes(await api(`/fnb/shifts/${s.id}/close/`, { method: "POST", body: { counted_cash: counted } })), reload)}>{tr("Close shift")}</Button></div></>) : (
      <div className="flex items-end gap-2"><Input label="Opening float (cash in the drawer)" type="number" min="0" step="0.01" value={flt} onChange={(e: any) => setFlt(e.target.value)} />
        <Button onClick={() => act(() => api("/fnb/shifts/", { method: "POST", body: { outlet: outlet.id, opening_float: flt } }), reload)}>{tr("Open shift")}</Button></div>)}
      <ErrorBox msg={cur.error} />
      {res && <div className="text-sm rounded-lg bg-surface2 p-3">{tr("Shift closed.")} {tr("Expected")} <b className="num">{money(res.expected_cash)}</b>, {tr("counted")} <b className="num">{money(res.counted_cash)}</b>, {tr("difference")} <b className={`num ${Number(res.variance) ? "text-danger" : ""}`}>{money(res.variance)}</b></div>}</div></Card>
    <Card><Table head={[tr("Opened"), tr("By"), tr("Float"), tr("Expected"), tr("Counted"), tr("Difference"), tr("Closed")]}>
      {(all.data || []).map((x: any) => (<tr key={x.id}><Td>{fmtDate((x.opened_at || "").slice(0, 10))} {(x.opened_at || "").slice(11, 16)}</Td><Td>{x.opened_by_name}</Td><Td right>{money(x.opening_float)}</Td>
        <Td right>{x.closed_at ? money(x.expected_cash) : "—"}</Td><Td right>{x.closed_at ? money(x.counted_cash) : "—"}</Td><Td right>{x.closed_at ? money(x.variance) : "—"}</Td>
        <Td>{x.closed_at ? fmtDate(x.closed_at.slice(0, 10)) : <Badge tone="green">{tr("Open")}</Badge>}</Td></tr>))}</Table></Card></div>);
}

/* ---------- reports ---------- */
function Report({ outlet }: { outlet: any }) {
  const [from, setFrom] = useState(addDays(today(), -29)); const [to, setTo] = useState(today());
  const r = useLoad(() => api(`/fnb/orders/report/?outlet=${outlet.id}&from=${from}&to=${to}`), [outlet.id, from, to]);
  const d = r.data;
  return (<div className="space-y-3"><div className="flex gap-2 items-end"><Input label="From" type="date" value={from} onChange={(e: any) => setFrom(e.target.value)} /><Input label="To" type="date" value={to} onChange={(e: any) => setTo(e.target.value)} /></div>
    <ErrorBox msg={r.error} />
    {d && <><div className="grid grid-cols-2 sm:grid-cols-4 gap-3"><Stat label="Sales" value={money(d.total)} /><Stat label="Orders" value={String(d.orders)} /><Stat label="Average bill" value={money(d.average)} /><Stat label="Tips" value={money(d.tips)} /></div>
      <div className="grid md:grid-cols-2 gap-3">
        <Card><div className="p-3 text-sm font-medium">{tr("Sales by day")}</div><Table plain head={[tr("Date"), tr("Orders"), tr("Sales")]}>{d.by_day.map((x: any) => <tr key={x.date}><Td>{fmtDate(x.date)}</Td><Td right>{x.orders}</Td><Td right>{money(x.sales)}</Td></tr>)}</Table></Card>
        <div className="space-y-3"><Card><div className="p-3 text-sm font-medium">{tr("Best sellers")}</div><Table plain head={[tr("Item"), tr("Sold")]}>{d.top_items.map((x: any) => <tr key={x.name}><Td>{x.name}</Td><Td right>{x.qty}</Td></tr>)}</Table></Card>
          <Card><div className="p-3 text-sm font-medium">{tr("How guests paid")}</div><Table plain head={[tr("Method"), tr("Amount")]}>{Object.entries(d.by_method).map(([m, a]: any) => <tr key={m}><Td>{pretty(m)}</Td><Td right>{money(a)}</Td></tr>)}</Table>
            <div className="px-3 pb-3 text-xs text-muted">{tr("Cancelled orders")}: {d.voids}</div></Card></div></div></>}</div>);
}

/* ---------- landlord view: what tenant operators declared, and the rent it gives ---------- */
function TenantSales() {
  const dec = useLoad(() => fetchAll("/fnb/declarations/"), []); const [form, setForm] = useState<any>(null);
  const outlets = useLoad(() => fetchAll("/hotel/outlets/"), []);
  const rented = (outlets.data || []).filter((o: any) => o.operator_type !== "owner");
  const name = (id: number) => (outlets.data || []).find((o: any) => o.id === id)?.name || id;
  return (<div className="space-y-3"><Button onClick={() => setForm({ period_start: addDays(today(), -29), period_end: today() })}><Plus size={14} />{tr("Record declared sales")}</Button>
    <ErrorBox msg={dec.error} />
    <Card><Table name="declarations" head={[tr("Outlet"), tr("From"), tr("Period end"), tr("Declared sales"), tr("Rent due"), tr("Fees due"), tr("Status"), ""]} empty={tr("No sales declared yet.")}>
      {(dec.data || []).map((x: any) => (<tr key={x.id}><Td className="font-medium">{name(x.outlet)}</Td><Td>{fmtDate(x.period_start)}</Td><Td>{fmtDate(x.period_end)}</Td><Td right>{money(x.gross_sales)}</Td><Td right>{money(x.rent_due)}</Td><Td right>{money(x.fees_due)}</Td>
        <Td><Badge tone={x.status === "accepted" ? "green" : x.status === "disputed" ? "red" : "amber"}>{tr(pretty(x.status))}</Badge></Td>
        <Td>{x.status === "accepted" && !x.invoice && <Button small onClick={() => act(async () => { const r = await api(`/fnb/declarations/${x.id}/invoice/`, { method: "POST" }); toast(`${tr("Invoice created")} ${r.invoice_number}`, "success"); }, dec.reload)}>{tr("Create invoice")}</Button>}
          {x.status === "accepted" && x.invoice && <Badge tone="green">{tr("Invoiced")}</Badge>}
          {x.status === "submitted" && <div className="flex gap-1"><Button small onClick={() => act(() => api(`/fnb/declarations/${x.id}/accept/`, { method: "POST" }), dec.reload)}>{tr("Accept")}</Button>
          <Button small variant="ghost" onClick={() => act(() => api(`/fnb/declarations/${x.id}/dispute/`, { method: "POST", body: { note: "Disputed by the landlord" } }), dec.reload)}>{tr("Dispute")}</Button></div>}</Td></tr>))}</Table></Card>
    <p className="text-xs text-muted">{tr("Create invoice bills what the sales add on top of the lease rent already invoiced each month, plus the software fee and revenue share.")}</p>
    {form && <FormModal title={tr("Declared sales")} initial={form} onClose={() => setForm(null)}
      fields={[{ k: "outlet", label: "Outlet", type: "select", required: true, options: rented.map((o: any) => [String(o.id), o.name]) }, { k: "period_start", label: "First day", type: "date", required: true },
        { k: "period_end", label: "Last day", type: "date", required: true }, { k: "gross_sales", label: "Sales for the period", type: "number", step: "0.01", required: true }, { k: "note", label: "Note" }]}
      onSubmit={async (v) => { await api("/fnb/declarations/", { method: "POST", body: { ...v, outlet: Number(v.outlet) } }); dec.reload(); }} />}</div>);
}


/** Shown only in a demo company: loads the sample cafes, menus, sales and requests (or rebuilds them). */
function SampleData({ onDone }: { onDone: () => void }) {
  const st = useLoad(() => api("/fnb/sample-data/").catch(() => null), []);
  const [busy, setBusy] = useState(false);
  if (!st.data || !st.data.is_demo) return null;
  const go = async () => {
    setBusy(true);
    try { await api("/fnb/sample-data/", { method: "POST", body: {} }); toast(tr("Sample data loaded."), "success"); st.reload(); onDone(); window.setTimeout(() => window.location.reload(), 600); }
    catch (e: any) { toast(e.message, "error"); }
    setBusy(false);
  };
  return (<div className="mb-3 flex items-center justify-between gap-3 rounded-xl border border-line px-4 py-3 text-sm">
    <span>{tr("This is a demo company. Load sample cafes, menus, sales and requests to try every screen.")}</span>
    <Button small onClick={go} disabled={busy}>{st.data.loaded ? tr("Rebuild sample data") : tr("Load sample data")}</Button>
  </div>);
}
