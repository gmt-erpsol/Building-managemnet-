import { useMemo, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, Input, Modal, PageHeader, Select, Table, Tabs, Td, act, fmtDate, pretty, toast, today, useLoad } from "../ui";
import { tr } from "../i18n";
import { Attachments } from "../Attachments";

const TONE: Record<string, string> = { draft: "gray", submitted: "amber", approved: "blue", partly: "blue", fulfilled: "green", rejected: "red", returned: "amber", cancelled: "gray", closed: "gray" };
const TYPE_HINT: Record<string, string> = {
  purchase: "Buy goods or services from a supplier. After approval it becomes a purchase order.",
  material: "Take items out of a store for a department, unit or project. After approval the store issues them.",
  transfer: "Move stock from one store to another.",
  payment: "Ask for a payment to be made (advance, refund, expense). Finance records the payment.",
  service: "Ask for a repair, cleaning or other service. After approval it becomes a work order.",
  asset: "Ask for equipment or an asset to be bought or assigned.",
  custom: "Anything else that needs a decision.",
};
const sourceLabel = (s: string) => ({ staff: "Staff", low_stock: "Low stock", work_order: "Work order", portal: "Portal" } as any)[s] || pretty(s);

/** Requests: one document for purchases, store material, transfers, payments, services and assets, with its approval, fulfilment and links. */
export default function Requests() {
  const { user } = useApp();
  const [tab, setTab] = useState("mine");
  const [open, setOpen] = useState<any>(null);       // request detail
  const [form, setForm] = useState<any>(null);       // new / edit request
  const counts = useLoad(() => api("/reqs/requests/counts/"), []);
  const list = useLoad(() => tab === "low" ? Promise.resolve([]) : fetchAll(`/reqs/requests/?view=${tab === "all" ? "" : tab}`), [tab]);
  const refresh = () => { list.reload(); counts.reload(); };
  const c = counts.data || {};
  const tabs: [string, string][] = [["mine", `${tr("Mine")}${c.mine ? ` (${c.mine})` : ""}`], ["approve", `${tr("To approve")}${c.to_approve ? ` (${c.to_approve})` : ""}`],
    ["fulfil", `${tr("To fulfil")}${c.to_fulfil ? ` (${c.to_fulfil})` : ""}`], ["all", tr("All")], ["low", tr("Low stock")]];
  const openOne = async (id: number) => setOpen(await api(`/reqs/requests/${id}/`));
  return (<div>
    <PageHeader title={tr("Requests")}><Button onClick={() => setForm({})}><Plus size={14} /> {tr("New request")}</Button></PageHeader>
    <Tabs value={tab} onChange={setTab} tabs={tabs} />
    <ErrorBox msg={list.error} />
    {tab === "low" ? <LowStock onDone={(r: any) => { setTab("mine"); refresh(); openOne(r.id); }} /> :
      <Card><Table name="requests" head={[tr("Number"), tr("Title"), tr("Type"), tr("Status"), tr("From"), tr("Amount"), tr("Needed by"), tr("Date"), ""]} empty={tr("No requests here yet.")}>
        {(list.data || []).map((r: any) => (<tr key={r.id}>
          <Td className="num"><button className="text-primary hover:underline" onClick={() => openOne(r.id)}>{r.number}</button></Td>
          <Td className="font-medium">{r.title}</Td><Td>{tr(r.kind_label)}</Td>
          <Td><Badge tone={TONE[r.status]}>{tr(r.status_label)}</Badge></Td>
          <Td>{r.requester_name} <span className="text-muted text-xs">{tr(sourceLabel(r.source))}</span></Td>
          <Td right>{Number(r.amount) ? money(r.amount) : "—"}</Td><Td>{r.needed_by ? fmtDate(r.needed_by) : "—"}</Td>
          <Td>{fmtDate((r.created_at || "").slice(0, 10))}</Td>
          <Td>{r.can_decide ? <Button small onClick={() => openOne(r.id)}>{tr("Decide")}</Button> : <Button small variant="ghost" onClick={() => openOne(r.id)}>{tr("Open")}</Button>}</Td></tr>))}
      </Table></Card>}
    {form && <RequestForm initial={form} onClose={() => setForm(null)} onSaved={(r: any) => { setForm(null); refresh(); openOne(r.id); }} />}
    {open && <Detail r={open} me={user} onClose={() => setOpen(null)} onChange={(r: any) => { setOpen(r); refresh(); }} onEdit={() => { setForm(open); setOpen(null); }} />}
  </div>);
}

/* ---------- R2: new request, shaped by its type ---------- */
function RequestForm({ initial, onClose, onSaved }: { initial: any; onClose: () => void; onSaved: (r: any) => void }) {
  const edit = !!initial.id;
  const [v, setV] = useState<any>(() => ({ kind: "purchase", title: "", needed_by: "", department: "", justification: "", warehouse: "", to_warehouse: "", project: "", unit: "", ...initial,
    warehouse: initial.warehouse ? String(initial.warehouse) : "", to_warehouse: initial.to_warehouse ? String(initial.to_warehouse) : "",
    lines: (initial.lines || []).map((l: any) => ({ item: l.item ? String(l.item) : "", description: l.description, qty: l.qty, est_price: l.est_price })) }));
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const types = useLoad(() => api("/reqs/requests/types/"), []);
  const items = useLoad(() => fetchAll("/procurement/items/").catch(() => []), []);
  const whs = useLoad(() => fetchAll("/procurement/warehouses/").catch(() => []), []);
  const projects = useLoad(() => fetchAll("/construction/projects/").catch(() => []), []);
  const set = (k: string, x: any) => setV((o: any) => ({ ...o, [k]: x }));
  const k = v.kind;
  const stockLines = k === "material" || k === "transfer";
  const hasLines = ["purchase", "material", "transfer", "asset", "payment"].includes(k);
  const setLine = (i: number, patch: any) => setV((o: any) => ({ ...o, lines: o.lines.map((l: any, j: number) => (j === i ? { ...l, ...patch } : l)) }));
  const total = (v.lines || []).reduce((s: number, l: any) => s + Number(l.qty || 0) * Number(l.est_price || 0), 0);
  const save = async (submit: boolean) => {
    setBusy(true); setErr("");
    try {
      const body = { ...v, submit, warehouse: v.warehouse || null, to_warehouse: v.to_warehouse || null, project: v.project || null, unit: v.unit || null, needed_by: v.needed_by || null,
        lines: (v.lines || []).filter((l: any) => l.item || l.description).map((l: any) => ({ ...l, item: l.item ? Number(l.item) : null })) };
      const r = await api(edit ? `/reqs/requests/${initial.id}/` : "/reqs/requests/", { method: edit ? "PUT" : "POST", body });
      toast(submit ? tr("Sent for approval.") : tr("Saved as a draft."), "success"); onSaved(r);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (<Modal title={edit ? `${tr("Edit request")} ${initial.number}` : tr("New request")} onClose={onClose} wide>
    <div className="space-y-4">
      {!edit && <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">{(types.data || []).map((t: any) => (
        <button key={t.value} onClick={() => set("kind", t.value)} className={`text-left rounded-xl border p-2.5 text-sm transition ${k === t.value ? "border-primary bg-primary/10" : "border-line hover:bg-surface2"}`}>
          <div className="font-medium">{tr(t.label)}</div><div className="text-[11px] text-muted mt-0.5">{tr("Decided by")} {tr(t.approver)}</div></button>))}</div>}
      <div className="text-xs text-muted">{tr(TYPE_HINT[k] || "")}</div>
      <Input label="Title" value={v.title} onChange={(e: any) => set("title", e.target.value)} placeholder={tr("What do you need?")} required />
      <div className="grid sm:grid-cols-3 gap-3">
        <Input label="Needed by" type="date" min={today()} value={v.needed_by || ""} onChange={(e: any) => set("needed_by", e.target.value)} />
        <Input label="Department" value={v.department} onChange={(e: any) => set("department", e.target.value)} />
        {(k === "purchase" || k === "material" || k === "asset") && <Select label="Project (optional)" value={v.project || ""} onChange={(e: any) => set("project", e.target.value)}>
          <option value="">—</option>{(projects.data || []).map((p: any) => <option key={p.id} value={p.id}>{p.name || p.code}</option>)}</Select>}
      </div>
      {stockLines && <div className="grid sm:grid-cols-2 gap-3">
        <Select label={k === "transfer" ? "Take from store" : "Issue from store"} value={v.warehouse} onChange={(e: any) => set("warehouse", e.target.value)} required><option value="">—</option>
          {(whs.data || []).map((w: any) => <option key={w.id} value={w.id}>{w.name}</option>)}</Select>
        {k === "transfer" && <Select label="Send to store" value={v.to_warehouse} onChange={(e: any) => set("to_warehouse", e.target.value)} required><option value="">—</option>
          {(whs.data || []).filter((w: any) => String(w.id) !== String(v.warehouse)).map((w: any) => <option key={w.id} value={w.id}>{w.name}</option>)}</Select>}</div>}
      <Input label={k === "service" || k === "custom" ? "Describe the request" : "Reason"} value={v.justification} onChange={(e: any) => set("justification", e.target.value)} />
      {hasLines && <div>
        <div className="text-sm font-medium mb-1">{tr("Lines")}</div>
        <div className="space-y-2">{(v.lines || []).map((l: any, i: number) => (<div key={i} className="grid grid-cols-12 gap-2 items-end">
          <div className={stockLines ? "col-span-8" : "col-span-5"}>
            <Select label={i === 0 ? "Stock item" : ""} value={l.item} onChange={(e: any) => { const it = (items.data || []).find((x: any) => String(x.id) === e.target.value); setLine(i, { item: e.target.value, description: it ? it.name : l.description, est_price: it && !Number(l.est_price) ? it.avg_cost || 0 : l.est_price }); }}>
              <option value="">{tr("— not in stock list —")}</option>{(items.data || []).map((x: any) => <option key={x.id} value={x.id}>{x.code} · {x.name}</option>)}</Select></div>
          {!stockLines && <div className="col-span-3"><Input label={i === 0 ? "Description" : ""} value={l.description || ""} onChange={(e: any) => setLine(i, { description: e.target.value })} /></div>}
          <div className="col-span-2"><Input label={i === 0 ? "Qty" : ""} type="number" min="0" step="0.001" value={l.qty} onChange={(e: any) => setLine(i, { qty: e.target.value })} /></div>
          {!stockLines && <div className="col-span-1 sm:col-span-1"><Input label={i === 0 ? "Est. price" : ""} type="number" min="0" step="0.01" value={l.est_price} onChange={(e: any) => setLine(i, { est_price: e.target.value })} /></div>}
          <div className="col-span-1"><Button small variant="ghost" onClick={() => setV((o: any) => ({ ...o, lines: o.lines.filter((_: any, j: number) => j !== i) }))}><Trash2 size={13} /></Button></div></div>))}</div>
        <div className="flex items-center justify-between mt-2">
          <Button small variant="ghost" onClick={() => setV((o: any) => ({ ...o, lines: [...(o.lines || []), { item: "", description: "", qty: 1, est_price: 0 }] }))}><Plus size={13} /> {tr("Add line")}</Button>
          {!stockLines && <span className="text-sm">{tr("Estimated total")}: <b className="num">{money(total)}</b></span>}</div></div>}
      <ErrorBox msg={err} />
      <div className="flex flex-wrap justify-end gap-2 pt-1">
        <Button variant="ghost" onClick={onClose}>{tr("Cancel")}</Button>
        <Button variant="ghost" disabled={busy} onClick={() => save(false)}>{tr("Save draft")}</Button>
        <Button disabled={busy} onClick={() => save(true)}>{tr("Send for approval")}</Button></div>
    </div></Modal>);
}

/* ---------- R3: the request as a document: timeline, linked documents, actions ---------- */
function Detail({ r, me, onClose, onChange, onEdit }: { r: any; me: any; onClose: () => void; onChange: (r: any) => void; onEdit: () => void }) {
  const [note, setNote] = useState(""); const [err, setErr] = useState(""); const [sup, setSup] = useState("");
  const suppliers = useLoad(() => (r.kind === "purchase" || r.kind === "asset") ? fetchAll("/procurement/suppliers/").catch(() => []) : Promise.resolve([]), [r.id]);
  const call = async (path: string, body: any = {}) => { setErr(""); try { const x = await api(`/reqs/requests/${r.id}/${path}/`, { method: "POST", body }); onChange(x); setNote(""); } catch (e: any) { setErr(e.message); } };
  const mine = r.requester === me?.id || me?.role === "company_admin";
  const draft = r.status === "draft" || r.status === "returned";
  const openFor = r.status === "approved" || r.status === "partly";
  const links = r.links || [];
  return (<Modal title={`${r.number} · ${tr(r.kind_label)}`} onClose={onClose} wide>
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2"><h3 className="text-lg font-semibold">{r.title}</h3><Badge tone={TONE[r.status]}>{tr(r.status_label)}</Badge>
        <span className="text-xs text-muted">{r.requester_name} · {tr(sourceLabel(r.source))}{r.department ? ` · ${r.department}` : ""}</span></div>
      <div className="grid sm:grid-cols-3 gap-2 text-sm">
        {Number(r.amount) > 0 && <div><span className="text-muted">{tr("Estimated")}:</span> <b className="num">{money(r.amount)}</b></div>}
        {r.needed_by && <div><span className="text-muted">{tr("Needed by")}:</span> {fmtDate(r.needed_by)}</div>}
        {r.approver_label && <div><span className="text-muted">{tr("Decided by")}:</span> {tr(r.approver_label)}</div>}
        {r.warehouse_name && <div><span className="text-muted">{r.kind === "transfer" ? tr("From") : tr("Store")}:</span> {r.warehouse_name}</div>}
        {r.to_warehouse_name && <div><span className="text-muted">{tr("To")}:</span> {r.to_warehouse_name}</div>}</div>
      {r.justification && <div className="text-sm rounded-lg bg-surface2 p-2.5">{r.justification}</div>}
      {r.decision_note && <div className="text-sm rounded-lg border border-line p-2.5"><span className="text-muted">{tr("Decision note")}:</span> {r.decision_note}</div>}
      {(r.lines || []).length > 0 && <Table head={[tr("Item"), tr("Qty"), tr("Done"), tr("Est. price")]} plain>
        {r.lines.map((l: any) => <tr key={l.id}><Td>{l.description}</Td><Td right>{Number(l.qty)} {l.unit}</Td><Td right>{Number(l.fulfilled_qty)}</Td><Td right>{Number(l.est_price) ? money(l.est_price) : "—"}</Td></tr>)}</Table>}
      {links.length > 0 && <div><div className="text-sm font-medium mb-1">{tr("What was done")}</div>
        <div className="flex flex-wrap gap-2">{links.map((x: any) => <Badge key={x.id} tone="blue">{pretty(x.kind)} {x.ref_no}</Badge>)}</div></div>}
      <div><div className="text-sm font-medium mb-1">{tr("Photos and documents")}</div><Attachments target="reqs.Request" id={r.id} /></div>
      <div><div className="text-sm font-medium mb-1">{tr("Timeline")}</div>
        <ol className="space-y-1 text-sm border-l border-line pl-3">{(r.events || []).map((e: any) => (<li key={e.id}><span className="text-muted text-xs">{fmtDate((e.at || "").slice(0, 10))} {(e.at || "").slice(11, 16)}</span> · <b>{tr(pretty(e.action))}</b> {e.by_name && <span className="text-muted">{e.by_name}</span>}{e.note ? ` — ${e.note}` : ""}</li>))}</ol></div>
      <ErrorBox msg={err} />
      {(r.can_decide || openFor || draft || r.status === "fulfilled") && <div className="border-t border-line pt-3 space-y-2">
        {(r.can_decide || (openFor && ["service", "custom", "payment", "asset"].includes(r.kind))) && <Input label={r.can_decide ? "Note (needed to reject or return)" : "What was done"} value={note} onChange={(e: any) => setNote(e.target.value)} />}
        <div className="flex flex-wrap gap-2">
          {draft && mine && <><Button onClick={onEdit} variant="ghost">{tr("Edit")}</Button><Button onClick={() => act(() => call("submit"))}>{tr("Send for approval")}</Button></>}
          {r.can_decide && <><Button onClick={() => act(() => call("approve", { note }))}>{tr("Approve")}</Button><Button variant="ghost" onClick={() => act(() => call("return", { note }))}>{tr("Return for changes")}</Button>
            <Button variant="ghost" onClick={() => act(() => call("reject", { note }))}>{tr("Reject")}</Button></>}
          {openFor && (r.kind === "purchase" || r.kind === "asset") && <div className="flex gap-2 items-end">
            <Select label="Supplier" value={sup} onChange={(e: any) => setSup(e.target.value)}><option value="">—</option>{(suppliers.data || []).map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</Select>
            <Button onClick={() => call("make-po", { supplier: sup })}>{tr("Make purchase order")}</Button></div>}
          {openFor && r.kind === "material" && <Button onClick={() => call("issue")}>{tr("Issue from store")}</Button>}
          {openFor && r.kind === "transfer" && <Button onClick={() => call("transfer")}>{tr("Transfer now")}</Button>}
          {openFor && r.kind === "service" && <Button onClick={() => call("work-order")}>{tr("Create work order")}</Button>}
          {openFor && ["custom", "payment", "asset"].includes(r.kind) && <Button variant="ghost" onClick={() => call("fulfil", { note })}>{tr("Mark as done")}</Button>}
          {(openFor || r.status === "fulfilled") && <Button variant="ghost" onClick={() => call("close")}>{tr("Close")}</Button>}
          {!["fulfilled", "closed", "cancelled", "rejected"].includes(r.status) && mine && links.length === 0 && <Button variant="ghost" onClick={() => call("cancel")}>{tr("Cancel request")}</Button>}
        </div></div>}
    </div></Modal>);
}

/* ---------- R4: low-stock proposals ---------- */
function LowStock({ onDone }: { onDone: (r: any) => void }) {
  const p = useLoad(() => api("/reqs/requests/proposals/"), []);
  const [qty, setQty] = useState<Record<number, string>>({}); const [sel, setSel] = useState<Record<number, boolean>>({});
  const rows = p.data || [];
  const chosen = useMemo(() => rows.filter((x: any) => sel[x.item] !== false), [rows, sel]);
  return (<Card><div className="p-3 text-sm text-muted">{tr("Items at or below their reorder level. Choose what to buy and send it as one purchase request.")}</div>
    <ErrorBox msg={p.error} />
    <Table name="lowstock" plain head={["", tr("Item"), tr("On hand"), tr("Reorder level"), tr("Order qty")]} empty={tr("Nothing is below its reorder level.")}>
      {rows.map((x: any) => (<tr key={x.item}><Td><input type="checkbox" checked={sel[x.item] !== false} onChange={(e) => setSel({ ...sel, [x.item]: e.target.checked })} /></Td>
        <Td>{x.code} · {x.name}</Td><Td right>{Number(x.on_hand)} {x.uom}</Td><Td right>{Number(x.reorder_level)}</Td>
        <Td right><input className="tv-mini-select w-24 text-right" type="number" min="0" value={qty[x.item] ?? x.suggested} onChange={(e) => setQty({ ...qty, [x.item]: e.target.value })} /></Td></tr>))}</Table>
    {rows.length > 0 && <div className="p-3 flex justify-end"><Button onClick={() => act(async () => onDone(await api("/reqs/requests/from-low-stock/", { method: "POST", body: { items: chosen.map((x: any) => ({ item: x.item, qty: qty[x.item] ?? x.suggested })), submit: true } })))}>{tr("Create purchase request")} ({chosen.length})</Button></div>}
  </Card>);
}
