import { useState } from "react";
import { Building2, KeyRound, Palette, Plus, ShieldCheck, Users as UsersIcon } from "lucide-react";
import { Link } from "react-router-dom";
import { api, setCompany } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, Input, PageHeader, Stat, Table, Td, act, toast, useLoad } from "../ui";
import { tr } from "../i18n";

/** Home of the platform owner when no company is open. */
export function PlatformHome() {
  const { user } = useApp();
  const list = useLoad(() => api("/sysadmin/companies/"), []);
  const cs: any[] = list.data || [];
  const open = (c: any) => { setCompany(c.id); window.location.href = "/"; };
  return (<div className="space-y-4">
    <PageHeader title={tr("Platform")}><Link to="/companies"><Button><Plus size={15} />{tr("New company")}</Button></Link></PageHeader>
    {user?.default_password && <Link to="/account" className="block rounded-xl border border-danger/40 bg-danger/10 px-4 py-3 text-sm text-danger">
      <b>{tr("You are still using the installation password.")}</b>{" "}{tr("Change it now: anyone who knows the default can control every company.")}{" "}<u>{tr("Change password")}</u></Link>}
    <div className="text-sm text-muted max-w-3xl">{tr("You are signed in as the platform owner. You create the companies, decide which modules each may use, create their administrators and control how the whole application looks. Company data (properties, books, tenants) is only visible after you open a company.")}</div>
    <ErrorBox msg={list.error} />
    <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
      <Stat label={tr("Companies")} value={String(cs.length)} sub={tr("{0} active", cs.filter((c) => c.is_active).length)} icon={Building2} />
      <Stat label={tr("Staff logins")} value={String(cs.reduce((n, c) => n + (c.users || 0), 0))} sub={tr("across all companies")} icon={UsersIcon} />
      <Stat label={tr("Without an administrator")} value={String(cs.filter((c) => !c.admins?.length).length)} sub={tr("needs attention")} icon={ShieldCheck} tone={cs.some((c) => !c.admins?.length) ? "text-danger" : undefined} />
      <Link to="/appearance" className="block"><Stat label={tr("Look of the application")} value="Appearance" sub={tr("colours for light and dark")} icon={Palette} /></Link>
    </div>
    <Card><Table head={[tr("Company"), tr("Administrators"), tr("Users"), tr("Modules"), tr("Status"), ""]} empty={!list.loading && !cs.length ? tr("No company yet. Create the first company to get started.") : ""}>
      {cs.map((c) => <tr key={c.id}><Td className="font-medium">{tr(c.name)}{c.is_demo && <Badge tone="amber">demo</Badge>}<div className="text-xs text-muted">{tr(c.slug)} · {tr(c.default_currency)}</div></Td>
        <Td className="text-xs">{c.admins?.length ? c.admins.join(", ") : <span className="text-danger">none</span>}</Td><Td className="num">{tr(c.users)}</Td><Td className="text-xs">{tr("{0} of 12", c.modules.length)}</Td>
        <Td><Badge tone={c.is_active ? "green" : "gray"}>{c.is_active ? tr("Active") : tr("Switched off")}</Badge></Td>
        <Td><div className="flex gap-1.5 justify-end"><Button small onClick={() => open(c)} disabled={!c.is_active}>{tr("Open")}</Button><Link to={`/users?company=${c.id}`}><Button small variant="ghost">{tr("Users")}</Button></Link></div></Td></tr>)}</Table></Card>
  </div>);
}

/** The signed-in person's own password (every user; the platform owner is warned while the installation password is unchanged). */
export function OwnAccount() {
  const { user } = useApp();
  const [f, setF] = useState({ current: "", next: "", again: "" }); const [busy, setBusy] = useState(false);
  const mismatch = !!f.again && f.next !== f.again;
  const submit = async (e: any) => {
    e.preventDefault(); if (mismatch) return; setBusy(true);
    await act(async () => { await api("/me/change-password/", { method: "POST", body: { current: f.current, new: f.next } }); toast(tr("Password changed."), "success"); setF({ current: "", next: "", again: "" }); window.location.reload(); });
    setBusy(false);
  };
  return (<div>
    <PageHeader title={tr("My account")} />
    <Card className="p-5 max-w-lg">
      <div className="flex items-center gap-2 font-semibold mb-1"><KeyRound size={16} />{tr("Change password")}</div>
      <div className="text-sm text-muted mb-3">{tr("Signed in as")}{" "}<b className="text-fg">{tr(user?.username)}</b>{tr(". Any length and any characters are allowed.")}</div>
      {user?.default_password && <div className="mb-3 rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-sm text-danger">{tr("This account still uses the installation password. Please change it.")}</div>}
      <form onSubmit={submit} className="space-y-3">
        <Input label={tr("Current password")} type="password" autoComplete="current-password" required value={f.current} onChange={(e: any) => setF({ ...f, current: e.target.value })} />
        <Input label={tr("New password")} type="password" autoComplete="new-password" required value={f.next} onChange={(e: any) => setF({ ...f, next: e.target.value })} />
        <Input label={tr("New password again")} type="password" autoComplete="new-password" required value={f.again} onChange={(e: any) => setF({ ...f, again: e.target.value })} />
        {mismatch && <div className="text-xs text-danger">{tr("The two new passwords are not the same.")}</div>}
        <Button type="submit" disabled={busy || mismatch}>{tr("Change password")}</Button>
      </form>
    </Card>
  </div>);
}
