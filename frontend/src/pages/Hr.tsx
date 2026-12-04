import { useState } from "react";
import { Plus, Printer } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { DocsBtn } from "../Attachments";
import { Badge, Button, Card, DeleteBtn, ErrorBox, FormModal, Input, Modal, PageHeader, Select, Stat, Table, Tabs, Td, act, today, useLoad, fmtDate } from "../ui";
import { tr } from "../i18n";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const TYPES: [string, string][] = [["permanent", "Permanent"], ["contract", "Fixed-term contract"], ["part_time", "Part-time"], ["casual", "Casual / daily"]];
const STATUSES: [string, string][] = [["active", "Active"], ["on_leave", "On leave"], ["terminated", "Left the company"]];
const LEAVES: [string, string][] = [["annual", "Annual leave"], ["sick", "Sick leave"], ["maternity", "Maternity / paternity"], ["unpaid", "Unpaid leave"], ["other", "Other"]];
const ATT: [string, string][] = [["present", "Present"], ["late", "Late"], ["absent", "Absent"], ["leave", "On leave"], ["off", "Day off"]];
const METHODS: [string, string][] = [["bank_transfer", "Bank transfer"], ["cash", "Cash"], ["cheque", "Cheque"], ["mobile", "Mobile money"]];
const TONE: Record<string, any> = { active: "green", on_leave: "amber", terminated: "gray", pending: "amber", approved: "green", rejected: "red", cancelled: "gray", draft: "amber", paid: "green" };

export default function Hr() {
  const { user } = useApp();
  const [tab, setTab] = useState("people");
  const tabs: [string, string][] = [["people", "Employees"], ["departments", "Departments"], ["leave", "Leave"], ["attendance", "Attendance"], ["payroll", "Payroll"], ["components", "Pay components"], ["tax", "Tax & pension"]];
  if (user?.settings?.__none) return null;
  return (<div><PageHeader title={tr("Human resources")} /><Overview /><Tabs tabs={tabs} value={tab} onChange={setTab} />
    {tab === "people" && <People />}{tab === "departments" && <Departments />}{tab === "leave" && <Leave />}{tab === "attendance" && <Attendance />}
    {tab === "payroll" && <Payroll />}{tab === "components" && <PayComponents />}{tab === "tax" && <TaxTable />}</div>);
}

function Overview() {
  const s = useLoad(() => api("/hr/summary/"), []);
  const d = s.data;
  if (s.error) return <ErrorBox msg={s.error} />;
  if (!d) return null;
  return <div className="grid gap-3 grid-cols-2 lg:grid-cols-4 mb-4"><Stat label={tr("Employees")} value={String(d.headcount)} sub={d.by_department.slice(0, 2).map((x: any) => `${x.name} ${x.count}`).join(" · ")} />
    <Stat label={tr("On leave today")} value={String(d.on_leave_today)} sub={tr("{0} request(s) waiting", d.pending_leave)} /><Stat label={tr("Monthly basic pay")} value={money(d.monthly_basic)} />
    <Stat label={tr("Last payroll")} value={d.last_payroll ? `${MONTHS[d.last_payroll.month - 1]} ${d.last_payroll.year}` : "—"} sub={d.last_payroll ? tr("net {0} · {1}", money(d.last_payroll.net_pay), d.last_payroll.status) : tr("none yet")} /></div>;
}

function People() {
  const list = useLoad(() => fetchAll("/hr/employees/"), []);
  const deps = useLoad(() => fetchAll("/hr/departments/"), []);
  const comps = useLoad(() => fetchAll("/hr/components/"), []);
  const activeComps: any[] = (comps.data || []).filter((c: any) => c.is_active);
  const [form, setForm] = useState<any>(null); const [q, setQ] = useState(""); const [all, setAll] = useState(false);
  const rows = (list.data || []).filter((e: any) => (all || e.status !== "terminated") && (`${e.full_name} ${e.employee_no} ${e.job_title}`).toLowerCase().includes(q.toLowerCase()));
  return (<div>
    <div className="flex flex-wrap gap-2 items-center mb-3"><input className="tv-input max-w-xs" placeholder={tr("Search name, number, job…")} value={q} onChange={(e) => setQ(e.target.value)} />
      <label className="text-sm flex items-center gap-1.5"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />{tr("Show people who left")}</label>
      <div className="ml-auto"><Button onClick={() => setForm({})}><Plus size={15} />{tr("New employee")}</Button></div></div>
    <ErrorBox msg={list.error} />
    <Card><Table head={[tr("No."), tr("Name"), tr("Job"), tr("Department"), tr("Type"), tr("Basic pay"), tr("Employee pension"), tr("Employer pension"), tr("Annual leave left"), tr("Status"), ""]} empty={!list.loading && !rows.length ? tr("No employees yet.") : ""}>
      {rows.map((e: any) => <tr key={e.id} className="hover:bg-surface2/60"><Td className="num">{tr(e.employee_no)}</Td><Td className="font-medium">{tr(e.full_name)}</Td><Td>{e.job_title || "—"}</Td><Td>{e.department_name || "—"}</Td>
        <Td>{tr(TYPES.find((x) => x[0] === e.employment_type)?.[1])}</Td><Td className="num">{money(e.basic_salary)}</Td><Td className="num">{money(e.pension_preview?.employee)}</Td><Td className="num">{money(e.pension_preview?.employer)}</Td><Td className="num">{tr(e.leave?.remaining)}</Td>
        <Td><Badge tone={TONE[e.status]}>{tr(STATUSES.find((x) => x[0] === e.status)?.[1])}</Badge></Td>
        <Td><div className="flex gap-1.5 justify-end"><Button small variant="ghost" onClick={() => setForm(e)}>{tr("Open")}</Button><DocsBtn target="hr.Employee" id={e.id} /><DeleteBtn path={`/hr/employees/${e.id}/`} what={e.full_name} onDone={list.reload} /></div></Td></tr>)}</Table></Card>
    {form && <FormModal title={form.id ? `${form.employee_no} · ${form.full_name}` : tr("New employee")} wide docs="hr.Employee" onClose={() => setForm(null)}
      initial={{ ...form, department: form.department ? String(form.department) : "", ...Object.fromEntries((form.component_values || []).map((c: any) => [`comp_${c.component}`, String(c.amount)])) }} fields={[
        { k: "full_name", label: tr("Full name"), required: true }, { k: "gender", label: tr("Gender"), type: "select", options: [["M", "Male"], ["F", "Female"]] },
        { k: "date_of_birth", label: tr("Date of birth"), type: "date" }, { k: "phone", label: tr("Phone") }, { k: "email", label: tr("Email") }, { k: "address", label: tr("Address") },
        { k: "national_id", label: tr("National ID / Kebele ID") }, { k: "tin", label: tr("TIN (tax number)") }, { k: "pension_no", label: tr("Pension number") },
        { k: "department", label: tr("Department"), type: "select", options: deps.data?.filter((d: any) => d.is_active).map((d: any) => [String(d.id), d.name]) },
        { k: "job_title", label: tr("Job title") }, { k: "employment_type", label: tr("Employment type"), type: "select", options: TYPES, def: "permanent" },
        { k: "status", label: tr("Status"), type: "select", options: STATUSES, def: "active", hint: tr("People are never deleted: choose ‘Left the company’ and enter the end date.") },
        { k: "hire_date", label: tr("Hire date"), type: "date", required: true, def: today() }, { k: "end_date", label: tr("End date (if left)"), type: "date" },
        { k: "basic_salary", label: tr("Basic salary per month"), type: "number", step: "0.01", required: true, def: 0 },
        { k: "allowance_taxable", label: tr("Taxable allowances per month"), type: "number", step: "0.01", def: 0, hint: tr("e.g. position or responsibility allowance") },
        { k: "allowance_nontaxable", label: tr("Non-taxable allowances per month"), type: "number", step: "0.01", def: 0, hint: tr("e.g. transport within the legal limit") },
        { k: "pension_applies", label: tr("Pension applies"), type: "checkbox", def: true },
        ...(form.pension_preview ? [{ k: "__pension", label: tr("Pension per month (info)"), type: "text", disabled: true, def: tr("Employee {0}% = {1} · employer {2}% = {3}", form.pension_preview.employee_percent, money(form.pension_preview.employee), form.pension_preview.employer_percent, money(form.pension_preview.employer)) }] : []),
        ...activeComps.map((c: any) => ({ k: `comp_${c.id}`, label: `${c.name} (${c.kind === "earning" ? tr("earning") : tr("deduction")}${c.calc === "percent_basic" ? ` · % ${tr("of basic")}` : ""} · ${c.taxable ? (c.kind === "earning" ? tr("taxable") : tr("before tax")) : (c.kind === "earning" ? tr("not taxed") : tr("after tax"))})`, type: "number" as const, step: "0.01", def: String(c.default_amount) })), { k: "annual_leave_days", label: tr("Annual leave days"), type: "number", def: 16 },
        { k: "bank_name", label: tr("Bank") }, { k: "bank_account", label: tr("Bank account number") },
        { k: "emergency_name", label: tr("Emergency contact") }, { k: "emergency_phone", label: tr("Emergency phone") }, { k: "notes", label: tr("Notes"), type: "textarea" }]}
      onSubmit={async (v) => {
        const body: any = { ...v, department: v.department ? Number(v.department) : null, end_date: v.end_date || null, date_of_birth: v.date_of_birth || null };
        body.components = activeComps.map((c: any) => ({ component: c.id, amount: Number(v[`comp_${c.id}`] || 0) }));
        for (const k of Object.keys(body)) if (k.startsWith("comp_") || k === "__pension") delete body[k];
        delete body.leave; delete body.department_name; delete body.component_values; delete body.pension_preview;
        const r = form.id ? await api(`/hr/employees/${form.id}/`, { method: "PATCH", body }) : await api("/hr/employees/", { method: "POST", body });
        list.reload(); return r; }} />}
  </div>);
}

function Departments() {
  const list = useLoad(() => fetchAll("/hr/departments/"), []);
  const [form, setForm] = useState<any>(null);
  return (<div><div className="flex justify-end mb-3"><Button onClick={() => setForm({})}><Plus size={15} />{tr("New department")}</Button></div><ErrorBox msg={list.error} />
    <Card><Table head={[tr("Department"), tr("Employees"), tr("Status"), ""]} empty={!list.loading && !list.data?.length ? tr("Add departments such as Security, Cleaning, Maintenance, Leasing, Finance.") : ""}>
      {list.data?.map((d: any) => <tr key={d.id}><Td className="font-medium">{tr(d.name)}</Td><Td className="num">{tr(d.employees)}</Td><Td><Badge tone={d.is_active ? "green" : "gray"}>{d.is_active ? tr("Active") : tr("Off")}</Badge></Td>
        <Td><div className="flex gap-1.5 justify-end"><Button small variant="ghost" onClick={() => setForm(d)}>{tr("Edit")}</Button>
          <Button small variant="ghost" onClick={() => act(() => api(`/hr/departments/${d.id}/`, { method: "PATCH", body: { is_active: !d.is_active } }), list.reload)}>{d.is_active ? tr("Switch off") : tr("Switch on")}</Button></div></Td></tr>)}</Table></Card>
    {form && <FormModal title={form.id ? tr("Edit department") : tr("New department")} onClose={() => setForm(null)} initial={form} fields={[{ k: "name", label: tr("Name"), required: true }]}
      onSubmit={async (v) => { form.id ? await api(`/hr/departments/${form.id}/`, { method: "PATCH", body: { name: v.name } }) : await api("/hr/departments/", { method: "POST", body: { name: v.name } }); list.reload(); }} />}</div>);
}

function Leave() {
  const list = useLoad(() => fetchAll("/hr/leaves/"), []);
  const emps = useLoad(() => fetchAll("/hr/employees/?status=active"), []);
  const [form, setForm] = useState(false);
  const run = (id: number, a: string) => act(() => api(`/hr/leaves/${id}/${a}/`, { method: "POST", body: {} }), list.reload);
  return (<div><div className="flex justify-end mb-3"><Button onClick={() => setForm(true)}><Plus size={15} />{tr("New leave request")}</Button></div><ErrorBox msg={list.error} />
    <Card><Table head={[tr("Employee"), tr("Type"), tr("From"), tr("To"), tr("Days"), tr("Reason"), tr("Status"), ""]} empty={!list.loading && !list.data?.length ? tr("No leave requests.") : ""}>
      {list.data?.map((l: any) => <tr key={l.id}><Td className="font-medium">{tr(l.employee_no)} · {tr(l.employee_name)}</Td><Td>{tr(LEAVES.find((x) => x[0] === l.kind)?.[1])}</Td><Td>{fmtDate(l.start_date)}</Td><Td>{fmtDate(l.end_date)}</Td>
        <Td className="num">{tr(l.days)}</Td><Td>{l.reason || "—"}</Td><Td><Badge tone={TONE[l.status]}>{tr(l.status)}</Badge></Td>
        <Td><div className="flex gap-1.5 justify-end">{l.status === "pending" && <><Button small onClick={() => run(l.id, "approve")}>{tr("Approve")}</Button><Button small variant="danger" onClick={() => run(l.id, "reject")}>{tr("Reject")}</Button></>}
          {(l.status === "pending" || l.status === "approved") && <Button small variant="ghost" onClick={() => run(l.id, "cancel")}>{tr("Cancel")}</Button>}</div></Td></tr>)}</Table></Card>
    {form && <FormModal title={tr("New leave request")} onClose={() => setForm(false)} fields={[
      { k: "employee", label: tr("Employee"), type: "select", required: true, options: emps.data?.map((e: any) => [String(e.id), `${e.employee_no} · ${e.full_name}`]) },
      { k: "kind", label: tr("Type"), type: "select", options: LEAVES, def: "annual" }, { k: "start_date", label: tr("From"), type: "date", required: true }, { k: "end_date", label: tr("To"), type: "date", required: true },
      { k: "days", label: tr("Days (empty = every calendar day)"), type: "number", step: "0.5", hint: tr("Enter fewer days if weekends or holidays are inside the dates.") }, { k: "reason", label: tr("Reason") }]}
      onSubmit={async (v) => { await api("/hr/leaves/", { method: "POST", body: { ...v, employee: Number(v.employee), days: v.days || null } }); list.reload(); }} />}</div>);
}

function Attendance() {
  const [day, setDay] = useState(today());
  const emps = useLoad(() => fetchAll("/hr/employees/?status=active"), []);
  const recs = useLoad(() => fetchAll(`/hr/attendance/?date=${day}`), [day]);
  const st = (id: number) => recs.data?.find((r: any) => r.employee === id)?.status || "";
  const mark = (id: number, status: string) => act(() => api("/hr/attendance/", { method: "POST", body: { employee: id, date: day, status } }), recs.reload);
  return (<div><div className="flex flex-wrap gap-2 items-end mb-3"><div><Input label={tr("Day")} type="date" value={day} onChange={(e: any) => setDay(e.target.value)} /></div>
    <Button variant="ghost" onClick={() => act(() => api("/hr/attendance/bulk/", { method: "POST", body: { date: day, status: "present" } }), recs.reload)}>{tr("Mark everyone not yet marked as present")}</Button></div>
    <ErrorBox msg={recs.error || emps.error} />
    <Card><Table head={[tr("Employee"), tr("Department"), tr("Status")]} empty={!emps.loading && !emps.data?.length ? tr("No active employees.") : ""}>
      {emps.data?.map((e: any) => <tr key={e.id}><Td className="font-medium">{tr(e.employee_no)} · {tr(e.full_name)}</Td><Td>{e.department_name || "—"}</Td>
        <Td><div className="w-44"><Select value={st(e.id)} onChange={(ev: any) => ev.target.value && mark(e.id, ev.target.value)}><option value="">{tr("not marked")}</option>{ATT.map(([a, b]) => <option key={a} value={a}>{tr(b)}</option>)}</Select></div></Td></tr>)}</Table></Card></div>);
}

function Payroll() {
  const list = useLoad(() => fetchAll("/hr/payroll/"), []);
  const [form, setForm] = useState(false); const [open, setOpen] = useState<number | null>(null);
  const now = new Date();
  return (<div><div className="flex justify-between items-center mb-3"><div className="text-sm text-muted max-w-2xl">{tr("One payroll per month. Create it (amounts are calculated from each employee’s pay), adjust overtime and deductions, then finance approves, pays and later remits tax and pension.")}</div>
    <Button onClick={() => setForm(true)}><Plus size={15} />{tr("New monthly payroll")}</Button></div><ErrorBox msg={list.error} />
    <Card><Table head={[tr("Month"), tr("Employees"), tr("Gross"), tr("Income tax"), tr("Pension (ee + er)"), tr("Net pay"), tr("Status"), ""]} empty={!list.loading && !list.data?.length ? tr("No payroll yet.") : ""}>
      {list.data?.map((r: any) => <tr key={r.id}><Td className="font-medium">{tr(MONTHS[r.month - 1])} {tr(r.year)}</Td><Td className="num">{tr(r.employees)}</Td><Td className="num">{money(r.gross)}</Td><Td className="num">{money(r.income_tax)}</Td>
        <Td className="num">{money(Number(r.employee_pension) + Number(r.employer_pension))}</Td><Td className="num">{money(r.net_pay)}</Td>
        <Td><Badge tone={TONE[r.status]}>{tr(r.status)}</Badge>{r.remitted_at && <Badge tone="blue">remitted</Badge>}</Td><Td><Button small variant="ghost" onClick={() => setOpen(r.id)}>{tr("Open")}</Button></Td></tr>)}</Table></Card>
    {form && <FormModal title={tr("New monthly payroll")} onClose={() => setForm(false)} initial={{ year: now.getFullYear(), month: now.getMonth() + 1 }} fields={[
      { k: "month", label: tr("Month"), type: "select", required: true, options: MONTHS.map((m, i) => [String(i + 1), m]) }, { k: "year", label: tr("Year"), type: "number", required: true }]}
      onSubmit={async (v) => { const r = await api("/hr/payroll/", { method: "POST", body: { year: Number(v.year), month: Number(v.month) } }); list.reload(); setOpen(r.id); }} />}
    {open !== null && <RunDetail id={open} onClose={() => { setOpen(null); list.reload(); }} />}</div>);
}

function RunDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const d = useLoad(() => api(`/hr/payroll/${id}/`), [id]);
  const [edit, setEdit] = useState<any>(null); const [pay, setPay] = useState<string | null>(null); const r = d.data;
  const post = (a: string, body: any = {}) => act(() => api(`/hr/payroll/${id}/${a}/`, { method: "POST", body }), d.reload);
  return (<Modal title={r ? tr("Payroll {0} {1} · {2}", MONTHS[r.month - 1], r.year, r.status) : tr("Payroll")} onClose={onClose} wide>
    <ErrorBox msg={d.error} />
    {r && <div className="space-y-3">
      {(r.warnings || []).map((w: string, i: number) => <div key={i} className="text-sm rounded-lg bg-warning/10 text-warning px-3 py-2 border border-warning/30">{tr(w)}</div>)}
      <div className="overflow-x-auto"><Table head={[tr("Employee"), tr("Basic"), tr("Allowances"), tr("Extra pay"), tr("Overtime"), tr("Gross"), tr("Income tax"), tr("Employee pension"), tr("Employer pension"), tr("Other ded."), tr("Net pay"), ""]}>
        {r.lines.map((l: any) => <tr key={l.id}><Td className="font-medium">{tr(l.employee_no)} · {tr(l.employee_name)}</Td><Td className="num">{money(l.basic)}</Td>
          <Td className="num">{money(Number(l.allowance_taxable) + Number(l.allowance_nontaxable))}</Td><Td className="num">{money(l.component_earnings)}</Td><Td className="num">{money(l.overtime)}</Td><Td className="num">{money(l.gross)}</Td>
          <Td className="num">{money(l.income_tax)}</Td><Td className="num">{money(l.employee_pension)}</Td><Td className="num">{money(l.employer_pension)}</Td><Td className="num">{money(Number(l.other_deduction) + Number(l.component_deductions))}</Td><Td className="num font-medium">{money(l.net_pay)}</Td>
          <Td>{r.status === "draft" && <Button small variant="ghost" onClick={() => setEdit(l)}>{tr("Adjust")}</Button>}</Td></tr>)}
        <tr className="font-semibold"><Td>{tr("Total")}</Td><Td /><Td /><Td /><Td /><Td className="num">{money(r.gross)}</Td><Td className="num">{money(r.income_tax)}</Td><Td className="num">{money(r.employee_pension)}</Td><Td className="num">{money(r.employer_pension)}</Td><Td className="num">{money(r.other_deductions)}</Td><Td className="num">{money(r.net_pay)}</Td><Td /></tr></Table></div>
      <div className="text-xs text-muted">{tr("The company also pays employer pension of {0} on top. Accounting entries are made when the payroll is approved, paid and remitted.", money(r.employer_pension))}</div>
      <div className="flex flex-wrap gap-2 justify-end">
        <Button variant="ghost" onClick={() => window.print()}><Printer size={14} />{tr("Print")}</Button>
        {r.status === "draft" && <><Button variant="danger" onClick={() => act(async () => { await api(`/hr/payroll/${id}/`, { method: "DELETE" }); onClose(); })}>{tr("Delete draft")}</Button><Button onClick={() => post("approve")}>{tr("Approve payroll")}</Button></>}
        {r.status === "approved" && <Button onClick={() => setPay("pay")}>{tr("Pay salaries")}</Button>}
        {r.status !== "draft" && !r.remitted_at && <Button variant="ghost" onClick={() => setPay("remit")}>{tr("Pay tax & pension to authorities")}</Button>}</div></div>}
    {edit && <FormModal title={tr("Adjust {0}", edit.employee_name)} onClose={() => setEdit(null)} initial={edit} fields={[
      { k: "overtime", label: tr("Overtime pay"), type: "number", step: "0.01" }, { k: "other_deduction", label: tr("Other deductions (advance, penalty…)"), type: "number", step: "0.01", hint: (edit.components || []).length ? tr("Already applied automatically: {0}", (edit.components || []).map((c: any) => `${c.name} ${c.kind === "earning" ? "+" : "−"}${money(c.amount)}`).join(", ")) : undefined }]}
      onSubmit={async (v) => { await api(`/hr/payroll/${id}/lines/${edit.id}/`, { method: "PATCH", body: { overtime: v.overtime || 0, other_deduction: v.other_deduction || 0 } }); d.reload(); }} />}
    {pay && <FormModal title={pay === "pay" ? tr("Pay salaries") : tr("Pay income tax and pension")} onClose={() => setPay(null)} initial={{ date: today(), method: "bank_transfer" }} fields={[
      { k: "date", label: tr("Date"), type: "date", required: true }, { k: "method", label: tr("Paid from"), type: "select", options: METHODS, required: true }]}
      onSubmit={async (v) => { await api(`/hr/payroll/${id}/${pay}/`, { method: "POST", body: v }); d.reload(); }} />}
  </Modal>);
}

export function PensionSettings() {
  const d = useLoad(() => api("/hr/pension-settings/"), []);
  const [edit, setEdit] = useState(false);
  const x = d.data;
  return (<Card><div className="p-4 text-sm space-y-1 mb-3">
    <div className="font-semibold">{tr("Pension settings")}</div>
    <ErrorBox msg={d.error} />
    {x && <>
      <div>{tr("Employee pension (withheld from pay)")}: <b>{x.employee_percent}%</b> {tr("of basic salary")}</div>
      <div>{tr("Employer pension (paid by the company on top)")}: <b>{x.employer_percent}%</b> {tr("of basic salary")}</div>
      <div>{tr("Employee pension reduces taxable income")}: <b>{x.reduces_taxable ? tr("Yes") : tr("No")}</b></div>
      <div className="text-xs text-muted pt-1">{tr("Posted to")}: {x.accounts.map((a: any) => `${tr(a.label)} ${a.code} ${tr(a.name)}`).join(" · ")}</div>
      <div className="text-xs text-muted">{tr("A change applies to payrolls approved from now on; a draft payroll is recalculated with the new percentages when it is approved.")}</div>
      <Button small onClick={() => setEdit(true)}>{tr("Edit")}</Button></>}
    {edit && x && <FormModal title={tr("Pension settings")} initial={x} onClose={() => setEdit(false)} fields={[
      { k: "employee_percent", label: tr("Employee pension (% of basic salary)"), type: "number", step: "1", required: true },
      { k: "employer_percent", label: tr("Employer pension (% of basic salary)"), type: "number", step: "1", required: true },
      { k: "reduces_taxable", label: tr("Employee pension reduces taxable income"), type: "checkbox" }]}
      onSubmit={async (v) => { await api("/hr/pension-settings/", { method: "PUT", body: { employee_percent: Number(v.employee_percent), employer_percent: Number(v.employer_percent), reduces_taxable: !!v.reduces_taxable } }); d.reload(); }} />}
  </div></Card>);
}

function TaxTable() {
  const d = useLoad(() => api("/hr/tax-brackets/"), []);
  const [rows, setRows] = useState<any[] | null>(null); const [err, setErr] = useState(""); const [eff, setEff] = useState("");
  const cur = rows || d.data || [];
  const set = (i: number, k: string, v: string) => setRows(cur.map((r: any, j: number) => (j === i ? { ...r, [k]: v } : r)));
  return (<div className="max-w-3xl"><PensionSettings /><div className="text-sm text-muted mb-3">{tr("Monthly income-tax table: tax = taxable pay × rate − deduction, using the highest bracket whose lower limit the pay reaches. The values shown are a starting point only:")}{" "}<b>{tr("have your accountant confirm them against the current law before running a real payroll.")}</b>{" "}{tr("Pension percentages are under System Administration → Settings → Payroll.")}</div>
    <ErrorBox msg={err || d.error} />
    <div className="text-sm mb-2">{tr("Table in force today: effective from")}{" "}<b>{d.data?.[0]?.effective_from || "—"}</b>{d.data?.[0]?.is_default && <span className="ml-2 text-warning">{tr("· built-in starting table, not yet confirmed")}</span>}{tr(". Payroll always reads the table saved here: a draft payroll is recalculated from it when approved, and an older month keeps the table that applied to it.")}</div>
    <Card><Table head={[tr("Pay from"), tr("Rate %"), tr("Deduction")]}>{cur.map((r: any, i: number) => <tr key={i}>
      <Td><input className="tv-input w-32" value={r.lower} onChange={(e) => set(i, "lower", e.target.value)} /></Td><Td><input className="tv-input w-24" value={r.rate} onChange={(e) => set(i, "rate", e.target.value)} /></Td>
      <Td><input className="tv-input w-32" value={r.deduction} onChange={(e) => set(i, "deduction", e.target.value)} /></Td></tr>)}</Table></Card>
    <div className="flex gap-2 justify-end items-center mt-3"><label className="text-xs text-muted">{tr("New table effective from (empty = edit the table in force)")}</label><input type="date" className="tv-input w-40" value={eff} onChange={(e) => setEff(e.target.value)} />
      <Button variant="ghost" onClick={() => setRows([...cur, { lower: "", rate: "", deduction: "0" }])}>{tr("Add bracket")}</Button>
      {rows && <Button variant="ghost" onClick={() => setRows(null)}>{tr("Undo")}</Button>}
      <Button disabled={!rows} onClick={async () => { setErr(""); try { const n = await api("/hr/tax-brackets/", { method: "PUT", body: { brackets: cur.map((r: any) => ({ lower: r.lower, rate: r.rate, deduction: r.deduction })), effective_from: eff || undefined } }); setRows(null); d.reload(); void n; } catch (e: any) { setErr(e.message); } }}>{tr("Save table")}</Button></div></div>);
}

const KINDS: [string, string][] = [["earning", "Earning (added to pay)"], ["deduction", "Deduction (taken from pay)"]];
const CALCS: [string, string][] = [["fixed", "Fixed amount per month"], ["percent_basic", "Percent of basic salary"]];
function PayComponents() {
  const list = useLoad(() => fetchAll("/hr/components/"), []);
  const [form, setForm] = useState<any>(null);
  return (<div>
    <div className="flex justify-between items-center mb-3 gap-3"><div className="text-sm text-muted max-w-3xl">{tr("Define extra salary components once. Every active component gets its own field on each employee record and is applied automatically in every monthly payroll. An earning can be taxable or not and can count towards pension; a deduction can be taken before income tax (reduces taxable pay) or after it.")}</div>
      <Button onClick={() => setForm({})}><Plus size={15} />{tr("New component")}</Button></div>
    <ErrorBox msg={list.error} />
    <Card><Table head={[tr("Name"), tr("Type"), tr("How it is worked out"), tr("Tax"), tr("Pension"), tr("Default"), tr("Status"), ""]} empty={!list.loading && !list.data?.length ? tr("No components yet. Basic salary, allowances, overtime, income tax and pension are always included.") : ""}>
      {list.data?.map((c: any) => <tr key={c.id} className="hover:bg-surface2/60"><Td className="font-medium">{tr(c.name)}</Td><Td><Badge tone={c.kind === "earning" ? "green" : "amber"}>{tr(c.kind === "earning" ? "Earning" : "Deduction")}</Badge></Td>
        <Td>{tr(CALCS.find((x) => x[0] === c.calc)?.[1])}</Td>
        <Td>{c.kind === "earning" ? (c.taxable ? tr("Taxable") : tr("Not taxed")) : (c.taxable ? tr("Before income tax") : tr("After income tax"))}</Td>
        <Td>{c.kind === "earning" && c.pension_applies ? tr("Counts") : "—"}</Td><Td className="num">{c.calc === "percent_basic" ? `${c.default_amount}%` : money(c.default_amount)}</Td>
        <Td><Badge tone={c.is_active ? "green" : "gray"}>{c.is_active ? tr("Active") : tr("Off")}</Badge></Td>
        <Td><div className="flex gap-1.5 justify-end"><Button small variant="ghost" onClick={() => setForm(c)}>{tr("Edit")}</Button><DeleteBtn path={`/hr/components/${c.id}/`} what={c.name} onDone={list.reload} /></div></Td></tr>)}</Table></Card>
    {form && <FormModal title={form.id ? tr("Edit {0}", form.name) : tr("New component")} onClose={() => setForm(null)} initial={form} fields={[
      { k: "name", label: tr("Name"), required: true, hint: tr("e.g. Transport allowance, Staff loan repayment") },
      { k: "kind", label: tr("Type"), type: "select", options: KINDS, required: true, def: "earning" },
      { k: "calc", label: tr("How it is worked out"), type: "select", options: CALCS, required: true, def: "fixed" },
      { k: "taxable", label: tr("Tax applies (earning: taxable pay · deduction: taken before income tax)"), type: "checkbox", def: true },
      { k: "pension_applies", label: tr("Counts towards pension (earning only)"), type: "checkbox", def: false },
      { k: "default_amount", label: tr("Default amount (or percent)"), type: "number", step: "0.01", def: 0, hint: tr("Given to every current employee when you save a new component; changeable per person on the employee record.") },
      { k: "is_active", label: tr("Active"), type: "checkbox", def: true }]}
      onSubmit={async (v) => { const body = { name: v.name, kind: v.kind, calc: v.calc, taxable: !!v.taxable, pension_applies: v.kind === "earning" && !!v.pension_applies, default_amount: v.default_amount || 0, is_active: !!v.is_active };
        const r = form.id ? await api(`/hr/components/${form.id}/`, { method: "PATCH", body }) : await api("/hr/components/", { method: "POST", body }); list.reload(); return r; }} />}
  </div>);
}
