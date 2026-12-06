import { useEffect, useMemo, useState } from "react";
import { Minus, Plus, Printer, Utensils, WifiOff } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { Badge, Button, Card, ErrorBox, Input, Modal, Select, act, pretty, toast, useLoad } from "../ui";
import { tr } from "../i18n";

/* ---------- receipts: printed on a 80 mm roll through the browser; the first print is the original, later ones say COPY ---------- */
export function printReceipt(r: any) {
  const m = (v: any) => Number(v ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const esc = (x: any) => String(x ?? "").replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" } as any)[c]);
  const rows = (r.lines || []).map((l: any) => `<tr><td>${esc(l.qty)} x ${esc(l.name)}</td><td class="r">${m(l.total)}</td></tr>`).join("");
  const pay = (r.payments || []).map((p: any) => `<tr><td>${esc(p.method)}</td><td class="r">${m(p.amount)}</td></tr>`).join("");
  const html = `<html><head><meta charset="utf-8"><title>${esc(r.receipt_no || r.order)}</title><style>
    @page{size:80mm auto;margin:3mm}body{font:12px/1.35 monospace;width:74mm;margin:0}h1{font-size:15px;text-align:center;margin:0}.c{text-align:center}.r{text-align:right}
    table{width:100%;border-collapse:collapse}hr{border:0;border-top:1px dashed #000;margin:5px 0}.big{font-size:14px;font-weight:bold}.copy{border:1px solid #000;text-align:center;padding:2px;margin:4px 0;font-weight:bold}</style></head><body>
    <h1>${esc(r.company)}</h1><div class="c">${esc(r.outlet)}${r.tin ? `<br>TIN ${esc(r.tin)}` : ""}</div>
    ${r.copy ? `<div class="copy">COPY ${esc(r.copies)}</div>` : ""}${r.pending ? `<div class="copy">OFFLINE - NOT YET SYNCED</div>` : ""}<hr>
    <div>${tr("Receipt")}: ${esc(r.receipt_no || "—")}<br>${tr("Order")}: ${esc(r.order || "")}${r.table ? ` · ${tr("Table")} ${esc(r.table)}` : ""}<br>${esc(String(r.date || "").replace("T", " ").slice(0, 16))}</div><hr>
    <table>${rows}</table><hr><table>
    <tr><td>${tr("Subtotal")}</td><td class="r">${m(r.subtotal)}</td></tr>
    ${Number(r.service_charge) ? `<tr><td>${tr("Service charge")}</td><td class="r">${m(r.service_charge)}</td></tr>` : ""}
    ${Number(r.discount) ? `<tr><td>${tr("Discount")}</td><td class="r">-${m(r.discount)}</td></tr>` : ""}
    <tr class="big"><td>${tr("Total")}</td><td class="r">${m(r.total)}</td></tr>
    ${r.tax !== undefined && Number(r.tax) ? `<tr><td>${tr("of which VAT")} ${r.tax_rate ? Number(r.tax_rate) + "%" : ""}</td><td class="r">${m(r.tax)}</td></tr>` : ""}</table><hr>
    <table>${pay}</table>${Number(r.tip) ? `<div>${tr("Tip")}: ${m(r.tip)}</div>` : ""}
    ${r.fiscal_ref ? `<hr><div class="c">${tr("Fiscal receipt no.")}: <b>${esc(r.fiscal_ref)}</b></div>` : ""}<hr><div class="c">${tr("Thank you")}</div></body></html>`;
  const f = document.createElement("iframe"); f.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0";
  document.body.appendChild(f); const d = f.contentWindow!.document; d.open(); d.write(html); d.close();
  setTimeout(() => { f.contentWindow!.focus(); f.contentWindow!.print(); setTimeout(() => f.remove(), 2000); }, 250);
}

/* ---------- offline till: menu and tables are remembered on this device; orders taken without a connection wait here and are sent when it returns ---------- */
const qKey = (id: number) => `tv_pos_queue_${id}`; const cKey = (id: number) => `tv_pos_cache_${id}`;
const readJson = (k: string, d: any) => { try { return JSON.parse(localStorage.getItem(k) || "") ?? d; } catch { return d; } };
const uid = () => (crypto as any)?.randomUUID ? (crypto as any).randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
const isNet = (e: any) => !e?.status;        // no HTTP status = the request never reached the server

function useOnline() {
  const [on, setOn] = useState(navigator.onLine);
  useEffect(() => { const a = () => setOn(true), b = () => setOn(false); window.addEventListener("online", a); window.addEventListener("offline", b); return () => { window.removeEventListener("online", a); window.removeEventListener("offline", b); }; }, []);
  return on;
}

const LINE_TONE: Record<string, string> = { new: "gray", sent: "amber", preparing: "blue", ready: "green", served: "gray", void: "red" };

/** Touch point of sale: pick a table (or takeaway / room), tap items, send to the kitchen, take payment. */
export function Pos({ outlet }: { outlet: any }) {
  const tables = useLoad(() => fetchAll(`/fnb/tables/?outlet=${outlet.id}`), [outlet.id]);
  const cats = useLoad(() => fetchAll(`/fnb/categories/?outlet=${outlet.id}`), [outlet.id]);
  const menu = useLoad(() => fetchAll(`/fnb/menu/?outlet=${outlet.id}`), [outlet.id]);
  const open = useLoad(() => fetchAll(`/fnb/orders/?outlet=${outlet.id}&status=open`), [outlet.id]);
  const shift = useLoad(() => api(`/fnb/shifts/current/?outlet=${outlet.id}`), [outlet.id]);
  const stays = useLoad(() => outlet.operator_type === "owner" ? fetchAll("/hotel/reservations/?status=checked_in").catch(() => []) : Promise.resolve([]), [outlet.id]);
  const online = useOnline();
  const [queue, setQueue] = useState<any[]>(() => readJson(qKey(outlet.id), []));
  const saveQueue = (q: any[]) => { setQueue(q); localStorage.setItem(qKey(outlet.id), JSON.stringify(q)); };
  useEffect(() => { if (tables.data && cats.data && menu.data) localStorage.setItem(cKey(outlet.id), JSON.stringify({ tables: tables.data, cats: cats.data, menu: menu.data })); }, [tables.data, cats.data, menu.data]);  // eslint-disable-line
  const cache = useMemo(() => readJson(cKey(outlet.id), null), [outlet.id, online]);  // eslint-disable-line
  const [syncMsg, setSyncMsg] = useState("");
  const sync = async () => {
    try {
      const res = await api("/fnb/orders/sync/", { method: "POST", body: { outlet: outlet.id, orders: queue } });
      const okRefs = new Set(res.filter((r: any) => r.ok).map((r: any) => r.client_ref));
      const bad = res.filter((r: any) => !r.ok);
      saveQueue(queue.filter((q) => !okRefs.has(q.client_ref)));
      setSyncMsg(bad.length ? `${okRefs.size} ${tr("sent")}, ${bad.length} ${tr("need attention")}: ${bad.map((b: any) => b.error).join("; ")}` : `${okRefs.size} ${tr("orders sent to the server.")}`);
      open.reload(); shift.reload();
    } catch (e: any) { if (!isNet(e)) setSyncMsg(e.message); }
  };
  useEffect(() => { if (online && queue.length) sync(); }, [online]);  // eslint-disable-line
  const [cur, setCur] = useState<number | null>(null); const [cat, setCat] = useState<string>("");
  const [pay, setPay] = useState(false); const [start, setStart] = useState<any>(null); const [err, setErr] = useState("");
  const order = (open.data || []).find((o: any) => o.id === cur) || null;
  const items = (menu.data || []).filter((i: any) => i.available && (!cat || String(i.category) === cat));
  const byTable = (id: number) => (open.data || []).find((o: any) => o.table === id);
  const run = async (fn: () => Promise<any>) => { setErr(""); try { await fn(); await open.reload(); } catch (e: any) { setErr(e.message); } };
  const call = (path: string, body: any = {}) => run(() => api(`/fnb/orders/${cur}/${path}/`, { method: "POST", body }));
  const create = async (b: any) => { setErr(""); try { const o = await api("/fnb/orders/", { method: "POST", body: { outlet: outlet.id, ...b } }); await open.reload(); setCur(o.id); setStart(null); } catch (e: any) { setErr(e.message); } };
  const total = order ? Number(order.total) : 0;
  if (!online || (open.error && !open.data && cache)) return <OfflineTill outlet={outlet} cache={cache} queue={queue} saveQueue={saveQueue} />;
  return (<div className="space-y-3">
    {queue.length > 0 && <div className="rounded-lg bg-primary/10 border border-primary/30 text-sm px-3 py-2 flex items-center justify-between gap-2"><span>{queue.length} {tr("orders taken offline are waiting to be sent.")}</span><Button small onClick={sync}>{tr("Send now")}</Button></div>}
    {syncMsg && <div className="rounded-lg bg-surface2 text-sm px-3 py-2">{syncMsg}</div>}
    {!shift.loading && !shift.data && <div className="rounded-lg bg-warn/10 border border-warn/30 text-sm px-3 py-2">{tr("No shift is open. Open one under Shifts & cash so the drawer can be balanced at the end of the day.")}</div>}
    <ErrorBox msg={err || open.error} />
    <div className="grid lg:grid-cols-12 gap-3">
      <div className="lg:col-span-3 space-y-2">
        <div className="flex gap-2"><Button small onClick={() => setStart({ kind: "dine_in" })}><Plus size={13} />{tr("New order")}</Button><Button small variant="ghost" onClick={() => create({ kind: "takeaway" })}>{tr("Takeaway")}</Button></div>
        <div className="grid grid-cols-3 lg:grid-cols-2 gap-2">{(tables.data || []).filter((t: any) => t.is_active).map((t: any) => { const o = byTable(t.id); return (
          <button key={t.id} onClick={() => o ? setCur(o.id) : create({ kind: "dine_in", table: t.id })} className={`rounded-xl border p-2 text-left text-sm transition ${o ? (cur === o.id ? "border-primary bg-primary/15" : "border-warn/50 bg-warn/10") : "border-line hover:bg-surface2"}`}>
            <div className="font-semibold">{t.code}</div><div className="text-[11px] text-muted">{o ? `${money(o.total)}` : `${t.seats} ${tr("seats")}`}</div></button>); })}</div>
        {(open.data || []).filter((o: any) => !o.table).map((o: any) => (<button key={o.id} onClick={() => setCur(o.id)} className={`w-full rounded-xl border p-2 text-left text-sm ${cur === o.id ? "border-primary bg-primary/15" : "border-line"}`}>
          {o.number} · {tr(pretty(o.kind))}{o.room ? ` · ${o.room}` : ""} <span className="float-right num">{money(o.total)}</span></button>))}</div>
      <div className="lg:col-span-5 space-y-2">
        <div className="flex flex-wrap gap-1.5"><button onClick={() => setCat("")} className={`px-3 py-1.5 rounded-full text-sm border ${!cat ? "bg-primary text-white border-primary" : "border-line"}`}>{tr("All")}</button>
          {(cats.data || []).map((c: any) => <button key={c.id} onClick={() => setCat(String(c.id))} className={`px-3 py-1.5 rounded-full text-sm border ${cat === String(c.id) ? "bg-primary text-white border-primary" : "border-line"}`}>{c.name}</button>)}</div>
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">{items.map((i: any) => (
          <button key={i.id} disabled={!order} onClick={() => call("add", { item: i.id, qty: 1 })} className="rounded-xl border border-line p-3 text-left hover:bg-surface2 disabled:opacity-50 min-h-[72px]">
            <div className="font-medium text-sm leading-tight">{i.name}</div><div className="text-xs text-muted mt-1 num">{money(i.price)}</div></button>))}
          {!items.length && <div className="col-span-full text-sm text-muted py-6 text-center"><Utensils className="mx-auto mb-1" size={20} />{tr("No items on the menu yet. Add them under Menu.")}</div>}</div></div>
      <Card className="lg:col-span-4 p-3 space-y-2 self-start">
        {!order ? <div className="text-sm text-muted py-8 text-center">{tr("Pick a table or start a new order.")}</div> : (<>
          <div className="flex items-center justify-between"><div><b>{order.number}</b> <span className="text-xs text-muted">{order.table_code ? `${tr("Table")} ${order.table_code}` : tr(pretty(order.kind))}{order.room ? ` · ${order.room} ${order.guest_name}` : ""}</span></div>
            {order.source === "guest" && <Badge tone="blue">{tr("Guest order")}</Badge>}</div>
          <div className="divide-y divide-line">{order.lines.filter((l: any) => l.status !== "void").map((l: any) => (<div key={l.id} className="py-1.5 flex items-center gap-2 text-sm">
            <div className="flex-1 min-w-0"><div className="truncate">{l.qty} × {l.name}</div><Badge tone={LINE_TONE[l.status]}>{tr(pretty(l.status))}</Badge></div>
            <span className="num">{money(l.qty * l.price)}</span>
            <button className="p-1 rounded hover:bg-surface2" aria-label={tr("Remove")} onClick={() => { const reason = l.status === "new" ? "" : (window.prompt(tr("Why is this item cancelled?")) || ""); if (l.status === "new" || reason) call("void-line", { line: l.id, reason }); }}><Minus size={14} /></button></div>))}</div>
          <div className="text-sm space-y-0.5 pt-1 border-t border-line">
            <div className="flex justify-between"><span className="text-muted">{tr("Subtotal")}</span><span className="num">{money(order.subtotal)}</span></div>
            {Number(order.service_charge) > 0 && <div className="flex justify-between"><span className="text-muted">{tr("Service charge")}</span><span className="num">{money(order.service_charge)}</span></div>}
            {Number(order.discount) > 0 && <div className="flex justify-between"><span className="text-muted">{tr("Discount")}</span><span className="num">−{money(order.discount)}</span></div>}
            <div className="flex justify-between text-base font-semibold"><span>{tr("Total")}</span><span className="num">{money(total)}</span></div></div>
          <div className="grid grid-cols-2 gap-2">
            <Button variant="ghost" onClick={() => act(() => call("send").then(() => toast(tr("Sent to the kitchen."), "success")))}>{tr("Send to kitchen")}</Button>
            <Button disabled={!order.lines.some((l: any) => l.status !== "void")} onClick={() => setPay(true)}>{tr("Pay")} {money(total)}</Button>
            <Button small variant="ghost" onClick={() => { const a = window.prompt(tr("Discount amount")); if (!a) return; const r = window.prompt(tr("Reason for the discount")) || ""; call("discount", { amount: a, reason: r }); }}>{tr("Discount")}</Button>
            <Button small variant="ghost" onClick={() => { const r = window.prompt(tr("Why is the whole order cancelled?")); if (r) call("void", { reason: r }).then(() => setCur(null)); }}>{tr("Cancel order")}</Button></div></>)}</Card></div>
    {start && <Modal title={tr("New order")} onClose={() => setStart(null)}><div className="space-y-3">
      <Select label="Order type" value={start.kind} onChange={(e: any) => setStart({ ...start, kind: e.target.value })}><option value="dine_in">{tr("Dine in")}</option><option value="takeaway">{tr("Takeaway")}</option>{outlet.operator_type === "owner" && <option value="room">{tr("Room (charge to the guest's bill)")}</option>}</Select>
      {start.kind === "dine_in" && <Select label="Table" value={start.table || ""} onChange={(e: any) => setStart({ ...start, table: e.target.value })}><option value="">—</option>{(tables.data || []).filter((t: any) => t.is_active && !byTable(t.id)).map((t: any) => <option key={t.id} value={t.id}>{t.code}</option>)}</Select>}
      {start.kind === "room" && <Select label="Guest" value={start.reservation || ""} onChange={(e: any) => setStart({ ...start, reservation: e.target.value })}><option value="">—</option>{(stays.data || []).map((r: any) => <option key={r.id} value={r.id}>{r.number} · {r.guest_name || r.guest}</option>)}</Select>}
      <div className="flex justify-end"><Button onClick={() => create({ kind: start.kind, table: start.table ? Number(start.table) : null, reservation: start.reservation ? Number(start.reservation) : null })}>{tr("Start")}</Button></div></div></Modal>}
    {pay && order && <PayModal order={order} fiscal={outlet.fiscal_mode === "manual"} onClose={() => setPay(false)} onPaid={async (r: any) => { setPay(false); setCur(null); await open.reload(); toast(tr("Paid."), "success"); try { printReceipt(await api(`/fnb/orders/${r.id}/receipt/`, { method: "POST" })); } catch { /* printing is optional */ } if (r.stock_short?.length) toast(`${tr("Stock was short for")}: ${r.stock_short.join(", ")}`, "info"); }} />}
  </div>);
}

function PayModal({ order, fiscal, onClose, onPaid }: { order: any; fiscal?: boolean; onClose: () => void; onPaid: (r: any) => void }) {
  const total = Number(order.total);
  const [rows, setRows] = useState<any[]>([{ method: "cash", amount: String(total) }]); const [tip, setTip] = useState("0"); const [fref, setFref] = useState(""); const [err, setErr] = useState("");
  const sum = rows.reduce((s, r) => s + Number(r.amount || 0), 0);
  const methods: [string, string][] = [["cash", "Cash"], ["card", "Card"], ["mobile", "Mobile money"], ...(order.reservation ? [["room", "Room charge"] as [string, string]] : [])];
  return (<Modal title={`${tr("Pay")} ${order.number}`} onClose={onClose}><div className="space-y-3">
    <div className="text-2xl font-semibold num text-center">{money(total)}</div>
    {rows.map((r, i) => (<div key={i} className="grid grid-cols-12 gap-2 items-end">
      <div className="col-span-5"><Select label={i === 0 ? "Method" : ""} value={r.method} onChange={(e: any) => setRows(rows.map((x, j) => j === i ? { ...x, method: e.target.value } : x))}>{methods.map(([v, l]) => <option key={v} value={v}>{tr(l)}</option>)}</Select></div>
      <div className="col-span-5"><Input label={i === 0 ? "Amount" : ""} type="number" min="0" step="0.01" value={r.amount} onChange={(e: any) => setRows(rows.map((x, j) => j === i ? { ...x, amount: e.target.value } : x))} /></div>
      <div className="col-span-2">{rows.length > 1 && <Button small variant="ghost" onClick={() => setRows(rows.filter((_, j) => j !== i))}>×</Button>}</div></div>))}
    <div className="flex justify-between text-sm"><Button small variant="ghost" onClick={() => setRows([...rows, { method: "card", amount: String(Math.max(0, total - sum).toFixed(2)) }])}>{tr("Split payment")}</Button>
      <span className={Math.abs(sum - total) < 0.005 ? "text-ok" : "text-danger"}>{tr("Entered")} <b className="num">{money(sum)}</b></span></div>
    <Input label="Tip (not part of the sale)" type="number" min="0" step="0.01" value={tip} onChange={(e: any) => setTip(e.target.value)} />
    {fiscal && <Input label="Fiscal machine receipt number" value={fref} onChange={(e: any) => setFref(e.target.value)} required />}
    <ErrorBox msg={err} />
    <div className="flex justify-end gap-2"><Button variant="ghost" onClick={onClose}>{tr("Back")}</Button>
      <Button onClick={async () => { try { onPaid(await api(`/fnb/orders/${order.id}/pay/`, { method: "POST", body: { tenders: rows, tip, fiscal_ref: fref } })); } catch (e: any) { setErr(e.message); } }}>{tr("Take payment")}</Button></div></div></Modal>);
}

/** Kitchen and bar screen: what has been sent and is not served yet, oldest first. Refreshes every few seconds. */
export function Kitchen({ outlet }: { outlet: any }) {
  const [station, setStation] = useState(""); const q = useLoad(() => api(`/fnb/orders/kitchen/?outlet=${outlet.id}${station ? `&station=${station}` : ""}`), [outlet.id, station]);
  useEffect(() => { const t = setInterval(() => q.reload(), 8000); return () => clearInterval(t); }, [outlet.id, station]);  // eslint-disable-line
  const mins = (s: string) => Math.max(0, Math.round((Date.now() - new Date(s).getTime()) / 60000));
  const set = (id: number, line: number, status: string) => act(() => api(`/fnb/orders/${id}/line-status/`, { method: "POST", body: { line, status } }), q.reload);
  return (<div className="space-y-3">
    <div className="flex gap-1.5">{[["", "All"], ["kitchen", "Kitchen"], ["bar", "Bar"]].map(([v, l]) => <button key={v} onClick={() => setStation(v)} className={`px-3 py-1.5 rounded-full text-sm border ${station === v ? "bg-primary text-white border-primary" : "border-line"}`}>{tr(l)}</button>)}</div>
    <ErrorBox msg={q.error} />
    {(q.data || []).length === 0 && <Card><div className="p-8 text-center text-sm text-muted">{tr("Nothing waiting.")}</div></Card>}
    <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-3">{(q.data || []).map((o: any) => { const m = mins(o.since); return (
      <Card key={o.id} className={`p-3 space-y-2 ${m >= 15 ? "border-danger" : m >= 8 ? "border-warn" : ""}`}>
        <div className="flex justify-between"><b>{o.table ? `${tr("Table")} ${o.table}` : tr(pretty(o.kind))}</b><span className="text-xs text-muted">{o.number} · {m} {tr("min")}</span></div>
        {o.lines.map((l: any) => (<div key={l.id} className="flex items-center gap-2 text-sm"><div className="flex-1"><b>{l.qty}×</b> {l.name}{l.note && <div className="text-xs text-muted">{l.note}</div>}</div>
          <Badge tone={LINE_TONE[l.status]}>{tr(pretty(l.status))}</Badge>
          {l.status === "sent" && <Button small onClick={() => set(o.id, l.id, "preparing")}>{tr("Start")}</Button>}
          {l.status === "preparing" && <Button small onClick={() => set(o.id, l.id, "ready")}>{tr("Ready")}</Button>}
          {l.status === "ready" && <Button small variant="ghost" onClick={() => set(o.id, l.id, "served")}>{tr("Served")}</Button>}</div>))}</Card>); })}</div></div>);
}


/** No connection: take orders from the remembered menu, take payment, print a slip; everything is sent when the connection is back. */
function OfflineTill({ outlet, cache, queue, saveQueue }: { outlet: any; cache: any; queue: any[]; saveQueue: (q: any[]) => void }) {
  const [cart, setCart] = useState<Record<number, number>>({}); const [table, setTable] = useState(""); const [kind, setKind] = useState("dine_in"); const [pay, setPay] = useState(false);
  const [method, setMethod] = useState("cash"); const [fref, setFref] = useState(""); const [err, setErr] = useState("");
  if (!cache) return <Card><div className="p-6 text-sm text-muted"><WifiOff className="inline mr-1" size={16} />{tr("No connection, and this till has not loaded the menu yet. Connect once to remember the menu.")}</div></Card>;
  const items = (cache.menu || []).filter((i: any) => i.available);
  const lines = items.filter((i: any) => cart[i.id] > 0);
  const sub = lines.reduce((s: number, i: any) => s + cart[i.id] * Number(i.price), 0);
  const total = Math.round((sub + sub * Number(outlet.service_charge_pct || 0) / 100) * 100) / 100;
  const done = () => {
    if (outlet.fiscal_mode === "manual" && !fref.trim()) { setErr(tr("Type the receipt number printed by the fiscal machine.")); return; }
    const tcode = (cache.tables || []).find((t: any) => String(t.id) === table)?.code || "";
    const o = { client_ref: uid(), kind, table: table ? Number(table) : null, table_code: tcode, paid_at: new Date().toISOString(), fiscal_ref: fref,
      lines: lines.map((i: any) => ({ item: i.id, qty: cart[i.id] })), tenders: [{ method, amount: total }] };
    saveQueue([...queue, o]);
    printReceipt({ company: outlet.name, outlet: outlet.name, order: o.client_ref.slice(0, 8), table: tcode, date: o.paid_at, pending: true, fiscal_ref: fref,
      lines: lines.map((i: any) => ({ name: i.name, qty: cart[i.id], total: cart[i.id] * Number(i.price) })), subtotal: sub, total, payments: [{ method, amount: total }] });
    setCart({}); setPay(false); setFref(""); setErr(""); toast(tr("Saved on this device. It will be sent when the connection returns."), "success");
  };
  return (<div className="space-y-3">
    <div className="rounded-lg bg-warn/10 border border-warn/30 text-sm px-3 py-2 flex items-center gap-2"><WifiOff size={16} />{tr("Offline till: orders are saved on this device and sent later.")} {queue.length > 0 && <b>{queue.length} {tr("waiting")}</b>}</div>
    <div className="grid lg:grid-cols-3 gap-3"><div className="lg:col-span-2 grid grid-cols-2 sm:grid-cols-3 gap-2">{items.map((i: any) => (
      <button key={i.id} onClick={() => setCart({ ...cart, [i.id]: (cart[i.id] || 0) + 1 })} className="rounded-xl border border-line p-3 text-left hover:bg-surface2 min-h-[72px]"><div className="font-medium text-sm">{i.name}</div><div className="text-xs text-muted num">{money(i.price)}</div></button>))}</div>
      <Card className="p-3 space-y-2 self-start">
        <Select label="Order type" value={kind} onChange={(e: any) => setKind(e.target.value)}><option value="dine_in">{tr("Dine in")}</option><option value="takeaway">{tr("Takeaway")}</option></Select>
        {kind === "dine_in" && <Select label="Table" value={table} onChange={(e: any) => setTable(e.target.value)}><option value="">—</option>{(cache.tables || []).map((t: any) => <option key={t.id} value={t.id}>{t.code}</option>)}</Select>}
        {lines.map((i: any) => <div key={i.id} className="flex items-center gap-2 text-sm"><span className="flex-1">{cart[i.id]} × {i.name}</span><span className="num">{money(cart[i.id] * Number(i.price))}</span>
          <button className="p-1" onClick={() => setCart({ ...cart, [i.id]: cart[i.id] - 1 })}><Minus size={14} /></button></div>)}
        <div className="flex justify-between font-semibold border-t border-line pt-2"><span>{tr("Total")}</span><span className="num">{money(total)}</span></div>
        <Button disabled={!lines.length} onClick={() => setPay(true)}>{tr("Take payment")}</Button></Card></div>
    {pay && <Modal title={tr("Take payment")} onClose={() => setPay(false)}><div className="space-y-3"><div className="text-2xl font-semibold num text-center">{money(total)}</div>
      <Select label="Method" value={method} onChange={(e: any) => setMethod(e.target.value)}><option value="cash">{tr("Cash")}</option><option value="card">{tr("Card")}</option><option value="mobile">{tr("Mobile money")}</option></Select>
      {outlet.fiscal_mode === "manual" && <Input label="Fiscal machine receipt number" value={fref} onChange={(e: any) => setFref(e.target.value)} required />}
      <ErrorBox msg={err} /><div className="flex justify-end"><Button onClick={done}><Printer size={14} /> {tr("Paid: save and print")}</Button></div></div></Modal>}
  </div>);
}
