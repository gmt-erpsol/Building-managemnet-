import { useState } from "react";
import { Plus, Send } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, FormModal, PageHeader, STATUS_TONE, Table, Tabs, Td, act, pretty, today, useLoad, DeleteBtn } from "../ui";
import { tr } from "../i18n";
import { SlipModal } from "../PortalSlip";

export function Sms() {
  const { t } = useApp();
  const list = useLoad(() => fetchAll("/sms/messages/"), []);
  const st = useLoad(() => api("/sms/messages/status/"), []);
  const [form, setForm] = useState(false); const [msg, setMsg] = useState("");
  return (
    <div><PageHeader title={t("nav.sms")}>
      <Button variant="ghost" onClick={() => act(async () => { const r = await api("/sms/messages/reminders/", { method: "POST", body: { as_of: today(), days_before: 3 } }); setMsg(tr("Reminders: {0}", JSON.stringify(r))); }, list.reload)}>{tr("Send rent reminders")}</Button>
      <Button onClick={() => setForm(true)}><Send size={15} />{tr("Send SMS / test")}</Button></PageHeader>
      {st.data && (st.data.live
        ? <div className="mb-3 text-sm rounded-lg bg-success/10 text-success px-3 py-2 border border-success/30">{tr("Live gateway: {0}{1}. Send a test SMS to your own phone to confirm delivery.", st.data.gateway_host, st.data.sender ? tr(" · sender {0}", st.data.sender) : "")}</div>
        : <div className="mb-3 text-sm rounded-lg bg-warning/10 text-warning px-3 py-2 border border-warning/30">{st.data.provider === "mock" ? tr("Test mode: messages are recorded but NOT delivered. To go live, set SMS_PROVIDER=http and the SMS_GATEWAY_* settings (see backend/.env.example and the Developer Guide).") : tr("SMS gateway not ready: {0}", st.data.problems?.join("; "))}</div>)}
      {msg && <div className="mb-3 text-sm rounded-lg bg-success/10 text-success px-3 py-2 border border-success/30 break-all">{tr(msg)}</div>}
      <ErrorBox msg={list.error} />
      <Card><Table head={[tr("When"), tr("To"), tr("Message"), tr("Type"), tr("Status")]} empty={!list.loading && !list.data?.length ? t("common.none") : ""}>
        {list.data?.map((m: any) => <tr key={m.id}><Td className="num whitespace-nowrap">{String(m.created_at).slice(0, 16).replace("T", " ")}</Td><Td>{tr(m.to)}</Td><Td className="max-w-md">{tr(m.body)}</Td><Td>{pretty(m.kind)}</Td>
          <Td><Badge tone={m.status === "sent" ? "green" : m.status === "failed" ? "red" : "gray"}>{pretty(m.status)}</Badge>{m.error && <div className="text-xs text-danger">{tr(m.error)}</div>}</Td></tr>)}</Table></Card>
      {form && <FormModal title={tr("Send SMS")} onClose={() => setForm(false)} fields={[{ k: "to", label: tr("Phone (e.g. 0911223344)"), required: true }, { k: "body", label: tr("Message"), type: "textarea", required: true }]}
        onSubmit={async (v) => { const r = await api("/sms/messages/send/", { method: "POST", body: v }); list.reload(); if (r.status === "failed") throw new Error("Not delivered: " + (r.error || "gateway error")); }} />}
    </div>
  );
}

export function Penalties() {
  const { t } = useApp();
  const [tab, setTab] = useState("pen");
  const pol = useLoad(() => fetchAll("/billing/penalty-policies/"), []);
  const pen = useLoad(() => fetchAll("/billing/penalties/"), []);
  const [form, setForm] = useState<any>(null); const [waive, setWaive] = useState<any>(null); const [msg, setMsg] = useState("");
  return (
    <div><PageHeader title={t("nav.penalties")}>
      <Button variant="ghost" onClick={() => act(async () => { const r = await api("/billing/penalties/run/", { method: "POST", body: { as_of: today() } }); setMsg(tr("Penalty run: {0}", JSON.stringify(r))); }, () => { pen.reload(); })}>{tr("Assess late penalties now")}</Button>
      <Button onClick={() => setForm({})}><Plus size={15} />{tr("New policy")}</Button></PageHeader>
    <div className="mb-3 text-sm rounded-lg bg-warning/10 text-warning px-3 py-2 border border-warning/30">{tr("No penalty is charged unless you create a policy. Confirm the rate against your lease contracts and legal advice — the system ships with no default.")}</div>
      {msg && <div className="mb-3 text-sm rounded-lg bg-success/10 text-success px-3 py-2 border border-success/30 break-all">{tr(msg)}</div>}
      <Tabs tabs={[["pen", "Penalties charged"], ["pol", "Policies"]]} value={tab} onChange={setTab} />
      <ErrorBox msg={pen.error || pol.error} />
      {tab === "pen" && <Card><Table head={[tr("Tenant"), tr("Invoice"), tr("Period"), tr("Penalty"), tr("Tax"), tr("Penalty invoice"), ""]} empty={!pen.loading && !pen.data?.length ? t("common.none") : ""}>
        {pen.data?.map((p: any) => <tr key={p.id}><Td>{tr(p.tenant_name)}</Td><Td className="num">{tr(p.invoice_number)}</Td><Td right>{tr(p.period_index)}</Td><Td right>{money(p.amount)}</Td><Td right>{money(p.tax_amount)}</Td>
          <Td>{p.waived ? <Badge tone="gray">{tr("Waived")}</Badge> : <Badge tone="blue">{p.penalty_invoice_number || "—"}</Badge>}</Td>
          <Td>{!p.waived && <Button small variant="ghost" onClick={() => setWaive(p)}>{tr("Waive")}</Button>}</Td></tr>)}</Table></Card>}
      {tab === "pol" && <Card><Table head={[tr("Name"), tr("Grace days"), tr("% per period"), tr("Period days"), tr("Cap %"), tr("From"), tr("Active")]} empty={!pol.data?.length ? tr("No policy — no penalties are charged.") : ""}>
        {pol.data?.map((p: any) => <tr key={p.id}><Td className="font-medium">{tr(p.name)}</Td><Td right>{tr(p.grace_days)}</Td><Td right>{tr(p.percent_per_period)}</Td><Td right>{tr(p.period_days)}</Td><Td right>{p.cap_percent ?? tr("none")}</Td><Td className="num">{tr(p.effective_from)}</Td>
          <Td><div className="flex gap-1.5 justify-end"><Button small variant="ghost" onClick={() => setForm(p)}>{tr("Edit")}</Button><Button small variant="ghost" onClick={() => act(() => api(`/billing/penalty-policies/${p.id}/`, { method: "PATCH", body: { is_active: !p.is_active } }), pol.reload)}>{p.is_active ? tr("Active — turn off") : tr("Off — turn on")}</Button></div></Td></tr>)}</Table></Card>}
      {form && <FormModal title={form.id ? tr("Edit penalty policy") : tr("New penalty policy")} initial={form.id ? form : undefined} wide onClose={() => setForm(null)} fields={[
        { k: "name", label: tr("Name"), required: true }, { k: "grace_days", label: tr("Grace days after due date"), type: "number", def: 0 },
        { k: "percent_per_period", label: tr("% of unpaid balance per period"), type: "number", step: "0.001", required: true }, { k: "period_days", label: tr("Period length (days)"), type: "number", def: 30 },
        { k: "cap_percent", label: tr("Cap, % of invoice (empty = none)"), type: "number", step: "0.01" }, { k: "effective_from", label: tr("Effective from"), type: "date", def: today(), required: true },
        { k: "vat_applicable", label: tr("Charge VAT on penalties"), type: "checkbox" }]}
        onSubmit={async (v) => { await api(form.id ? `/billing/penalty-policies/${form.id}/` : "/billing/penalty-policies/", { method: form.id ? "PATCH" : "POST", body: { ...v, cap_percent: v.cap_percent || null, vat_applicable: !!v.vat_applicable } }); pol.reload(); }} />}
      {waive && <FormModal title={tr("Waive penalty (issues a credit note)")} onClose={() => setWaive(null)} fields={[{ k: "reason", label: tr("Reason"), required: true }]}
        onSubmit={async (v) => { await api(`/billing/penalties/${waive.id}/waive/`, { method: "POST", body: v }); pen.reload(); }} />}
    </div>
  );
}

export function PortalAccounts() {
  const { t } = useApp();
  const list = useLoad(() => fetchAll("/portals/accounts/"), []);
  const { user } = useApp();
  const front = ["receptionist", "reservation_officer", "hotel_manager"].includes(user?.role || "");             // front desk makes guest logins, billing and leasing make tenant logins
  const billing = ["accountant", "finance_manager", "cashier", "leasing_officer", "property_manager"].includes(user?.role || "");
  const tenants = useLoad(() => (front && !billing ? Promise.resolve([]) : fetchAll("/leasing/tenants/")), []);
  const [form, setForm] = useState(false); const [pw, setPw] = useState<any>(null); const [slip, setSlip] = useState<any>(null);
  return (
    <div><PageHeader title={t("nav.portals")}>{!(front && !billing) && <Button onClick={() => setForm(true)}><Plus size={15} />{tr("New portal login")}</Button>}</PageHeader>
      <ErrorBox msg={list.error} />
      <Card><Table head={[tr("Username"), tr("Code"), tr("Belongs to"), tr("Type"), tr("Stay"), tr("Status"), ""]} empty={!list.loading && !list.data?.length ? t("common.none") : ""}>
        {list.data?.map((a: any) => <tr key={a.id}><Td className="font-medium">{tr(a.username)}</Td><Td className="num">{a.code || "—"}</Td><Td>{tr(a.subject)}</Td><Td>{a.tenant ? tr("Tenant") : tr("Hotel guest")}</Td><Td className="num whitespace-nowrap">{a.stay ? `${a.stay}${a.stay_password ? ` · ${a.stay_password}` : ""}` : "—"}</Td>
          <Td><Badge tone={a.ended_at ? "gray" : a.active ? "green" : "gray"}>{a.ended_at ? tr("Stay ended") : a.active ? tr("Active") : tr("Disabled")}</Badge></Td>
          <Td><div className="flex gap-1.5 justify-end">{!a.ended_at && <Button small variant="ghost" onClick={() => { if (a.stay || window.confirm(tr("This sets a new temporary password for {0} so that it can be printed. The old password stops working. Continue?", a.username))) act(async () => { const r = await api(`/portals/accounts/${a.id}/reissue/`, { method: "POST" }); setSlip(r.slip); list.reload(); }); }}>{tr("Print slip")}</Button>}{!a.ended_at && <Button small variant="ghost" onClick={() => setPw(a)}>{tr("New password")}</Button>}<DeleteBtn path={`/portals/accounts/${a.id}/`} what={tr("login {0}", a.username)} onDone={list.reload} />{!a.ended_at && <Button small variant="ghost" onClick={() => act(() => api(`/portals/accounts/${a.id}/${a.active ? "deactivate" : "activate"}/`, { method: "POST" }), list.reload)}>{a.active ? tr("Disable") : tr("Enable")}</Button>}</div></Td></tr>)}</Table></Card>
      {pw && <FormModal title={tr("New password for {0}", pw.username)} onClose={() => setPw(null)} fields={[{ k: "password", label: tr("New password"), required: true }]}
        onSubmit={async (v) => { await api(`/portals/accounts/${pw.id}/set-password/`, { method: "POST", body: v }); }} />}
      {form && <FormModal title={tr("New portal login")} onClose={() => setForm(false)} fields={[
        { k: "tenant", label: tr("Tenant"), required: true, type: "select", options: tenants.data?.map((x: any) => [String(x.id), x.trade_name || x.legal_name]) },
                { k: "username", label: tr("Username"), hint: "Leave empty to use a generated one" }, { k: "password", label: tr("Temporary password"), hint: "Leave empty to generate one" }]}
        onSubmit={async (v) => { const r = await api("/portals/accounts/create/", { method: "POST", body: { ...v, tenant: v.tenant ? Number(v.tenant) : null, guest: v.guest ? Number(v.guest) : null } }); list.reload(); setSlip(r.slip); }} />}
      {slip && <SlipModal slip={slip} onClose={() => setSlip(null)} />}
    </div>
  );
}
