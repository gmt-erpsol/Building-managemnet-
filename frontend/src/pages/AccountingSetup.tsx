import { Trash2 } from "lucide-react";
import { useState } from "react";
import { api, fetchAll } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, Field, FormModal, Input, Modal, PageHeader, Select, Stat, Table, Tabs, Td, act, fmtDate, pretty, today, toast, useLoad } from "../ui";
import { tr } from "../i18n";
import { PensionSettings } from "./Hr";

const STATUS: any = { draft: "gray", pending: "amber", active: "green", rejected: "red", retired: "gray" };

/** Accounting Rules & Transaction Mapping: setup checklist, default accounts, posting rules with simulation, inventory/approval settings, change history. */
export default function AccountingSetup() {
  const { t } = useApp();
  const [tab, setTab] = useState("setup");
  return (<div><PageHeader title={t("setup.title")} />
    <Tabs value={tab} onChange={setTab} tabs={[["setup", t("setup.checklist")], ["chart", t("nav.chart")], ["accounts", t("setup.defaults")], ["rules", t("setup.rules")], ["periods", t("setup.periods")], ["cc", t("setup.costCenters")], ["banks", tr("Bank accounts")], ["reconcile", tr("Bank reconciliation")], ["tax", t("setup.tax")], ["codes", t("setup.costCodes")], ["settings", t("setup.settings")], ["history", t("setup.history")]]} />
    {tab === "setup" && <Checklist go={setTab} />}
    {tab === "chart" && <ChartTab />}
    {tab === "periods" && <PeriodsTab />}
    {tab === "cc" && <CostCentersTab />}
    {tab === "banks" && <BankAccountsTab />}
    {tab === "reconcile" && <BankReconcile />}
    {tab === "tax" && <TaxTab />}
    {tab === "codes" && <CostCodesTab />}
    {tab === "accounts" && <Defaults />}
    {tab === "rules" && <Rules />}
    {tab === "settings" && <Settings />}
    {tab === "history" && <History />}
  </div>);
}

function Checklist({ go }: { go: (k: string) => void }) {
  const { t } = useApp();
  const { data, error } = useLoad(() => api("/accounting/setup-status/"), []);
  if (!data) return <ErrorBox msg={error} />;
  const ok = (b: boolean) => <Badge tone={b ? "green" : "red"}>{b ? tr("OK") : t("setup.todo")}</Badge>;
  return (<div className="space-y-4">
    <div className="grid gap-3 sm:grid-cols-4">
      <Stat label={t("setup.accounts")} value={String(data.accounts)} /><Stat label={t("setup.activeRules")} value={String(data.active_rules)} />
      <Stat label={t("setup.pendingRules")} value={String(data.pending_rules)} /><Stat label={t("setup.openPeriods")} value={String(data.open_periods)} /></div>
    <Card><div className="p-4 space-y-2 text-sm">
      {([["1", t("setup.stepChart"), data.accounts > 0, "chart"], ["2", t("setup.stepYear"), data.fiscal_years > 0, "periods"], ["3", t("setup.stepDefaults"), !data.missing_default_accounts.length, "accounts"],
        ["4", t("setup.stepCc"), data.cost_centers > 0, "cc"], ["5", t("setup.stepTax"), data.tax_rates > 0, "tax"], ["6", t("setup.stepRules"), data.active_rules > 0 && !data.invalid_rules.length, "rules"],
        ["7", t("setup.stepCodes"), data.cost_codes > 0, "codes"], ["8", t("setup.stepTin"), !!data.settings.tin, "settings"]] as [string, string, boolean, string][]).map(([n, label, done, tabKey]) => (
        <div key={n} className="flex items-center justify-between gap-2"><span>{n}. {tr(label)}</span><span className="flex items-center gap-2">{ok(done)}<Button small variant="ghost" onClick={() => go(tabKey)}>{t("setup.open")}</Button></span></div>))}
      {data.missing_default_accounts.length > 0 && <div className="text-red-600">{t("setup.missing")}: {data.missing_default_accounts.join(", ")} <Button small variant="ghost" onClick={() => go("accounts")}>{t("setup.fix")}</Button></div>}
      {data.invalid_rules.map((r: any) => <div key={r.id} className="text-red-600">{tr(r.name)}: {r.errors.join(" ")}</div>)}
    </div></Card></div>);
}

function Defaults() {
  const { t } = useApp();
  const { data, error, reload } = useLoad(async () => ({ maps: await fetchAll("/accounting/mappings/"), accts: await fetchAll("/accounting/accounts/") }), []);
  const [edit, setEdit] = useState<any>(null);
  const [add, setAdd] = useState(false);
  return (<div><ErrorBox msg={error} />
    <p className="text-xs text-muted mb-2">{t("setup.defaultsHint")}</p>
    <p className="text-xs text-muted mb-2">{t("setup.methodHint")}</p>
    <div className="mb-3"><Button onClick={() => setAdd(true)}>{t("setup.newKey")}</Button></div>
    {add && <FormModal title={t("setup.newKey")} onClose={() => setAdd(false)} fields={[{ k: "key", label: t("setup.key"), required: true, hint: tr("e.g. method_telebirr, method_cheque") },
      { k: "account", label: t("setup.account"), type: "select", required: true, options: data!.accts.filter((a: any) => a.is_active).map((a: any) => [String(a.id), `${a.code} ${a.name}`]) }]}
      onSubmit={async (v) => { await api("/accounting/mappings/", { method: "POST", body: { key: v.key.trim(), account: Number(v.account) } }); reload(); }} />}
    <Card><Table head={[t("setup.key"), t("setup.account"), ""]}>
      {data?.maps.map((m: any) => (<tr key={m.id}><Td className="font-medium">{pretty(m.key)}</Td><Td>{tr(m.account_code)} {tr(m.account_name)}</Td>
        <Td right><Button small variant="ghost" onClick={() => setEdit(m)}>{t("common.edit")}</Button></Td></tr>))}</Table></Card>
    {edit && <FormModal title={pretty(edit.key)} initial={{ account: edit.account }} onClose={() => setEdit(null)}
      fields={[{ k: "account", label: t("setup.account"), type: "select", required: true, options: data!.accts.filter((a: any) => a.is_active).map((a: any) => [String(a.id), `${a.code} ${a.name}`]) }]}
      onSubmit={async (v) => { await api(`/accounting/mappings/${edit.id}/`, { method: "PATCH", body: { account: Number(v.account) } }); reload(); }} />}
  </div>);
}

function Rules() {
  const { t } = useApp();
  const { data, error, reload } = useLoad(() => fetchAll("/accounting/rules/"), []);
  const [ev, setEv] = useState("");
  const [sel, setSel] = useState<any>(null);
  const [form, setForm] = useState<any>(null);
  const rows = (data || []).filter((r: any) => !ev || r.event === ev);
  const events = Array.from(new Set((data || []).map((r: any) => r.event))).sort() as string[];
  const doAct = (r: any, a: string) => act(() => api(`/accounting/rules/${r.id}/${a}/`, { method: "POST", body: {} }).then(() => toast(a, "success")), reload);
  return (<div><ErrorBox msg={error} />
    <div className="flex gap-2 mb-3 items-end"><div className="w-64"><Select label={t("setup.event")} value={ev} onChange={(e: any) => setEv(e.target.value)}><option value="">{t("common.all")}</option>{events.map((e) => <option key={e}>{tr(e)}</option>)}</Select></div>
      <Button onClick={() => setForm({})}>{t("setup.newRule")}</Button></div>
    <Card><Table head={[t("setup.event"), t("common.name"), t("setup.conditions"), "P", "v", t("setup.effective"), t("common.status"), ""]}>
      {rows.map((r: any) => (<tr key={r.id}><Td className="num">{tr(r.event)}</Td><Td className="font-medium">{tr(r.name)}</Td>
        <Td className="text-xs">{Object.entries(r.conditions || {}).map(([k, v]) => `${k}=${v}`).join(", ") || "—"}</Td><Td>{tr(r.priority)}</Td><Td>{tr(r.version)}</Td>
        <Td className="text-xs">{r.effective_from ? fmtDate(r.effective_from) : "—"}{r.effective_to ? ` → ${fmtDate(r.effective_to)}` : ""}</Td>
        <Td><Badge tone={STATUS[r.status]}>{pretty(r.status)}</Badge></Td>
        <Td right><div className="flex gap-1 justify-end flex-wrap">
          <Button small variant="ghost" onClick={() => setSel(r)}>{t("setup.view")}</Button>
          {r.status === "draft" && <Button small variant="ghost" onClick={() => doAct(r, "submit")}>{t("setup.submit")}</Button>}
          {r.status === "pending" && <Button small variant="ghost" onClick={() => doAct(r, "approve")}>{t("setup.approve")}</Button>}
          {r.status === "pending" && <Button small variant="ghost" onClick={() => doAct(r, "reject")}>{t("setup.reject")}</Button>}
          {r.status === "active" && <Button small variant="ghost" onClick={() => doAct(r, "new-version")}>{t("setup.newVersion")}</Button>}
          {r.status === "active" && !r.is_default && <Button small variant="ghost" onClick={() => doAct(r, "retire")}>{t("setup.retire")}</Button>}
        </div></Td></tr>))}</Table></Card>
    {sel && <RuleView rule={sel} onClose={() => setSel(null)} />}
    {form && <RuleForm onClose={() => setForm(null)} onSaved={reload} />}
  </div>);
}

function RuleView({ rule, onClose }: { rule: any; onClose: () => void }) {
  const { t } = useApp();
  const [amount, setAmount] = useState("1000");
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState("");
  const run = async () => {
    setErr("");
    try { setRes(await api(`/accounting/rules/${rule.id}/simulate/`, { method: "POST", body: { date: today(), amounts: Object.fromEntries((rule.lines || []).map((l: any) => [l.role, amount])) } })); } catch (e: any) { setErr(e.message); }
  };
  return (<Modal title={`${rule.name} (v${rule.version})`} onClose={onClose} wide>
    <Table head={[t("setup.side"), t("setup.role"), t("setup.account")]}>
      {rule.lines.map((l: any) => <tr key={l.id}><Td>{pretty(l.side)}</Td><Td>{pretty(l.role)}</Td><Td>{l.account_code ? `${l.account_code} ${l.account_name}` : l.account_key ? tr("{0} (default)", pretty(l.account_key)) : t("setup.fromTransaction")}</Td></tr>)}</Table>
    <div className="flex items-end gap-2 mt-3"><div className="w-40"><Input label={t("setup.simAmount")} type="number" value={amount} onChange={(e: any) => setAmount(e.target.value)} /></div><Button onClick={run}>{t("setup.simulate")}</Button></div>
    <ErrorBox msg={err} />
    {res && <div className="mt-3 text-sm">{res.ok ? <Table head={[t("setup.side"), t("setup.account"), t("common.amount")]}>
      {res.lines.map((l: any, i: number) => <tr key={i}><Td>{pretty(l.side)}</Td><Td>{tr(l.code)} {tr(l.name)}</Td><Td className="num">{tr(l.amount)}</Td></tr>)}</Table> : <ErrorBox msg={(res.errors || []).join(" ")} />}
      <div className="text-xs text-muted mt-1">{t("setup.simNote")}</div></div>}
  </Modal>);
}

function RuleForm({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const { t } = useApp();
  const { data } = useLoad(async () => ({ ev: await api("/accounting/rule-events/"), accts: await fetchAll("/accounting/accounts/"), maps: await fetchAll("/accounting/mappings/") }), []);
  const [event, setEvent] = useState("");
  const [name, setName] = useState("");
  const [priority, setPriority] = useState("0");
  const [cond, setCond] = useState<Record<string, string>>({});
  const [lines, setLines] = useState<any[]>([{ side: "debit", role: "", target: "" }, { side: "credit", role: "", target: "" }]);
  const [err, setErr] = useState("");
  const e = data?.ev.events.find((x: any) => x.key === event);
  const setLine = (i: number, p: any) => setLines(lines.map((l, j) => (j === i ? { ...l, ...p } : l)));
  const save = async () => {
    setErr("");
    try {
      const body = { event, name, priority: Number(priority), conditions: Object.fromEntries(Object.entries(cond).filter(([, v]) => v).map(([k, v]) => [k, /^\d+$/.test(String(v)) ? Number(v) : v])),
        lines: lines.map((l) => (l.target.startsWith("a:") ? { side: l.side, role: l.role, account: Number(l.target.slice(2)) } : { side: l.side, role: l.role, account_key: l.target.slice(2) })) };
      await api("/accounting/rules/", { method: "POST", body }); toast(t("ui.saved"), "success"); onSaved(); onClose();
    } catch (x: any) { setErr(x.message); }
  };
  return (<Modal title={t("setup.newRule")} onClose={onClose} wide>
    <div className="grid gap-3 sm:grid-cols-3">
      <Select label={t("setup.event")} value={event} onChange={(x: any) => setEvent(x.target.value)}><option value="">—</option>{data?.ev.events.map((x: any) => <option key={x.key} value={x.key}>{tr(x.module)}: {tr(x.label)}</option>)}</Select>
      <Input label={t("common.name")} value={name} onChange={(x: any) => setName(x.target.value)} />
      <Input label={t("setup.priority")} type="number" value={priority} onChange={(x: any) => setPriority(x.target.value)} />
    </div>
    <div className="mt-3 text-xs text-muted">{t("setup.conditionsHint")}</div>
    <div className="grid gap-2 sm:grid-cols-4 mt-1">{(data?.ev.condition_keys || []).map((k: string) => <Input key={k} label={pretty(k)} value={cond[k] || ""} onChange={(x: any) => setCond({ ...cond, [k]: x.target.value })} />)}</div>
    <div className="mt-3 space-y-2">{lines.map((l, i) => (<div key={i} className="grid gap-2 sm:grid-cols-4 items-end">
      <Select label={t("setup.side")} value={l.side} onChange={(x: any) => setLine(i, { side: x.target.value })}><option value="debit">{tr("Debit")}</option><option value="credit">{tr("Credit")}</option></Select>
      <Select label={t("setup.role")} value={l.role} onChange={(x: any) => setLine(i, { role: x.target.value })}><option value="">—</option>{e?.roles.map((r: any) => <option key={r.key} value={r.key}>{r.label || pretty(r.key)}</option>)}</Select>
      <Select label={t("setup.account")} value={l.target} onChange={(x: any) => setLine(i, { target: x.target.value })}><option value="">—</option>
        <optgroup label={t("setup.defaults")}>{data?.maps.map((m: any) => <option key={m.key} value={"k:" + m.key}>{pretty(m.key)}</option>)}</optgroup>
        <optgroup label={t("setup.fixedAccount")}>{data?.accts.map((a: any) => <option key={a.id} value={"a:" + a.id}>{tr(a.code)} {tr(a.name)}</option>)}</optgroup></Select>
      <Button small variant="ghost" onClick={() => setLines(lines.filter((_, j) => j !== i))}>×</Button></div>))}
      <Button small variant="ghost" onClick={() => setLines([...lines, { side: "debit", role: "", target: "" }])}>+ {t("setup.addLine")}</Button></div>
    <ErrorBox msg={err} />
    <div className="text-xs text-muted mt-2">{t("setup.draftNote")}</div>
    <div className="flex justify-end gap-2 mt-3"><Button variant="ghost" onClick={onClose}>{t("common.cancel")}</Button><Button onClick={save}>{t("common.save")}</Button></div>
  </Modal>);
}

function Settings() {
  const { t } = useApp();
  const { data, error, reload } = useLoad(() => api("/accounting/settings/"), []);
  const [edit, setEdit] = useState(false);
  if (!data) return <ErrorBox msg={error} />;
  return (<div><Card><div className="p-4 text-sm space-y-1">
    <div>{t("setup.valuation")}: <b>{pretty(data.inventory_valuation)}</b> <span className="text-xs text-muted">({t("setup.fifoNote")})</span></div>
    <div>{t("setup.reqApproval")}: <b>{data.require_rule_approval ? tr("Yes") : tr("No")}</b></div>
    <div>{t("setup.reqReview")}: <b>{data.require_capitalization_review ? tr("Yes") : tr("No")}</b></div>
    <div>{t("setup.assetLife")}: <b>{tr(data.default_asset_life_months)}</b></div>
    <div>{tr("TIN:")}{" "}<b>{data.tin || "—"}</b></div>
    <div>{t("setup.pricesIncl")}: <b>{data.prices_include_tax ? tr("Yes") : tr("No")}</b></div>
    <div>{tr("Rent VAT")}: <b>{data.rent_vat_absorbed ? tr("Landlord pays the VAT out of the agreed rent (tenant pays only the agreed rent)") : tr("VAT is added on top of the rent")}</b></div>
    <div>{tr("Withholding tax")}: <b>{data.wht_mode === "automatic" ? tr("Worked out by the system (no-TIN supplier {0}%)", Number(data.wht_no_tin_percent)) + (data.wht_allow_override ? " · " + tr("manual change allowed") : "") : tr("Typed by the user")}</b></div>
    <div>{tr("Manual journals")}: <b>{data.manual_journal_no_self_post ? tr("A second person must post them") : tr("The writer may post them")}</b></div>
    <div>{tr("VAT:")}{" "}<b className={data.vat_mode === "unset" ? "text-warning" : ""}>{data.vat_mode === "registered" ? "VAT-registered" : data.vat_mode === "not_registered" ? tr("Not VAT-registered") : tr("Not decided yet — the first invoice is blocked until you choose")}</b></div>
    <Button small onClick={() => setEdit(true)}>{t("common.edit")}</Button></div></Card>
    <div className="mt-4"><PensionSettings /></div>
    {edit && <FormModal title={t("setup.settings")} initial={data} onClose={() => setEdit(false)}
      fields={[{ k: "inventory_valuation", label: t("setup.valuation"), type: "select", options: [["weighted_average", "Weighted average"], ["fifo", "FIFO (first in, first out)"]] },
        { k: "require_rule_approval", label: t("setup.reqApproval"), type: "checkbox" }, { k: "require_capitalization_review", label: t("setup.reqReview"), type: "checkbox" },
        { k: "default_asset_life_months", label: t("setup.assetLife"), type: "number" }, { k: "base_currency", label: t("setup.currency") }, { k: "tin", label: tr("TIN") }, { k: "prices_include_tax", label: t("setup.pricesIncl") + " (cannot be changed after the first invoice)", type: "checkbox" },
        { k: "rent_vat_absorbed", label: tr("Rent: the landlord pays the VAT out of the agreed rent (tenant pays only the agreed rent; VAT = rate % of it, e.g. rent 10,000 at 15%: income 8,500, VAT 1,500)"), type: "checkbox" },
        { k: "wht_mode", label: tr("Withholding tax on supplier payments"), type: "select", options: [["manual", "Typed by the user"], ["automatic", "Worked out by the system from the withholding rates (Tax rates)"]] },
        { k: "wht_supplier_code", label: tr("Withholding rate code for suppliers (empty = the rate in force)") }, { k: "wht_tenant_code", label: tr("Withholding rate code that limits tenant withholding (empty = the rate in force)") },
        { k: "wht_no_tin_percent", label: tr("Withholding percent for a supplier without a TIN"), type: "number", step: "0.01" },
        { k: "wht_allow_override", label: tr("Automatic mode: let finance type a different withholding amount"), type: "checkbox" },
        { k: "manual_journal_no_self_post", label: tr("The person who wrote a manual journal cannot post it (a second person must)"), type: "checkbox" },
        { k: "vat_mode", label: tr("VAT"), type: "select", options: [["registered", "VAT-registered (a VAT rate must exist)"], ["not_registered", "Not VAT-registered"], ["unset", "Not decided yet"]] }]}
      onSubmit={async (v) => { await api("/accounting/settings/", { method: "PATCH", body: v }); reload(); }} />}
  </div>);
}

function History() {
  const { t } = useApp();
  const { data, error } = useLoad(() => api("/accounting/config-history/"), []);
  const rows = Array.isArray(data) ? data : data?.results || [];
  return (<div><ErrorBox msg={error} /><Card><Table head={[t("common.date"), t("setup.who"), t("setup.what"), t("setup.target"), t("setup.change")]}>
    {rows.map((h: any) => <tr key={h.id}><Td className="text-xs">{fmtDate(h.created_at)}</Td><Td>{h.user_name || "—"}</Td><Td>{pretty(h.kind)} · {pretty(h.action)}</Td><Td>{tr(h.target)}</Td>
      <Td className="text-xs">{h.before ? JSON.stringify(h.before) : ""} → {h.after ? JSON.stringify(h.after) : ""}</Td></tr>)}</Table></Card></div>);
}


/* ---------- generic configuration table (list + add + edit) ---------- */
type Col = [string, (r: any) => any];
function Crud({ path, head, cols, fields, title, toBody, hint, extra, tree, del }: { del?: boolean; path: string; head: string[]; cols: Col[]; fields: (rows: any[]) => Field[]; title: string; toBody?: (v: any) => any; hint?: string; extra?: (reload: () => void) => any; tree?: (rows: any[], edit: (r: any) => void) => any }) {
  const { t } = useApp();
  const [mode, setMode] = useState<"list" | "tree">("list");
  const { data, error, reload } = useLoad(() => fetchAll(path), [path]);
  const [form, setForm] = useState<any>(null);
  const rows = data || [];
  return (<div><ErrorBox msg={error} />
    {hint && <p className="text-xs text-muted mb-2">{tr(hint)}</p>}
    <div className="flex gap-2 mb-3 items-center"><Button onClick={() => setForm({})}>{t("common.add")}</Button>{extra && extra(reload)}
      {tree && <div className="ml-auto inline-flex rounded border border-line overflow-hidden text-sm" role="group" aria-label={t("setup.viewMode")}>
        {(["list", "tree"] as const).map((m) => <button key={m} type="button" aria-pressed={mode === m} onClick={() => setMode(m)}
          className={`px-3 py-1 ${mode === m ? "bg-primary text-white" : "text-muted hover:text-fg"}`}>{t(m === "list" ? "setup.listView" : "setup.treeView")}</button>)}</div>}</div>
    {tree && mode === "tree" ? <Card>{tree(rows, setForm)}</Card> : <Card><Table head={[...head, ""]} empty={!rows.length ? t("common.none") : ""}>
      {rows.map((r: any) => (<tr key={r.id}>{cols.map(([k, f]) => <Td key={k}>{f(r)}</Td>)}<Td right><div className="flex gap-1.5 justify-end"><Button small variant="ghost" onClick={() => setForm(r)}>{t("common.edit")}</Button>
        {del && <Button small variant="danger" onClick={async () => { if (!confirm(tr("Delete \"{0}\"? This is recorded in the change history. Documents already issued keep the tax they were charged.", r.name || r.code))) return; try { await api(`${path}${r.id}/`, { method: "DELETE" }); toast(tr("Deleted."), "success"); reload(); } catch (x: any) { toast(x.message || tr("Could not delete."), "error"); } }}><Trash2 size={13} />{tr("Delete")}</Button>}</div></Td></tr>))}</Table></Card>}
    {form && <FormModal title={tr(title)} initial={form} fields={fields(rows)} onClose={() => setForm(null)}
      onSubmit={async (v) => { const body = toBody ? toBody(v) : v; await api(form.id ? `${path}${form.id}/` : path, { method: form.id ? "PATCH" : "POST", body }); reload(); }} />}
  </div>);
}
const num = (v: any) => (v === "" || v === undefined || v === null ? null : Number(v));
const yn = (b: boolean) => (b ? "Yes" : "No");

function ChartTab() {
  const { t } = useApp();
  const TYPES: [string, string][] = [["asset", "Asset"], ["liability", "Liability"], ["equity", "Equity"], ["revenue", "Revenue"], ["expense", "Expense"]];
  return <Crud path="/accounting/accounts/" title={t("nav.chart")} hint={t("setup.chartHint")}
    head={[t("common.code"), t("common.name"), t("acc.type"), t("setup.group"), t("setup.reportClass"), t("setup.parent"), t("setup.postable"), t("common.status")]}
    cols={[["c", (a) => <b className="num">{tr(a.code)}</b>], ["n", (a) => a.name], ["t", (a) => <Badge>{pretty(a.type)}</Badge>], ["g", (a) => a.group || "—"], ["r", (a) => a.report_class || "—"],
      ["p", (a) => a.parent || "—"], ["po", (a) => yn(a.is_postable)], ["s", (a) => (a.is_active ? "Active" : "Inactive")]]}
    fields={(rows) => [{ k: "code", label: t("common.code"), required: true }, { k: "name", label: t("common.name"), required: true }, { k: "type", label: t("acc.type"), type: "select", options: TYPES, required: true },
      { k: "parent", label: t("setup.parent"), type: "select", options: rows.filter((r) => !r.is_postable || true).map((r) => [String(r.id), `${r.code} ${r.name}`]) },
      { k: "group", label: t("setup.group"), hint: tr("e.g. Current assets") }, { k: "report_class", label: t("setup.reportClass"), hint: tr("e.g. Statement of financial position: Current assets") },
      { k: "is_postable", label: t("setup.postable"), type: "checkbox", def: true }, { k: "is_active", label: t("common.active"), type: "checkbox", def: true }]}
    toBody={(v) => ({ ...v, parent: num(v.parent) })}
    tree={(rows, edit) => <AccountTree rows={rows} types={TYPES} edit={edit} />} />;
}

/** Tree view of the chart: Type > Group > header accounts (parent) > accounts. Expand/collapse any branch. */
function AccountTree({ rows, types, edit }: { rows: any[]; types: [string, string][]; edit: (r: any) => void }) {
  const { t } = useApp();
  const [open, setOpen] = useState<Record<string, boolean>>(() => Object.fromEntries(types.map(([k]) => ["t:" + k, true])));
  const toggle = (k: string) => setOpen((o) => ({ ...o, [k]: !o[k] }));
  const ids = new Set(rows.map((r) => r.id));
  const kids = (pid: number) => rows.filter((r) => r.parent === pid);
  // every branch key, so Expand all / Collapse all can reach them
  const allKeys = [...types.map(([k]) => "t:" + k), ...types.flatMap(([k]) => Array.from(new Set(rows.filter((r) => r.type === k && !(r.parent && ids.has(r.parent)) && r.group).map((r) => `g:${k}:${r.group}`)))), ...rows.filter((r) => kids(r.id).length).map((r) => "a:" + r.id)];
  const setAll = (v: boolean) => setOpen(Object.fromEntries(allKeys.map((k) => [k, v])));
  const node = (a: any, depth: number): any => {
    const ch = kids(a.id), key = "a:" + a.id, isOpen = !!open[key];
    return (<div key={a.id}>
      <div className="flex items-center gap-2 py-1 hover:bg-line/30 rounded" style={{ paddingLeft: depth * 20 + 8 }}>
        {ch.length ? <button type="button" aria-expanded={isOpen} aria-label={tr(a.name)} onClick={() => toggle(key)} className="w-5 text-muted">{isOpen ? "▾" : "▸"}</button> : <span className="w-5" />}
        <b className="num">{tr(a.code)}</b><span className={a.is_active ? "" : "text-muted line-through"}>{tr(a.name)}</span>
        {!a.is_postable && <Badge>{t("setup.header")}</Badge>}{!a.is_active && <Badge>{t("setup.inactive")}</Badge>}
        {ch.length > 0 && <span className="text-xs text-muted">({tr(ch.length)})</span>}
        <span className="ml-auto pr-2"><Button small variant="ghost" onClick={() => edit(a)}>{t("common.edit")}</Button></span>
      </div>
      {isOpen && ch.map((c) => node(c, depth + 1))}
    </div>);
  };
  return (<div className="p-2">
    <div className="flex gap-2 mb-2"><Button small variant="ghost" onClick={() => setAll(true)}>{t("setup.expandAll")}</Button><Button small variant="ghost" onClick={() => setAll(false)}>{t("setup.collapseAll")}</Button></div>
    {types.map(([tk, tl]) => {
      const mine = rows.filter((r) => r.type === tk), roots = mine.filter((r) => !(r.parent && ids.has(r.parent)));
      const groups = Array.from(new Set(roots.map((r) => r.group || ""))).sort((a, b) => (a === "" ? 1 : b === "" ? -1 : a.localeCompare(b)));
      const key = "t:" + tk;
      return (<div key={tk} className="mb-1">
        <button type="button" aria-expanded={!!open[key]} onClick={() => toggle(key)} className="flex items-center gap-2 w-full text-left py-1.5 px-2 font-semibold hover:bg-line/30 rounded">
          <span className="w-5 text-muted">{open[key] ? "▾" : "▸"}</span>{tr(tl)}<span className="text-xs text-muted font-normal">({tr(mine.length)})</span></button>
        {open[key] && (mine.length === 0 ? <div className="pl-9 py-1 text-sm text-muted">{t("common.none")}</div> : groups.map((g) => {
          const items = roots.filter((r) => (r.group || "") === g), gk = `g:${tk}:${g}`;
          if (!g) return <div key="_">{items.map((a) => node(a, 1))}</div>;
          return (<div key={g}>
            <button type="button" aria-expanded={!!open[gk]} onClick={() => toggle(gk)} className="flex items-center gap-2 w-full text-left py-1 hover:bg-line/30 rounded" style={{ paddingLeft: 28 }}>
              <span className="w-5 text-muted">{open[gk] ? "▾" : "▸"}</span><span className="font-medium">{tr(g)}</span><span className="text-xs text-muted">({tr(items.length)})</span></button>
            {open[gk] && items.map((a) => node(a, 2))}</div>);
        }))}
      </div>);
    })}
  </div>);
}

function PeriodsTab() {
  const { t } = useApp();
  const years = useLoad(() => fetchAll("/accounting/fiscal-years/"), []);
  const periods = useLoad(() => fetchAll("/accounting/periods/"), []);
  const [form, setForm] = useState(false);
  const lock = (p: any) => act(() => api(`/accounting/periods/${p.id}/`, { method: "PATCH", body: { is_closed: !p.is_closed } }), periods.reload);
  const [reopen, setReopen] = useState<any>(null);
  const lockYear = (y: any) => y.is_closed ? setReopen(y) : act(() => api(`/accounting/fiscal-years/${y.id}/close/`, { method: "POST" }), () => { years.reload(); periods.reload(); });
  return (<div><ErrorBox msg={years.error || periods.error} /><p className="text-xs text-muted mb-2">{t("setup.periodsHint")}</p>
    <div className="mb-3"><Button onClick={() => setForm(true)}>{t("setup.newYear")}</Button></div>
    <Card><Table head={[t("common.name"), t("setup.from"), t("setup.to"), t("common.status"), ""]}>
      {years.data?.map((y: any) => <tr key={y.id}><Td className="font-medium">{tr(y.name)}</Td><Td>{fmtDate(y.start_date)}</Td><Td>{fmtDate(y.end_date)}</Td><Td><Badge tone={y.is_closed ? "red" : "green"}>{y.is_closed ? tr("Locked") : tr("Open")}</Badge></Td>
        <Td right><Button small variant="ghost" onClick={() => lockYear(y)}>{y.is_closed ? tr("Reopen year") : tr("Close year")}</Button></Td></tr>)}</Table></Card>
      <div className="text-xs text-muted mt-1">{tr("Closing a year posts the year-end entry (profit or loss to retained earnings) and locks the year. It needs every journal of the year to be posted. Only the finance manager can close or reopen a year.")}</div>
      {reopen && <FormModal title={tr("Reopen {0}", reopen.name)} onClose={() => setReopen(null)} initial={{ reason: "" }} fields={[{ k: "reason", label: tr("Why is this year being reopened?"), required: true }]}
        onSubmit={async (v) => { await api(`/accounting/fiscal-years/${reopen.id}/reopen/`, { method: "POST", body: { reason: v.reason } }); years.reload(); periods.reload(); }} />}
    <div className="mt-4"><Card><Table head={[t("setup.period"), t("setup.from"), t("setup.to"), t("common.status"), ""]}>
      {periods.data?.map((p: any) => <tr key={p.id}><Td>{tr(p.name)}</Td><Td>{fmtDate(p.start_date)}</Td><Td>{fmtDate(p.end_date)}</Td><Td><Badge tone={p.is_closed ? "red" : "green"}>{p.is_closed ? tr("Locked") : tr("Open")}</Badge></Td>
        <Td right><Button small variant="ghost" onClick={() => lock(p)}>{p.is_closed ? t("setup.unlock") : t("setup.lock")}</Button></Td></tr>)}</Table></Card></div>
    {form && <FormModal title={t("setup.newYear")} onClose={() => setForm(false)} fields={[{ k: "name", label: t("common.name"), required: true, hint: tr("e.g. FY2027") },
      { k: "start_date", label: t("setup.from"), type: "date", required: true }, { k: "end_date", label: t("setup.to"), type: "date", required: true }]}
      onSubmit={async (v) => { await api("/accounting/fiscal-years/", { method: "POST", body: { ...v, generate_periods: true } }); years.reload(); periods.reload(); }} />}
  </div>);
}

/** Reconcile one bank account at a time: tick the ledger lines that appear on the bank statement; it saves only when they add up to the statement balance. */
function BankReconcile() {
  const banks = useLoad(() => fetchAll("/accounting/bank-accounts/?is_active=true"), []);
  const [bank, setBank] = useState(""); const [day, setDay] = useState(today()); const [bal, setBal] = useState(""); const [ticked, setTicked] = useState<number[]>([]); const [note, setNote] = useState("");
  const st = useLoad(() => (bank ? api(`/accounting/bank-accounts/${bank}/reconcile/?date=${day}`) : Promise.resolve(null)), [bank, day]);
  const d = st.data; const rows: any[] = d?.uncleared || [];
  const sel = rows.filter((r) => ticked.includes(r.id));
  const net = sel.reduce((a, r) => a + Number(r.in) - Number(r.out), 0);
  const expected = d ? Number(d.cleared_balance) + net : 0;
  const diff = bal === "" ? null : Number(bal) - expected;
  const m = (v: number) => v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const save = () => act(async () => { await api(`/accounting/bank-accounts/${bank}/reconcile/`, { method: "POST", body: { date: day, statement_balance: bal, lines: ticked, note } }); toast(tr("Reconciliation saved.")); setTicked([]); setBal(""); setNote(""); }, st.reload);
  const undo = () => act(async () => { await api(`/accounting/bank-accounts/${bank}/reconcile/?date=${day}`, { method: "DELETE" }); toast(tr("Last reconciliation undone.")); }, st.reload);
  return (<div><div className="text-sm text-muted mb-3 max-w-3xl">{tr("Pick a bank account, enter the statement date and closing balance, then tick the lines that appear on the bank statement. It can be saved only when the difference is zero. Each bank account is reconciled on its own.")}</div>
    <div className="flex flex-wrap gap-2 items-end mb-3"><div className="w-64"><Select label={tr("Bank account")} value={bank} onChange={(e: any) => { setBank(e.target.value); setTicked([]); }}><option value="">{tr("Choose…")}</option>{(banks.data || []).map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></div>
      <div><Input label={tr("Statement date")} type="date" value={day} onChange={(e: any) => { setDay(e.target.value); setTicked([]); }} /></div>
      <div><Input label={tr("Statement closing balance")} type="number" step="0.01" value={bal} onChange={(e: any) => setBal(e.target.value)} /></div></div>
    <ErrorBox msg={st.error || banks.error} />
    {d && <><div className="grid gap-3 md:grid-cols-4 mb-3"><Stat label={tr("Book balance (ledger)")} value={m(Number(d.book_balance))} /><Stat label={tr("Already reconciled")} value={m(Number(d.cleared_balance))} /><Stat label={tr("Ticked now")} value={m(net)} />
      <Stat label={tr("Difference")} value={diff === null ? "—" : m(diff)} /></div>
      <Card><Table head={["", tr("Date"), tr("Journal"), tr("Description"), tr("Money in"), tr("Money out")]} empty={!st.loading && !rows.length ? tr("Nothing left to reconcile up to this date.") : ""}>
        {rows.map((r) => <tr key={r.id} className="cursor-pointer" onClick={() => setTicked(ticked.includes(r.id) ? ticked.filter((x) => x !== r.id) : [...ticked, r.id])}>
          <Td><input type="checkbox" checked={ticked.includes(r.id)} onChange={() => {}} aria-label={tr("Cleared by the bank")} /></Td><Td>{fmtDate(r.date)}</Td><Td>{r.number || "—"}</Td><Td>{r.memo || "—"}</Td>
          <Td className="num">{Number(r.in) ? m(Number(r.in)) : ""}</Td><Td className="num">{Number(r.out) ? m(Number(r.out)) : ""}</Td></tr>)}</Table></Card>
      <div className="flex flex-wrap gap-2 items-end mt-3"><div className="w-80"><Input label={tr("Note")} value={note} onChange={(e: any) => setNote(e.target.value)} /></div>
        <Button onClick={save} disabled={!ticked.length || diff === null || Math.abs(diff) > 0.005}>{tr("Save reconciliation")}</Button>
        {d.last && <Button variant="ghost" onClick={undo}>{tr("Undo last reconciliation")} ({fmtDate(d.last.statement_date)})</Button>}</div></>}</div>);
}

function BankAccountsTab() {
  const { t } = useApp();
  const accts = useLoad(() => fetchAll("/accounting/accounts/"), []);
  return <Crud del path="/accounting/bank-accounts/" title={tr("Bank accounts")}
    hint={tr("List every bank or mobile-money account the company uses. Each one posts to its own ledger account. On a payment form people pick which one; if they pick none, the default is used.")}
    head={[t("common.name"), tr("Bank"), tr("Account no."), tr("Ledger account"), tr("Default"), tr("On invoices"), tr("Active")]}
    cols={[["n", (r) => <b>{r.name}</b>], ["b", (r) => r.bank_name || "—"], ["a", (r) => <span className="num">{r.account_number || "—"}</span>], ["l", (r) => (accts.data || []).find((a: any) => a.id === r.account)?.name || r.account],
      ["d", (r) => (r.is_default ? tr("Yes") : "")], ["s", (r) => (r.show_on_invoices ? tr("Yes") : tr("No"))], ["x", (r) => (r.is_active ? tr("Yes") : tr("No"))]]}
    fields={() => [{ k: "name", label: t("common.name"), required: true, hint: tr("e.g. CBE main account") }, { k: "bank_name", label: tr("Bank") }, { k: "account_number", label: tr("Account no.") },
      { k: "account", label: tr("Ledger account"), type: "select", required: true, hint: tr("An asset account, one per bank account, so each bank reconciles on its own."), options: (accts.data || []).filter((a: any) => a.type === "asset" && a.is_postable && a.is_active).map((a: any) => [String(a.id), `${a.code} ${a.name}`]) },
      { k: "is_default", label: tr("Default account"), type: "checkbox" }, { k: "show_on_invoices", label: tr("Print on invoices (Pay to list)"), type: "checkbox", def: true }, { k: "is_active", label: tr("Active"), type: "checkbox", def: true }]}
    toBody={(v) => ({ ...v, account: Number(v.account) })} />;
}

function CostCentersTab() {
  const { t } = useApp();
  return <Crud path="/accounting/cost-centers/" title={t("setup.costCenters")} hint={t("setup.ccHint")} head={[t("common.code"), t("common.name")]}
    cols={[["c", (r) => <b className="num">{tr(r.code)}</b>], ["n", (r) => r.name]]} fields={() => [{ k: "code", label: t("common.code"), required: true }, { k: "name", label: t("common.name"), required: true }]} />;
}

function TaxTab() {
  const { t } = useApp();
  const accts = useLoad(() => fetchAll("/accounting/accounts/"), []);
  return <Crud del path="/accounting/tax-rates/" title={t("setup.tax")} hint={t("setup.taxHint")}
    head={[t("common.code"), t("common.name"), "%", t("setup.category"), t("setup.withholding"), tr("Threshold"), t("setup.inclusive"), t("setup.from"), t("setup.to")]}
    cols={[["c", (r) => <b className="num">{tr(r.code)}</b>], ["n", (r) => r.name], ["p", (r) => r.rate_percent], ["k", (r) => r.category || "—"], ["w", (r) => yn(r.is_withholding)], ["th", (r) => (r.is_withholding && Number(r.threshold) ? r.threshold : "—")], ["i", (r) => yn(r.is_inclusive)],
      ["f", (r) => fmtDate(r.effective_from)], ["e", (r) => (r.effective_to ? fmtDate(r.effective_to) : "—")]]}
    fields={() => [{ k: "code", label: t("common.code"), required: true, hint: tr("VAT, WHT …") }, { k: "name", label: t("common.name"), required: true }, { k: "rate_percent", label: "%", type: "number", step: "0.0001", required: true },
      { k: "category", label: t("setup.category"), hint: tr("standard, zero_rated, exempt …") }, { k: "reporting_class", label: t("setup.reportClass") }, { k: "is_withholding", label: t("setup.withholding"), type: "checkbox" },
      { k: "threshold", label: tr("Threshold (withholding only)"), type: "number", step: "0.01", def: 0, hint: tr("Withholding applies when the amount before VAT is at least this much.") },
      { k: "payable_account", label: tr("Tax payable account"), type: "select", hint: tr("Leave empty to use the default VAT payable account."), options: (accts.data || []).filter((a: any) => a.type === "liability" && a.is_active).map((a: any) => [String(a.id), `${a.code} ${a.name}`]) },
      { k: "is_inclusive", label: t("setup.inclusive"), type: "checkbox" }, { k: "effective_from", label: t("setup.from"), type: "date", required: true }, { k: "effective_to", label: t("setup.to"), type: "date" }]}
    toBody={(v) => ({ ...v, effective_to: v.effective_to || null, payable_account: v.payable_account ? Number(v.payable_account) : null, threshold: v.threshold === "" ? 0 : v.threshold })} />;
}

function CostCodesTab() {
  const { t } = useApp();
  const CATS: [string, string][] = [["materials", "Direct materials"], ["labour", "Direct labour"], ["equipment", "Equipment & machinery"], ["contractor", "Contractor / subcontractor"], ["professional", "Professional & consultancy"],
    ["permits", "Permits & regulatory"], ["transport", "Transport & logistics"], ["site_overhead", "Site overhead"], ["general_overhead", "General overhead"], ["contingency", "Contingency"], ["other", "Other"]];
  return <Crud path="/construction/cost-codes/" title={t("setup.costCodes")} hint={t("setup.codesHint")}
    head={[t("common.code"), t("common.name"), tr("Group"), t("setup.category"), t("setup.capitalizable")]}
    cols={[["c", (r) => <b className="num">{tr(r.code)}</b>], ["n", (r) => r.name], ["g", (r) => r.group], ["k", (r) => pretty(r.category)], ["cap", (r) => yn(r.capitalizable)]]}
    toBody={(v) => ({ ...v, parent: num(v.parent) })}
    fields={(rows) => [{ k: "code", label: t("common.code"), required: true }, { k: "name", label: t("common.name"), required: true }, { k: "category", label: t("setup.category"), type: "select", options: CATS, required: true },
      { k: "parent", label: t("setup.wbs"), type: "select", hint: tr("Parent cost code in your work breakdown structure"), options: rows.map((r) => [String(r.id), `${r.code} ${r.name}`]) }, { k: "capitalizable", label: t("setup.capitalizable"), type: "checkbox", def: true }, { k: "is_active", label: t("common.active"), type: "checkbox", def: true }]} />;
}
