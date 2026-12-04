import { Attachments } from "../Attachments";
import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, FileSignature, Receipt, Wallet } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { Badge, Card, EmptyState, ErrorBox, ExportButtons, PageHeader, STATUS_TONE, Skeleton, Stat, Table, Tabs, Td, fmtDate, pretty, useLoad } from "../ui";
import { tr } from "../i18n";

/** One tenant: summary, leases, and a dated timeline built from the real statement of account plus lease events. */
export default function TenantDetail() {
  const { id } = useParams();
  const [tab, setTab] = useState("overview");
  const t = useLoad(() => api(`/leasing/tenants/${id}/`), [id]);
  const leases = useLoad(() => fetchAll(`/leasing/leases/?tenant=${id}`), [id]);
  const stmt = useLoad(() => api(`/billing/statement/?tenant=${id}`).catch(() => null), [id]);
  const inv = useLoad(() => fetchAll(`/billing/invoices/?tenant=${id}`).catch(() => []), [id]);
  const d = t.data, active = (leases.data || []).find((l: any) => l.status === "active");
  const timeline = useMemo(() => {
    const ev: { date: string; kind: string; text: string; amount?: string }[] = [];
    (stmt.data?.rows || []).forEach((r: any) => ev.push({ date: r.date, kind: r.type, text: `${r.type} ${r.ref}${r.memo ? " · " + r.memo : ""}`, amount: Number(r.debit) ? `+${money(r.debit)}` : `−${money(r.credit)}` }));
    (leases.data || []).forEach((l: any) => { ev.push({ date: l.start_date, kind: "Lease", text: `Lease ${l.contract_no} starts · ${l.unit_code}` });
      if (l.terminated_at) ev.push({ date: l.terminated_at, kind: "Lease", text: `Lease ${l.contract_no} terminated${l.termination_reason ? ": " + l.termination_reason : ""}` }); });
    return ev.sort((a, b) => String(b.date).localeCompare(String(a.date)));
  }, [stmt.data, leases.data]);
  if (t.loading && !d) return <Skeleton h="h-64" />;
  return (
    <div className="space-y-4">
      <Link to="/tenants" className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-fg"><ArrowLeft size={14} />{tr("Tenants")}</Link>
      <ErrorBox msg={t.error} />
      {d && <>
        <PageHeader title={tr(d.display_name)}><Badge tone={STATUS_TONE[d.status]}>{pretty(d.status)}</Badge>{stmt.data && <ExportButtons kind="tenant-statement" params={{ tenant: id }} />}</PageHeader>
        <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
          <Stat icon={Wallet} label={tr("Balance owed")} value={stmt.data ? money(stmt.data.closing_balance) : "—"} tone={stmt.data && Number(stmt.data.closing_balance) > 0 ? "text-warning" : "text-success"} />
          <Stat icon={FileSignature} label={tr("Active lease")} value={active ? active.unit_code : "None"} sub={active ? tr("until {0}", fmtDate(active.end_date)) : undefined} />
          <Stat icon={Wallet} label={tr("Monthly rent")} value={active ? money(active.monthly_rent) : "—"} />
          <Stat icon={Receipt} label={tr("Invoices")} value={String(inv.data?.length ?? 0)} />
        </div>
        <Tabs tabs={[["overview", "Overview"], ["leases", "Leases"], ["timeline", "Timeline"], ["invoices", "Invoices"], ["docs", "Documents"]]} value={tab} onChange={setTab} />
        {tab === "overview" && <Card className="p-5 fade-in"><dl className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4 text-sm">
          {[["Legal name", d.legal_name], ["Trade name", d.trade_name], ["Type", pretty(d.kind || "")], ["TIN", d.tin], ["Contact", d.contact_person], ["Phone", d.phone], ["Email", d.email]].map(([k, v]) => (
            <div key={k as string}><dt className="text-xs text-muted">{tr(k)}</dt><dd>{(v as string) || "—"}</dd></div>))}</dl></Card>}
        {tab === "leases" && <Card className="fade-in"><Table head={[tr("Contract"), tr("Unit"), tr("Start"), tr("End"), tr("Monthly rent"), tr("Status")]} empty={!leases.data?.length ? tr("No leases yet") : ""}>
          {leases.data?.map((l: any) => <tr key={l.id}><Td className="num font-medium">{tr(l.contract_no)}</Td><Td>{tr(l.unit_code)}</Td><Td className="num">{fmtDate(l.start_date)}</Td><Td className="num">{fmtDate(l.end_date)}</Td><Td right>{money(l.monthly_rent)}</Td>
            <Td><Badge tone={STATUS_TONE[l.status]}>{pretty(l.status)}</Badge></Td></tr>)}</Table></Card>}
        {tab === "docs" && <Card className="p-5 fade-in"><Attachments target="leasing.Tenant" id={Number(id)} /></Card>}
        {tab === "timeline" && <Card className="p-5 fade-in">{timeline.length ? <ol className="relative border-l border-line ml-2 space-y-4">{timeline.map((e, i) => (
          <li key={i} className="pl-5 relative"><i className="absolute -left-[5px] top-1.5 w-2.5 h-2.5 rounded-full bg-primary" /><div className="flex items-baseline gap-3 flex-wrap"><span className="num text-xs text-muted w-24">{fmtDate(e.date)}</span><span className="text-sm flex-1">{tr(e.text)}</span>{e.amount && <b className="num text-sm">{tr(e.amount)}</b>}</div></li>))}</ol>
          : <EmptyState title={tr("No activity yet")} />}</Card>}
        {tab === "invoices" && <Card className="fade-in"><Table head={[tr("Invoice"), tr("Issued"), tr("Due"), tr("Total"), tr("Paid"), tr("Status")]} empty={!inv.data?.length ? tr("No invoices yet") : ""}>
          {inv.data?.map((i: any) => <tr key={i.id}><Td className="num font-medium">{tr(i.number)}</Td><Td className="num">{fmtDate(i.issue_date)}</Td><Td className="num">{fmtDate(i.due_date)}</Td><Td right>{money(i.total)}</Td><Td right>{money(i.amount_paid)}</Td>
            <Td><Badge tone={STATUS_TONE[i.status]}>{pretty(i.status)}</Badge></Td></tr>)}</Table></Card>}
      </>}
    </div>
  );
}
