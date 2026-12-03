import { useEffect, useState } from "react";
import { Plus, ShieldCheck, Users as UsersIcon, Workflow, ClipboardCheck, SlidersHorizontal, ScrollText, LayoutDashboard, Lock, Building } from "lucide-react";
import { api, fetchAll } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, FooterBar, FormModal, PageHeader, Select, Stat, Table, Tabs, Td, act, pretty, toast, useLoad } from "../ui";
import UsersPage from "./Users";
import { AppearanceEditor } from "./Appearance";
import { setCompany } from "../api";

const TABS: [string, string][] = [["overview", "Overview"], ["company", "Company"], ["companies", "Companies"], ["appearance", "Appearance"], ["users", "Users"], ["roles", "Roles & permissions"], ["workflows", "Workflows"], ["approvals", "Approvals"], ["settings", "Settings"], ["audit", "Audit trail"], ["demo", "Demo data"]];
const when = (s: any) => (s ? String(s).slice(0, 16).replace("T", " ") : "—");

/* ------------------------------------------------------------------ overview */
function Overview({ go }: { go: (t: string) => void }) {
  const o = useLoad(() => api("/sysadmin/overview/"), []);
  const d = o.data;
  return (<div className="space-y-4">
    <ErrorBox msg={o.error} />
    {d && <>
      <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
        <Stat label="Active users" value={String(d.users_active)} sub={`${d.users_disabled} disabled · ${d.never_logged_in} never signed in`} icon={UsersIcon} />
        <Stat label="Custom roles" value={String(d.custom_roles)} sub={`${d.roles_with_overrides} roles with own permissions`} icon={ShieldCheck} />
        <Stat label="Active workflows" value={String(d.workflows_active)} icon={Workflow} />
        <Stat label="Waiting for approval" value={String(d.approvals_waiting)} tone={d.approvals_waiting ? "text-warning" : undefined} icon={ClipboardCheck} />
      </div>
      {d.admins < 2 && <div className="rounded-lg border border-warning/40 bg-warning/10 text-sm p-3">Only {d.admins} company administrator is active. Consider creating a second one so you are never locked out.</div>}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="p-4"><h3 className="font-semibold mb-2">What you can do here</h3>
          <ul className="text-sm space-y-2">
            {([["users", "Create and disable logins, reset passwords, pick each person’s role."], ["roles", "Design your own roles and decide, module by module, who can see or change what."], ["workflows", "Make big payments, bills or discounts wait for a manager’s approval."], ["approvals", "Approve or reject what is waiting for you."], ["settings", "Footer text, brand colour, automatic sign-out, password length, menu behaviour."], ["audit", "See who did what and when (nothing can be edited or deleted)."]] as [string, string][]).map(([k, txt]) =>
              <li key={k}><button onClick={() => go(k)} className="text-primary hover:underline font-medium">{pretty(k)}</button> — <span className="text-muted">{txt}</span></li>)}
          </ul></Card>
        <Card className="p-4"><h3 className="font-semibold mb-2">Licensed modules</h3>
          <div className="flex flex-wrap gap-1.5">{d.modules.map((m: any) => <Badge key={m.module} tone={m.enabled ? "green" : "gray"}>{m.label}{m.valid_until ? ` · to ${m.valid_until}` : ""}</Badge>)}</div>
          <div className="text-xs text-muted mt-2">Modules are switched on by Triple Vox under your licence. Permission levels below can only restrict what a role may do inside a licensed module.</div>
          <h3 className="font-semibold mt-4 mb-2">Latest activity</h3>
          <ul className="text-xs space-y-1">{d.recent.map((r: any, i: number) => <li key={i} className="flex justify-between gap-2"><span><b>{r.user}</b> · {r.action}</span><span className="text-muted num">{when(r.when)}</span></li>)}</ul></Card>
      </div></>}
  </div>);
}

/* ------------------------------------------------------------------ roles & permissions */
const LEVEL_TXT: Record<string, string> = { default: "Standard", none: "No access", read: "View only", write: "View & change" };
function Roles() {
  const cat = useLoad(() => api("/sysadmin/role-catalogue/"), []);
  const matrix = useLoad(() => api("/sysadmin/permission-matrix/"), []);
  const [sel, setSel] = useState("");
  const [perm, setPerm] = useState<any>(null); const [draft, setDraft] = useState<Record<string, string>>({});
  const [form, setForm] = useState<any>(null);
  const roles: any[] = cat.data || [];
  const base = ((): [string, string][] => roles.filter((r) => !r.custom && r.code !== "company_admin").map((r) => [r.code, r.name]))();
  useEffect(() => { if (!sel && roles.length) setSel(roles.find((r) => r.code !== "company_admin")?.code || ""); }, [roles.length]);   // eslint-disable-line
  const loadPerm = () => { if (!sel) return; api(`/sysadmin/permissions/?role=${sel}`).then((p) => { setPerm(p); setDraft(Object.fromEntries(p.modules.map((m: any) => [m.module, m.level]))); }).catch((e) => toast(e.message, "error")); };
  useEffect(loadPerm, [sel]);   // eslint-disable-line
  const dirty = perm && perm.modules.some((m: any) => draft[m.module] !== m.level);
  const save = () => act(() => api("/sysadmin/permissions/", { method: "PUT", body: { role: sel, levels: draft } }), () => { toast("Permissions saved. They apply the next time each person opens a page.", "success"); loadPerm(); matrix.reload(); });
  const cur = roles.find((r) => r.code === sel);
  return (<div className="grid gap-4 lg:grid-cols-[17rem_1fr]">
    <Card className="p-3">
      <div className="flex items-center justify-between mb-2"><h3 className="font-semibold text-sm">Roles</h3><Button small onClick={() => setForm({})}><Plus size={13} />New role</Button></div>
      <ul className="space-y-0.5 max-h-[60vh] overflow-auto">{roles.map((r) => (
        <li key={r.code}><button disabled={!r.editable} onClick={() => setSel(r.code)}
          className={`w-full text-left px-2.5 py-1.5 rounded-lg text-sm flex items-center justify-between gap-2 ${sel === r.code ? "bg-primary/15 text-primary" : "hover:bg-surface2"} ${!r.editable ? "opacity-60" : ""}`}>
          <span className="truncate">{r.name}{r.custom && <span className="ml-1 text-[10px] text-accent">custom</span>}</span>
          {!r.editable ? <Lock size={12} /> : <span className="text-[11px] text-muted num">{r.user_count}</span>}</button></li>))}</ul>
      <div className="text-[11px] text-muted mt-2">Number = people with the role. The company administrator always has full control.</div>
    </Card>
    <div className="space-y-4">
      <Card className="p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-1"><h3 className="font-semibold">{cur ? cur.name : "Choose a role"}</h3>
          <div className="flex gap-2">{cur?.custom && <><Button small variant="ghost" onClick={() => setForm(cur)}>Edit role</Button>
            <Button small variant="danger" onClick={() => act(() => api(`/sysadmin/roles/${cur.id ?? ""}/`, { method: "DELETE" }), () => { setSel(""); cat.reload(); })}>Delete</Button></>}</div></div>
        <div className="text-sm text-muted mb-3">For each module choose what this role may do. <b>Standard</b> keeps the built-in behaviour. <b>No access</b> hides the module. <b>View only</b> allows reading but no changes. <b>View &amp; change</b> allows everything in that module.</div>
        <ErrorBox msg={cat.error} />
        {perm && <div className="overflow-x-auto"><table className="w-full text-sm"><tbody>{perm.modules.map((m: any) => (
          <tr key={m.module} className="border-t border-line"><td className="py-2 pr-3 font-medium">{m.label}{!m.licensed && <span className="ml-2 text-[10px] text-muted">(not licensed)</span>}</td>
            <td className="py-1.5"><div className="inline-flex rounded-lg border border-line overflow-hidden" role="radiogroup" aria-label={m.label}>
              {["default", "none", "read", "write"].map((lv) => <button key={lv} role="radio" aria-checked={draft[m.module] === lv} onClick={() => setDraft({ ...draft, [m.module]: lv })}
                className={`px-2.5 py-1 text-xs transition ${draft[m.module] === lv ? (lv === "none" ? "bg-danger/20 text-danger" : lv === "write" ? "bg-success/20 text-success" : "bg-primary/20 text-primary") + " font-medium" : "hover:bg-surface2 text-muted"}`}>{LEVEL_TXT[lv]}</button>)}</div></td></tr>))}</tbody></table></div>}
        <div className="flex justify-end gap-2 mt-3"><Button variant="ghost" disabled={!dirty} onClick={loadPerm}>Undo changes</Button><Button disabled={!dirty} onClick={save}>Save permissions</Button></div>
      </Card>
      <Card className="p-4"><h3 className="font-semibold mb-2">Roles with their own permissions</h3>
        {matrix.data && (Object.keys(matrix.data.roles).length ? <div className="overflow-x-auto"><table className="text-xs w-full"><thead><tr className="text-left text-muted"><th className="py-1 pr-3">Role</th>{matrix.data.modules.map((m: any) => <th key={m.module} className="px-1.5">{m.label}</th>)}</tr></thead>
          <tbody>{Object.entries(matrix.data.roles).map(([role, lv]: any) => <tr key={role} className="border-t border-line"><td className="py-1 pr-3 font-medium">{roles.find((r) => r.code === role)?.name || pretty(role)}</td>
            {matrix.data.modules.map((m: any) => <td key={m.module} className="px-1.5">{lv[m.module] ? <Badge tone={lv[m.module] === "none" ? "red" : lv[m.module] === "write" ? "green" : "blue"}>{LEVEL_TXT[lv[m.module]]}</Badge> : <span className="text-muted">—</span>}</td>)}</tr>)}</tbody></table></div>
          : <div className="text-sm text-muted">No role has been changed yet: everyone uses the standard behaviour.</div>)}</Card>
    </div>
    {form && <FormModal title={form.id ? `Edit ${form.name}` : "New role"} onClose={() => setForm(null)} initial={form} fields={[
      { k: "name", label: "Role name", required: true, hint: "e.g. Counter clerk" },
      ...(form.id ? [] : [{ k: "code", label: "Short code (letters, numbers, dashes)", required: true, hint: "Cannot be changed later." }]),
      { k: "base_role", label: "Start from", type: "select" as const, options: base, required: true, hint: "The new role behaves like this one until you change its permissions." },
      { k: "description", label: "Description" }]}
      onSubmit={async (v) => { const r = form.id ? await api(`/sysadmin/roles/${form.id}/`, { method: "PATCH", body: { name: v.name, base_role: v.base_role, description: v.description || "" } })
        : await api("/sysadmin/roles/", { method: "POST", body: { name: v.name, code: v.code, base_role: v.base_role, description: v.description || "" } }); cat.reload(); if (!form.id) setSel(r.code); }} />}
  </div>);
}

/* ------------------------------------------------------------------ workflows & approvals */
function Workflows() {
  const list = useLoad(() => fetchAll("/sysadmin/workflows/"), []);
  const ev = useLoad(() => api("/sysadmin/workflows/events/"), []);
  const cat = useLoad(() => api("/sysadmin/role-catalogue/"), []);
  const [form, setForm] = useState<any>(null);
  const evOpts: [string, string][] = ev.data?.map((e: any) => [e.value, e.label]) || [];
  const roleOpts: [string, string][] = cat.data?.filter((r: any) => !r.custom || r.is_active).map((r: any) => [r.code, r.name]) || [];
  return (<div>
    <div className="flex items-center justify-between mb-2 gap-3"><div className="text-sm text-muted max-w-3xl">A workflow says: <i>“when someone does this and the amount is at least this much, a person with this role must approve first.”</i> The person asking is told the request number and waits; the approver decides under <b>Approvals</b>; then the person repeats the action once and it goes through. Users who hold the approving role (and the company administrator) are never blocked.</div>
      <Button onClick={() => setForm({ is_active: true })}><Plus size={15} />New workflow</Button></div>
    <ErrorBox msg={list.error} />
    <Card><Table head={["Name", "When someone…", "Amount from", "Needs approval by", "Status", ""]} empty={!list.loading && !list.data?.length ? "No workflows yet. Everything goes through without extra approval." : ""}>
      {list.data?.map((p: any) => <tr key={p.id} className="hover:bg-surface2/60"><Td className="font-medium">{p.name}</Td><Td>{p.event_label}</Td><Td className="num">{Number(p.min_amount).toLocaleString()}</Td><Td>{p.approver_label}</Td>
        <Td><Badge tone={p.is_active ? "green" : "gray"}>{p.is_active ? "Active" : "Off"}</Badge></Td>
        <Td><div className="flex gap-1.5 justify-end"><Button small variant="ghost" onClick={() => setForm(p)}>Edit</Button>
          <Button small variant="ghost" onClick={() => act(() => api(`/sysadmin/workflows/${p.id}/`, { method: "PATCH", body: { is_active: !p.is_active } }), list.reload)}>{p.is_active ? "Turn off" : "Turn on"}</Button>
          <Button small variant="danger" onClick={() => { if (confirm("Delete this workflow? Requests already made stay in the history.")) act(() => api(`/sysadmin/workflows/${p.id}/`, { method: "DELETE" }), list.reload); }}>Delete</Button></div></Td></tr>)}</Table></Card>
    {form && <FormModal title={form.id ? "Edit workflow" : "New workflow"} onClose={() => setForm(null)} initial={form} fields={[
      { k: "name", label: "Name", required: true, hint: "e.g. Large supplier bills" },
      { k: "event", label: "When someone does this", type: "select", options: evOpts, required: true },
      { k: "min_amount", label: "and the amount is at least", type: "number", step: "0.01", required: true, def: "0" },
      { k: "approver_role", label: "this role must approve", type: "select", options: roleOpts, required: true },
      { k: "is_active", label: "Active", type: "checkbox" }]}
      onSubmit={async (v) => { const body = { name: v.name, event: v.event, min_amount: v.min_amount, approver_role: v.approver_role, is_active: !!v.is_active };
        form.id ? await api(`/sysadmin/workflows/${form.id}/`, { method: "PATCH", body }) : await api("/sysadmin/workflows/", { method: "POST", body }); list.reload(); }} />}
  </div>);
}

export function ApprovalsList() {
  const [scope, setScope] = useState("waiting");
  const list = useLoad(() => fetchAll(`/approvals/?scope=${scope}`), [scope]);
  const [dec, setDec] = useState<any>(null);
  const { user } = useApp();
  return (<div>
    <Tabs tabs={[["waiting", "Waiting"], ["mine", "My requests"], ["all", "Everything"]]} value={scope} onChange={setScope} />
    <ErrorBox msg={list.error} />
    <Card><Table head={["#", "What", "Amount", "Asked by", "Needs", "Status", "When", ""]} empty={!list.loading && !list.data?.length ? "Nothing here." : ""}>
      {list.data?.map((r: any) => <tr key={r.id} className="hover:bg-surface2/60"><Td className="num">{r.id}</Td><Td><div className="font-medium">{r.event_label}</div><div className="text-xs text-muted">{r.summary}</div></Td>
        <Td className="num">{Number(r.amount).toLocaleString()}</Td><Td>{r.requested_by_name}</Td><Td>{r.approver_label}</Td>
        <Td><Badge tone={r.status === "approved" || r.status === "used" ? "green" : r.status === "rejected" ? "red" : r.status === "pending" ? "amber" : "gray"}>{r.status === "pending" ? "Waiting" : pretty(r.status)}</Badge>{r.decided_by_name && <div className="text-[11px] text-muted">by {r.decided_by_name}</div>}</Td>
        <Td className="num text-xs">{when(r.created_at)}</Td>
        <Td><div className="flex gap-1.5 justify-end">{r.can_decide && <><Button small onClick={() => setDec({ r, approve: true })}>Approve</Button><Button small variant="danger" onClick={() => setDec({ r, approve: false })}>Reject</Button></>}
          {r.status === "pending" && r.requested_by_name === user?.username && <Button small variant="ghost" onClick={() => act(() => api(`/approvals/${r.id}/cancel/`, { method: "POST", body: {} }), list.reload)}>Cancel</Button>}</div></Td></tr>)}</Table></Card>
    {dec && <FormModal title={`${dec.approve ? "Approve" : "Reject"} request #${dec.r.id}`} onClose={() => setDec(null)} fields={[{ k: "note", label: "Note (optional)" }]}
      onSubmit={async (v) => { await api(`/approvals/${dec.r.id}/${dec.approve ? "approve" : "reject"}/`, { method: "POST", body: { note: v.note || "" } }); list.reload(); }} />}
  </div>);
}

/* ------------------------------------------------------------------ settings */
function Settings() {
  const s = useLoad(() => api("/sysadmin/settings/"), []);
  const [vals, setVals] = useState<Record<string, any>>({});
  useEffect(() => { if (s.data) setVals(Object.fromEntries(s.data.map((x: any) => [x.key, x.value]))); }, [s.data]);
  const items: any[] = s.data || [];
  const groups = Array.from(new Set(items.map((x) => x.group)));
  const dirty = items.some((x) => vals[x.key] !== x.value);
  const save = () => act(() => api("/sysadmin/settings/", { method: "PATCH", body: { values: Object.fromEntries(items.filter((x) => vals[x.key] !== x.value).map((x) => [x.key, x.type.startsWith("int") ? Number(vals[x.key]) : vals[x.key]])) } }),
    () => { toast("Settings saved. Reload the page (F5) to see footer and colour changes everywhere.", "success"); s.reload(); });
  return (<div className="space-y-4"><ErrorBox msg={s.error} />
    {groups.map((g) => <Card key={g} className="p-4"><h3 className="font-semibold mb-3">{g}</h3>
      <div className="grid gap-4 md:grid-cols-2">{items.filter((x) => x.group === g).map((x) => (
        <div key={x.key} className="text-sm">
          {x.type === "bool" ? <label className="flex items-center gap-2 pt-1"><input type="checkbox" checked={!!vals[x.key]} onChange={(e) => setVals({ ...vals, [x.key]: e.target.checked })} />{x.label}</label>
            : x.type.startsWith("choice:") ? <Select label={x.label} value={vals[x.key] ?? ""} onChange={(e: any) => setVals({ ...vals, [x.key]: e.target.value })}>{x.type.split(":")[1].split("|").map((o: string) => <option key={o} value={o}>{pretty(o)}</option>)}</Select>
            : x.type === "color" ? <label className="block"><span className="text-muted">{x.label}</span><div className="flex gap-2 mt-1"><input type="color" value={vals[x.key] || "#0f9d58"} onChange={(e) => setVals({ ...vals, [x.key]: e.target.value })} className="h-9 w-12 rounded border border-line bg-transparent" />
              <input value={vals[x.key] ?? ""} onChange={(e) => setVals({ ...vals, [x.key]: e.target.value })} placeholder="#0f9d58" className="flex-1 rounded-lg bg-surface2 border border-line px-3 py-2 text-sm" /></div></label>
            : <label className="block"><span className="text-muted">{x.label}</span><input type={x.type.startsWith("int") ? "number" : "text"} value={vals[x.key] ?? ""} onChange={(e) => setVals({ ...vals, [x.key]: e.target.value })} className="mt-1 w-full rounded-lg bg-surface2 border border-line px-3 py-2 text-sm" /></label>}
          <div className="text-[11px] text-muted mt-0.5">{x.help}</div></div>))}</div></Card>)}
    <Card className="p-4"><h3 className="font-semibold mb-2">Footer preview</h3><FooterBar s={{ ...Object.fromEntries(items.map((x) => [x.key, vals[x.key]])) }} /></Card>
    <div className="flex justify-end gap-2"><Button variant="ghost" disabled={!dirty} onClick={() => s.reload()}>Undo</Button><Button disabled={!dirty} onClick={save}>Save settings</Button></div></div>);
}

/* ------------------------------------------------------------------ audit */
/* ------------------------------------------------------------------ demo data */
function Demo() {
  const st = useLoad(() => api("/sysadmin/demo/"), []);
  const [word, setWord] = useState(""); const [busy, setBusy] = useState(false);
  const d = st.data;
  const run = async (action: "generate" | "clear") => {
    setBusy(true);
    await act(async () => { await api("/sysadmin/demo/", { method: "POST", body: { action, confirm: action === "clear" ? word : "" } }); toast(action === "generate" ? "Demo data created" : "Demo data cleared", "success"); setWord(""); st.reload && st.reload(); setTimeout(() => window.location.reload(), 600); });
    setBusy(false);
  };
  if (st.error) return <ErrorBox msg={st.error} />;
  if (!d) return <Card><div className="p-4 text-muted">Loading…</div></Card>;
  return (<div className="grid gap-4 md:grid-cols-2">
    <Card className="p-5 space-y-3"><h2 className="font-semibold">Generate demo data</h2>
      <p className="text-sm text-muted">Fills this company with a realistic sample portfolio (buildings, tenants, leases, invoices, hotel, procurement, construction, accounting) so you can present the system. Only allowed while the company has no business data.</p>
      <Button disabled={!d.can_generate || busy} onClick={() => run("generate")}>Generate demo data</Button>
      {!d.can_generate && <p className="text-xs text-warning">Not available: this company already contains data.</p>}</Card>
    <Card className="p-5 space-y-3"><h2 className="font-semibold">Clear demo data</h2>
      <p className="text-sm text-muted">Removes all business data and the demo logins, then restores a clean chart of accounts. Your admin login, roles, settings and audit trail are kept. A real company can never be cleared from here.</p>
      <input className="w-full rounded-lg bg-surface2 border border-line px-3 py-2 text-sm" placeholder={`Type ${d.confirm_text} to confirm`} value={word} onChange={(e) => setWord(e.target.value)} disabled={!d.can_clear} />
      <Button disabled={!d.can_clear || busy || word !== d.confirm_text} onClick={() => run("clear")}>Clear demo data</Button>
      {!d.can_clear && <p className="text-xs text-muted">Only available when this company was filled by “Generate demo data”.</p>}</Card>
    <Card className="p-5 md:col-span-2"><div className="section-title mb-2">What is in this company now</div>
      <div className="flex flex-wrap gap-2">{Object.entries(d.counts || {}).map(([k, v]) => <Badge key={k}>{pretty(k)}: {String(v)}</Badge>)}</div></Card>
  </div>);
}

/* ------------------------------------------------------------------ company profile */
/** Shrinks the chosen picture to at most 256 px (PNG) in the browser, so even a large photo becomes a small logo before it is sent. */
function shrinkImage(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file); const img = new Image();
    img.onload = () => {
      const k = Math.min(1, 256 / Math.max(img.width, img.height)); const c = document.createElement("canvas");
      c.width = Math.max(1, Math.round(img.width * k)); c.height = Math.max(1, Math.round(img.height * k));
      c.getContext("2d")!.drawImage(img, 0, 0, c.width, c.height); URL.revokeObjectURL(url); resolve(c.toDataURL("image/png"));
    };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("This file is not a picture.")); };
    img.src = url;
  });
}

function CompanyLogo({ logo, reload }: { logo?: string; reload: () => void }) {
  const [busy, setBusy] = useState(false);
  const pick = async (f?: File | null) => {
    if (!f) return;
    if (!/^image\/(png|jpeg|webp|gif)$/.test(f.type)) { toast("Choose a PNG, JPEG, WebP or GIF picture.", "error"); return; }
    setBusy(true);
    try { const data = await shrinkImage(f); await act(() => api("/sysadmin/company/logo/", { method: "PUT", body: { logo: data } }), () => { toast("Logo saved. Reload (F5) to see it in the corner of every page.", "success"); reload(); }); }
    catch (e: any) { toast(e.message || "Could not read the picture.", "error"); }
    setBusy(false);
  };
  const remove = async () => { setBusy(true); await act(() => api("/sysadmin/company/logo/", { method: "DELETE" }), () => { toast("Logo removed.", "success"); reload(); }); setBusy(false); };
  return (<Card className="p-5"><h3 className="font-medium mb-3">Logo</h3>
    <div className="flex flex-wrap items-center gap-4">
      <div className="h-16 w-16 rounded-2xl border border-line bg-white grid place-items-center overflow-hidden">{logo ? <img src={logo} alt="Company logo" className="max-h-full max-w-full object-contain" /> : <Building size={24} className="text-muted" />}</div>
      <div className="text-sm text-muted max-w-md">Shown in the badge at the bottom right of every page. A square picture works best (PNG, JPEG, WebP or GIF). Large pictures are shrunk automatically.</div>
      <div className="flex gap-2"><label className={`inline-flex items-center rounded-lg border border-line px-3 py-1.5 text-sm cursor-pointer hover:border-primary ${busy ? "opacity-50 pointer-events-none" : ""}`}>{logo ? "Replace logo" : "Upload logo"}
        <input type="file" accept="image/png,image/jpeg,image/webp,image/gif" className="hidden" onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} /></label>
        {logo && <Button variant="ghost" onClick={remove} disabled={busy}>Remove</Button>}</div>
    </div></Card>);
}

export function CompanyProfile() {
  const c = useLoad(() => api("/sysadmin/company/"), []);
  const [v, setV] = useState<Record<string, any>>({}); const [busy, setBusy] = useState(false);
  useEffect(() => { if (c.data) setV(c.data); }, [c.data]);
  if (c.error) return <ErrorBox msg={c.error} />;
  if (!c.data) return <Card><div className="p-4 text-muted">Loading…</div></Card>;
  const inp = "mt-1 w-full rounded-lg bg-surface2 border border-line px-3 py-2 text-sm";
  const F = (k: string, label: string, wide?: boolean, help?: string) => (
    <label key={k} className={`block text-sm ${wide ? "md:col-span-2" : ""}`}><span className="text-muted">{label}</span>
      <input className={inp} value={v[k] ?? ""} onChange={(e) => setV({ ...v, [k]: e.target.value })} />{help && <span className="text-xs text-muted">{help}</span>}</label>);
  const dirty = ["name", "legal_name", "tin", "vat_number", "registration_no", "address", "city", "country", "phone", "email", "website", "default_currency", "default_language"].some((k) => (v[k] ?? "") !== (c.data[k] ?? ""));
  const save = async () => { setBusy(true); await act(() => api("/sysadmin/company/", { method: "PATCH", body: v }), () => { toast("Company profile saved. Reload (F5) to see the new name everywhere.", "success"); c.reload(); }); setBusy(false); };
  return (<div className="space-y-4">
    <Card className="p-5"><h2 className="font-semibold">Company definition</h2>
      <p className="text-sm text-muted mt-1">Everything in the system belongs to this company: its properties, buildings, floors, units, tenants, hotel, projects and books. Next step after this page: <a className="text-primary hover:underline" href="/structure">define your properties and buildings</a>.</p></Card>
    <Card className="p-5"><h3 className="font-medium mb-3">Identity</h3>
      <div className="grid gap-4 md:grid-cols-2">{F("name", "Company name (shown in the app)")}{F("legal_name", "Registered legal name")}
        {F("tin", "TIN")}{F("vat_number", "VAT registration no.")}{F("registration_no", "Trade licence / registration no.")}</div></Card>
    <CompanyLogo logo={c.data.logo} reload={c.reload} />
    <Card className="p-5"><h3 className="font-medium mb-3">Contact & address</h3>
      <div className="grid gap-4 md:grid-cols-2">{F("address", "Address", true)}{F("city", "City")}{F("country", "Country")}{F("phone", "Phone")}{F("email", "Email")}{F("website", "Website", true)}</div></Card>
    <Card className="p-5"><h3 className="font-medium mb-3">Defaults</h3>
      <div className="grid gap-4 md:grid-cols-2">{F("default_currency", "Base currency (3-letter code)", false, "Changing it does not convert existing amounts.")}
        <label className="block text-sm"><span className="text-muted">Default language</span><select className={inp} value={v.default_language ?? "en"} onChange={(e) => setV({ ...v, default_language: e.target.value })}>
          {(c.data.languages || []).map(([k, l]: string[]) => <option key={k} value={k}>{l}</option>)}</select></label></div>
      <p className="text-xs text-muted mt-3">Company code (fixed): <b>{c.data.slug}</b></p></Card>
    <div className="flex justify-end"><Button onClick={save} disabled={!dirty || busy}>Save company profile</Button></div>
  </div>);
}

function Audit() {
  const [f, setF] = useState({ action: "", user: "", from: "", to: "" });
  const [q, setQ] = useState(f); const [off, setOff] = useState(0);
  const qs = new URLSearchParams({ ...Object.fromEntries(Object.entries(q).filter(([, v]) => v)), limit: "50", offset: String(off) }).toString();
  const a = useLoad(() => api(`/sysadmin/audit/?${qs}`), [qs]);
  const inp = "rounded-lg bg-surface2 border border-line px-2.5 py-1.5 text-sm";
  return (<div>
    <div className="flex flex-wrap gap-2 items-end mb-3">
      <label className="text-xs text-muted">Action<input className={inp + " block mt-0.5"} value={f.action} onChange={(e) => setF({ ...f, action: e.target.value })} placeholder="e.g. user. or role." /></label>
      <label className="text-xs text-muted">Person<input className={inp + " block mt-0.5"} value={f.user} onChange={(e) => setF({ ...f, user: e.target.value })} /></label>
      <label className="text-xs text-muted">From<input type="date" className={inp + " block mt-0.5"} value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })} /></label>
      <label className="text-xs text-muted">To<input type="date" className={inp + " block mt-0.5"} value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })} /></label>
      <Button onClick={() => { setOff(0); setQ(f); }}>Search</Button></div>
    <ErrorBox msg={a.error} />
    <Card><Table head={["When", "Who", "Action", "Record", "Details"]} empty={!a.loading && !a.data?.results.length ? "Nothing found." : ""}>
      {a.data?.results.map((r: any) => <tr key={r.id} className="hover:bg-surface2/60 align-top"><Td className="num text-xs whitespace-nowrap">{when(r.when)}</Td><Td>{r.user}</Td><Td><Badge tone="blue">{r.action}</Badge></Td>
        <Td className="text-xs">{r.model}{r.object_id ? ` #${r.object_id}` : ""}</Td><Td className="text-xs text-muted max-w-md break-words">{Object.keys(r.detail || {}).length ? JSON.stringify(r.detail) : ""}</Td></tr>)}</Table></Card>
    <div className="flex items-center justify-between mt-3 text-sm text-muted"><span>{a.data ? `${a.data.count} entries` : ""}</span>
      <div className="flex gap-2"><Button small variant="ghost" disabled={off === 0} onClick={() => setOff(Math.max(0, off - 50))}>Newer</Button><Button small variant="ghost" disabled={!a.data || off + 50 >= a.data.count} onClick={() => setOff(off + 50)}>Older</Button></div></div>
    <div className="text-xs text-muted mt-2">The audit trail is append-only: entries cannot be edited or deleted by anyone, including administrators.</div>
  </div>);
}

/* ------------------------------------------------------------------ companies (platform owner only) */
const MODS: [string, string][] = [["properties", "Properties"], ["leasing", "Leasing"], ["billing", "Billing"], ["accounting", "Accounting"], ["construction", "Construction"], ["hotel", "Hotel"], ["utilities", "Utilities"], ["maintenance", "Maintenance"], ["procurement", "Procurement"], ["sms", "SMS"], ["portals", "Portals"], ["hr", "Human resources"]];
export function Companies() {
  const list = useLoad(() => api("/sysadmin/companies/"), []);
  const [form, setForm] = useState<any>(null); const [mods, setMods] = useState<any>(null); const [adm, setAdm] = useState<any>(null);
  const open = (c: any) => { setCompany(c.id); window.location.href = "/"; };
  return (<div>
    <div className="flex items-start justify-between gap-3 mb-3"><div className="text-sm text-muted max-w-3xl">You are the platform owner: you create every company, choose which modules it may use and create its administrators. Each company is completely separate (its own users, properties, books and documents). <b>Open</b> lets you work inside a company; the company administrators run their company day to day.</div>
      <Button onClick={() => setForm({})}><Plus size={15} />New company</Button></div>
    <ErrorBox msg={list.error} />
    <Card><Table head={["Company", "Code", "Currency", "Administrators", "Users", "Modules", "Status", ""]} empty={!list.loading && !list.data?.length ? "No company yet. Create the first one." : ""}>
      {list.data?.map((c: any) => <tr key={c.id}><Td className="font-medium">{c.name}{c.is_demo && <Badge tone="amber">demo</Badge>}</Td><Td>{c.slug}</Td><Td>{c.default_currency}</Td>
        <Td className="text-xs">{c.admins?.length ? c.admins.join(", ") : <span className="text-danger">none</span>}</Td><Td className="num">{c.users}</Td>
        <Td className="text-xs">{c.modules.length} of {MODS.length}</Td><Td><Badge tone={c.is_active ? "green" : "gray"}>{c.is_active ? "Active" : "Switched off"}</Badge></Td>
        <Td><div className="flex gap-1.5 justify-end whitespace-nowrap"><Button small onClick={() => open(c)} disabled={!c.is_active}>Open</Button>
          <Button small variant="ghost" onClick={() => setAdm(c)}>Add administrator</Button>
          <Button small variant="ghost" onClick={() => setMods(c)}>Modules</Button>
          <Button small variant="ghost" onClick={() => act(() => api(`/sysadmin/companies/${c.id}/`, { method: "PATCH", body: { is_active: !c.is_active } }), list.reload)}>{c.is_active ? "Switch off" : "Switch on"}</Button></div></Td></tr>)}</Table></Card>
    {form && <FormModal title="New company" wide onClose={() => setForm(null)} fields={[
      { k: "name", label: "Company name", required: true }, { k: "slug", label: "Company code (letters, numbers, dashes)", hint: "Empty = made from the name." },
      { k: "default_currency", label: "Currency (3 letters)", def: "ETB" }, { k: "default_language", label: "Language", type: "select", options: [["en", "English"], ["am", "አማርኛ"], ["om", "Afaan Oromoo"], ["ti", "ትግርኛ"], ["so", "Soomaali"]], def: "en" },
      { k: "admin_username", label: "First administrator username", required: true }, { k: "admin_password", label: "Administrator temporary password", required: true },
      { k: "fy_start", label: "First fiscal year (e.g. 2026)", def: String(new Date().getFullYear()) }]}
      onSubmit={async (v) => { await api("/sysadmin/companies/", { method: "POST", body: { ...v, fy_start: v.fy_start ? `${v.fy_start}-01-01` : undefined } }); list.reload(); }} />}
    {adm && <FormModal title={`New administrator for ${adm.name}`} onClose={() => setAdm(null)} fields={[
      { k: "username", label: "Username", required: true }, { k: "password", label: "Temporary password", required: true },
      { k: "first_name", label: "First name" }, { k: "last_name", label: "Last name" }, { k: "email", label: "Email", type: "email" }]}
      onSubmit={async (v) => { await api("/users/", { method: "POST", body: { ...v, role: "company_admin", company: adm.id } }); list.reload(); }} />}
    {mods && <FormModal title={`Modules for ${mods.name}`} onClose={() => setMods(null)} initial={Object.fromEntries(MODS.map(([k]) => [k, mods.modules.includes(k)]))}
      fields={MODS.map(([k, l]) => ({ k, label: l, type: "checkbox" as const }))}
      onSubmit={async (v) => { await api(`/sysadmin/companies/${mods.id}/`, { method: "PATCH", body: { modules: MODS.map(([k]) => k).filter((k) => v[k]) } }); list.reload(); }} />}
  </div>);
}

/* ------------------------------------------------------------------ page */
export default function SystemAdmin() {
  const { user } = useApp();
  const [tab, setTab] = useState(() => new URLSearchParams(location.search).get("tab") || "overview");
  if (user?.role !== "company_admin") return <ErrorBox msg="Only the company administrator can open System Administration." />;
  const tabs = TABS.filter(([k]) => (k !== "companies" && k !== "appearance") || user?.is_platform_owner);
  return (<div>
    <PageHeader title="System Administration" />
    <Tabs tabs={tabs} value={tab} onChange={setTab} />
    {tab === "overview" && <Overview go={setTab} />}
    {tab === "users" && <UsersPage embedded />}
    {tab === "roles" && <Roles />}
    {tab === "workflows" && <Workflows />}
    {tab === "approvals" && <ApprovalsList />}
    {tab === "settings" && <Settings />}
    {tab === "company" && <CompanyProfile />}
    {tab === "companies" && user?.is_platform_owner && <Companies />}
    {tab === "appearance" && user?.is_platform_owner && <AppearanceEditor />}
    {tab === "audit" && <Audit />}
    {tab === "demo" && <Demo />}
  </div>);
}
