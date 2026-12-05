import { useState } from "react";
import { api, fetchAll } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, FormModal, PageHeader, Table, Tabs, Td, fmtDate, pretty, today, useLoad, useBanks, bankField } from "../ui";
import { tr } from "../i18n";

const money = (v: any) => Number(v || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
type Op = { kind: string; item?: any; po?: any };

/** Stock operations: transfer, count adjustment, write-off, return, issue (to a project, maintenance or sale); purchase landed cost,
 *  returns to supplier and supplier advances. Every action posts through the configured posting rules. */
export default function StockOps() {
  const banks = useBanks();
  const { t } = useApp();
  const [tab, setTab] = useState("items");
  const [op, setOp] = useState<Op | null>(null);
  const items = useLoad(() => fetchAll("/procurement/items/"), []);
  const whs = useLoad(() => fetchAll("/procurement/warehouses/"), []);
  const projects = useLoad(() => fetchAll("/construction/projects/"), []);
  const pos = useLoad(() => fetchAll("/procurement/orders/"), []);
  const suppliers = useLoad(() => fetchAll("/procurement/suppliers/"), []);
  const bills = useLoad(() => fetchAll("/procurement/bills/"), []);
  const advances = useLoad(() => fetchAll("/procurement/advances/"), []);
  const byWh = useLoad(() => api("/procurement/reports/stock-by-warehouse/"), []);
  const costCenters = useLoad(() => fetchAll("/accounting/cost-centers/"), []);
  const whOpts: [string, string][] = (whs.data || []).map((w: any) => [String(w.id), w.name]);
  const reloadAll = () => { items.reload(); byWh.reload(); advances.reload(); pos.reload(); bills.reload(); };
  const post = (url: string, body: any) => api(url, { method: "POST", body }).then(reloadAll);
  const n = (v: any) => (v === "" || v === undefined ? undefined : Number(v));
  const common = (extra: any[] = []) => [{ k: "date", label: t("common.date"), type: "date" as const, def: today() }, ...extra, { k: "reason", label: t("stock.reason") }];

  const form = () => {
    if (!op) return null;
    const it = op.item, close = () => setOp(null);
    const wh = (k = "warehouse", label = t("stock.warehouse")) => ({ k, label, type: "select" as const, options: whOpts });
    if (op.kind === "transfer") return <FormModal title={`${t("stock.transfer")} — ${it.name}`} onClose={close} fields={[wh("from_warehouse", t("stock.from")), wh("to_warehouse", t("stock.to")), { k: "qty", label: t("stock.qty"), type: "number", step: "0.001", required: true }, ...common()]}
      onSubmit={(v) => post(`/procurement/items/${it.id}/transfer/`, { ...v, qty: n(v.qty) })} />;
    if (op.kind === "adjust") return <FormModal title={`${t("stock.adjust")} — ${it.name}`} onClose={close} fields={[wh(), { k: "counted_qty", label: t("stock.counted"), type: "number", step: "0.001", required: true, hint: t("stock.countedHint") }, { k: "unit_cost", label: t("stock.unitCost"), type: "number", step: "0.01", hint: t("stock.unitCostHint") }, ...common()]}
      onSubmit={(v) => post(`/procurement/items/${it.id}/adjust/`, { ...v, counted_qty: n(v.counted_qty), unit_cost: n(v.unit_cost) })} />;
    if (op.kind === "writeoff") return <FormModal title={`${t("stock.writeoff")} — ${it.name}`} onClose={close} fields={[wh(), { k: "kind", label: t("stock.why"), type: "select", def: "damaged", options: [["damaged", "Damaged"], ["expired", "Expired"]] }, { k: "qty", label: t("stock.qty"), type: "number", step: "0.001", required: true }, ...common()]}
      onSubmit={(v) => post(`/procurement/items/${it.id}/write-off/`, { ...v, qty: n(v.qty) })} />;
    if (op.kind === "return") return <FormModal title={`${t("stock.return")} — ${it.name}`} onClose={close} fields={[wh(), { k: "project", label: t("stock.fromProject"), type: "select", options: (projects.data || []).map((p: any) => [String(p.id), `${p.code} ${p.name}`]) }, { k: "qty", label: t("stock.qty"), type: "number", step: "0.001", required: true }, ...common()]}
      onSubmit={(v) => post(`/procurement/items/${it.id}/return/`, { ...v, qty: n(v.qty), project: n(v.project) })} />;
    if (op.kind === "issue") return <FormModal title={`${t("stock.issue")} — ${it.name}`} onClose={close} fields={[wh(), { k: "purpose", label: t("stock.purpose"), type: "select", def: "maintenance", options: [["construction", "Construction project"], ["maintenance", "Maintenance"], ["sale", "Sale / cost of goods sold"]] },
      { k: "project", label: t("stock.project"), type: "select", options: (projects.data || []).map((p: any) => [String(p.id), `${p.code} ${p.name}`]) },
      { k: "cost_center", label: t("setup.costCenters"), type: "select", options: (costCenters.data || []).map((c: any) => [String(c.id), `${c.code} ${c.name}`]) }, { k: "qty", label: t("stock.qty"), type: "number", step: "0.001", required: true }, ...common()]}
      onSubmit={(v) => post(`/procurement/items/${it.id}/issue/`, { ...v, qty: n(v.qty), project: n(v.project), cost_center: n(v.cost_center), purpose: v.project ? "construction" : v.purpose })} />;
    if (op.kind === "landed") return <FormModal title={`${t("stock.landed")} — ${op.po.number}`} onClose={close} fields={[{ k: "grn", label: t("stock.grn"), type: "select", required: true, options: (op.po.receipts || []).map((g: any) => [String(g.id), g.number]) }, { k: "amount", label: t("common.amount"), type: "number", step: "0.01", required: true }, { k: "description", label: t("common.description"), hint: tr("Freight, duty, handling…") }, { k: "date", label: t("common.date"), type: "date", def: today() }]}
      onSubmit={(v) => post("/procurement/orders/landed-cost/", { ...v, grn: n(v.grn), amount: n(v.amount) })} />;
    if (op.kind === "poreturn") return <FormModal title={`${t("stock.poReturn")} — ${op.po.number}`} onClose={close} fields={[wh(), ...op.po.lines.filter((l: any) => Number(l.received_qty) > 0).map((l: any) => ({ k: `q${l.id}`, label: `${l.description} (received ${l.received_qty})`, type: "number" as const, step: "0.001" })), ...common()]}
      onSubmit={(v) => post(`/procurement/orders/${op.po.id}/return/`, { warehouse: n(v.warehouse), date: v.date, reason: v.reason, lines: op.po.lines.filter((l: any) => Number(v[`q${l.id}`]) > 0).map((l: any) => ({ line: l.id, qty: Number(v[`q${l.id}`]) })) })} />;
    if (op.kind === "advance") return <FormModal title={t("stock.newAdvance")} onClose={close} fields={[{ k: "supplier", label: t("stock.supplier"), type: "select", required: true, options: (suppliers.data || []).map((s: any) => [String(s.id), s.name]) }, { k: "amount", label: t("common.amount"), type: "number", step: "0.01", required: true },
      { k: "method", label: t("stock.method"), type: "select", def: "bank_transfer", options: [["bank_transfer", "Bank transfer"], ["cash", "Cash"], ["cheque", "Cheque"], ["telebirr", "Telebirr"]] }, bankField(banks), { k: "date", label: t("common.date"), type: "date", def: today() }, { k: "reference", label: t("common.reference") }]}
      onSubmit={(v) => post("/procurement/advances/", { ...v, supplier: n(v.supplier), amount: n(v.amount) })} />;
    if (op.kind === "applyadv") return <FormModal title={`${t("stock.applyAdvance")} — ${op.item.number}`} onClose={close} fields={[{ k: "bill", label: t("stock.bill"), type: "select", required: true, options: (bills.data || []).filter((b: any) => b.supplier === op.item.supplier && b.status === "open").map((b: any) => [String(b.id), `${b.number} (${money(b.balance)})`]) }, { k: "amount", label: t("common.amount"), type: "number", step: "0.01", required: true }, { k: "date", label: t("common.date"), type: "date", def: today() }]}
      onSubmit={(v) => post(`/procurement/advances/${op.item.id}/apply/`, { ...v, bill: n(v.bill), amount: n(v.amount) })} />;
    return null;
  };

  return (<div><PageHeader title={t("nav.stockops")} />
    <Tabs value={tab} onChange={setTab} tabs={[["items", t("stock.items")], ["wh", t("stock.byWarehouse")], ["po", t("stock.purchases")], ["adv", t("stock.advances")]]} />
    <ErrorBox msg={items.error || whs.error} />
    {tab === "items" && <Card><Table head={[t("common.code"), t("common.name"), t("stock.onHand"), t("stock.value"), ""]}>
      {items.data?.map((i: any) => <tr key={i.id}><Td className="num">{tr(i.code)}</Td><Td className="font-medium">{tr(i.name)}</Td><Td right>{tr(i.qty_on_hand)} {tr(i.uom)}</Td><Td right>{money(i.stock_value)}</Td>
        <Td right><div className="flex gap-1 justify-end flex-wrap">{["issue", "transfer", "adjust", "writeoff", "return"].map((k) => <Button key={k} small variant="ghost" onClick={() => setOp({ kind: k, item: i })}>{t(`stock.${k}`)}</Button>)}</div></Td></tr>)}</Table></Card>}
    {tab === "wh" && <Card><Table head={[t("stock.warehouse"), t("common.code"), t("common.name"), t("stock.onHand"), t("stock.value")]}>
      {(byWh.data?.rows || []).map((r: any, k: number) => <tr key={k}><Td>{tr(r.warehouse)}</Td><Td className="num">{tr(r.code)}</Td><Td>{tr(r.item)}</Td><Td right>{tr(r.qty)}</Td><Td right>{money(r.value)}</Td></tr>)}</Table></Card>}
    {tab === "po" && <Card><Table head={[t("stock.po"), t("stock.supplier"), t("common.status"), t("stock.received"), ""]}>
      {pos.data?.map((p: any) => <tr key={p.id}><Td className="num">{tr(p.number)}</Td><Td>{tr(p.supplier_name)}</Td><Td><Badge>{pretty(p.status)}</Badge></Td><Td right>{money(p.received_value)}</Td>
        <Td right><div className="flex gap-1 justify-end"><Button small variant="ghost" onClick={() => setOp({ kind: "landed", po: p })}>{t("stock.landed")}</Button><Button small variant="ghost" onClick={() => setOp({ kind: "poreturn", po: p })}>{t("stock.poReturn")}</Button></div></Td></tr>)}</Table></Card>}
    {tab === "adv" && <><div className="mb-3"><Button onClick={() => setOp({ kind: "advance" })}>{t("stock.newAdvance")}</Button></div>
      <Card><Table head={[t("common.reference"), t("stock.supplier"), t("common.date"), t("common.amount"), t("stock.applied"), t("stock.balance"), ""]}>
        {advances.data?.map((a: any) => <tr key={a.id}><Td className="num">{tr(a.number)}</Td><Td>{tr(a.supplier_name)}</Td><Td>{fmtDate(a.date)}</Td><Td right>{money(a.amount)}</Td><Td right>{money(a.applied)}</Td><Td right>{money(a.balance)}</Td>
          <Td right>{Number(a.balance) > 0 && <Button small variant="ghost" onClick={() => setOp({ kind: "applyadv", item: a })}>{t("stock.applyAdvance")}</Button>}</Td></tr>)}</Table></Card></>}
    {form()}
  </div>);
}
