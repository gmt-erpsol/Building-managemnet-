import { useState } from "react";
import { LogOut } from "lucide-react";
import { api, money } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, FormModal, Modal, STATUS_TONE, Stat, Table, Tabs, Td, pretty, useLoad, fmtDate } from "../ui";
import { tr } from "../i18n";

function Folio({ id, onClose }: { id: number; onClose: () => void }) {
  const f = useLoad(() => api(`/portal/folio/${id}/`), [id]); const d = f.data;
  return <Modal title={tr("Your bill")} onClose={onClose} wide><ErrorBox msg={f.error} />{d && <>
    <div className="grid grid-cols-2 gap-3 mb-3"><Stat label={tr("Charges (incl. tax)")} value={money(d.charges_total)} /><Stat label={tr("Balance due")} value={money(d.balance_due)} /></div>
    <Table head={[tr("Date"), tr("Charge"), tr("Total")]}>{d.charges.map((c: any) => <tr key={c.id}><Td className="num">{fmtDate(c.date)}</Td><Td>{tr(c.description)}</Td><Td right>{money(c.total)}</Td></tr>)}</Table></>}</Modal>;
}

export default function PortalApp() {
  const { user, logout } = useApp();
  const me = useLoad(() => api("/portal/me/"), []);
  const isTenant = me.data?.kind === "tenant";
  const [tab, setTab] = useState(""); const tabKey = tab || (isTenant ? "inv" : "stays");
  const inv = useLoad(() => (isTenant ? api("/portal/invoices/") : Promise.resolve([])), [isTenant]);
  const st = useLoad(() => (isTenant ? api("/portal/statement/") : Promise.resolve(null)), [isTenant]);
  const leases = useLoad(() => (isTenant ? api("/portal/leases/") : Promise.resolve([])), [isTenant]);
  const reqs = useLoad(() => (isTenant ? api("/portal/requests/") : Promise.resolve([])), [isTenant]);
  const stays = useLoad(() => (!isTenant && me.data ? api("/portal/stays/") : Promise.resolve([])), [isTenant, me.data]);
  const [form, setForm] = useState(false); const [folio, setFolio] = useState<number | null>(null); const [chg, setChg] = useState(true);
  return (
    <div className="min-h-full bg-bg text-fg">
      <header className="flex items-center justify-between px-5 h-14 border-b border-line bg-surface">
        <div className="font-bold tracking-wide">{tr("TRIPLE VOX")}{" "}<span className="text-muted font-normal text-sm ml-2">{me.data?.kind === "guest" ? tr("Guest portal") : tr("Tenant portal")}</span></div>
        <div className="flex items-center gap-3 text-sm"><span className="text-muted">{me.data?.name || user?.username}</span><Button small variant="ghost" onClick={logout}><LogOut size={14} />{tr("Sign out")}</Button></div></header>
      <main className="max-w-5xl mx-auto p-5">
        <ErrorBox msg={me.error} />
        {me.data?.must_change_password && <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-3 mb-4 text-sm flex items-center justify-between gap-3"><span>{tr("You are using a temporary password. Please choose your own.")}</span><Button small onClick={() => setChg(true)}>{tr("Change password")}</Button></div>}
        {me.data?.must_change_password && chg && <FormModal title={tr("Choose your own password")} onClose={() => { setChg(false); me.reload(); }} fields={[
          { k: "current", label: tr("Temporary password"), type: "password", required: true }, { k: "next", label: tr("New password"), type: "password", required: true }, { k: "again", label: tr("New password again"), type: "password", required: true }]}
          onSubmit={async (v) => { if (v.next !== v.again) throw new Error(tr("The two new passwords are different.")); await api("/me/change-password/", { method: "POST", body: { current: v.current, new: v.next } }); }} />}
        {isTenant && <>
          <div className="grid grid-cols-2 gap-3 mb-4"><Stat label={tr("Balance you owe")} value={money(st.data?.closing_balance || 0)} /><Stat label={tr("Open invoices")} value={String(inv.data?.filter((i: any) => ["issued", "partially_paid", "overdue"].includes(i.status)).length || 0)} /></div>
          <Tabs tabs={[["inv", "Invoices"], ["stmt", "Statement"], ["lease", "My leases"], ["req", "Maintenance requests"]]} value={tabKey} onChange={setTab} />
          {tabKey === "inv" && <Card><Table head={[tr("Number"), tr("Issued"), tr("Due"), tr("Total"), tr("Paid"), tr("Status")]} empty={!inv.data?.length ? tr("No invoices") : ""}>{inv.data?.map((i: any) => <tr key={i.id}><Td className="num">{tr(i.number)}</Td><Td className="num">{fmtDate(i.issue_date)}</Td><Td className="num">{fmtDate(i.due_date)}</Td><Td right>{money(i.total)}</Td><Td right>{money(i.amount_paid)}</Td><Td><Badge tone={STATUS_TONE[i.status]}>{pretty(i.status)}</Badge></Td></tr>)}</Table></Card>}
          {tabKey === "stmt" && <Card><Table head={[tr("Date"), tr("Document"), tr("Debit"), tr("Credit"), tr("Balance")]} empty={!st.data?.rows?.length ? tr("Nothing yet") : ""}>{st.data?.rows?.map((r: any, i: number) => <tr key={i}><Td className="num">{fmtDate(r.date)}</Td><Td>{tr(r.type)} {tr(r.ref)}<span className="text-muted"> {tr(r.memo)}</span></Td><Td right>{Number(r.debit) ? money(r.debit) : ""}</Td><Td right>{Number(r.credit) ? money(r.credit) : ""}</Td><Td right>{money(r.balance)}</Td></tr>)}</Table></Card>}
          {tabKey === "lease" && <Card><Table head={[tr("Lease"), tr("Unit"), tr("Start"), tr("End"), tr("Status")]} empty={!leases.data?.length ? tr("No leases") : ""}>{leases.data?.map((l: any) => <tr key={l.id}><Td className="num">{tr(l.contract_no)}</Td><Td>{tr(l.unit_code)}</Td><Td className="num">{fmtDate(l.start_date)}</Td><Td className="num">{fmtDate(l.end_date)}</Td><Td><Badge tone={STATUS_TONE[l.status]}>{pretty(l.status)}</Badge></Td></tr>)}</Table></Card>}
          {tabKey === "req" && <><div className="mb-3"><Button onClick={() => setForm(true)}>{tr("Report a problem")}</Button></div><Card><Table head={[tr("Number"), tr("Problem"), tr("Priority"), tr("Status")]} empty={!reqs.data?.length ? tr("No requests") : ""}>{reqs.data?.map((r: any) => <tr key={r.id}><Td className="num">{tr(r.number)}</Td><Td>{tr(r.title)}</Td><Td>{pretty(r.priority)}</Td><Td><Badge tone={STATUS_TONE[r.status]}>{pretty(r.status)}</Badge></Td></tr>)}</Table></Card></>}
          {form && <FormModal title={tr("Report a problem")} onClose={() => setForm(false)} fields={[
            { k: "unit", label: tr("Your unit"), type: "select", required: true, options: leases.data?.filter((l: any) => l.status === "active").map((l: any) => [String(l.unit), l.unit_code]) },
            { k: "title", label: tr("What is wrong?"), required: true }, { k: "description", label: tr("Details"), type: "textarea" }]}
            onSubmit={async (v) => { await api("/portal/requests/", { method: "POST", body: { ...v, unit: Number(v.unit) } }); reqs.reload(); }} />}
        </>}
        {me.data && !isTenant && <><h2 className="font-semibold mb-3">{tr("My stays")}</h2><Card><Table head={[tr("Reservation"), "Check-in", "Check-out", tr("Status"), ""]} empty={!stays.data?.length ? tr("No stays") : ""}>
          {stays.data?.map((s: any) => <tr key={s.id}><Td className="num">{tr(s.number)}</Td><Td className="num">{fmtDate(s.check_in)}</Td><Td className="num">{fmtDate(s.check_out)}</Td><Td><Badge tone={STATUS_TONE[s.status]}>{pretty(s.status)}</Badge></Td><Td><Button small variant="ghost" onClick={() => setFolio(s.id)}>{tr("View bill")}</Button></Td></tr>)}</Table></Card>
          {folio && <Folio id={folio} onClose={() => setFolio(null)} />}</>}
      </main>
    </div>
  );
}
