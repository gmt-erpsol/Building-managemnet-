import { useState } from "react";
import { KeyRound, Plus } from "lucide-react";
import { api, fetchAll } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, FormModal, PageHeader, Select, Table, Td, act, pretty, useLoad } from "../ui";

export default function Users({ embedded }: { embedded?: boolean }) {
  const { t, user } = useApp();
  const platform = !!user?.is_platform_owner;
  const [co, setCo] = useState(() => (platform ? new URLSearchParams(location.search).get("company") || "" : ""));
  const companies = useLoad(() => platform ? api("/sysadmin/companies/") : Promise.resolve([]), [platform]);
  const list = useLoad(() => fetchAll(`/users/${co ? `?company=${co}` : ""}`), [co]);
  const roles = useLoad(() => api("/users/roles/"), []);
  const custom = useLoad(() => fetchAll("/sysadmin/roles/"), []);
  const [form, setForm] = useState<any>(null); const [pw, setPw] = useState<any>(null);
  const R: [string, string][] = roles.data?.map((r: any) => [r.value, r.label]) || [];
  const C: [string, string][] = custom.data?.filter((r: any) => r.is_active).map((r: any) => [String(r.id), r.name]) || [];
  const langs: [string, string][] = [["en", "English"], ["am", "አማርኛ"], ["om", "Afaan Oromoo"], ["ti", "ትግርኛ"], ["so", "Soomaali"]];
  if (user?.role !== "company_admin" && !platform) return <ErrorBox msg="Only the company administrator can manage users." />;
  return (
    <div>
      {embedded ? <div className="flex justify-end mb-3"><Button onClick={() => setForm({})}><Plus size={15} />New user</Button></div>
        : <PageHeader title={t("nav.users")}><Button onClick={() => setForm({})}><Plus size={15} />New user</Button></PageHeader>}
      <div className="text-sm text-muted mb-3">Create staff logins and choose their role. The role decides which actions are allowed (see the User Guide, "Who can do what"). Tenant and guest logins are created under Portal Logins.</div>
      <ErrorBox msg={list.error} />
      {platform && <div className="mb-3 max-w-xs"><Select label="Company" value={co} onChange={(e: any) => setCo(e.target.value)}><option value="">All companies</option>{companies.data?.map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select></div>}
      <Card><Table head={["Username", ...(platform ? ["Company"] : []), "Name", "Role", "Email", "Last login", "Status", ""]} empty={!list.loading && !list.data?.length ? t("common.none") : ""}>
        {list.data?.map((u: any) => <tr key={u.id} className="hover:bg-surface2/60"><Td className="font-medium">{u.username}</Td>{platform && <Td>{u.company_name}</Td>}<Td>{`${u.first_name} ${u.last_name}`.trim() || "—"}</Td>
          <Td><Badge tone={u.role === "company_admin" ? "amber" : "blue"}>{u.role_label}</Badge></Td><Td>{u.email || "—"}</Td>
          <Td className="num text-xs">{u.last_login ? String(u.last_login).slice(0, 16).replace("T", " ") : "never"}</Td>
          <Td><Badge tone={u.is_active ? "green" : "gray"}>{u.is_active ? "Active" : "Disabled"}</Badge></Td>
          <Td><div className="flex gap-1.5 justify-end whitespace-nowrap"><Button small variant="ghost" onClick={() => setForm(u)}>Edit</Button>
            <Button small variant="ghost" onClick={() => setPw(u)}><KeyRound size={13} />Password</Button>
            {u.id !== user.id && <Button small variant={u.is_active ? "danger" : "ghost"} onClick={() => act(() => api(`/users/${u.id}/`, { method: "PATCH", body: { is_active: !u.is_active } }), list.reload)}>{u.is_active ? "Disable" : "Enable"}</Button>}</div></Td></tr>)}</Table></Card>
      {form && <FormModal title={form.id ? `Edit ${form.username}` : "New user"} wide onClose={() => setForm(null)} initial={{ ...form, custom_role: form.custom_role ? String(form.custom_role) : "" }} fields={[
        ...(form.id || !platform ? [] : [{ k: "company", label: "Company", type: "select" as const, required: true, options: (companies.data || []).filter((c: any) => c.is_active).map((c: any) => [String(c.id), c.name] as [string, string]), def: String(user?.organization || ""), hint: "The user will belong to this company and see only its data." }]),
        ...(form.id ? [] : [{ k: "username", label: "Username", required: true }, { k: "password", label: "Temporary password (any length)", required: true }]),
        { k: "first_name", label: "First name" }, { k: "last_name", label: "Last name" }, { k: "email", label: "Email", type: "email" as const },
        { k: "role", label: "Role", type: "select" as const, options: R, required: true, def: platform ? "company_admin" : "auditor", hint: form.id === user.id ? "You cannot change your own role." : "" },
        { k: "custom_role", label: "Custom role (optional)", type: "select" as const, options: C, hint: C.length ? "Overrides the role above with your own role’s permissions." : "Design your own roles under Roles & permissions." },
        { k: "language", label: "Language", type: "select" as const, options: langs }]}
        onSubmit={async (v) => { form.id ? await api(`/users/${form.id}/`, { method: "PATCH", body: { first_name: v.first_name, last_name: v.last_name, email: v.email, language: v.language || "", ...(form.id === user.id ? {} : { role: v.role, custom_role: v.custom_role ? Number(v.custom_role) : null }) } })
          : await api("/users/", { method: "POST", body: { ...v, company: v.company ? Number(v.company) : undefined, custom_role: v.custom_role ? Number(v.custom_role) : null } }); list.reload(); }} />}
      {pw && <FormModal title={`New password for ${pw.username}`} onClose={() => setPw(null)} fields={[{ k: "password", label: "New password (any length)", required: true }]}
        onSubmit={async (v) => { await api(`/users/${pw.id}/set-password/`, { method: "POST", body: v }); }} />}
    </div>
  );
}
