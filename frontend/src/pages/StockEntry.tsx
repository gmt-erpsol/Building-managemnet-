import { useState } from "react";
import { Plus } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { Badge, Button, Card, ErrorBox, FormModal, PageHeader, Table, Tabs, Td, fmtDate, today, useLoad } from "../ui";
import { useNavigate } from "react-router-dom";
import { tr } from "../i18n";

/** Stock entry: opening balances and count surpluses, the goods received notes (GRN) made when a purchase order is received,
 *  and goods issue vouchers (GRIV) for stock that leaves the store. */
export function StockEntry() {
  const nav = useNavigate();
  const [tab, setTab] = useState("entry"); const [form, setForm] = useState<string | null>(null);
  const items = useLoad(() => fetchAll("/procurement/items/"), []);
  const whs = useLoad(() => fetchAll("/procurement/warehouses/"), []);
  const projects = useLoad(() => fetchAll("/construction/projects/"), []);
  const moves = useLoad(() => fetchAll("/procurement/movements/"), []);
  const grns = useLoad(() => fetchAll("/procurement/grns/"), []);
  const itemOpts: [string, string][] = (items.data || []).map((i: any) => [String(i.id), `${i.code} · ${i.name} (${i.uom})`]);
  const whOpts: [string, string][] = (whs.data || []).filter((w: any) => w.is_active !== false).map((w: any) => [String(w.id), w.name]);
  const reload = () => { items.reload(); moves.reload(); grns.reload(); };
  const entries = (moves.data || []).filter((m: any) => ["opening", "gain"].includes(m.kind));
  const grivs = (moves.data || []).filter((m: any) => m.kind === "issue");
  const n = (v: any) => (v === "" || v === undefined || v === null ? undefined : Number(v));
  return (<div>
    <PageHeader title={tr("Stock entry")}><Button variant="ghost" onClick={() => setForm("griv")} disabled={!items.data?.length}><Plus size={15} />{tr("New GRIV (issue)")}</Button>
      <Button onClick={() => setForm("entry")} disabled={!items.data?.length}><Plus size={15} />{tr("New stock entry")}</Button></PageHeader>
    <Tabs tabs={[["entry", "Stock entries"], ["grn", "GRN · goods received"], ["griv", "GRIV · goods issued"]]} value={tab} onChange={setTab} />
    <ErrorBox msg={items.error || moves.error || grns.error} />
    {tab === "entry" && <Card><Table head={[tr("Date"), tr("Item"), tr("Warehouse"), tr("Type"), tr("Qty"), tr("Value"), tr("Reference / note")]} empty={!moves.loading && !entries.length ? tr("No stock entries yet. Define items first under Items & units.") : ""}>
      {entries.map((m: any) => <tr key={m.id}><Td className="num">{fmtDate(m.date)}</Td><Td>{tr(m.item_code)} · {tr(m.item_name)}</Td><Td>{m.warehouse_name || "—"}</Td><Td><Badge tone="green">{m.kind === "opening" ? tr("Opening stock") : tr("Count surplus")}</Badge></Td>
        <Td right>{tr(m.qty)}</Td><Td right>{money(m.value)}</Td><Td>{tr(m.reference)} {tr(m.reason)}</Td></tr>)}</Table></Card>}
    {tab === "grn" && <><div className="flex items-center justify-between gap-3 mb-3"><div className="text-sm text-muted max-w-2xl">{tr("A GRN (goods received note) is created automatically when you receive goods against a purchase order. Its number appears here and on the order.")}</div>
      <Button variant="ghost" onClick={() => nav("/procurement/orders")}>{tr("Receive against a purchase order")}</Button></div>
      <Card><Table head={[tr("GRN"), tr("Date"), tr("Purchase order"), tr("Supplier"), tr("Value")]} empty={!grns.loading && !grns.data?.length ? tr("No goods received yet.") : ""}>
        {grns.data?.map((g: any) => <tr key={g.id}><Td className="num font-medium">{tr(g.number)}</Td><Td>{fmtDate(g.date)}</Td><Td className="num">{tr(g.po_number)}</Td><Td>{tr(g.supplier_name)}</Td><Td right>{money(g.value)}</Td></tr>)}</Table></Card></>}
    {tab === "griv" && <Card><Table head={[tr("GRIV"), tr("Date"), tr("Item"), tr("Warehouse"), tr("Qty"), tr("Value"), tr("Used for")]} empty={!moves.loading && !grivs.length ? tr("No issues yet.") : ""}>
      {grivs.map((m: any) => <tr key={m.id}><Td className="num font-medium">{m.reference || "—"}</Td><Td>{fmtDate(m.date)}</Td><Td>{tr(m.item_code)} · {tr(m.item_name)}</Td><Td>{m.warehouse_name || "—"}</Td>
        <Td right>{Math.abs(Number(m.qty))}</Td><Td right>{money(Math.abs(Number(m.value)))}</Td><Td>{tr(m.reason)}</Td></tr>)}</Table></Card>}
    {form === "entry" && <FormModal title={tr("Stock entry")} onClose={() => setForm(null)} fields={[
      { k: "item", label: tr("Item"), type: "select", required: true, options: itemOpts }, { k: "warehouse", label: tr("Warehouse"), type: "select", options: whOpts, hint: tr("Empty = the main warehouse.") },
      { k: "kind", label: tr("Why is stock being added?"), type: "select", def: "opening", options: [["opening", "Opening stock (when starting to use the system) – finance only"], ["gain", "Stock-count surplus (found more than recorded)"]] },
      { k: "qty", label: tr("Quantity"), type: "number", step: "0.001", required: true }, { k: "unit_cost", label: tr("Unit cost"), type: "number", step: "0.0001", hint: tr("Required for opening stock. For a surplus, empty = current average cost.") },
      { k: "date", label: tr("Date"), type: "date", def: today() }, { k: "reference", label: tr("Reference (count sheet no.)") }, { k: "reason", label: tr("Note") }]}
      onSubmit={async (v) => { await api(`/procurement/items/${v.item}/stock-in/`, { method: "POST", body: { ...v, warehouse: n(v.warehouse), unit_cost: v.unit_cost || null } }); reload(); }} />}
    {form === "griv" && <FormModal title={tr("Goods issue voucher (GRIV)")} onClose={() => setForm(null)} fields={[
      { k: "item", label: tr("Item"), type: "select", required: true, options: itemOpts }, { k: "warehouse", label: tr("Warehouse"), type: "select", options: whOpts },
      { k: "purpose", label: tr("Issued for"), type: "select", def: "maintenance", options: [["construction", "Construction project"], ["maintenance", "Maintenance"], ["sale", "Sale / cost of goods sold"]] },
      { k: "project", label: tr("Project (if construction)"), type: "select", options: (projects.data || []).map((p: any) => [String(p.id), `${p.code} ${p.name}`]) },
      { k: "qty", label: tr("Quantity"), type: "number", step: "0.001", required: true }, { k: "date", label: tr("Date"), type: "date", def: today() }, { k: "reason", label: tr("Reason / used for"), required: true, hint: tr("The GRIV number is given automatically.") }]}
      onSubmit={async (v) => { await api(`/procurement/items/${v.item}/issue/`, { method: "POST", body: { ...v, warehouse: n(v.warehouse), project: n(v.project), purpose: v.project ? "construction" : v.purpose } }); reload(); }} />}
  </div>);
}

