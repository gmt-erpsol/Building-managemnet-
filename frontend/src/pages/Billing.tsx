import { useState } from "react";
import { Download, Play, Plus } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, Field, FormModal, Modal, PageHeader, STATUS_TONE, Stat, Table, Td, Tabs, ExportButtons, downloadCsv, pretty, today, useLoad, fmtDate, useQuickNew, useBanks, bankField } from "../ui";
import { DocOpen, Sub } from "../DocOpen";
import { tr } from "../i18n";

const METHODS: [string, string][] = [["cash", "Cash"], ["bank_transfer", "Bank transfer"], ["cheque", "Cheque"], ["pos", "POS"], ["telebirr", "Telebirr"], ["other", "Other"]];

export function Invoices() {
  const banks = useBanks();
  const { t } = useApp();
  const [status, setStatus] = useState(""); const [q, setQ] = useState("");
  const list = useLoad(() => fetchAll(`/billing/invoices/?search=${encodeURIComponent(q)}${status ? "&status=" + status : ""}`), [q, status]);
  const [run, setRun] = useState(false); const [view, setView] = useState<any>(null); const [cn, setCn] = useState<any>(null); const [pay, setPay] = useState<any>(null);
  const [msg, setMsg] = useState(""); const [edit, setEdit] = useState<any>(null); const [voidDoc, setVoidDoc] = useState<any>(null);
  return (
    <div>
      <PageHeader title={t("nav.invoices")}>
        <input placeholder={tr("Search number, tenant…")} value={q} onChange={(e) => setQ(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm w-52" />
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm">
          <option value="">{tr("All")}</option><option value="open">{tr("Open")}</option><option value="paid">{tr("Paid")}</option></select>
        <ExportButtons kind="invoices" />
        <Button onClick={() => setRun(true)}><Play size={15} />{tr("Run billing")}</Button>
      </PageHeader>
      {msg && <div className="mb-3 text-sm rounded-lg bg-success/10 text-success px-3 py-2 border border-success/30">{tr(msg)}</div>}
      <ErrorBox msg={list.error} />
      <Card><Table head={[tr("Number"), tr("Tenant"), tr("For"), tr("Issued"), tr("Due"), tr("Total"), tr("Paid"), tr("Balance"), tr("Status"), ""]} empty={!list.loading && !list.data?.length ? tr("No invoices yet. Click “Run billing” to bill active leases.") : ""}>
        {list.data?.map((i: any) => (<tr key={i.id} className="hover:bg-surface2/60">
          <Td className="num font-medium"><button className="text-primary hover:underline" onClick={() => setView(i)}>{tr(i.number)}</button>{i.kind === "credit_note" && <span className="ml-1.5"><Badge tone="amber">{tr("Credit note")}</Badge></span>}</Td>
          <Td>{tr(i.tenant_name)}</Td><Td className="text-xs max-w-[14rem]">{tr(i.summary) || "—"}{i.contract_no ? <div className="text-muted num">{i.contract_no}</div> : null}</Td><Td className="num">{fmtDate(i.issue_date)}</Td><Td className="num">{fmtDate(i.due_date)}</Td>
          <Td right>{money(i.total)}</Td><Td right>{money(i.amount_paid)}</Td><Td right className={Number(i.balance) > 0 ? "text-warning" : ""}>{money(i.balance)}</Td>
          <Td><Badge tone={STATUS_TONE[i.status]}>{pretty(i.status)}</Badge></Td>
          <Td><div className="flex gap-1.5 justify-end whitespace-nowrap"><Button small variant="ghost" onClick={() => setView(i)}>{tr("Open")}</Button><Button small variant="ghost" onClick={() => setEdit(i)}>{tr("Edit")}</Button>
            {i.kind === "invoice" && i.status === "open" && Number(i.amount_paid) === 0 && <Button small variant="ghost" onClick={() => setVoidDoc({ kind: "invoice", doc: i })}>{tr("Void")}</Button>}
            {i.kind === "invoice" && i.status === "open" && Number(i.balance) > 0 && <Button small onClick={() => setPay(i)}>{tr("Receive payment")}</Button>}</div></Td></tr>))}
      </Table></Card>
      {run && <FormModal title={tr("Run billing")} onClose={() => setRun(false)}
        fields={[{ k: "as_of", label: tr("Bill everything due up to"), type: "date", def: today(), hint: tr("Safe to run again — periods already billed are skipped.") }]}
        onSubmit={async (v) => { const r = await api("/billing/run/", { method: "POST", body: v }); setMsg(tr("{0} invoice(s) created.", r.created)); list.reload(); }} />}
      {view && <DocOpen title={`${view.kind === "credit_note" ? tr("Credit note") : tr("Invoice")} ${view.number}`} onClose={() => setView(null)} docs={{ target: "billing.Invoice", id: view.id }} onEdit={() => { setEdit(view); setView(null); }}
        fields={[[tr("Tenant"), tr(view.tenant_name)], [tr("Contract"), view.contract_no], [tr("Issued"), fmtDate(view.issue_date)], [tr("Due"), fmtDate(view.due_date)],
          [tr("Status"), <Badge tone={STATUS_TONE[view.status]}>{pretty(view.status)}</Badge>], [tr("Credit note for"), view.original_number], [tr("Note"), tr(view.memo)]]}
        linesHead={[tr("Description"), tr("Amount"), tr("Tax %"), tr("Tax")]}
        lines={view.lines.map((l: any) => [tr(l.description), money(l.amount), String(Number(l.tax_percent)), money(l.tax_amount)])}
        totals={[[tr("Amount excl. VAT"), money(view.subtotal)], [tr("VAT"), money(view.tax_amount)], [tr("Invoice total"), money(view.total)], [tr("Paid"), money(view.amount_paid)], [tr("Balance"), money(view.balance)]]}>
        {view.kind === "invoice" && Number(view.balance) > 0 && banks.some((b: any) => b.show_on_invoices) && <><Sub>{tr("Pay to")}</Sub>
          <div className="text-sm grid gap-1 sm:grid-cols-2">{banks.filter((b: any) => b.show_on_invoices).map((b: any) => <div key={b.id} className="rounded-lg border border-line px-3 py-2"><b>{b.bank_name || b.name}</b>{b.bank_name && b.name !== b.bank_name ? <span className="text-muted"> · {b.name}</span> : null}<div className="num">{b.account_number || "—"}</div></div>)}</div></>}
        {view.settlements?.length > 0 && <><Sub>{tr("Payments and credits applied")}</Sub><div className="text-sm space-y-1">{view.settlements.map((x: any, k: number) =>
          <div key={k} className="flex justify-between gap-4"><span><b className="num">{x.number || tr("Applied")}</b> · {fmtDate(x.date)} · {tr(x.note) || pretty(x.type)}</span><span className="num">{money(x.amount)}</span></div>)}</div></>}
        <div className="flex flex-wrap gap-2 mt-4"><Button small variant="ghost" onClick={() => window.print()}>{tr("Print")}</Button>
          {view.kind === "invoice" && Number(view.balance) > 0 && <Button small onClick={() => { setPay(view); setView(null); }}>{tr("Receive payment")}</Button>}
          {view.kind === "invoice" && <Button small variant="ghost" onClick={() => { setCn(view); setView(null); }}>{tr("Issue credit note")}</Button>}
          <span className="text-xs text-muted self-center">{tr("Amounts of an issued invoice are in the books: you can change the due date and the note. To correct an amount, issue a credit note.")}</span></div>
      </DocOpen>}
      {voidDoc?.kind === "invoice" && <FormModal title={tr("Void invoice {0}", voidDoc.doc.number)} onClose={() => setVoidDoc(null)} initial={{ reason: "" }}
        fields={[{ k: "reason", label: tr("Why is this invoice being cancelled?"), required: true, hint: tr("The invoice journal is reversed and the rent period can be billed again. Only an invoice with no payments or credits can be voided.") }]}
        onSubmit={async (v) => { await api(`/billing/invoices/${voidDoc.doc.id}/void/`, { method: "POST", body: { reason: v.reason } }); list.reload(); }} />}
      {edit && <FormModal title={tr("Edit {0}", edit.number)} onClose={() => setEdit(null)} initial={{ due_date: edit.due_date, memo: edit.memo }}
        fields={[{ k: "due_date", label: tr("Due date"), type: "date" }, { k: "memo", label: tr("Note") }]}
        onSubmit={async (v) => { await api(`/billing/invoices/${edit.id}/`, { method: "PATCH", body: { due_date: v.due_date, memo: v.memo || "" } }); list.reload(); }} />}
      {pay && <FormModal title={tr("Receive payment · {0} · {1}", pay.number, pay.tenant_name)} onClose={() => setPay(null)}
        fields={[{ k: "amount", label: `Total settled (invoice balance ${money(pay.balance)})`, type: "number", step: "0.01", required: true, def: pay.balance, hint: tr("Cash received plus any tax withheld. Paying less leaves the rest of the invoice open.") },
          { k: "withheld", label: tr("Tax withheld by the tenant"), type: "number", step: "0.01", def: 0 },
          { k: "method", label: tr("Method"), type: "select", options: METHODS, def: "cash" }, bankField(banks), { k: "date", label: tr("Date"), type: "date", def: today() },
          { k: "reference", label: tr("Reference (bank slip, Telebirr ID…)") }]}
        onSubmit={async (v) => { await api("/billing/payments/", { method: "POST", body: { ...v, tenant: pay.tenant, invoice: pay.id, purpose: "rent" } }); setMsg(tr("Payment received against {0}.", pay.number)); list.reload(); }} />}
      {cn && <FormModal title={tr("Credit note against {0}", cn.number)} onClose={() => setCn(null)}
        fields={[{ k: "amount", label: tr("Credit amount (tax included)"), type: "number", step: "0.01", required: true, def: cn.balance }, { k: "reason", label: tr("Reason"), type: "textarea", required: true }, { k: "date", label: tr("Date"), type: "date", def: today() }]}
        onSubmit={async (v) => { await api(`/billing/invoices/${cn.id}/credit-note/`, { method: "POST", body: v }); list.reload(); }} />}
    </div>
  );
}

export function Payments() {
  const banks = useBanks();
  useQuickNew(() => setForm(true));
  const { t } = useApp();
  const [q, setQ] = useState("");
  const list = useLoad(() => fetchAll(`/billing/payments/?search=${encodeURIComponent(q)}`), [q]);
  const tenants = useLoad(() => fetchAll("/leasing/tenants/"), []);
  const [form, setForm] = useState(false); const [view, setView] = useState<any>(null); const [edit, setEdit] = useState<any>(null); const [voidDoc, setVoidDoc] = useState<any>(null);
  const wh = useLoad(() => api("/billing/tenant-withholding/"), [list.data]);
  const fields: Field[] = [
    { k: "tenant", label: tr("Tenant"), type: "select", required: true, options: tenants.data?.map((x: any) => [String(x.id), x.display_name]) },
    { k: "purpose", label: tr("What is this payment for?"), type: "select", options: [["rent", "Rent / invoices"], ["advance", "Advance rent (prepaid, applied to future invoices)"]], def: "rent" },
    { k: "amount", label: tr("Total settled (cash received + tax withheld)"), type: "number", step: "0.01", required: true },
    { k: "withheld", label: tr("Tax withheld by the tenant (rent only)"), type: "number", step: "0.01", def: 0, hint: tr("If your tenant pays the government part of the rent as withholding tax, enter it here. The cash you actually received is Total settled minus this amount. Keep the withholding receipt.") },
    { k: "method", label: tr("Method"), type: "select", options: METHODS, def: "cash" }, bankField(banks),
    { k: "date", label: tr("Date"), type: "date", def: today() },
    { k: "reference", label: tr("Reference (bank slip, Telebirr ID…)"), hint: tr("The same reference cannot be entered twice for one method.") },
  ];
  return (
    <div>
      <PageHeader title={t("nav.payments")}>
        <input placeholder={tr("Search receipt, reference…")} value={q} onChange={(e) => setQ(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm w-52" />
        <Button onClick={() => setForm(true)}><Plus size={15} />{tr("Receive payment")}</Button>
      </PageHeader>
      <ErrorBox msg={list.error} />
      {wh.data && Number(wh.data.total_withheld) > 0 && <div className="grid grid-cols-2 gap-3 mb-3"><Stat label={tr("Tax withheld by tenants (total)")} value={money(wh.data.total_withheld)} /><Stat label={tr("Prepaid tax still to claim (ledger 1150)")} value={money(wh.data.balance)} tone="text-primary" /></div>}
      <Card><Table head={[tr("Receipt"), tr("Date"), tr("Tenant"), tr("Method"), tr("Reference"), tr("Purpose"), tr("Applied to"), tr("Amount"), tr("Withheld"), tr("Unapplied"), ""]} empty={!list.loading && !list.data?.length ? t("common.none") : ""}>
        {list.data?.map((p: any) => (<tr key={p.id} className="hover:bg-surface2/60">
          <Td className="num font-medium">{tr(p.number)}</Td><Td className="num">{fmtDate(p.date)}</Td><Td>{tr(p.tenant_name)}</Td><Td>{pretty(p.method)}</Td>
          <Td>{p.reference || "—"}</Td><Td><Badge tone={p.purpose === "deposit" ? "blue" : "gray"}>{pretty(p.purpose)}</Badge></Td>
          <Td className="text-xs max-w-[12rem]">{p.applied_to?.length ? p.applied_to.map((a: any) => a.invoice).join(", ") : p.purpose === "rent" ? tr("Not applied yet") : pretty(p.purpose)}{p.contract_no ? <div className="text-muted num">{p.contract_no}</div> : null}</Td>
          <Td right>{money(p.amount)}</Td><Td right>{Number(p.withheld) ? money(p.withheld) : "—"}</Td><Td right className={Number(p.unallocated) > 0 ? "text-warning" : "text-muted"}>{money(p.unallocated)}</Td>
          <Td><div className="flex gap-1.5 justify-end whitespace-nowrap"><Button small variant="ghost" onClick={() => setView(p)}>{tr("Open")}</Button>{!p.voided && <Button small variant="ghost" onClick={() => setEdit(p)}>{tr("Edit")}</Button>}{!p.voided && <Button small variant="ghost" onClick={() => setVoidDoc({ kind: "receipt", doc: p })}>{tr("Void")}</Button>}{p.voided && <Badge tone="red">{tr("void")}</Badge>}</div></Td></tr>))}
      </Table></Card>
      {view && <DocOpen title={tr("Receipt {0}", view.number)} onClose={() => setView(null)} docs={{ target: "billing.Payment", id: view.id }} onEdit={() => { setEdit(view); setView(null); }}
        fields={[[tr("Tenant"), tr(view.tenant_name)], [tr("Contract"), view.contract_no], [tr("Date"), fmtDate(view.date)], [tr("Method"), pretty(view.method)], [tr("Reference"), view.reference],
          [tr("Purpose"), pretty(view.purpose)], [tr("Note"), tr(view.memo)]]}
        totals={[[tr("Total settled"), money(view.amount)], [tr("Tax withheld"), money(view.withheld)], [tr("Cash received"), money(Number(view.amount) - Number(view.withheld))], [tr("Applied to invoices"), money(view.allocated)], [tr("Unapplied"), money(view.unallocated)]]}
        linesHead={[tr("Invoice"), tr("Date"), tr("Amount")]} lines={(view.applied_to || []).map((a: any) => [a.invoice, fmtDate(a.date), money(a.amount)])}>
        <div className="text-xs text-muted mt-2">{tr("The amounts of a recorded receipt are in the books. You can correct the reference and the note.")}</div></DocOpen>}
      {voidDoc?.kind === "receipt" && <FormModal title={tr("Void receipt {0}", voidDoc.doc.number)} onClose={() => setVoidDoc(null)} initial={{ reason: "" }}
        fields={[{ k: "reason", label: tr("Why is this receipt being cancelled?"), required: true, hint: tr("The receipt journal is reversed and the invoices it paid become unpaid again. A settled deposit or used advance cannot be voided.") }]}
        onSubmit={async (v) => { await api(`/billing/payments/${voidDoc.doc.id}/void/`, { method: "POST", body: { reason: v.reason } }); list.reload(); }} />}
      {edit && <FormModal title={tr("Edit receipt {0}", edit.number)} onClose={() => setEdit(null)} initial={{ reference: edit.reference, memo: edit.memo }}
        fields={[{ k: "reference", label: tr("Reference (bank slip, Telebirr ID…)") }, { k: "memo", label: tr("Note") }]}
        onSubmit={async (v) => { await api(`/billing/payments/${edit.id}/`, { method: "PATCH", body: { reference: v.reference || "", memo: v.memo || "" } }); list.reload(); }} />}
      {form && <FormModal title={tr("Receive payment")} fields={fields} onClose={() => setForm(false)}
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
        <div className="flex items-center gap-2 mb-3 text-sm text-muted">{tr("As of")}{" "}<input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} className="rounded-lg bg-surface2 border border-line px-2 py-1 text-fg" />
          {a && <Button small variant="ghost" onClick={() => downloadCsv("aging.csv", [["Tenant", ...BL, "Total"], ...a.rows.map((r: any) => [r.tenant, ...B.map((b) => r[b]), r.total])])}><Download size={13} />{tr("CSV")}</Button>}<ExportButtons kind="receivable-aging" params={{ as_of: asOf }} /></div>
        <ErrorBox msg={aging.error} />
        {a && <>
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-3 mb-4">{B.map((b, i) => <Stat key={b} label={BL[i]} value={money(a.totals[b])} tone={i > 1 ? "text-danger" : i === 1 ? "text-warning" : ""} />)}</div>
          <Card><Table head={[tr("Tenant"), ...BL, tr("Total")]} empty={!a.rows.length ? tr("Nothing outstanding 🎉") : ""}>
            {a.rows.map((r: any) => <tr key={r.tenant_id} className="hover:bg-surface2/60"><Td className="font-medium"><button className="text-primary hover:underline" onClick={() => { setTenant(String(r.tenant_id)); setTab("statement"); }}>{tr(r.tenant)}</button></Td>
              {B.map((b) => <Td key={b} right className={Number(r[b]) ? "" : "text-muted"}>{money(r[b])}</Td>)}<Td right className="font-semibold">{money(r.total)}</Td></tr>)}
          </Table></Card></>}
      </>}
      {tab === "statement" && <>
        <div className="mb-3"><select value={tenant} onChange={(e) => setTenant(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm min-w-64">
          <option value="">{tr("Choose a tenant…")}</option>{tenants.data?.map((x: any) => <option key={x.id} value={x.id}>{tr(x.display_name)}</option>)}</select></div>
        <ErrorBox msg={stmt.error} />
        {stmt.data && <Card><div className="p-4 flex justify-between items-center border-b border-line"><div><div className="font-semibold">{tr(stmt.data.tenant)}</div><div className="text-xs text-muted">{tr("Statement of account")}</div></div>
          <div className="text-right"><div className="text-xs text-muted">{tr("Balance due")}</div><div className="text-xl font-semibold num">{money(stmt.data.closing_balance)}</div></div></div>
          <Table head={[tr("Date"), tr("Type"), tr("Reference"), tr("Note"), tr("Amount excl. VAT"), tr("VAT"), tr("Charges"), tr("Payments"), tr("Balance")]} empty={!stmt.data.rows.length ? tr("No activity") : ""}>
            {stmt.data.rows.map((r: any, i: number) => <tr key={i}><Td className="num">{fmtDate(r.date)}</Td><Td>{tr(r.type)}</Td><Td className="num">{tr(r.ref)}</Td><Td className="text-muted">{tr(r.memo)}</Td>
              <Td right>{Number(r.net) ? money(r.net) : ""}</Td><Td right>{Number(r.tax) ? money(r.tax) : ""}</Td><Td right>{Number(r.debit) ? money(r.debit) : ""}</Td><Td right>{Number(r.credit) ? money(r.credit) : ""}</Td><Td right className="font-medium">{money(r.balance)}</Td></tr>)}
          </Table>
          <div className="p-3 border-t border-line text-right"><Button small variant="ghost" onClick={() => window.print()}>{tr("Print statement")}</Button> <ExportButtons kind="tenant-statement" params={{ tenant }} /></div></Card>}
      </>}
    </div>
  );
}
