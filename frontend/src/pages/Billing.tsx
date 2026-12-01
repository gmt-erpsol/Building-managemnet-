import { useState } from "react";
import { Download, Play, Plus } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, Field, FormModal, Modal, PageHeader, STATUS_TONE, Stat, Table, Td, Tabs, ExportButtons, downloadCsv, pretty, today, useLoad, fmtDate, useQuickNew } from "../ui";

const METHODS: [string, string][] = [["cash", "Cash"], ["bank_transfer", "Bank transfer"], ["cheque", "Cheque"], ["pos", "POS"], ["telebirr", "Telebirr"], ["other", "Other"]];

export function Invoices() {
  const { t } = useApp();
  const [status, setStatus] = useState(""); const [q, setQ] = useState("");
  const list = useLoad(() => fetchAll(`/billing/invoices/?search=${encodeURIComponent(q)}${status ? "&status=" + status : ""}`), [q, status]);
  const [run, setRun] = useState(false); const [view, setView] = useState<any>(null); const [cn, setCn] = useState<any>(null); const [pay, setPay] = useState<any>(null);
  const [msg, setMsg] = useState("");
  return (
    <div>
      <PageHeader title={t("nav.invoices")}>
        <input placeholder="Search number, tenant…" value={q} onChange={(e) => setQ(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm w-52" />
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm">
          <option value="">All</option><option value="open">Open</option><option value="paid">Paid</option></select>
        <ExportButtons kind="invoices" />
        <Button onClick={() => setRun(true)}><Play size={15} />Run billing</Button>
      </PageHeader>
      {msg && <div className="mb-3 text-sm rounded-lg bg-success/10 text-success px-3 py-2 border border-success/30">{msg}</div>}
      <ErrorBox msg={list.error} />
      <Card><Table head={["Number", "Tenant", "Issued", "Due", "Total", "Paid", "Balance", "Status", ""]} empty={!list.loading && !list.data?.length ? "No invoices yet. Click “Run billing” to bill active leases." : ""}>
        {list.data?.map((i: any) => (<tr key={i.id} className="hover:bg-surface2/60">
          <Td className="num font-medium"><button className="text-primary hover:underline" onClick={() => setView(i)}>{i.number}</button>{i.kind === "credit_note" && <span className="ml-1.5"><Badge tone="amber">Credit note</Badge></span>}</Td>
          <Td>{i.tenant_name}</Td><Td className="num">{fmtDate(i.issue_date)}</Td><Td className="num">{fmtDate(i.due_date)}</Td>
          <Td right>{money(i.total)}</Td><Td right>{money(i.amount_paid)}</Td><Td right className={Number(i.balance) > 0 ? "text-warning" : ""}>{money(i.balance)}</Td>
          <Td><Badge tone={STATUS_TONE[i.status]}>{pretty(i.status)}</Badge></Td>
          <Td>{i.kind === "invoice" && Number(i.balance) > 0 && <Button small onClick={() => setPay(i)}>Receive payment</Button>}</Td></tr>))}
      </Table></Card>
      {run && <FormModal title="Run billing" onClose={() => setRun(false)}
        fields={[{ k: "as_of", label: "Bill everything due up to", type: "date", def: today(), hint: "Safe to run again — periods already billed are skipped." }]}
        onSubmit={async (v) => { const r = await api("/billing/run/", { method: "POST", body: v }); setMsg(`${r.created} invoice(s) created.`); list.reload(); }} />}
      {view && <Modal title={`${view.number} · ${view.tenant_name}`} onClose={() => setView(null)} wide>
        <Table head={["Description", "Amount", "Tax %", "Tax"]}>
          {view.lines.map((l: any) => <tr key={l.id}><Td>{l.description}</Td><Td right>{money(l.amount)}</Td><Td right>{l.tax_percent}</Td><Td right>{money(l.tax_amount)}</Td></tr>)}
          <tr className="font-semibold"><Td>Subtotal / tax</Td><Td right>{money(view.subtotal)}</Td><Td right></Td><Td right>{money(view.tax_amount)}</Td></tr>
          <tr className="font-semibold"><Td colSpan={3}>Invoice total</Td><Td right>{money(view.total)}</Td></tr>
        </Table>
        <div className="flex justify-between items-center mt-3 text-sm"><span className="text-muted">Paid {money(view.amount_paid)} · Balance {money(view.balance)}</span>
          <div className="flex gap-2"><Button small variant="ghost" onClick={() => window.print()}>Print</Button>
            {view.kind === "invoice" && Number(view.balance) > 0 && <Button small onClick={() => { setPay(view); setView(null); }}>Receive payment</Button>}
            {view.kind === "invoice" && <Button small variant="ghost" onClick={() => { setCn(view); setView(null); }}>Issue credit note</Button>}</div></div>
      </Modal>}
      {pay && <FormModal title={`Receive payment · ${pay.number} · ${pay.tenant_name}`} onClose={() => setPay(null)}
        fields={[{ k: "amount", label: `Total settled (invoice balance ${money(pay.balance)})`, type: "number", step: "0.01", required: true, def: pay.balance, hint: "Cash received plus any tax withheld. Paying less leaves the rest of the invoice open." },
          { k: "withheld", label: "Tax withheld by the tenant", type: "number", step: "0.01", def: 0 },
          { k: "method", label: "Method", type: "select", options: METHODS, def: "cash" }, { k: "date", label: "Date", type: "date", def: today() },
          { k: "reference", label: "Reference (bank slip, Telebirr ID…)" }]}
        onSubmit={async (v) => { await api("/billing/payments/", { method: "POST", body: { ...v, tenant: pay.tenant, invoice: pay.id, purpose: "rent" } }); setMsg(`Payment received against ${pay.number}.`); list.reload(); }} />}
      {cn && <FormModal title={`Credit note against ${cn.number}`} onClose={() => setCn(null)}
        fields={[{ k: "amount", label: "Credit amount (tax included)", type: "number", step: "0.01", required: true, def: cn.balance }, { k: "reason", label: "Reason", type: "textarea", required: true }, { k: "date", label: "Date", type: "date", def: today() }]}
        onSubmit={async (v) => { await api(`/billing/invoices/${cn.id}/credit-note/`, { method: "POST", body: v }); list.reload(); }} />}
    </div>
  );
}

export function Payments() {
  useQuickNew(() => setForm(true));
  const { t } = useApp();
  const [q, setQ] = useState("");
  const list = useLoad(() => fetchAll(`/billing/payments/?search=${encodeURIComponent(q)}`), [q]);
  const tenants = useLoad(() => fetchAll("/leasing/tenants/"), []);
  const [form, setForm] = useState(false);
  const wh = useLoad(() => api("/billing/tenant-withholding/"), [list.data]);
  const fields: Field[] = [
    { k: "tenant", label: "Tenant", type: "select", required: true, options: tenants.data?.map((x: any) => [String(x.id), x.display_name]) },
    { k: "purpose", label: "What is this payment for?", type: "select", options: [["rent", "Rent / invoices"], ["advance", "Advance rent (prepaid, applied to future invoices)"]], def: "rent" },
    { k: "amount", label: "Total settled (cash received + tax withheld)", type: "number", step: "0.01", required: true },
    { k: "withheld", label: "Tax withheld by the tenant (rent only)", type: "number", step: "0.01", def: 0, hint: "If your tenant pays the government part of the rent as withholding tax, enter it here. The cash you actually received is Total settled minus this amount. Keep the withholding receipt." },
    { k: "method", label: "Method", type: "select", options: METHODS, def: "cash" },
    { k: "date", label: "Date", type: "date", def: today() },
    { k: "reference", label: "Reference (bank slip, Telebirr ID…)", hint: "The same reference cannot be entered twice for one method." },
  ];
  return (
    <div>
      <PageHeader title={t("nav.payments")}>
        <input placeholder="Search receipt, reference…" value={q} onChange={(e) => setQ(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm w-52" />
        <Button onClick={() => setForm(true)}><Plus size={15} />Receive payment</Button>
      </PageHeader>
      <ErrorBox msg={list.error} />
      {wh.data && Number(wh.data.total_withheld) > 0 && <div className="grid grid-cols-2 gap-3 mb-3"><Stat label="Tax withheld by tenants (total)" value={money(wh.data.total_withheld)} /><Stat label="Prepaid tax still to claim (ledger 1150)" value={money(wh.data.balance)} tone="text-primary" /></div>}
      <Card><Table head={["Receipt", "Date", "Tenant", "Method", "Reference", "Purpose", "Amount", "Withheld", "Unapplied"]} empty={!list.loading && !list.data?.length ? t("common.none") : ""}>
        {list.data?.map((p: any) => (<tr key={p.id} className="hover:bg-surface2/60">
          <Td className="num font-medium">{p.number}</Td><Td className="num">{fmtDate(p.date)}</Td><Td>{p.tenant_name}</Td><Td>{pretty(p.method)}</Td>
          <Td>{p.reference || "—"}</Td><Td><Badge tone={p.purpose === "deposit" ? "blue" : "gray"}>{pretty(p.purpose)}</Badge></Td>
          <Td right>{money(p.amount)}</Td><Td right>{Number(p.withheld) ? money(p.withheld) : "—"}</Td><Td right className={Number(p.unallocated) > 0 ? "text-warning" : "text-muted"}>{money(p.unallocated)}</Td></tr>))}
      </Table></Card>
      {form && <FormModal title="Receive payment" fields={fields} onClose={() => setForm(false)}
        onSubmit={async (v) => { await api("/billing/payments/", { method: "POST", body: { ...v, tenant: Number(v.tenant) } }); list.reload(); }} />}
    </div>
  );
}

export function Receivables() {
  const { t } = useApp();
  const [tab, setTab] = useState("aging"); const [asOf, setAsOf] = useState(today());
  const [tenant, setTenant] = useState("");
  const tenants = useLoad(() => fetchAll("/leasing/tenants/"), []);
  const aging = useLoad(() => api(`/billing/aging/?as_of=${asOf}`), [asOf]);
  const stmt = useLoad(() => (tenant ? api(`/billing/statement/?tenant=${tenant}`) : Promise.resolve(null)), [tenant]);
  const B = ["current", "1_30", "31_60", "61_90", "over_90"], BL = ["Not yet due", "1–30 days", "31–60 days", "61–90 days", "Over 90"];
  const a = aging.data;
  return (
    <div>
      <PageHeader title={t("nav.receivables")} />
      <Tabs tabs={[["aging", "Aging (who owes what)"], ["statement", "Tenant statement"]]} value={tab} onChange={setTab} />
      {tab === "aging" && <>
        <div className="flex items-center gap-2 mb-3 text-sm text-muted">As of <input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} className="rounded-lg bg-surface2 border border-line px-2 py-1 text-fg" />
          {a && <Button small variant="ghost" onClick={() => downloadCsv("aging.csv", [["Tenant", ...BL, "Total"], ...a.rows.map((r: any) => [r.tenant, ...B.map((b) => r[b]), r.total])])}><Download size={13} />CSV</Button>}<ExportButtons kind="receivable-aging" params={{ as_of: asOf }} /></div>
        <ErrorBox msg={aging.error} />
        {a && <>
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-3 mb-4">{B.map((b, i) => <Stat key={b} label={BL[i]} value={money(a.totals[b])} tone={i > 1 ? "text-danger" : i === 1 ? "text-warning" : ""} />)}</div>
          <Card><Table head={["Tenant", ...BL, "Total"]} empty={!a.rows.length ? "Nothing outstanding 🎉" : ""}>
            {a.rows.map((r: any) => <tr key={r.tenant_id} className="hover:bg-surface2/60"><Td className="font-medium"><button className="text-primary hover:underline" onClick={() => { setTenant(String(r.tenant_id)); setTab("statement"); }}>{r.tenant}</button></Td>
              {B.map((b) => <Td key={b} right className={Number(r[b]) ? "" : "text-muted"}>{money(r[b])}</Td>)}<Td right className="font-semibold">{money(r.total)}</Td></tr>)}
          </Table></Card></>}
      </>}
      {tab === "statement" && <>
        <div className="mb-3"><select value={tenant} onChange={(e) => setTenant(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm min-w-64">
          <option value="">Choose a tenant…</option>{tenants.data?.map((x: any) => <option key={x.id} value={x.id}>{x.display_name}</option>)}</select></div>
        <ErrorBox msg={stmt.error} />
        {stmt.data && <Card><div className="p-4 flex justify-between items-center border-b border-line"><div><div className="font-semibold">{stmt.data.tenant}</div><div className="text-xs text-muted">Statement of account</div></div>
          <div className="text-right"><div className="text-xs text-muted">Balance due</div><div className="text-xl font-semibold num">{money(stmt.data.closing_balance)}</div></div></div>
          <Table head={["Date", "Type", "Reference", "Note", "Charges", "Payments", "Balance"]} empty={!stmt.data.rows.length ? "No activity" : ""}>
            {stmt.data.rows.map((r: any, i: number) => <tr key={i}><Td className="num">{fmtDate(r.date)}</Td><Td>{r.type}</Td><Td className="num">{r.ref}</Td><Td className="text-muted">{r.memo}</Td>
              <Td right>{Number(r.debit) ? money(r.debit) : ""}</Td><Td right>{Number(r.credit) ? money(r.credit) : ""}</Td><Td right className="font-medium">{money(r.balance)}</Td></tr>)}
          </Table>
          <div className="p-3 border-t border-line text-right"><Button small variant="ghost" onClick={() => window.print()}>Print statement</Button> <ExportButtons kind="tenant-statement" params={{ tenant }} /></div></Card>}
      </>}
    </div>
  );
}
