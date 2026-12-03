import { useState } from "react";
import { Plus, Printer } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { DocsBtn } from "../Attachments";
import { Badge, Button, Card, ErrorBox, FormModal, Input, Modal, PageHeader, Select, Stat, Table, Tabs, Td, act, today, useLoad, fmtDate } from "../ui";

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
  const tabs: [string, string][] = [["people", "Employees"], ["departments", "Departments"], ["leave", "Leave"], ["attendance", "Attendance"], ["payroll", "Payroll"], ["tax", "Tax & pension"]];
  if (user?.settings?.__none) return null;
  return (<div><PageHeader title="Human resources" /><Overview /><Tabs tabs={tabs} value={tab} onChange={setTab} />
    {tab === "people" && <People />}{tab === "departments" && <Departments />}{tab === "leave" && <Leave />}{tab === "attendance" && <Attendance />}
    {tab === "payroll" && <Payroll />}{tab === "tax" && <TaxTable />}</div>);
}

function Overview() {
  const s = useLoad(() => api("/hr/summary/"), []);
  const d = s.data;
  if (s.error) return <ErrorBox msg={s.error} />;
  if (!d) return null;
  return <div className="grid gap-3 grid-cols-2 lg:grid-cols-4 mb-4"><Stat label="Employees" value={String(d.headcount)} sub={d.by_department.slice(0, 2).map((x: any) => `${x.name} ${x.count}`).join(" · ")} />
    <Stat label="On leave today" value={String(d.on_leave_today)} sub={`${d.pending_leave} request(s) waiting`} /><Stat label="Monthly basic pay" value={money(d.monthly_basic)} />
    <Stat label="Last payroll" value={d.last_payroll ? `${MONTHS[d.last_payroll.month - 1]} ${d.last_payroll.year}` : "—"} sub={d.last_payroll ? `net ${money(d.last_payroll.net_pay)} · ${d.last_payroll.status}` : "none yet"} /></div>;
}

function People() {
  const list = useLoad(() => fetchAll("/hr/employees/"), []);
  const deps = useLoad(() => fetchAll("/hr/departments/"), []);
  const [form, setForm] = useState<any>(null); const [q, setQ] = useState(""); const [all, setAll] = useState(false);
  const rows = (list.data || []).filter((e: any) => (all || e.status !== "terminated") && (`${e.full_name} ${e.employee_no} ${e.job_title}`).toLowerCase().includes(q.toLowerCase()));
  return (<div>
    <div className="flex flex-wrap gap-2 items-center mb-3"><input className="tv-input max-w-xs" placeholder="Search name, number, job…" value={q} onChange={(e) => setQ(e.target.value)} />
      <label className="text-sm flex items-center gap-1.5"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />Show people who left</label>
      <div className="ml-auto"><Button onClick={() => setForm({})}><Plus size={15} />New employee</Button></div></div>
    <ErrorBox msg={list.error} />
    <Card><Table head={["No.", "Name", "Job", "Department", "Type", "Basic pay", "Annual leave left", "Status", ""]} empty={!list.loading && !rows.length ? "No employees yet." : ""}>
      {rows.map((e: any) => <tr key={e.id} className="hover:bg-surface2/60"><Td className="num">{e.employee_no}</Td><Td className="font-medium">{e.full_name}</Td><Td>{e.job_title || "—"}</Td><Td>{e.department_name || "—"}</Td>
        <Td>{TYPES.find((x) => x[0] === e.employment_type)?.[1]}</Td><Td className="num">{money(e.basic_salary)}</Td><Td className="num">{e.leave?.remaining}</Td>
        <Td><Badge tone={TONE[e.status]}>{STATUSES.find((x) => x[0] === e.status)?.[1]}</Badge></Td>
        <Td><div className="flex gap-1.5 justify-end"><Button small variant="ghost" onClick={() => setForm(e)}>Open</Button><DocsBtn target="hr.Employee" id={e.id} /></div></Td></tr>)}</Table></Card>
    {form && <FormModal title={form.id ? `${form.employee_no} · ${form.full_name}` : "New employee"} wide docs="hr.Employee" onClose={() => setForm(null)}
      initial={{ ...form, department: form.department ? String(form.department) : "" }} fields={[
        { k: "full_name", label: "Full name", required: true }, { k: "gender", label: "Gender", type: "select", options: [["M", "Male"], ["F", "Female"]] },
        { k: "date_of_birth", label: "Date of birth", type: "date" }, { k: "phone", label: "Phone" }, { k: "email", label: "Email" }, { k: "address", label: "Address" },
        { k: "national_id", label: "National ID / Kebele ID" }, { k: "tin", label: "TIN (tax number)" }, { k: "pension_no", label: "Pension number" },
        { k: "department", label: "Department", type: "select", options: deps.data?.filter((d: any) => d.is_active).map((d: any) => [String(d.id), d.name]) },
        { k: "job_title", label: "Job title" }, { k: "employment_type", label: "Employment type", type: "select", options: TYPES, def: "permanent" },
        { k: "status", label: "Status", type: "select", options: STATUSES, def: "active", hint: "People are never deleted: choose ‘Left the company’ and enter the end date." },
        { k: "hire_date", label: "Hire date", type: "date", required: true, def: today() }, { k: "end_date", label: "End date (if left)", type: "date" },
        { k: "basic_salary", label: "Basic salary per month", type: "number", step: "0.01", required: true, def: 0 },
        { k: "allowance_taxable", label: "Taxable allowances per month", type: "number", step: "0.01", def: 0, hint: "e.g. position or responsibility allowance" },
        { k: "allowance_nontaxable", label: "Non-taxable allowances per month", type: "number", step: "0.01", def: 0, hint: "e.g. transport within the legal limit" },
        { k: "pension_applies", label: "Pension applies", type: "checkbox", def: true }, { k: "annual_leave_days", label: "Annual leave days", type: "number", def: 16 },
        { k: "bank_name", label: "Bank" }, { k: "bank_account", label: "Bank account number" },
        { k: "emergency_name", label: "Emergency contact" }, { k: "emergency_phone", label: "Emergency phone" }, { k: "notes", label: "Notes", type: "textarea" }]}
      onSubmit={async (v) => {
        const body: any = { ...v, department: v.department ? Number(v.department) : null, end_date: v.end_date || null, date_of_birth: v.date_of_birth || null };
        delete body.leave; delete body.department_name;
        const r = form.id ? await api(`/hr/employees/${form.id}/`, { method: "PATCH", body }) : await api("/hr/employees/", { method: "POST", body });
        list.reload(); return r; }} />}
  </div>);
}

function Departments() {
  const list = useLoad(() => fetchAll("/hr/departments/"), []);
  const [form, setForm] = useState<any>(null);
  return (<div><div className="flex justify-end mb-3"><Button onClick={() => setForm({})}><Plus size={15} />New department</Button></div><ErrorBox msg={list.error} />
    <Card><Table head={["Department", "Employees", "Status", ""]} empty={!list.loading && !list.data?.length ? "Add departments such as Security, Cleaning, Maintenance, Leasing, Finance." : ""}>
      {list.data?.map((d: any) => <tr key={d.id}><Td className="font-medium">{d.name}</Td><Td className="num">{d.employees}</Td><Td><Badge tone={d.is_active ? "green" : "gray"}>{d.is_active ? "Active" : "Off"}</Badge></Td>
        <Td><div className="flex gap-1.5 justify-end"><Button small variant="ghost" onClick={() => setForm(d)}>Edit</Button>
          <Button small variant="ghost" onClick={() => act(() => api(`/hr/departments/${d.id}/`, { method: "PATCH", body: { is_active: !d.is_active } }), list.reload)}>{d.is_active ? "Switch off" : "Switch on"}</Button></div></Td></tr>)}</Table></Card>
    {form && <FormModal title={form.id ? "Edit department" : "New department"} onClose={() => setForm(null)} initial={form} fields={[{ k: "name", label: "Name", required: true }]}
      onSubmit={async (v) => { form.id ? await api(`/hr/departments/${form.id}/`, { method: "PATCH", body: { name: v.name } }) : await api("/hr/departments/", { method: "POST", body: { name: v.name } }); list.reload(); }} />}</div>);
}

function Leave() {
  const list = useLoad(() => fetchAll("/hr/leaves/"), []);
  const emps = useLoad(() => fetchAll("/hr/employees/?status=active"), []);
  const [form, setForm] = useState(false);
  const run = (id: number, a: string) => act(() => api(`/hr/leaves/${id}/${a}/`, { method: "POST", body: {} }), list.reload);
  return (<div><div className="flex justify-end mb-3"><Button onClick={() => setForm(true)}><Plus size={15} />New leave request</Button></div><ErrorBox msg={list.error} />
    <Card><Table head={["Employee", "Type", "From", "To", "Days", "Reason", "Status", ""]} empty={!list.loading && !list.data?.length ? "No leave requests." : ""}>
      {list.data?.map((l: any) => <tr key={l.id}><Td className="font-medium">{l.employee_no} · {l.employee_name}</Td><Td>{LEAVES.find((x) => x[0] === l.kind)?.[1]}</Td><Td>{fmtDate(l.start_date)}</Td><Td>{fmtDate(l.end_date)}</Td>
        <Td className="num">{l.days}</Td><Td>{l.reason || "—"}</Td><Td><Badge tone={TONE[l.status]}>{l.status}</Badge></Td>
        <Td><div className="flex gap-1.5 justify-end">{l.status === "pending" && <><Button small onClick={() => run(l.id, "approve")}>Approve</Button><Button small variant="danger" onClick={() => run(l.id, "reject")}>Reject</Button></>}
          {(l.status === "pending" || l.status === "approved") && <Button small variant="ghost" onClick={() => run(l.id, "cancel")}>Cancel</Button>}</div></Td></tr>)}</Table></Card>
    {form && <FormModal title="New leave request" onClose={() => setForm(false)} fields={[
      { k: "employee", label: "Employee", type: "select", required: true, options: emps.data?.map((e: any) => [String(e.id), `${e.employee_no} · ${e.full_name}`]) },
      { k: "kind", label: "Type", type: "select", options: LEAVES, def: "annual" }, { k: "start_date", label: "From", type: "date", required: true }, { k: "end_date", label: "To", type: "date", required: true },
      { k: "days", label: "Days (empty = every calendar day)", type: "number", step: "0.5", hint: "Enter fewer days if weekends or holidays are inside the dates." }, { k: "reason", label: "Reason" }]}
      onSubmit={async (v) => { await api("/hr/leaves/", { method: "POST", body: { ...v, employee: Number(v.employee), days: v.days || null } }); list.reload(); }} />}</div>);
}

function Attendance() {
  const [day, setDay] = useState(today());
  const emps = useLoad(() => fetchAll("/hr/employees/?status=active"), []);
  const recs = useLoad(() => fetchAll(`/hr/attendance/?date=${day}`), [day]);
  const st = (id: number) => recs.data?.find((r: any) => r.employee === id)?.status || "";
  const mark = (id: number, status: string) => act(() => api("/hr/attendance/", { method: "POST", body: { employee: id, date: day, status } }), recs.reload);
  return (<div><div className="flex flex-wrap gap-2 items-end mb-3"><div><Input label="Day" type="date" value={day} onChange={(e: any) => setDay(e.target.value)} /></div>
    <Button variant="ghost" onClick={() => act(() => api("/hr/attendance/bulk/", { method: "POST", body: { date: day, status: "present" } }), recs.reload)}>Mark everyone not yet marked as present</Button></div>
    <ErrorBox msg={recs.error || emps.error} />
    <Card><Table head={["Employee", "Department", "Status"]} empty={!emps.loading && !emps.data?.length ? "No active employees." : ""}>
      {emps.data?.map((e: any) => <tr key={e.id}><Td className="font-medium">{e.employee_no} · {e.full_name}</Td><Td>{e.department_name || "—"}</Td>
        <Td><div className="w-44"><Select value={st(e.id)} onChange={(ev: any) => ev.target.value && mark(e.id, ev.target.value)}><option value="">not marked</option>{ATT.map(([a, b]) => <option key={a} value={a}>{b}</option>)}</Select></div></Td></tr>)}</Table></Card></div>);
}

function Payroll() {
  const list = useLoad(() => fetchAll("/hr/payroll/"), []);
  const [form, setForm] = useState(false); const [open, setOpen] = useState<number | null>(null);
  const now = new Date();
  return (<div><div className="flex justify-between items-center mb-3"><div className="text-sm text-muted max-w-2xl">One payroll per month. Create it (amounts are calculated from each employee’s pay), adjust overtime and deductions, then finance approves, pays and later remits tax and pension.</div>
    <Button onClick={() => setForm(true)}><Plus size={15} />New monthly payroll</Button></div><ErrorBox msg={list.error} />
    <Card><Table head={["Month", "Employees", "Gross", "Income tax", "Pension (ee + er)", "Net pay", "Status", ""]} empty={!list.loading && !list.data?.length ? "No payroll yet." : ""}>
      {list.data?.map((r: any) => <tr key={r.id}><Td className="font-medium">{MONTHS[r.month - 1]} {r.year}</Td><Td className="num">{r.employees}</Td><Td className="num">{money(r.gross)}</Td><Td className="num">{money(r.income_tax)}</Td>
        <Td className="num">{money(Number(r.employee_pension) + Number(r.employer_pension))}</Td><Td className="num">{money(r.net_pay)}</Td>
        <Td><Badge tone={TONE[r.status]}>{r.status}</Badge>{r.remitted_at && <Badge tone="blue">remitted</Badge>}</Td><Td><Button small variant="ghost" onClick={() => setOpen(r.id)}>Open</Button></Td></tr>)}</Table></Card>
    {form && <FormModal title="New monthly payroll" onClose={() => setForm(false)} initial={{ year: now.getFullYear(), month: now.getMonth() + 1 }} fields={[
      { k: "month", label: "Month", type: "select", required: true, options: MONTHS.map((m, i) => [String(i + 1), m]) }, { k: "year", label: "Year", type: "number", required: true }]}
      onSubmit={async (v) => { const r = await api("/hr/payroll/", { method: "POST", body: { year: Number(v.year), month: Number(v.month) } }); list.reload(); setOpen(r.id); }} />}
    {open !== null && <RunDetail id={open} onClose={() => { setOpen(null); list.reload(); }} />}</div>);
}

function RunDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const d = useLoad(() => api(`/hr/payroll/${id}/`), [id]);
  const [edit, setEdit] = useState<any>(null); const [pay, setPay] = useState<string | null>(null); const r = d.data;
  const post = (a: string, body: any = {}) => act(() => api(`/hr/payroll/${id}/${a}/`, { method: "POST", body }), d.reload);
  return (<Modal title={r ? `Payroll ${MONTHS[r.month - 1]} ${r.year} · ${r.status}` : "Payroll"} onClose={onClose} wide>
    <ErrorBox msg={d.error} />
    {r && <div className="space-y-3">
      {(r.warnings || []).map((w: string, i: number) => <div key={i} className="text-sm rounded-lg bg-warning/10 text-warning px-3 py-2 border border-warning/30">{w}</div>)}
      <div className="overflow-x-auto"><Table head={["Employee", "Basic", "Allowances", "Overtime", "Gross", "Income tax", "Pension", "Other ded.", "Net pay", ""]}>
        {r.lines.map((l: any) => <tr key={l.id}><Td className="font-medium">{l.employee_no} · {l.employee_name}</Td><Td className="num">{money(l.basic)}</Td>
          <Td className="num">{money(Number(l.allowance_taxable) + Number(l.allowance_nontaxable))}</Td><Td className="num">{money(l.overtime)}</Td><Td className="num">{money(l.gross)}</Td>
          <Td className="num">{money(l.income_tax)}</Td><Td className="num">{money(l.employee_pension)}</Td><Td className="num">{money(l.other_deduction)}</Td><Td className="num font-medium">{money(l.net_pay)}</Td>
          <Td>{r.status === "draft" && <Button small variant="ghost" onClick={() => setEdit(l)}>Adjust</Button>}</Td></tr>)}
        <tr className="font-semibold"><Td>Total</Td><Td /><Td /><Td /><Td className="num">{money(r.gross)}</Td><Td className="num">{money(r.income_tax)}</Td><Td className="num">{money(r.employee_pension)}</Td><Td className="num">{money(r.other_deductions)}</Td><Td className="num">{money(r.net_pay)}</Td><Td /></tr></Table></div>
      <div className="text-xs text-muted">The company also pays employer pension of {money(r.employer_pension)} on top. Accounting entries are made when the payroll is approved, paid and remitted.</div>
      <div className="flex flex-wrap gap-2 justify-end">
        <Button variant="ghost" onClick={() => window.print()}><Printer size={14} />Print</Button>
        {r.status === "draft" && <><Button variant="danger" onClick={() => act(async () => { await api(`/hr/payroll/${id}/`, { method: "DELETE" }); onClose(); })}>Delete draft</Button><Button onClick={() => post("approve")}>Approve payroll</Button></>}
        {r.status === "approved" && <Button onClick={() => setPay("pay")}>Pay salaries</Button>}
        {r.status !== "draft" && !r.remitted_at && <Button variant="ghost" onClick={() => setPay("remit")}>Pay tax &amp; pension to authorities</Button>}</div></div>}
    {edit && <FormModal title={`Adjust ${edit.employee_name}`} onClose={() => setEdit(null)} initial={edit} fields={[
      { k: "overtime", label: "Overtime pay", type: "number", step: "0.01" }, { k: "other_deduction", label: "Other deductions (advance, penalty…)", type: "number", step: "0.01" }]}
      onSubmit={async (v) => { await api(`/hr/payroll/${id}/lines/${edit.id}/`, { method: "PATCH", body: { overtime: v.overtime || 0, other_deduction: v.other_deduction || 0 } }); d.reload(); }} />}
    {pay && <FormModal title={pay === "pay" ? "Pay salaries" : "Pay income tax and pension"} onClose={() => setPay(null)} initial={{ date: today(), method: "bank_transfer" }} fields={[
      { k: "date", label: "Date", type: "date", required: true }, { k: "method", label: "Paid from", type: "select", options: METHODS, required: true }]}
      onSubmit={async (v) => { await api(`/hr/payroll/${id}/${pay}/`, { method: "POST", body: v }); d.reload(); }} />}
  </Modal>);
}

function TaxTable() {
  const d = useLoad(() => api("/hr/tax-brackets/"), []);
  const [rows, setRows] = useState<any[] | null>(null); const [err, setErr] = useState(""); const [eff, setEff] = useState("");
  const cur = rows || d.data || [];
  const set = (i: number, k: string, v: string) => setRows(cur.map((r: any, j: number) => (j === i ? { ...r, [k]: v } : r)));
  return (<div className="max-w-3xl"><div className="text-sm text-muted mb-3">Monthly income-tax table: tax = taxable pay × rate − deduction, using the highest bracket whose lower limit the pay reaches. The values shown are a starting point only: <b>have your accountant confirm them against the current law before running a real payroll.</b> Pension percentages are under System Administration → Settings → Payroll.</div>
    <ErrorBox msg={err || d.error} />
    <div className="text-sm mb-2">Table in force today: effective from <b>{d.data?.[0]?.effective_from || "—"}</b>{d.data?.[0]?.is_default && <span className="ml-2 text-warning">· built-in starting table, not yet confirmed</span>}. Payroll always reads the table saved here: a draft payroll is recalculated from it when approved, and an older month keeps the table that applied to it.</div>
    <Card><Table head={["Pay from", "Rate %", "Deduction"]}>{cur.map((r: any, i: number) => <tr key={i}>
      <Td><input className="tv-input w-32" value={r.lower} onChange={(e) => set(i, "lower", e.target.value)} /></Td><Td><input className="tv-input w-24" value={r.rate} onChange={(e) => set(i, "rate", e.target.value)} /></Td>
      <Td><input className="tv-input w-32" value={r.deduction} onChange={(e) => set(i, "deduction", e.target.value)} /></Td></tr>)}</Table></Card>
    <div className="flex gap-2 justify-end items-center mt-3"><label className="text-xs text-muted">New table effective from (empty = edit the table in force)</label><input type="date" className="tv-input w-40" value={eff} onChange={(e) => setEff(e.target.value)} />
      <Button variant="ghost" onClick={() => setRows([...cur, { lower: "", rate: "", deduction: "0" }])}>Add bracket</Button>
      {rows && <Button variant="ghost" onClick={() => setRows(null)}>Undo</Button>}
      <Button disabled={!rows} onClick={async () => { setErr(""); try { const n = await api("/hr/tax-brackets/", { method: "PUT", body: { brackets: cur.map((r: any) => ({ lower: r.lower, rate: r.rate, deduction: r.deduction })), effective_from: eff || undefined } }); setRows(null); d.reload(); void n; } catch (e: any) { setErr(e.message); } }}>Save table</Button></div></div>);
}
