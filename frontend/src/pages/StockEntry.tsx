import { useState } from "react";
import { Plus } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { Badge, Button, Card, ErrorBox, FormModal, PageHeader, Table, Tabs, Td, fmtDate, today, useLoad } from "../ui";
import { useNavigate } from "react-router-dom";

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
    <PageHeader title="Stock entry"><Button variant="ghost" onClick={() => setForm("griv")} disabled={!items.data?.length}><Plus size={15} />New GRIV (issue)</Button>
      <Button onClick={() => setForm("entry")} disabled={!items.data?.length}><Plus size={15} />New stock entry</Button></PageHeader>
    <Tabs tabs={[["entry", "Stock entries"], ["grn", "GRN · goods received"], ["griv", "GRIV · goods issued"]]} value={tab} onChange={setTab} />
    <ErrorBox msg={items.error || moves.error || grns.error} />
    {tab === "entry" && <Card><Table head={["Date", "Item", "Warehouse", "Type", "Qty", "Value", "Reference / note"]} empty={!moves.loading && !entries.length ? "No stock entries yet. Define items first under Items & units." : ""}>
      {entries.map((m: any) => <tr key={m.id}><Td className="num">{fmtDate(m.date)}</Td><Td>{m.item_code} · {m.item_name}</Td><Td>{m.warehouse_name || "—"}</Td><Td><Badge tone="green">{m.kind === "opening" ? "Opening stock" : "Count surplus"}</Badge></Td>
        <Td right>{m.qty}</Td><Td right>{money(m.value)}</Td><Td>{m.reference} {m.reason}</Td></tr>)}</Table></Card>}
    {tab === "grn" && <><div className="flex items-center justify-between gap-3 mb-3"><div className="text-sm text-muted max-w-2xl">A GRN (goods received note) is created automatically when you receive goods against a purchase order. Its number appears here and on the order.</div>
      <Button variant="ghost" onClick={() => nav("/procurement/orders")}>Receive against a purchase order</Button></div>
      <Card><Table head={["GRN", "Date", "Purchase order", "Supplier", "Value"]} empty={!grns.loading && !grns.data?.length ? "No goods received yet." : ""}>
        {grns.data?.map((g: any) => <tr key={g.id}><Td className="num font-medium">{g.number}</Td><Td>{fmtDate(g.date)}</Td><Td className="num">{g.po_number}</Td><Td>{g.supplier_name}</Td><Td right>{money(g.value)}</Td></tr>)}</Table></Card></>}
    {tab === "griv" && <Card><Table head={["GRIV", "Date", "Item", "Warehouse", "Qty", "Value", "Used for"]} empty={!moves.loading && !grivs.length ? "No issues yet." : ""}>
      {grivs.map((m: any) => <tr key={m.id}><Td className="num font-medium">{m.reference || "—"}</Td><Td>{fmtDate(m.date)}</Td><Td>{m.item_code} · {m.item_name}</Td><Td>{m.warehouse_name || "—"}</Td>
        <Td right>{Math.abs(Number(m.qty))}</Td><Td right>{money(Math.abs(Number(m.value)))}</Td><Td>{m.reason}</Td></tr>)}</Table></Card>}
    {form === "entry" && <FormModal title="Stock entry" onClose={() => setForm(null)} fields={[
      { k: "item", label: "Item", type: "select", required: true, options: itemOpts }, { k: "warehouse", label: "Warehouse", type: "select", options: whOpts, hint: "Empty = the main warehouse." },
      { k: "kind", label: "Why is stock being added?", type: "select", def: "opening", options: [["opening", "Opening stock (when starting to use the system) – finance only"], ["gain", "Stock-count surplus (found more than recorded)"]] },
      { k: "qty", label: "Quantity", type: "number", step: "0.001", required: true }, { k: "unit_cost", label: "Unit cost", type: "number", step: "0.0001", hint: "Required for opening stock. For a surplus, empty = current average cost." },
      { k: "date", label: "Date", type: "date", def: today() }, { k: "reference", label: "Reference (count sheet no.)" }, { k: "reason", label: "Note" }]}
      onSubmit={async (v) => { await api(`/procurement/items/${v.item}/stock-in/`, { method: "POST", body: { ...v, warehouse: n(v.warehouse), unit_cost: v.unit_cost || null } }); reload(); }} />}
    {form === "griv" && <FormModal title="Goods issue voucher (GRIV)" onClose={() => setForm(null)} fields={[
      { k: "item", label: "Item", type: "select", required: true, options: itemOpts }, { k: "warehouse", label: "Warehouse", type: "select", options: whOpts },
      { k: "purpose", label: "Issued for", type: "select", def: "maintenance", options: [["construction", "Construction project"], ["maintenance", "Maintenance"], ["sale", "Sale / cost of goods sold"]] },
      { k: "project", label: "Project (if construction)", type: "select", options: (projects.data || []).map((p: any) => [String(p.id), `${p.code} ${p.name}`]) },
      { k: "qty", label: "Quantity", type: "number", step: "0.001", required: true }, { k: "date", label: "Date", type: "date", def: today() }, { k: "reason", label: "Reason / used for", required: true, hint: "The GRIV number is given automatically." }]}
      onSubmit={async (v) => { await api(`/procurement/items/${v.item}/issue/`, { method: "POST", body: { ...v, warehouse: n(v.warehouse), project: n(v.project), purpose: v.project ? "construction" : v.purpose } }); reload(); }} />}
  </div>);
}

