import { DocsBtn } from "../Attachments";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Plus } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { addDays, Badge, Button, Card, ErrorBox, Field, FormModal, Modal, PageHeader, STATUS_TONE, Stat, Table, Td, act, pretty, today, useLoad, fmtDate, useQuickNew, DeleteBtn, useBanks, bankField } from "../ui";
import { tr } from "../i18n";

const KINDS: [string, string][] = [["individual", "Individual"], ["sole_proprietor", "Sole proprietorship"], ["private_company", "Private company"],
  ["share_company", "Share company"], ["international", "International organization"]];

const TENANT_FIELDS: Field[] = [
  { k: "legal_name", get label() { return tr("Legal name"); }, required: true }, { k: "trade_name", get label() { return tr("Trade / shop name"); } },
  { k: "kind", get label() { return tr("Type"); }, type: "select", options: KINDS, def: "private_company", addable: "tenant_kind" }, { k: "tin", get label() { return tr("TIN"); } },
  { k: "business_reg_no", get label() { return tr("Business registration no."); } }, { k: "vat_reg_no", get label() { return tr("VAT registration no."); } },
  { k: "contact_person", get label() { return tr("Contact person"); } }, { k: "phone", get label() { return tr("Phone"); } }, { k: "email", get label() { return tr("Email"); }, type: "email" },
  { k: "business_sector", get label() { return tr("Business sector"); } }, { k: "address", get label() { return tr("Address"); } }, { k: "emergency_contact", get label() { return tr("Emergency contact"); } },
];

export function Tenants() {
  useQuickNew(() => setForm({}));
  const { t } = useApp();
  const [q, setQ] = useState(""); const [status, setStatus] = useState("");
  const list = useLoad(() => fetchAll(`/leasing/tenants/?search=${encodeURIComponent(q)}${status ? "&status=" + status : ""}`), [q, status]);
  const [form, setForm] = useState<any>(null);
  const pending = list.data?.filter((x: any) => x.status === "pending").length || 0;
  return (
    <div>
      <PageHeader title={t("nav.tenants")}>
        <input placeholder={tr("Search name, TIN, phone…")} value={q} onChange={(e) => setQ(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm w-52" />
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm">
          <option value="">{tr("All statuses")}</option><option value="pending">{tr("Pending")}</option><option value="approved">{tr("Approved")}</option><option value="suspended">{tr("Suspended")}</option></select>
        <Button onClick={() => setForm({})}><Plus size={15} />{tr("New tenant")}</Button>
      </PageHeader>
      {pending > 0 && <div className="mb-3 text-sm rounded-lg bg-warning/10 text-warning px-3 py-2 border border-warning/30">{tr("{0} tenant(s) waiting for approval. A lease can only be activated for an approved tenant.", pending)}</div>}
      <ErrorBox msg={list.error} />
      <Card><Table head={[tr("Tenant"), tr("Type"), tr("TIN"), tr("Contact"), tr("Phone"), tr("Status"), ""]} empty={!list.loading && !list.data?.length ? t("common.none") : ""}>
        {list.data?.map((x: any) => (<tr key={x.id} className="hover:bg-surface2/60">
          <Td className="font-medium"><Link to={`/tenants/${x.id}`} className="text-primary hover:underline">{tr(x.display_name)}</Link>{x.trade_name && <div className="text-xs text-muted">{tr(x.legal_name)}</div>}</Td>
          <Td>{pretty(x.kind)}</Td><Td className="num">{x.tin || "—"}</Td><Td>{x.contact_person || "—"}</Td><Td>{x.phone || "—"}</Td>
          <Td><Badge tone={STATUS_TONE[x.status]}>{pretty(x.status)}</Badge></Td>
          <Td><div className="flex gap-1.5 justify-end">
            {x.status !== "approved" && <Button small onClick={() => act(() => api(`/leasing/tenants/${x.id}/approve/`, { method: "POST" }), list.reload)}>{tr("Approve")}</Button>}
            {x.status === "approved" && <Button small variant="ghost" onClick={() => act(() => api(`/leasing/tenants/${x.id}/suspend/`, { method: "POST" }), list.reload)}>{tr("Suspend")}</Button>}
            <Button small variant="ghost" onClick={() => setForm(x)}>{tr("Edit")}</Button><DeleteBtn path={`/leasing/tenants/${x.id}/`} what={tr("tenant {0}", x.trade_name || x.legal_name)} onDone={list.reload} /></div><DocsBtn target="leasing.Tenant" id={x.id} /></Td></tr>))}
      </Table></Card>
      {form && <FormModal docs="leasing.Tenant" title={form.id ? tr("Edit tenant") : tr("New tenant")} fields={TENANT_FIELDS} initial={form} wide onClose={() => setForm(null)}
        onSubmit={async (v) => { const rec = await api(form.id ? `/leasing/tenants/${form.id}/` : "/leasing/tenants/", { method: form.id ? "PATCH" : "POST", body: v }); list.reload(); return rec; }} />}
    </div>
  );
}

export function Leases() {
  const banks = useBanks();
  useQuickNew(() => setForm({}));
  const { t } = useApp();
  const [status, setStatus] = useState(""); const [q, setQ] = useState("");
  const list = useLoad(() => fetchAll(`/leasing/leases/?search=${encodeURIComponent(q)}${status ? "&status=" + status : ""}`), [q, status]);
  const tenants = useLoad(() => fetchAll("/leasing/tenants/?status=approved"), []);
  const units = useLoad(() => fetchAll("/units/"), []);
  const [form, setForm] = useState<any>(null);
  const [view, setView] = useState<any>(null);
  const [dlg, setDlg] = useState<{ kind: string; lease: any } | null>(null);
  const active = list.data?.filter((x: any) => x.status === "active") || [];

  const fields: Field[] = [
    { k: "tenant", label: tr("Tenant (approved only)"), type: "select", required: true, options: tenants.data?.map((x: any) => [String(x.id), x.display_name]) },
    { k: "unit", label: tr("Unit"), type: "select", required: true, options: units.data?.filter((u: any) => ["available", "reserved", "under_negotiation"].includes(u.status)).map((u: any) => [String(u.id), `${u.code} · ${money(u.area_sqm)} m²`]) },
    { k: "start_date", label: tr("Lease start"), type: "date", required: true, def: today() },
    { k: "end_date", label: tr("Lease end"), type: "date", required: true },
    { k: "rent_commencement_date", label: tr("Rent starts"), type: "date", required: true, def: today(), hint: tr("Rent-free fit-out periods start before this date") },
    { k: "monthly_rent", label: tr("Monthly rent"), type: "number", step: "0.01", required: true },
    { k: "service_charge", label: tr("Service charge / month"), type: "number", step: "0.01", def: 0 },
    { k: "security_deposit", label: tr("Security deposit"), type: "number", step: "0.01", def: 0 },
    { k: "payment_frequency", label: tr("Billing frequency"), type: "select", options: [["monthly", "Monthly"], ["quarterly", "Quarterly"], ["annual", "Annual"]], def: "monthly", addable: "payment_frequency" },
    { k: "grace_days", label: tr("Grace days"), type: "number", def: 5 },
    { k: "escalation_percent", label: tr("Rent increase %"), type: "number", step: "0.01", def: 0 },
    { k: "escalation_months", label: tr("Increase every (months, 0 = never)"), type: "number", def: 12 },
    { k: "rent_free_months", label: tr("Rent-free months"), type: "number", def: 0 },
    { k: "vat_applicable", label: tr("VAT applies"), type: "checkbox", def: true },
    { k: "notes", label: tr("Notes"), type: "textarea" },
  ];
  const open = async (l: any) => setView({ lease: l, schedule: await api(`/leasing/leases/${l.id}/schedule/`) });

  return (
    <div>
      <PageHeader title={t("nav.leases")}>
        <input placeholder={tr("Search contract, tenant…")} value={q} onChange={(e) => setQ(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm w-52" />
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm">
          <option value="">{tr("All statuses")}</option>{["draft", "active", "terminated", "expired"].map((s) => <option key={s} value={s}>{pretty(s)}</option>)}</select>
        <Button onClick={() => setForm({})}><Plus size={15} />{tr("New lease")}</Button>
      </PageHeader>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-4">
        <Stat label={tr("Active leases")} value={String(active.length)} />
        <Stat label={tr("Monthly rent (active)")} value={money(active.reduce((a: number, x: any) => a + Math.round(Number(x.monthly_rent) * 100), 0) / 100)} />
        <Stat label={tr("Deposits held (leases shown)")} value={money((((list.data || []) as any[]).reduce((a: number, x: any) => a + Math.round((Number(x.deposit_received) - Number(x.deposit_settled)) * 100), 0)) / 100)} />
        <Stat label={tr("Ending in 90 days")} value={String(active.filter((x: any) => x.end_date <= addDays(today(), 90)).length)} tone="text-warning" />
      </div>
      <ErrorBox msg={list.error} />
      <Card><Table head={[tr("Contract"), tr("Tenant"), tr("Unit"), tr("Period"), tr("Rent / mo"), tr("Deposit"), tr("Status"), ""]} empty={!list.loading && !list.data?.length ? t("common.none") : ""}>
        {list.data?.map((l: any) => (<tr key={l.id} className="hover:bg-surface2/60">
          <Td className="font-medium num"><button className="text-primary hover:underline" onClick={() => open(l)}>{tr(l.contract_no)}</button></Td>
          <Td>{tr(l.tenant_name)}</Td><Td>{tr(l.unit_code)}</Td><Td className="num whitespace-nowrap">{fmtDate(l.start_date)} → {tr(l.end_date)}</Td>
          <Td right>{money(l.monthly_rent)}</Td><Td right>{money(l.deposit_received)} / {money(l.security_deposit)}</Td>
          <Td><Badge tone={STATUS_TONE[l.status]}>{pretty(l.status)}</Badge></Td>
          <Td><div className="flex gap-1.5 justify-end whitespace-nowrap">
            <Button small variant="ghost" onClick={() => open(l)}>{tr("Open")}</Button>
            {l.status === "draft" && <><Button small onClick={() => act(() => api(`/leasing/leases/${l.id}/activate/`, { method: "POST" }), () => { list.reload(); units.reload(); })}>{tr("Activate")}</Button>
              <Button small variant="ghost" onClick={() => setForm(l)}>{tr("Edit")}</Button><DeleteBtn path={`/leasing/leases/${l.id}/`} what={tr("draft lease {0}", l.contract_no)} onDone={list.reload} /></>}
            {l.status === "active" && <>
              <Button small variant="ghost" onClick={() => setDlg({ kind: "deposit", lease: l })}>{tr("Deposit")}</Button>
              <Button small variant="ghost" onClick={() => setDlg({ kind: "renew", lease: l })}>{tr("Renew")}</Button>
              <Button small variant="danger" onClick={() => setDlg({ kind: "terminate", lease: l })}>{tr("Terminate")}</Button></>}
            {l.status !== "draft" && l.status !== "active" && Number(l.deposit_received) - Number(l.deposit_settled) > 0 &&
              <Button small variant="ghost" onClick={() => setDlg({ kind: "settle", lease: l })}>{tr("Settle deposit")}</Button>}
          </div><DocsBtn target="leasing.Lease" id={l.id} /></Td></tr>))}
      </Table></Card>

      {form && <FormModal docs="leasing.Lease" title={form.id ? tr("Edit draft lease") : tr("New lease (draft)")} fields={fields} initial={form.id ? { ...form, tenant: String(form.tenant), unit: String(form.unit) } : {}} wide onClose={() => setForm(null)}
        onSubmit={async (v) => { const rec = await api(form.id ? `/leasing/leases/${form.id}/` : "/leasing/leases/", { method: form.id ? "PATCH" : "POST", body: { ...v, tenant: Number(v.tenant), unit: Number(v.unit) } }); list.reload(); return rec; }} />}

      {dlg?.kind === "deposit" && <FormModal title={tr("Collect deposit · {0}", dlg.lease.contract_no)} onClose={() => setDlg(null)}
        fields={[{ k: "amount", label: tr("Amount"), type: "number", step: "0.01", required: true, def: Number(dlg.lease.security_deposit) - Number(dlg.lease.deposit_received) },
          { k: "method", label: tr("Method"), type: "select", def: "cash", options: [["cash", "Cash"], ["bank_transfer", "Bank transfer"], ["cheque", "Cheque"], ["pos", "POS"], ["telebirr", "Telebirr"]] }, bankField(banks),
          { k: "date", label: tr("Date"), type: "date", def: today() }, { k: "reference", label: tr("Reference") }]}
        onSubmit={async (v) => { await api(`/leasing/leases/${dlg.lease.id}/deposit/`, { method: "POST", body: v }); list.reload(); }} />}
      {dlg?.kind === "terminate" && <FormModal title={tr("Terminate · {0}", dlg.lease.contract_no)} onClose={() => setDlg(null)}
        fields={[{ k: "date", label: tr("Termination date"), type: "date", def: today(), required: true }, { k: "reason", label: tr("Reason"), type: "textarea", required: true }]}
        onSubmit={async (v) => { await api(`/leasing/leases/${dlg.lease.id}/terminate/`, { method: "POST", body: v }); list.reload(); units.reload(); }} />}
      {dlg?.kind === "renew" && <FormModal title={tr("Renew · {0}", dlg.lease.contract_no)} onClose={() => setDlg(null)}
        fields={[{ k: "new_end_date", label: tr("New end date"), type: "date", required: true }, { k: "monthly_rent", label: tr("New monthly rent"), type: "number", step: "0.01", def: dlg.lease.monthly_rent }]}
        onSubmit={async (v) => { await api(`/leasing/leases/${dlg.lease.id}/renew/`, { method: "POST", body: v }); list.reload(); }} />}
      {dlg?.kind === "settle" && <FormModal title={tr("Settle deposit · {0}", dlg.lease.contract_no)} onClose={() => setDlg(null)}
        fields={[{ k: "refund", label: tr("Refund to tenant"), type: "number", step: "0.01", def: 0 }, { k: "apply_to_arrears", label: tr("Apply to unpaid invoices"), type: "number", step: "0.01", def: 0 },
          { k: "refund_method", label: tr("Refund paid from"), type: "select", options: [["bank_transfer", "Bank transfer"], ["cash", "Cash"], ["cheque", "Cheque"]], def: "bank_transfer" },
          { k: "deduction_income", label: tr("Deduction kept (damages, etc.)"), type: "number", step: "0.01", def: 0 }, { k: "date", label: tr("Date"), type: "date", def: today() }]}
        onSubmit={async (v) => { await api(`/leasing/leases/${dlg.lease.id}/settle-deposit/`, { method: "POST", body: v }); list.reload(); }} />}

      {view && <Modal title={`${view.lease.contract_no} · ${view.lease.tenant_name} · ${view.lease.unit_code}`} onClose={() => setView(null)} wide>
        <Table head={[tr("Period"), tr("Due"), tr("Rent"), tr("Service"), tr("Invoice")]}>
          {view.schedule.map((s: any) => <tr key={s.id}><Td className="num">{fmtDate(s.period_start)} → {tr(s.period_end)}</Td><Td className="num">{fmtDate(s.due_date)}</Td>
            <Td right>{money(s.rent_amount)}</Td><Td right>{money(s.service_amount)}</Td>
            <Td>{s.invoice_number ? <Badge tone="green">{tr(s.invoice_number)}</Badge> : <span className="text-muted">{tr("not yet billed")}</span>}</Td></tr>)}
        </Table></Modal>}
    </div>
  );
}
