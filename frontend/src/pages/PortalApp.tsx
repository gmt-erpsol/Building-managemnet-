import { useState } from "react";
import { ArrowLeft, ClipboardList, CreditCard, FileText, HandCoins, LogOut, Receipt, ScrollText, Sparkles, Store, UtensilsCrossed, Wrench } from "lucide-react";
import { api, money, upload } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, FormModal, Modal, STATUS_TONE, Stat, Table, Td, pretty, toast, today, useLoad, fmtDate } from "../ui";
import { tr } from "../i18n";

function Folio({ id, onClose }: { id: number; onClose: () => void }) {
  const f = useLoad(() => api(`/portal/folio/${id}/`), [id]); const d = f.data;
  return <Modal title={tr("Your bill")} onClose={onClose} wide><ErrorBox msg={f.error} />{d && <>
    <div className="grid grid-cols-2 gap-3 mb-3"><Stat label={tr("Charges (incl. tax)")} value={money(d.charges_total)} /><Stat label={tr("Balance due")} value={money(d.balance_due)} /></div>
    <Table head={[tr("Date"), tr("Charge"), tr("Total")]}>{d.charges.map((c: any) => <tr key={c.id}><Td className="num">{fmtDate(c.date)}</Td><Td>{tr(c.description)}</Td><Td right>{money(c.total)}</Td></tr>)}</Table></>}</Modal>;
}

/** Photos or a payment slip: choose files, they are sent right after the request is made. */
async function sendFiles(target: string, id: number, files: FileList | null) {
  for (const f of Array.from(files || [])) { const fd = new FormData(); fd.append("target", target); fd.append("id", String(id)); fd.append("file", f); fd.append("title", f.name); await upload("/portal/files/", fd); }
}
const FileBox = ({ label, onChange }: { label: string; onChange: (f: FileList | null) => void }) => (<label className="block text-sm"><span className="fld-label">{tr(label)}</span>
  <input type="file" multiple accept="image/*,application/pdf" onChange={(e) => onChange(e.target.files)} className="tv-mini-select w-full mt-1" /></label>);

/** A big tappable tile on the home screen. */
function Tile({ icon: Icon, label, hint, onClick, tone }: { icon: any; label: string; hint?: string; onClick: () => void; tone?: string }) {
  return (<button onClick={onClick} className="tv-card border border-line rounded-2xl p-3.5 text-left hover-lift min-h-[88px] flex flex-col gap-1.5">
    <span className={`w-9 h-9 rounded-xl grid place-items-center ${tone || "bg-primary/10 text-primary"}`}><Icon size={18} /></span>
    <span className="font-medium text-sm leading-tight">{tr(label)}</span>{hint && <span className="text-[11px] text-muted leading-tight">{tr(hint)}</span>}</button>);
}

const REQ_TONE: Record<string, string> = { submitted: "amber", approved: "blue", partly: "blue", fulfilled: "green", rejected: "red", returned: "amber", closed: "gray", cancelled: "gray", draft: "gray" };

/** Tenant and guest portal: card based and made for a phone. The home screen shows what matters; each tile opens one simple screen. */
export default function PortalApp() {
  const { user, logout } = useApp();
  const me = useLoad(() => api("/portal/me/"), []);
  const isTenant = me.data?.kind === "tenant";
  const home = useLoad(() => (me.data ? api("/portal/home/") : Promise.resolve(null)), [me.data?.kind]);
  const [view, setView] = useState("home"); const [chg, setChg] = useState(true); const [folio, setFolio] = useState<number | null>(null);
  const h = home.data;
  const back = () => { setView("home"); home.reload(); };
  return (
    <div className="min-h-full bg-bg text-fg pf-form">
      <header className="flex items-center justify-between px-4 sm:px-5 h-14 border-b border-line bg-surface sticky top-0 z-10">
        <div className="font-bold tracking-wide">{tr("TRIPLE VOX")}{" "}<span className="text-muted font-normal text-sm ml-2 hidden sm:inline">{me.data?.kind === "guest" ? tr("Guest portal") : tr("Tenant portal")}</span></div>
        <div className="flex items-center gap-3 text-sm"><span className="text-muted hidden sm:inline">{me.data?.name || user?.username}</span><Button small variant="ghost" onClick={logout}><LogOut size={14} />{tr("Sign out")}</Button></div></header>
      <main className="max-w-3xl mx-auto p-4 sm:p-5 space-y-4">
        <ErrorBox msg={me.error || home.error} />
        {me.data?.must_change_password && <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-3 mb-4 text-sm flex items-center justify-between gap-3"><span>{tr("You are using a temporary password. Please choose your own.")}</span><Button small onClick={() => setChg(true)}>{tr("Change password")}</Button></div>}
        {me.data?.must_change_password && chg && <FormModal title={tr("Choose your own password")} onClose={() => { setChg(false); me.reload(); }} fields={[
          { k: "current", label: tr("Temporary password"), type: "password", required: true }, { k: "next", label: tr("New password"), type: "password", required: true }, { k: "again", label: tr("New password again"), type: "password", required: true }]}
          onSubmit={async (v) => { if (v.next !== v.again) throw new Error(tr("The two new passwords are different.")); await api("/me/change-password/", { method: "POST", body: { current: v.current, new: v.next } }); }} />}
        {view !== "home" && <button onClick={back} className="inline-flex items-center gap-1.5 text-sm text-primary"><ArrowLeft size={16} />{tr("Back")}</button>}
        {view === "home" && h && (isTenant ? <TenantHome h={h} name={me.data?.name} go={setView} /> : <GuestHome h={h} name={me.data?.name} go={setView} openFolio={setFolio} />)}
        {view === "invoices" && <Invoices />}
        {view === "statement" && <Statement />}
        {view === "lease" && <Leases onAsk={() => setView("renewal")} />}
        {view === "problem" && <Problem />}
        {view === "renewal" && <Ask kinds={[["renewal", "I want to renew my lease"], ["notice", "I want to give notice to leave"]]} title="Lease renewal or notice" leases onDone={back} />}
        {view === "paid" && <Ask kinds={[["payment", "I have paid"]]} title="Tell us you paid" payment onDone={back} />}
        {view === "housekeeping" && <Ask kinds={[["housekeeping", "Housekeeping (cleaning, towels, supplies)"], ["other", "Something else"]]} title="Request" onDone={back} />}
        {view === "order" && <Order onDone={back} />}
        {view === "sales" && <Sales />}
        {view === "requests" && <MyRequests />}
        {folio && <Folio id={folio} onClose={() => setFolio(null)} />}
      </main>
    </div>
  );
}

function PayTo({ list }: { list: any[] }) {
  if (!list?.length) return null;
  return (<Card className="p-4"><div className="text-xs uppercase tracking-wide text-muted mb-2">{tr("How to pay")}</div>
    <div className="space-y-2">{list.map((b, i) => (<div key={i} className="flex items-center justify-between gap-3 text-sm"><div><div className="font-medium">{b.bank || b.name}</div><div className="text-xs text-muted">{b.name}</div></div>
      <button className="num font-semibold tracking-wide px-2 py-1 rounded-lg bg-surface2" onClick={() => { navigator.clipboard?.writeText(b.number); toast(tr("Copied"), "success"); }}>{b.number}</button></div>))}</div></Card>);
}

function TenantHome({ h, name, go }: { h: any; name: string; go: (v: string) => void }) {
  const lease = (h.leases || [])[0];
  return (<>
    <div><h1 className="text-xl font-semibold">{tr("Hello")}, {name}</h1><p className="text-sm text-muted">{tr("Here is where things stand.")}</p></div>
    <Card className="p-5"><div className="text-xs uppercase tracking-wide text-muted">{tr("Balance you owe")}</div>
      <div className="text-3xl font-semibold num mt-1">{money(h.balance)}</div>
      <div className="mt-2 flex flex-wrap gap-2 text-xs">{h.overdue > 0 && <Badge tone="red">{h.overdue} {tr("overdue")}</Badge>}{h.open_invoices > 0 && <Badge tone="amber">{h.open_invoices} {tr("open invoices")}</Badge>}{!h.open_invoices && <Badge tone="green">{tr("All paid")}</Badge>}</div>
      {h.next_due && <div className="mt-3 text-sm">{tr("Next payment")}: <b className="num">{money(h.next_due.amount)}</b> {tr("by")} <b>{fmtDate(h.next_due.due_date)}</b> <span className="text-muted">({h.next_due.number})</span></div>}</Card>
    <PayTo list={h.pay_to} />
    {lease && lease.days_left <= 90 && <Card className="p-4 border-warn/50"><div className="text-sm"><b>{tr("Your lease ends")} {fmtDate(lease.end_date)}</b> ({Math.max(0, lease.days_left)} {tr("days")}). <button className="text-primary underline" onClick={() => go("renewal")}>{tr("Ask to renew")}</button></div></Card>}
    <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
      <Tile icon={Receipt} label="Invoices" hint="See and download" onClick={() => go("invoices")} />
      <Tile icon={HandCoins} label="I have paid" hint="Tell us about your payment" onClick={() => go("paid")} />
      <Tile icon={ScrollText} label="Statement" hint="Everything on your account" onClick={() => go("statement")} />
      <Tile icon={FileText} label="My lease" hint="Dates, rent, renew or leave" onClick={() => go("lease")} />
      <Tile icon={Wrench} label="Report a problem" hint="Repairs and maintenance" onClick={() => go("problem")} tone="bg-warn/15 text-warn" />
      <Tile icon={ClipboardList} label="My requests" hint="Follow what you asked" onClick={() => go("requests")} />
      {(h.outlets || []).length > 0 && <Tile icon={Store} label="My shop sales" hint="Declare sales, see rent" onClick={() => go("sales")} />}</div></>);
}

function GuestHome({ h, name, go, openFolio }: { h: any; name: string; go: (v: string) => void; openFolio: (id: number) => void }) {
  const s = h.stay;
  return (<>
    <div><h1 className="text-xl font-semibold">{tr("Welcome")}, {name}</h1></div>
    {s ? <Card className="p-5"><div className="flex items-center justify-between"><div className="text-xs uppercase tracking-wide text-muted">{tr("Your stay")}</div><Badge tone={STATUS_TONE[s.status]}>{pretty(s.status)}</Badge></div>
      <div className="mt-1 flex items-baseline gap-3"><span className="text-2xl font-semibold">{s.room ? `${tr("Room")} ${s.room}` : s.number}</span></div>
      <div className="text-sm text-muted mt-1">{fmtDate(s.check_in)} → {fmtDate(s.check_out)}</div>
      <div className="mt-3 flex items-center justify-between"><div className="text-sm">{tr("Bill so far")}: <b className="num">{money(h.balance)}</b></div><Button small variant="ghost" onClick={() => openFolio(s.id)}>{tr("See my bill")}</Button></div></Card>
      : <Card className="p-5 text-sm text-muted">{tr("You have no stay at the moment.")}</Card>}
    <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
      {h.menu && <Tile icon={UtensilsCrossed} label="Order food & drinks" hint="Charged to your room" onClick={() => go("order")} />}
      {s && <Tile icon={Sparkles} label="Housekeeping" hint="Cleaning, towels, supplies" onClick={() => go("housekeeping")} />}
      {s && <Tile icon={CreditCard} label="My bill" hint="Charges and balance" onClick={() => openFolio(s.id)} />}
      <Tile icon={ClipboardList} label="My requests" hint="Follow what you asked" onClick={() => go("requests")} /></div>
    <PayTo list={h.pay_to} /></>);
}

function Invoices() {
  const inv = useLoad(() => api("/portal/invoices/"), []);
  return (<Card><div className="p-3 font-medium">{tr("Invoices")}</div><Table head={[tr("Number"), tr("Issued"), tr("Due"), tr("Total"), tr("Paid"), tr("Status")]} empty={!inv.data?.length ? tr("No invoices") : ""}>
    {inv.data?.map((i: any) => <tr key={i.id}><Td className="num">{tr(i.number)}</Td><Td className="num">{fmtDate(i.issue_date)}</Td><Td className="num">{fmtDate(i.due_date)}</Td><Td right>{money(i.total)}</Td><Td right>{money(i.amount_paid)}</Td><Td><Badge tone={STATUS_TONE[i.status]}>{pretty(i.status)}</Badge></Td></tr>)}</Table></Card>);
}

function Statement() {
  const st = useLoad(() => api("/portal/statement/"), []);
  return (<Card><div className="p-3 font-medium">{tr("Statement")}</div><Table head={[tr("Date"), tr("Document"), tr("Debit"), tr("Credit"), tr("Balance")]} empty={!st.data?.rows?.length ? tr("Nothing yet") : ""}>
    {st.data?.rows?.map((r: any, i: number) => <tr key={i}><Td className="num">{fmtDate(r.date)}</Td><Td>{tr(r.type)} {tr(r.ref)}<span className="text-muted"> {tr(r.memo)}</span></Td><Td right>{Number(r.debit) ? money(r.debit) : ""}</Td><Td right>{Number(r.credit) ? money(r.credit) : ""}</Td><Td right>{money(r.balance)}</Td></tr>)}</Table></Card>);
}

function Leases({ onAsk }: { onAsk: () => void }) {
  const l = useLoad(() => api("/portal/leases/"), []);
  return (<div className="space-y-3">{(l.data || []).map((x: any) => (<Card key={x.id} className="p-4 space-y-1 text-sm"><div className="flex justify-between"><b>{tr(x.contract_no)} · {tr(x.unit_code)}</b><Badge tone={STATUS_TONE[x.status]}>{pretty(x.status)}</Badge></div>
    <div className="text-muted">{fmtDate(x.start_date)} → {fmtDate(x.end_date)}</div><div>{tr("Rent")}: <b className="num">{money(x.monthly_rent)}</b> · {tr("Service charge")}: <b className="num">{money(x.service_charge)}</b></div></Card>))}
    {!l.data?.length && <Card className="p-4 text-sm text-muted">{tr("No leases")}</Card>}<Button onClick={onAsk}>{tr("Renew or give notice")}</Button></div>);
}

function Problem() {
  const [files, setFiles] = useState<FileList | null>(null); const [v, setV] = useState<any>({ unit: "", title: "", description: "" }); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const leases = useLoad(() => api("/portal/leases/"), []); const reqs = useLoad(() => api("/portal/requests/"), []);
  const act1 = (leases.data || []).filter((l: any) => l.status === "active");
  return (<div className="space-y-3"><Card className="p-4 space-y-3"><div className="font-medium">{tr("Report a problem")}</div>
    <label className="block text-sm"><span className="fld-label">{tr("Your unit")}</span><select className="tv-mini-select w-full mt-1" value={v.unit} onChange={(e) => setV({ ...v, unit: e.target.value })}><option value="">—</option>{act1.map((l: any) => <option key={l.id} value={l.unit}>{l.unit_code}</option>)}</select></label>
    <label className="block text-sm"><span className="fld-label">{tr("What is wrong?")}</span><input className="tv-mini-select w-full mt-1" value={v.title} onChange={(e) => setV({ ...v, title: e.target.value })} /></label>
    <label className="block text-sm"><span className="fld-label">{tr("Details")}</span><textarea rows={3} className="tv-mini-select w-full mt-1" value={v.description} onChange={(e) => setV({ ...v, description: e.target.value })} /></label>
    <FileBox label="Photos (optional)" onChange={setFiles} /><ErrorBox msg={err} />
    <Button disabled={busy} onClick={async () => { setBusy(true); setErr(""); try { const wo = await api("/portal/requests/", { method: "POST", body: { ...v, unit: Number(v.unit) } }); await sendFiles("maintenance.WorkOrder", wo.id, files); setV({ unit: "", title: "", description: "" }); setFiles(null); reqs.reload(); toast(tr("Sent. We will look at it."), "success"); } catch (e: any) { setErr(e.message); } finally { setBusy(false); } }}>{tr("Send")}</Button></Card>
    <Card><div className="p-3 font-medium">{tr("Maintenance requests")}</div><Table head={[tr("Number"), tr("Problem"), tr("Priority"), tr("Status")]} empty={!reqs.data?.length ? tr("No requests") : ""}>
      {reqs.data?.map((r: any) => <tr key={r.id}><Td className="num">{tr(r.number)}</Td><Td>{tr(r.title)}</Td><Td>{pretty(r.priority)}</Td><Td><Badge tone={STATUS_TONE[r.status]}>{pretty(r.status)}</Badge></Td></tr>)}</Table></Card></div>);
}

/** Renewal / notice / payment notice / housekeeping / other: all go to staff through the Requests engine. */
function Ask({ kinds, title, leases, payment, onDone }: { kinds: [string, string][]; title: string; leases?: boolean; payment?: boolean; onDone: () => void }) {
  const l = useLoad(() => (leases ? api("/portal/leases/") : Promise.resolve([])), []); const inv = useLoad(() => (payment ? api("/portal/invoices/") : Promise.resolve([])), []);
  const [v, setV] = useState<any>({ type: kinds[0][0], message: "", lease: "", invoice: "", amount: "", reference: "" }); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false); const [files, setFiles] = useState<FileList | null>(null);
  const set = (k: string, x: any) => setV((o: any) => ({ ...o, [k]: x }));
  return (<Card className="p-4 space-y-3"><div className="font-medium">{tr(title)}</div>
    {kinds.length > 1 && <div className="flex flex-wrap gap-2">{kinds.map(([k, label]) => <button key={k} onClick={() => set("type", k)} className={`px-3 py-2 rounded-xl border text-sm ${v.type === k ? "border-primary bg-primary/10" : "border-line"}`}>{tr(label)}</button>)}</div>}
    {leases && <label className="block text-sm"><span className="fld-label">{tr("Which lease?")}</span><select className="tv-mini-select w-full mt-1" value={v.lease} onChange={(e) => set("lease", e.target.value)}><option value="">—</option>{(l.data || []).filter((x: any) => x.status === "active").map((x: any) => <option key={x.id} value={x.id}>{x.contract_no} · {x.unit_code}</option>)}</select></label>}
    {payment && <><label className="block text-sm"><span className="fld-label">{tr("Invoice")}</span><select className="tv-mini-select w-full mt-1" value={v.invoice} onChange={(e) => set("invoice", e.target.value)}><option value="">—</option>{(inv.data || []).filter((x: any) => x.status !== "paid").map((x: any) => <option key={x.id} value={x.number}>{x.number} · {money(x.total - x.amount_paid)}</option>)}</select></label>
      <div className="grid grid-cols-2 gap-3"><label className="text-sm block"><span className="fld-label">{tr("Amount paid")}</span><input type="number" className="tv-mini-select w-full mt-1" value={v.amount} onChange={(e) => set("amount", e.target.value)} /></label>
        <label className="text-sm block"><span className="fld-label">{tr("Bank or receipt reference")}</span><input className="tv-mini-select w-full mt-1" value={v.reference} onChange={(e) => set("reference", e.target.value)} /></label></div></>}
    <label className="block text-sm"><span className="fld-label">{tr(payment ? "Note (date, bank, anything we should know)" : "Tell us more")}</span><textarea rows={3} className="tv-mini-select w-full mt-1" value={v.message} onChange={(e) => set("message", e.target.value)} /></label>
    <FileBox label={payment ? "Photo or PDF of your payment slip" : "Photos (optional)"} onChange={setFiles} />
    <ErrorBox msg={err} />
    <Button disabled={busy} onClick={async () => { setBusy(true); setErr(""); try { const made = await api("/portal/service-requests/", { method: "POST", body: { ...v, lease: v.lease ? Number(v.lease) : null, message: v.message || (payment ? "Payment made" : "") } }); await sendFiles("reqs.Request", made.id, files); toast(tr("Sent. We will answer you here."), "success"); onDone(); } catch (e: any) { setErr(e.message); } finally { setBusy(false); } }}>{tr("Send")}</Button>
  </Card>);
}

function MyRequests() {
  const q = useLoad(() => api("/portal/service-requests/"), []);
  return (<div className="space-y-2">{(q.data || []).map((r: any) => (<Card key={r.id} className="p-3 text-sm"><div className="flex justify-between gap-2"><b>{r.title}</b><Badge tone={REQ_TONE[r.status]}>{tr(r.status_label)}</Badge></div>
    <div className="text-xs text-muted">{r.number} · {fmtDate((r.created_at || "").slice(0, 10))}</div>{r.note && <div className="mt-1">{r.note}</div>}</Card>))}
    {!q.data?.length && <Card className="p-4 text-sm text-muted">{tr("Nothing yet.")}</Card>}</div>);
}

/** Guest: pick from the cafe and restaurant menus; the order goes to the kitchen and is charged to the room. */
function Order({ onDone }: { onDone: () => void }) {
  const m = useLoad(() => api("/portal/menu/"), []); const [oid, setOid] = useState(""); const [qty, setQty] = useState<Record<number, number>>({}); const [note, setNote] = useState(""); const [err, setErr] = useState("");
  const outs = m.data?.outlets || []; const cur = outs.find((o: any) => String(o.id) === oid) || outs[0];
  const lines = cur ? cur.items.filter((i: any) => qty[i.id] > 0) : []; const total = lines.reduce((s: number, i: any) => s + qty[i.id] * Number(i.price), 0);
  return (<div className="space-y-3"><ErrorBox msg={m.error} />
    {outs.length > 1 && <div className="flex gap-2 flex-wrap">{outs.map((o: any) => <button key={o.id} onClick={() => { setOid(String(o.id)); setQty({}); }} className={`px-3 py-2 rounded-xl border text-sm ${cur?.id === o.id ? "border-primary bg-primary/10" : "border-line"}`}>{o.name}</button>)}</div>}
    {!cur && <Card className="p-4 text-sm text-muted">{tr("Nothing to order right now.")}</Card>}
    {cur && <Card className="divide-y divide-line">{cur.items.map((i: any) => (<div key={i.id} className="p-3 flex items-center gap-3"><div className="flex-1"><div className="font-medium text-sm">{i.name}</div>{i.description && <div className="text-xs text-muted">{i.description}</div>}<div className="text-sm num mt-0.5">{money(i.price)}</div></div>
      <div className="flex items-center gap-2"><button className="w-9 h-9 rounded-full border border-line text-lg" onClick={() => setQty({ ...qty, [i.id]: Math.max(0, (qty[i.id] || 0) - 1) })}>−</button><span className="w-5 text-center num">{qty[i.id] || 0}</span>
        <button className="w-9 h-9 rounded-full border border-line text-lg" onClick={() => setQty({ ...qty, [i.id]: (qty[i.id] || 0) + 1 })}>+</button></div></div>))}</Card>}
    {cur && <><input className="tv-mini-select w-full" placeholder={tr("Note for the kitchen (optional)")} value={note} onChange={(e) => setNote(e.target.value)} /><ErrorBox msg={err} />
      <Button disabled={!lines.length} onClick={async () => { try { const r = await api("/portal/menu/", { method: "POST", body: { outlet: cur.id, note, lines: lines.map((i: any) => ({ item: i.id, qty: qty[i.id] })) } }); toast(`${tr("Order sent")} ${r.number}`, "success"); onDone(); } catch (e: any) { setErr(e.message); } }}>{tr("Order")} · {money(total)}</Button>
      <p className="text-[11px] text-muted">{tr("Charged to your room bill when served.")}</p></>}
    {(m.data?.orders || []).length > 0 && <Card className="p-3 text-sm space-y-1"><div className="font-medium">{tr("Your orders")}</div>{m.data.orders.map((o: any) => <div key={o.number} className="flex justify-between"><span>{o.number} · {o.outlet}</span><span><Badge tone={o.status === "paid" ? "green" : "amber"}>{o.status === "paid" ? tr("Served") : tr("In progress")}</Badge></span></div>)}</Card>}</div>);
}

/** Tenant-run cafe or shop: declare sales for a period; the rent that follows from the lease agreement is shown at once. */
function Sales() {
  const q = useLoad(() => api("/portal/sales/"), []); const [form, setForm] = useState<any>(null);
  return (<div className="space-y-3"><ErrorBox msg={q.error} />{(q.data || []).map((o: any) => (<Card key={o.id} className="p-4 space-y-2"><div className="flex justify-between items-center"><b>{o.name}</b><Button small onClick={() => setForm({ outlet: String(o.id), period_start: today().slice(0, 8) + "01", period_end: today() })}>{tr("Declare sales")}</Button></div>
    <div className="text-xs text-muted">{tr("Your agreement")}: {tr(pretty(o.rent_model || "fixed"))}{Number(o.percent_rate) > 0 ? ` · ${Number(o.percent_rate)}%` : ""} · {tr("report")} {tr(o.reporting)}{o.licence_expiry ? ` · ${tr("licence valid to")} ${fmtDate(o.licence_expiry)}` : ""}</div>
    <Table plain head={[tr("Period"), tr("Sales"), tr("Rent due"), tr("Status")]}>{o.declarations.map((d: any) => <tr key={d.id}><Td className="num">{fmtDate(d.period_start)} – {fmtDate(d.period_end)}</Td><Td right>{money(d.gross_sales)}</Td><Td right>{money(d.rent_due)}</Td><Td><Badge tone={d.status === "accepted" ? "green" : d.status === "disputed" ? "red" : "amber"}>{tr(pretty(d.status))}</Badge></Td></tr>)}</Table></Card>))}
    {form && <FormModal title={tr("Declare sales")} initial={form} onClose={() => setForm(null)} fields={[{ k: "period_start", label: tr("First day"), type: "date", required: true }, { k: "period_end", label: tr("Last day"), type: "date", required: true },
      { k: "gross_sales", label: tr("Total sales for the period"), type: "number", step: "0.01", required: true }, { k: "note", label: tr("Note") }]}
      onSubmit={async (v) => { const r = await api("/portal/sales/", { method: "POST", body: { ...v, outlet: Number(form.outlet) } }); q.reload(); toast(`${tr("Rent for this period")}: ${money(r.rent_due)}`, "success"); }} />}</div>);
}
