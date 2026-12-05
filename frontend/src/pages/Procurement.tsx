import { DocsBtn } from "../Attachments";
import { useEffect, useState } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, FormModal, Modal, PageHeader, STATUS_TONE, Stat, Table, Tabs, Td, ExportButtons, act, pretty, today, addDays, useLoad, Input, Select, fmtDate, useQuickNew, DeleteBtn, useBanks, bankField } from "../ui";
import { DocOpen, Sub } from "../DocOpen";
import { tr } from "../i18n";

/** Pay a supplier bill. The withholding amount is suggested from the company's own WHT rates (Accounting Rules -> Tax rates); the user can still change it. */
function PayBillModal({ bill, onClose, onDone }: { bill: any; onClose: () => void; onDone: () => void }) {
  const banks = useBanks();
  const rates = useLoad(() => fetchAll("/accounting/tax-rates/"), []);
  const whtRates = (rates.data || []).filter((r: any) => r.is_withholding);
  const [v, setV] = useState<any>({ amount: bill.balance, date: today(), method: "bank_transfer", reference: "", code: "", withholding: "0" });
  const [edited, setEdited] = useState(false);       // true once the user types their own withholding: we then stop overwriting it
  const [note, setNote] = useState(""); const [auto, setAuto] = useState<any>(null);
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const gross = Number(bill.amount) || 0;
  const exVat = gross > 0 ? Number(v.amount || 0) * (gross - Number(bill.input_vat || 0)) / gross : 0;
  const set = (k: string, x: any) => setV((o: any) => ({ ...o, [k]: x }));
  useEffect(() => {          // the company may let the system work out the withholding (Accounting rules -> Settings)
    let live = true;
    api(`/procurement/bills/${bill.id}/withholding-due/?amount=${Number(v.amount || 0)}&date=${v.date}`).then((r: any) => { if (live) setAuto(r); }).catch(() => {});
    return () => { live = false; };
  }, [v.amount, v.date]);   // eslint-disable-line
  const isAuto = auto?.mode === "automatic"; const locked = isAuto && !auto?.allow_override;
  useEffect(() => { if (isAuto && !edited) { set("withholding", String(auto.amount)); setNote(auto.no_tin ? tr("This supplier has no TIN: {0}% is withheld.", auto.no_tin_percent) : Number(auto.amount) > 0 ? tr("Worked out by the system from your withholding rates.") : tr("No withholding is due on this payment.")); } }, [auto]);   // eslint-disable-line
  useEffect(() => {
    if (edited || isAuto) return;
    if (!v.code) { set("withholding", "0"); setNote(whtRates.length ? tr("Choose a withholding type to get a suggestion, or leave none.") : tr("No withholding rates are set up (Accounting Rules → Tax rates). Enter an amount yourself if tax is withheld.")); return; }
    let live = true;
    api(`/accounting/withholding-suggestion/?base=${exVat.toFixed(2)}&date=${v.date}&code=${encodeURIComponent(v.code)}`)
      .then((r: any) => { if (!live) return; set("withholding", String(r.amount ?? 0)); setNote(Number(r.amount) > 0 ? tr("{0}% of {1} (the part of this payment before VAT).", r.rate_percent, money(exVat)) : (r.note ? tr("No withholding: {0}.", r.note) : "")); })
      .catch(() => live && setNote(tr("Could not get a suggestion; enter the amount yourself.")));
    return () => { live = false; };
  }, [v.code, v.amount, v.date, edited, whtRates.length]);   // eslint-disable-line
  const submit = async (e: any) => {
    e.preventDefault(); setErr(""); setBusy(true);
    try { await api(`/procurement/bills/${bill.id}/pay/`, { method: "POST", body: { amount: v.amount, date: v.date, ...(locked ? {} : { withholding: v.withholding || 0 }), method: v.method, reference: v.reference, bank_account: v.bank_account } }); onDone(); onClose(); }
    catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  };
  const net = Number(v.amount || 0) - Number(v.withholding || 0);
  return (
    <Modal title={tr("Pay {0} · balance {1}", bill.number, money(bill.balance))} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <Input label={tr("Amount")} type="number" step="0.01" required value={v.amount} onChange={(e: any) => set("amount", e.target.value)} />
          <Input label={tr("Date")} type="date" value={v.date} onChange={(e: any) => set("date", e.target.value)} />
          {!isAuto && <div>
            <Select label={tr("Withholding type")} value={v.code} onChange={(e: any) => { setEdited(false); set("code", e.target.value); }}>
              <option value="">{tr("None")}</option>{whtRates.map((r: any) => <option key={r.id} value={r.code}>{tr(r.name)} · {Number(r.rate_percent)}%</option>)}</Select>
            <div className="text-[11px] text-muted mt-0.5">{tr("Rates and thresholds come from Accounting Rules → Tax rates.")}</div>
          </div>}
          <div>
            <Input label={tr("Tax you withhold from this payment")} type="number" step="0.01" readOnly={locked} value={v.withholding} onChange={(e: any) => { setEdited(true); set("withholding", e.target.value); }} />
            <div className="text-[11px] text-muted mt-0.5">{tr("{0} Check the rate and rules with your tax advisor.", note)}</div>
          </div>
          <Select label={tr("Paid from")} value={v.method} onChange={(e: any) => set("method", e.target.value)}>
            <option value="bank_transfer">{tr("Bank transfer")}</option><option value="cash">{tr("Cash")}</option><option value="cheque">{tr("Cheque")}</option></Select>
          {banks.length > 1 && v.method !== "cash" && <Select label={tr("Bank account")} value={v.bank_account || ""} onChange={(e: any) => set("bank_account", e.target.value)}><option value="">{tr("Default account")}</option>{banks.map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select>}
          <Input label={tr("Reference")} value={v.reference} onChange={(e: any) => set("reference", e.target.value)} />
        </div>
        <div className="rounded-xl border border-line p-3 text-sm">{tr("Supplier receives")}{" "}<b>{money(net)}</b>{Number(v.withholding) > 0 && <>{" "}{tr("· you keep")}{" "}<b>{money(Number(v.withholding))}</b>{" "}{tr("to pay the tax authority")}</>}.</div>
        <ErrorBox msg={err} />
        <div className="flex justify-end gap-2"><Button variant="ghost" onClick={onClose}>{tr("Cancel")}</Button><Button type="submit" disabled={busy}>{busy ? tr("Saving…") : tr("Save")}</Button></div>
      </form>
    </Modal>
  );
}

export function Suppliers() {
  const { t } = useApp();
  const list = useLoad(() => fetchAll("/procurement/suppliers/"), []);
  const [form, setForm] = useState<any>(null);
  const f = [{ k: "name", label: tr("Name"), required: true }, { k: "tin", label: tr("TIN") }, { k: "phone", label: tr("Phone") }, { k: "email", label: tr("Email"), type: "email" as const }, { k: "address", label: tr("Address") }];
  return (
    <div><PageHeader title={t("nav.suppliers")}><Button onClick={() => setForm({})}><Plus size={15} />{tr("New supplier")}</Button></PageHeader>
      <ErrorBox msg={list.error} />
      <Card><Table head={[tr("Name"), tr("TIN"), tr("Phone"), tr("Email"), ""]} empty={!list.loading && !list.data?.length ? t("common.none") : ""}>
        {list.data?.map((s: any) => <tr key={s.id} className="hover:bg-surface2/60"><Td className="font-medium">{tr(s.name)}</Td><Td>{s.tin || "—"}</Td><Td>{s.phone || "—"}</Td><Td>{s.email || "—"}</Td><Td><Button small variant="ghost" onClick={() => setForm(s)}>{tr("Edit")}</Button><DeleteBtn path={`/procurement/suppliers/${s.id}/`} what={tr("supplier {0}", s.name)} onDone={list.reload} /><DocsBtn target="procurement.Supplier" id={s.id} /></Td></tr>)}</Table></Card>
      {form && <FormModal docs="procurement.Supplier" title={form.id ? tr("Edit supplier") : tr("New supplier")} fields={f} initial={form} onClose={() => setForm(null)}
        onSubmit={async (v) => { const rec = await api(form.id ? `/procurement/suppliers/${form.id}/` : "/procurement/suppliers/", { method: form.id ? "PATCH" : "POST", body: v }); list.reload(); return rec; }} />}
    </div>
  );
}

export function Stores() {
  const { t } = useApp();
  const [tab, setTab] = useState("items");
  const items = useLoad(() => fetchAll("/procurement/items/"), []);
  const moves = useLoad(() => fetchAll("/procurement/movements/"), []);
  const val = useLoad(() => api("/procurement/reports/stock/"), []);
  const [form, setForm] = useState<any>(null); const [issue, setIssue] = useState<any>(null); const [entry, setEntry] = useState<any>(null);
  const reload = () => { items.reload(); moves.reload(); val.reload(); };
  return (
    <div><PageHeader title={t("nav.stores")}><ExportButtons kind="stock" /><Button variant="ghost" onClick={() => setForm({})}><Plus size={15} />{tr("New item")}</Button><Button onClick={() => setEntry({ item: items.data?.[0]?.id })} disabled={!items.data?.length}><Plus size={15} />{tr("Stock entry")}</Button></PageHeader>
      <div className="grid grid-cols-2 gap-3 mb-4"><Stat label={tr("Stock value (weighted average)")} value={money(val.data?.total_value || 0)} /><Stat label={tr("Items below reorder level")} value={String(items.data?.filter((i: any) => Number(i.qty_on_hand) <= Number(i.reorder_level)).length || 0)} tone="text-warning" /></div>
      <Tabs tabs={[["items", "Items"], ["moves", "Movements"]]} value={tab} onChange={setTab} />
      <ErrorBox msg={items.error} />
      {tab === "items" && <Card><Table head={[tr("Code"), tr("Item"), tr("On hand"), tr("Avg cost"), tr("Value"), tr("Reorder at"), ""]} empty={!items.loading && !items.data?.length ? t("common.none") : ""}>
        {items.data?.map((i: any) => <tr key={i.id} className="hover:bg-surface2/60"><Td className="num font-medium">{tr(i.code)}</Td><Td>{tr(i.name)}</Td>
          <Td right className={Number(i.qty_on_hand) <= Number(i.reorder_level) ? "text-warning" : ""}>{tr(i.qty_on_hand)} {tr(i.uom)}</Td><Td right>{money(i.avg_cost)}</Td><Td right>{money(i.stock_value)}</Td><Td right>{tr(i.reorder_level)}</Td>
          <Td><div className="flex gap-1.5 justify-end"><Button small variant="ghost" onClick={() => setEntry({ item: i.id })}>{tr("Stock in")}</Button><Button small variant="ghost" onClick={() => setIssue(i)} disabled={!Number(i.qty_on_hand)}>{tr("Issue")}</Button><Button small variant="ghost" onClick={() => setForm(i)} aria-label={tr("Edit {0}", i.code)}><Pencil size={13} />{tr("Edit")}</Button><DeleteBtn path={`/procurement/items/${i.id}/`} what={tr("item {0}", i.code)} onDone={items.reload} /></div></Td></tr>)}</Table></Card>}
      {tab === "moves" && <Card><Table head={[tr("Date"), tr("Item"), tr("Type"), tr("Qty"), tr("Value"), tr("Reference / reason")]} empty={!moves.data?.length ? t("common.none") : ""}>
        {moves.data?.map((m: any) => <tr key={m.id}><Td className="num">{fmtDate(m.date)}</Td><Td>{tr(m.item_code)}</Td><Td><Badge tone={m.kind === "issue" ? "amber" : "green"}>{pretty(m.kind)}</Badge></Td><Td right>{tr(m.qty)}</Td><Td right>{money(m.value)}</Td><Td>{tr(m.reference)} {tr(m.reason)}</Td></tr>)}</Table></Card>}
      {form && <FormModal title={form.id ? tr("Edit item {0}", form.code) : tr("New stock item")} initial={form.id ? form : undefined} onClose={() => setForm(null)} fields={[{ k: "code", label: tr("Code"), required: true }, { k: "name", label: tr("Name"), required: true }, { k: "uom", label: tr("Unit"), def: "pcs" },
        { k: "reorder_level", label: tr("Reorder level"), type: "number", def: 0 }]} onSubmit={async (v) => { if (form.id) await api(`/procurement/items/${form.id}/`, { method: "PATCH", body: { code: v.code, name: v.name, uom: v.uom, reorder_level: v.reorder_level } }); else await api("/procurement/items/", { method: "POST", body: v }); reload(); }} />}
      {entry && <FormModal title={tr("Stock entry (stock in)")} onClose={() => setEntry(null)} fields={[
        { k: "item", label: tr("Item"), type: "select", required: true, options: items.data?.map((i: any) => [String(i.id), `${i.code} · ${i.name}`]), def: String(entry.item || "") },
        { k: "kind", label: tr("Why is stock being added?"), type: "select", def: "opening", options: [["opening", "Opening stock (when starting to use the system) – finance only"], ["gain", "Stock-count surplus (found more than recorded)"]] },
        { k: "qty", label: tr("Quantity"), type: "number", step: "0.001", required: true }, { k: "unit_cost", label: tr("Unit cost"), type: "number", step: "0.0001", hint: tr("Required for opening stock. For a surplus, leave empty to use the current average cost.") },
        { k: "date", label: tr("Date"), type: "date", def: today() }, { k: "reference", label: tr("Reference (count sheet no.)") }, { k: "reason", label: tr("Note") }]}
        onSubmit={async (v) => { await api(`/procurement/items/${v.item}/stock-in/`, { method: "POST", body: { ...v, unit_cost: v.unit_cost || null } }); reload(); }} />}
      <div className="mt-2 text-xs text-muted">{tr("Purchased goods enter stock through Purchase Orders → Receive. Use Stock entry for opening balances and count surpluses; use Issue for usage, losses and write-offs.")}</div>
      {issue && <FormModal title={tr("Issue {0} from store", issue.code)} onClose={() => setIssue(null)} fields={[
        { k: "qty", label: `Quantity (max ${issue.qty_on_hand})`, type: "number", step: "0.001", required: true }, { k: "date", label: tr("Date"), type: "date", def: today() },
        { k: "reason", label: tr("Reason / used for"), required: true }]}
        onSubmit={async (v) => { await api(`/procurement/items/${issue.id}/issue/`, { method: "POST", body: v }); reload(); }} />}
    </div>
  );
}

function POForm({ onClose, onDone, edit }: { onClose: () => void; onDone: () => void; edit?: any }) {
  const sup = useLoad(() => fetchAll("/procurement/suppliers/"), []); const items = useLoad(() => fetchAll("/procurement/items/"), []);
  const projects = useLoad(() => fetchAll("/construction/projects/"), []);
  const [supplier, setSupplier] = useState(edit ? String(edit.supplier) : ""); const [project, setProject] = useState(edit?.project ? String(edit.project) : ""); const [date, setDate] = useState(edit?.date || today());
  const [memo, setMemo] = useState(edit?.memo || "");
  const [lines, setLines] = useState<any[]>(edit ? edit.lines.map((l: any) => ({ item: l.item ? String(l.item) : "", description: l.description, qty: l.qty, unit_price: l.unit_price })) : [{ item: "", description: "", qty: 1, unit_price: 0 }]); const [err, setErr] = useState("");
  const set = (i: number, k: string, v: any) => setLines(lines.map((l, j) => (j === i ? { ...l, [k]: v } : l)));
  const total = lines.reduce((a, l) => a + Number(l.qty || 0) * Number(l.unit_price || 0), 0);
  const save = async () => {
    setErr("");
    try { await api(edit ? `/procurement/orders/${edit.id}/` : "/procurement/orders/", { method: edit ? "PUT" : "POST", body: { supplier: Number(supplier), date, project: project ? Number(project) : null, memo,
      lines: lines.map((l) => ({ item: l.item ? Number(l.item) : null, description: l.description, qty: l.qty, unit_price: l.unit_price })) } }); onDone(); onClose(); } catch (e: any) { setErr(e.message); }
  };
  return (
    <Modal title={edit ? tr("Edit purchase order {0}", edit.number) : tr("New purchase order")} onClose={onClose} wide>
      <div className="grid sm:grid-cols-3 gap-3 mb-3">
        <Select label={tr("Supplier")} value={supplier} onChange={(e: any) => setSupplier(e.target.value)}><option value="">—</option>{sup.data?.map((s: any) => <option key={s.id} value={s.id}>{tr(s.name)}</option>)}</Select>
        <Input label={tr("Date")} type="date" value={date} onChange={(e: any) => setDate(e.target.value)} />
        <Select label={tr("Construction project (optional)")} value={project} onChange={(e: any) => setProject(e.target.value)}><option value="">—</option>{projects.data?.filter((p: any) => p.status === "active").map((p: any) => <option key={p.id} value={p.id}>{tr(p.code)}</option>)}</Select></div>
      <div className="mb-3"><Input label={tr("Note (optional)")} value={memo} onChange={(e: any) => setMemo(e.target.value)} /></div>
      <div className="space-y-2">{lines.map((l, i) => <div key={i} className="grid grid-cols-12 gap-2 items-end max-sm:rounded-xl max-sm:border max-sm:border-line max-sm:p-2">
        <div className="col-span-12 sm:col-span-4"><Select label={<span className={i ? "sm:hidden" : ""}>{tr("Stock item")}</span>} value={l.item} onChange={(e: any) => set(i, "item", e.target.value)}><option value="">{tr("Not a stock item")}</option>{items.data?.map((x: any) => <option key={x.id} value={x.id}>{tr(x.code)} · {tr(x.name)}</option>)}</Select></div>
        <div className="col-span-12 sm:col-span-3"><Input label={<span className={i ? "sm:hidden" : ""}>{tr("Description")}</span>} value={l.description} onChange={(e: any) => set(i, "description", e.target.value)} /></div>
        <div className="col-span-5 sm:col-span-2"><Input label={<span className={i ? "sm:hidden" : ""}>{tr("Qty")}</span>} type="number" step="0.001" value={l.qty} onChange={(e: any) => set(i, "qty", e.target.value)} /></div>
        <div className="col-span-5 sm:col-span-2"><Input label={<span className={i ? "sm:hidden" : ""}>{tr("Unit price")}</span>} type="number" step="0.01" value={l.unit_price} onChange={(e: any) => set(i, "unit_price", e.target.value)} /></div>
        <div className="col-span-2 sm:col-span-1"><Button small variant="ghost" onClick={() => setLines(lines.filter((_, j) => j !== i))} disabled={lines.length === 1}><Trash2 size={14} /></Button></div></div>)}</div>
      <div className="flex justify-between items-center mt-3"><Button small variant="ghost" onClick={() => setLines([...lines, { item: "", description: "", qty: 1, unit_price: 0 }])}><Plus size={14} />{tr("Add line")}</Button><div className="font-semibold num">{tr("Total {0}", money(total))}</div></div>
      <ErrorBox msg={err} /><div className="flex justify-end gap-2 mt-3"><Button variant="ghost" onClick={onClose}>{tr("Cancel")}</Button><Button onClick={save} disabled={!supplier}>{tr("Save as draft")}</Button></div>
    </Modal>
  );
}

export function PurchaseOrders() {
  useQuickNew(() => setForm(true));
  const { t, user } = useApp();
  const list = useLoad(() => fetchAll("/procurement/orders/"), []);
  const [form, setForm] = useState(false); const [recv, setRecv] = useState<any>(null); const [bill, setBill] = useState<any>(null); const [qty, setQty] = useState<any>({});
  const [view, setView] = useState<any>(null); const [edit, setEdit] = useState<any>(null);
  const run = (p: string, body?: any) => act(() => api(p, { method: "POST", body }), list.reload);
  return (
    <div><PageHeader title={t("nav.orders")}><Button onClick={() => setForm(true)}><Plus size={15} />{tr("New purchase order")}</Button></PageHeader>
      <div className="text-xs text-muted mb-3">{tr("An order must be approved by a different person than the one who created it (company admin excepted).")}</div>
      <ErrorBox msg={list.error} />
      <Card><Table head={[tr("Number"), tr("Supplier"), tr("Items"), tr("Date"), tr("Total"), tr("Received"), tr("Billed"), tr("Status"), ""]} empty={!list.loading && !list.data?.length ? t("common.none") : ""}>
        {list.data?.map((p: any) => <tr key={p.id} className="hover:bg-surface2/60"><Td className="num font-medium">{tr(p.number)}</Td><Td>{tr(p.supplier_name)}</Td><Td className="text-xs max-w-[16rem]">{p.items_summary || "—"}{p.project_code ? <div className="text-muted">{tr("Project")} {p.project_code}</div> : null}</Td><Td className="num">{fmtDate(p.date)}</Td><Td right>{money(p.total)}</Td>
          <Td right>{money(p.received_value)}</Td><Td right>{money(p.billed_value)}</Td><Td><Badge tone={STATUS_TONE[p.status]}>{pretty(p.status)}</Badge></Td>
          <Td><div className="flex gap-1.5 justify-end whitespace-nowrap">
            <Button small variant="ghost" onClick={() => setView(p)}>{tr("Open")}</Button>
            {p.status === "draft" && <Button small variant="ghost" onClick={() => setEdit(p)}>{tr("Edit")}</Button>}
            {p.status === "draft" && <Button small onClick={() => run(`/procurement/orders/${p.id}/approve/`)}>{tr("Approve")}</Button>}
            {["approved", "partially_received"].includes(p.status) && <Button small onClick={() => { setRecv(p); setQty(Object.fromEntries(p.lines.map((l: any) => [l.id, Number(l.qty) - Number(l.received_qty)]))); }}>{tr("Receive")}</Button>}
            {Number(p.received_value) > Number(p.billed_value) && <Button small variant="ghost" onClick={() => setBill(p)}>{tr("Enter bill")}</Button>}
            {["draft", "approved"].includes(p.status) && <Button small variant="danger" onClick={() => confirm(tr("Cancel this order?")) && run(`/procurement/orders/${p.id}/cancel/`)}>{tr("Cancel")}</Button>}</div><DocsBtn target="procurement.PurchaseOrder" id={p.id} /></Td></tr>)}</Table></Card>
      {form && <POForm onClose={() => setForm(false)} onDone={list.reload} />}
      {edit && <POForm edit={edit} onClose={() => setEdit(null)} onDone={list.reload} />}
      {view && <DocOpen title={tr("Purchase order {0}", view.number)} onClose={() => setView(null)} docs={{ target: "procurement.PurchaseOrder", id: view.id }}
        onEdit={view.status === "draft" ? () => { setEdit(view); setView(null); } : undefined} editHint={view.status !== "draft" ? tr("Only a draft order can be edited. An approved order is a commitment to the supplier: cancel it and raise a new one.") : undefined}
        fields={[[tr("Supplier"), tr(view.supplier_name)], [tr("Date"), fmtDate(view.date)], [tr("Status"), <Badge tone={STATUS_TONE[view.status]}>{pretty(view.status)}</Badge>],
          [tr("Project"), view.project_code], [tr("Expected on"), view.expected_date ? fmtDate(view.expected_date) : ""], [tr("Note"), tr(view.memo)]]}
        linesHead={[tr("Item"), tr("Description"), tr("Unit"), tr("Ordered"), tr("Unit price"), tr("Line total"), tr("Received")]}
        lines={view.lines.map((l: any) => [l.item_code ? `${l.item_code} · ${l.item_name}` : tr("Not a stock item"), l.description, l.unit || "—", String(Number(l.qty)), money(l.unit_price), money(l.line_total), String(Number(l.received_qty))])}
        totals={[[tr("Order total"), money(view.total)], [tr("Received value"), money(view.received_value)], [tr("Billed"), money(view.billed_value)]]}>
        {(view.receipts?.length > 0 || view.bills?.length > 0) && <><Sub>{tr("Linked documents")}</Sub><div className="text-sm space-y-1">
          {view.receipts?.map((g: any) => <div key={g.id}>{tr("Goods received note")} <b className="num">{g.number}</b></div>)}
          {view.bills?.map((b: any) => <div key={b.id}>{tr("Supplier bill")} <b className="num">{b.number}</b>{b.supplier_ref ? ` · ${b.supplier_ref}` : ""} · {money(b.amount)} · {pretty(b.status)}</div>)}</div></>}
      </DocOpen>}
      {recv && <Modal title={tr("Receive goods · {0}", recv.number)} onClose={() => setRecv(null)}>
        <Table head={[tr("Line"), tr("Ordered"), tr("Already"), tr("Receive now")]}>{recv.lines.map((l: any) => <tr key={l.id}><Td>{l.description || tr("Item #{0}", l.item)}</Td><Td right>{tr(l.qty)}</Td><Td right>{tr(l.received_qty)}</Td>
          <Td right><input type="number" step="0.001" className="w-24 rounded bg-surface2 border border-line px-2 py-1 text-right" value={qty[l.id] ?? 0} onChange={(e) => setQty({ ...qty, [l.id]: e.target.value })} /></Td></tr>)}</Table>
        <div className="flex justify-end gap-2 mt-3"><Button variant="ghost" onClick={() => setRecv(null)}>{tr("Cancel")}</Button>
          <Button onClick={() => act(() => api(`/procurement/orders/${recv.id}/receive/`, { method: "POST", body: { date: today(), lines: recv.lines.filter((l: any) => Number(qty[l.id]) > 0).map((l: any) => ({ line: l.id, qty: qty[l.id] })) } }), () => { setRecv(null); list.reload(); })}>{tr("Confirm receipt")}</Button></div></Modal>}
      {bill && <FormModal title={tr("Supplier bill for {0}", bill.number)} onClose={() => setBill(null)} fields={[
        { k: "supplier_ref", label: tr("Supplier invoice no.") }, { k: "date", label: tr("Bill date"), type: "date", def: today() }, { k: "due_date", label: tr("Due date"), type: "date", def: addDays(today(), 30) },
        { k: "amount", label: tr("Total on the supplier's invoice (incl. VAT)"), type: "number", step: "0.01", required: true, def: (Number(bill.received_value) - Number(bill.billed_value)).toFixed(2), hint: tr("Amount excluding VAT cannot exceed goods received but not yet billed.") },
        { k: "input_vat", label: tr("of which VAT you can reclaim"), type: "number", step: "0.01", def: 0 }]}
        onSubmit={async (v) => { await api("/procurement/bills/", { method: "POST", body: { ...v, supplier: bill.supplier, po: bill.id } }); list.reload(); }} />}
    </div>
  );
}

export function SupplierBills() {
  const banks = useBanks();
  const { t } = useApp();
  const [tab, setTab] = useState("bills");
  const list = useLoad(() => fetchAll("/procurement/bills/"), []);
  const aging = useLoad(() => api("/procurement/reports/payables-aging/"), []);
  const sup = useLoad(() => fetchAll("/procurement/suppliers/"), []);
  const wht = useLoad(() => fetchAll("/procurement/withholding/"), []);
  const tax = useLoad(() => api("/procurement/reports/tax/"), []);
  const [form, setForm] = useState(false); const [pay, setPay] = useState<any>(null); const [rem, setRem] = useState(false);
  const [view, setView] = useState<any>(null); const [edit, setEdit] = useState<any>(null); const [voidPay, setVoidPay] = useState<any>(null);
  const reload = () => { list.reload(); aging.reload(); wht.reload(); tax.reload(); };
  const a = aging.data;
  return (
    <div><PageHeader title={t("nav.bills")}><Button onClick={() => setForm(true)}><Plus size={15} />{tr("Direct bill (no order)")}</Button></PageHeader>
      <Tabs tabs={[["bills", "Bills"], ["aging", "Payables aging"], ["wht", "Withholding & VAT"]]} value={tab} onChange={setTab} />
      {tab === "aging" && <div className="mb-3"><ExportButtons kind="payables-aging" /></div>}
      <ErrorBox msg={list.error || aging.error} />
      {tab === "bills" && <Card><Table head={[tr("Number"), tr("Supplier"), tr("For"), tr("Their ref"), tr("Due"), tr("Amount"), tr("of which VAT"), tr("Paid"), tr("Balance"), tr("Status"), ""]} empty={!list.loading && !list.data?.length ? t("common.none") : ""}>
        {list.data?.map((b: any) => <tr key={b.id} className="hover:bg-surface2/60"><Td className="num font-medium">{tr(b.number)}</Td><Td>{tr(b.supplier_name)}</Td><Td className="text-xs max-w-[14rem]">{b.items_summary || tr(b.memo) || "—"}{b.po_number ? <div className="text-muted num">{b.po_number}</div> : null}</Td><Td>{b.supplier_ref || "—"}</Td><Td className="num">{fmtDate(b.due_date)}</Td>
          <Td right>{money(b.amount)}</Td><Td right>{Number(b.input_vat) ? money(b.input_vat) : "—"}</Td><Td right>{money(b.amount_paid)}</Td><Td right>{money(b.balance)}</Td><Td><Badge tone={STATUS_TONE[b.status]}>{pretty(b.status)}</Badge></Td>
          <Td><div className="flex gap-1.5 justify-end whitespace-nowrap"><Button small variant="ghost" onClick={() => setView(b)}>{tr("Open")}</Button><Button small variant="ghost" onClick={() => setEdit(b)}>{tr("Edit")}</Button>
            {Number(b.balance) > 0 && <Button small onClick={() => setPay(b)}>{tr("Pay")}</Button>}<DocsBtn target="procurement.SupplierBill" id={b.id} /></div></Td></tr>)}</Table></Card>}
      {view && <DocOpen title={tr("Supplier bill {0}", view.number)} onClose={() => setView(null)} docs={{ target: "procurement.SupplierBill", id: view.id }} onEdit={() => { setEdit(view); setView(null); }}
        fields={[[tr("Supplier"), tr(view.supplier_name)], [tr("Their invoice no."), view.supplier_ref], [tr("Order"), view.po_number], [tr("Bill date"), fmtDate(view.date)], [tr("Due"), fmtDate(view.due_date)],
          [tr("Status"), <Badge tone={STATUS_TONE[view.status]}>{pretty(view.status)}</Badge>], [tr("What it is for"), view.items_summary || tr(view.memo)], [tr("Note"), tr(view.memo)]]}
        totals={[[tr("Amount"), money(view.amount)], [tr("of which VAT"), money(view.input_vat)], [tr("Paid"), money(view.amount_paid)], [tr("Balance"), money(view.balance)]]}
        linesHead={[tr("Payment"), tr("Date"), tr("Method"), tr("Reference"), tr("Amount"), tr("Tax withheld"), ""]}
        lines={(view.payments || []).map((x: any) => [x.voided ? `${x.number} (${tr("void")})` : x.number, fmtDate(x.date), pretty(x.method), x.reference || "—", money(x.amount), money(x.withholding),
          x.voided ? <span className="text-xs text-muted">{x.void_reason}</span> : <Button small variant="ghost" onClick={() => setVoidPay({ bill: view, pay: x })}>{tr("Void")}</Button>])}>
        <div className="text-xs text-muted mt-2">{tr("The amounts of a posted bill are in the books and cannot be edited. You can change the supplier's invoice number, the due date and the note.")}</div></DocOpen>}
      {voidPay && <FormModal title={tr("Void payment {0}", voidPay.pay.number)} onClose={() => setVoidPay(null)} initial={{ reason: "" }}
        fields={[{ k: "reason", label: tr("Why is this payment being cancelled?"), required: true, hint: tr("The payment journal is reversed and the bill is open again. The payment stays in the list as void.") }]}
        onSubmit={async (v) => { await api(`/procurement/bills/${voidPay.bill.id}/void-payment/`, { method: "POST", body: { payment: voidPay.pay.id, reason: v.reason } }); setView(null); reload(); }} />}
      {edit && <FormModal title={tr("Edit bill {0}", edit.number)} onClose={() => setEdit(null)} initial={{ supplier_ref: edit.supplier_ref, due_date: edit.due_date, memo: edit.memo }}
        fields={[{ k: "supplier_ref", label: tr("Supplier invoice no.") }, { k: "due_date", label: tr("Due date"), type: "date" }, { k: "memo", label: tr("Note") }]}
        onSubmit={async (v) => { await api(`/procurement/bills/${edit.id}/`, { method: "PATCH", body: { supplier_ref: v.supplier_ref || "", due_date: v.due_date, memo: v.memo || "" } }); reload(); }} />}
      {tab === "aging" && a && <Card><div className="p-4">
        <div className="grid grid-cols-2 lg:grid-cols-5 gap-3 mb-4">{Object.entries(a.totals || {}).map(([k, v]: any) => <Stat key={k} label={k === "total" ? tr("Total owed") : pretty(String(k).replace("_", " "))} value={money(v)} />)}</div>
        <Table head={[tr("Supplier"), tr("Total owed")]} empty={!a.rows?.length ? tr("Nothing owed") : ""}>{a.rows?.map((r: any, i: number) => <tr key={i}><Td>{r.supplier_name || r.supplier}</Td><Td right>{money(r.total)}</Td></tr>)}</Table></div></Card>}
      {tab === "wht" && <>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-3">
          <Stat label={tr("Withholding tax owed to the tax authority")} value={money(tax.data?.withholding_owed_now || 0)} tone={Number(tax.data?.withholding_owed_now) > 0 ? "text-warning" : ""} />
          <Stat label={tr("Withheld this year")} value={money(tax.data?.withheld || 0)} /><Stat label={tr("Remitted this year")} value={money(tax.data?.remitted || 0)} />
          <Stat label={tr("Input VAT claimed this year")} value={money(tax.data?.input_vat || 0)} sub={tr("reduces VAT payable")} /></div>
        <div className="mb-3"><Button onClick={() => setRem(true)} disabled={!Number(tax.data?.withholding_owed_now)}>{tr("Record remittance to tax authority")}</Button></div>
        <Card><Table head={[tr("Number"), tr("Date"), tr("Amount"), tr("Paid from"), tr("Reference")]} empty={!wht.data?.length ? tr("No remittances yet") : ""}>
          {wht.data?.map((r: any) => <tr key={r.id}><Td className="num">{tr(r.number)}</Td><Td className="num">{fmtDate(r.date)}</Td><Td right>{money(r.amount)}</Td><Td>{pretty(r.method)}</Td><Td>{tr(r.reference)}</Td></tr>)}</Table></Card></>}
      {rem && <FormModal title={tr("Remit withholding tax")} onClose={() => setRem(false)} fields={[
        { k: "amount", label: tr("Amount"), type: "number", step: "0.01", required: true, def: tax.data?.withholding_owed_now }, { k: "date", label: tr("Date"), type: "date", def: today() },
        { k: "method", label: tr("Paid from"), type: "select", def: "bank_transfer", options: [["bank_transfer", "Bank transfer"], ["cash", "Cash"]] }, bankField(banks), { k: "reference", label: tr("Payment slip / reference") }]}
        onSubmit={async (v) => { await api("/procurement/withholding/", { method: "POST", body: v }); reload(); }} />}
      {form && <FormModal title={tr("Direct supplier bill")} onClose={() => setForm(false)} fields={[
        { k: "supplier", label: tr("Supplier"), type: "select", required: true, options: sup.data?.map((s: any) => [String(s.id), s.name]) }, { k: "supplier_ref", label: tr("Supplier invoice no.") },
        { k: "date", label: tr("Bill date"), type: "date", def: today() }, { k: "due_date", label: tr("Due date"), type: "date", def: addDays(today(), 30) },
        { k: "amount", label: tr("Total on the supplier's invoice (incl. VAT)"), type: "number", step: "0.01", required: true },
        { k: "input_vat", label: tr("of which VAT you can reclaim"), type: "number", step: "0.01", def: 0, hint: tr("Leave 0 if the supplier is not VAT registered or VAT is not reclaimable.") },
        { k: "expense_key", label: tr("Expense type"), type: "select", def: "maintenance_expense", options: [["maintenance_expense", "Maintenance & repairs"], ["utilities_expense", "Utilities"]] },
        { k: "memo", label: tr("Memo") }]}
        onSubmit={async (v) => { await api("/procurement/bills/", { method: "POST", body: { ...v, supplier: Number(v.supplier) } }); reload(); }} />}
      {pay && <PayBillModal bill={pay} onClose={() => setPay(null)} onDone={reload} />}
    </div>
  );
}
