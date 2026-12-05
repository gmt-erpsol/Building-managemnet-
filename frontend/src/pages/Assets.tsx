import { DocsBtn } from "../Attachments";
import { useState } from "react";
import { Calculator, Plus } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, FormModal, Modal, PageHeader, Stat, Table, Td, ExportButtons, act, fmtDate, today, useLoad, DeleteBtn, useBanks, bankField } from "../ui";
import { tr } from "../i18n";

const DEP_METHODS: [string, string][] = [["straight_line", "Straight-line"], ["declining_balance", "Declining balance (needs annual rate)"], ["double_declining", "Double-declining balance"], ["sum_of_years", "Sum-of-the-years' digits"], ["none", "Not depreciated"]];

export default function Assets() {
  const banks = useBanks();
  const { t } = useApp();
  const list = useLoad(() => fetchAll("/assets/"), []);
  const reg = useLoad(() => api("/assets/register/"), []);
  const blds = useLoad(() => fetchAll("/buildings/"), []);
  const flrs = useLoad(() => fetchAll("/floors/"), []);
  const projects = useLoad(() => fetchAll("/construction/projects/"), []);
  const classes = useLoad(() => fetchAll("/asset-classes/"), []);
  const [form, setForm] = useState(false); const [disp, setDisp] = useState<any>(null); const [edit, setEdit] = useState<any>(null); const [view, setView] = useState<any>(null); const [msg, setMsg] = useState("");
  const reload = () => { list.reload(); reg.reload(); };
  return (
    <div>
      <PageHeader title={t("nav.assets")}>
        <ExportButtons kind="asset-register" />
        <Button variant="ghost" onClick={() => act(async () => { const r = await api("/assets/run/", { method: "POST", body: { as_of: today() } }); setMsg(tr("Depreciation booked: {0} entries, total {1} (completed months only).", r.entries, money(r.total))); }, reload)}><Calculator size={15} />{tr("Run depreciation")}</Button>
        <Button onClick={() => setForm(true)}><Plus size={15} />{tr("Register asset")}</Button></PageHeader>
      {msg && <div className="mb-3 text-sm rounded-lg bg-success/10 text-success px-3 py-2 border border-success/30">{tr(msg)}</div>}
      <div className="grid grid-cols-3 gap-3 mb-4"><Stat label={tr("Cost")} value={money(reg.data?.total_cost || 0)} /><Stat label={tr("Accumulated depreciation")} value={money(reg.data?.total_accumulated || 0)} /><Stat label={tr("Net book value")} value={money(reg.data?.total_nbv || 0)} tone="text-primary" /></div>
      <ErrorBox msg={list.error} />
      <Card><Table head={[tr("Code"), tr("Asset"), tr("Building / floor"), tr("In service"), tr("Life"), tr("Cost"), tr("Accumulated"), tr("Net book value"), ""]} empty={!list.loading && !list.data?.length ? t("common.none") : ""}>
        {list.data?.map((a: any) => <tr key={a.id} className="hover:bg-surface2/60"><Td className="num font-medium">{tr(a.code)}</Td><Td>{tr(a.name)}{a.project_code && <span className="ml-2"><Badge tone="blue">{tr(a.project_code)}</Badge></span>}</Td><Td>{blds.data?.find((b: any) => b.id === a.building)?.name || "—"}{a.floor ? ` · ${flrs.data?.find((f: any) => f.id === a.floor)?.name || ""}` : ""}</Td>
          <Td className="num">{fmtDate(a.in_service_date)}</Td><Td right>{tr("{0} mo · {1}", a.life_months, String(a.method || "straight_line").replace(/_/g, " "))}</Td><Td right>{money(a.cost)}</Td><Td right>{money(a.accumulated)}</Td><Td right>{a.is_active ? money(a.net_book_value) : "—"}</Td>
          <Td><div className="flex gap-1.5 justify-end"><Button small variant="ghost" onClick={async () => setView({ a, rows: await api(`/assets/${a.id}/entries/`) })}>{tr("Schedule")}</Button>
            {a.is_active && <Button small variant="ghost" onClick={() => setEdit(a)}>{tr("Edit")}</Button>}{a.is_active && <DeleteBtn path={`/assets/${a.id}/`} what={tr("asset {0} (its purchase and depreciation entries are reversed)", a.code)} onDone={reload} />}
            {a.is_active ? <Button small variant="ghost" onClick={() => setDisp(a)}>{tr("Dispose")}</Button> : <Badge tone="gray">{tr("Disposed {0} · {1} {2}", fmtDate(a.disposed_on), Number(a.disposal_gain) >= 0 ? tr("gain") : tr("loss"), money(Math.abs(Number(a.disposal_gain))))}</Badge>}</div><DocsBtn target="assets.FixedAsset" id={a.id} /></Td></tr>)}</Table></Card>
      <div className="mt-2 text-xs text-muted">{tr("Method per asset class (see Depreciation setup), full-month convention: depreciation starts in the in-service month and is booked only for completed months. Disposal books depreciation up to the month before the disposal month, then removes the asset and records the gain or loss.")}</div>
      {form && <FormModal title={tr("Register fixed asset")} wide onClose={() => setForm(false)} fields={[
        { k: "code", label: tr("Asset code"), required: true }, { k: "name", label: tr("Name"), required: true },
        { k: "asset_category", label: tr("Asset class (depreciation method, life and residual % come from Depreciation setup)"), type: "select", options: classes.data?.filter((c: any) => c.is_active).map((c: any) => [String(c.id), `${c.code} · ${c.name} · ${c.method_label}`]) },
        { k: "building", label: tr("Building"), type: "select", options: blds.data?.map((b: any) => [String(b.id), `${b.code} · ${b.name}`]) },
        { k: "floor", label: tr("Floor"), type: "select", options: flrs.data?.map((f: any) => [String(f.id), `${blds.data?.find((b: any) => b.id === f.building)?.code || ""} · ${f.name || f.level}`]) },
        { k: "purchase_method", label: tr("Bought now? How was it paid (leave empty if already in the books)"), type: "select", options: [["bank_transfer", "Bank transfer"], ["cash", "Cash"], ["cheque", "Cheque"], ["payable", "Owed to supplier (not yet paid)"]] },
        { k: "cost", label: tr("Cost"), type: "number", step: "0.01", required: true }, { k: "salvage_value", label: tr("Salvage (residual) value"), type: "number", step: "0.01", def: 0 },
        { k: "life_months", label: tr("Useful life (months) – leave empty to take it from the class"), type: "number" }, { k: "in_service_date", label: tr("In service from"), type: "date", required: true, def: today() },
        { k: "project", label: tr("From capitalized construction project (cost already in the books)"), type: "select", options: projects.data?.filter((p: any) => p.status === "capitalized").map((p: any) => [String(p.id), `${p.code} · ${p.name}`]) },
        { k: "in_ledger", label: tr("Already in the books (cost was posted by a journal or project, nothing to post now)"), type: "checkbox" },
        { k: "opening", label: tr("Opening asset (already owned before using the system – posts its cost against opening balances)"), type: "checkbox" },
        { k: "depreciated_through", label: tr("Opening only: depreciation already booked up to"), type: "date", hint: tr("The accumulated depreciation to date is calculated from the schedule.") }]}
        onSubmit={async (v) => { await api("/assets/create/", { method: "POST", body: { ...v, building: v.building ? Number(v.building) : null, floor: v.floor ? Number(v.floor) : null, purchase_method: v.opening ? null : v.purchase_method || null, asset_category: v.asset_category ? Number(v.asset_category) : null, life_months: v.life_months ? Number(v.life_months) : null, in_ledger: !!v.in_ledger, project: v.project ? Number(v.project) : null, opening: !!v.opening, depreciated_through: v.depreciated_through || null } }); reload(); }} />}
      {edit && <FormModal title={tr("Edit asset · {0}", edit.code)} wide onClose={() => setEdit(null)}
        initial={{ name: edit.name, category: edit.category, building: edit.building ? String(edit.building) : "", floor: edit.floor ? String(edit.floor) : "", method: edit.method, life_months: edit.life_months, rate_percent: edit.rate_percent ?? "", salvage_value: edit.salvage_value }}
        fields={[
        { k: "name", label: tr("Name"), required: true },
        { k: "building", label: tr("Building"), type: "select", options: blds.data?.map((b: any) => [String(b.id), `${b.code} · ${b.name}`]) },
        { k: "floor", label: tr("Floor"), type: "select", options: flrs.data?.map((f: any) => [String(f.id), `${blds.data?.find((b: any) => b.id === f.building)?.code || ""} · ${f.name || f.level}`]) },
        { k: "method", label: tr("Depreciation method"), type: "select", options: DEP_METHODS, hint: Number(edit.accumulated) > 0 ? `Depreciation of ${money(edit.accumulated)} is already booked. A change applies from the next unbooked month: the booked months stay as they are, and the remaining net book value (${money(edit.net_book_value)}) less the residual is spread over the remaining months.` : "Nothing is booked yet, so the new terms apply from the first month." },
        { k: "life_months", label: tr("Total useful life (months, counted from the in-service date)"), type: "number" },
        { k: "rate_percent", label: tr("Annual rate % (declining balance)"), type: "number", step: "0.001" },
        { k: "salvage_value", label: tr("Residual (salvage) value"), type: "number", step: "0.01", hint: tr("Cost and in-service date cannot be edited here because they are already in the ledger; correct them with a journal.") }]}
        onSubmit={async (v) => { await api(`/assets/${edit.id}/edit/`, { method: "POST", body: { ...v, building: v.building ? Number(v.building) : null, floor: v.floor ? Number(v.floor) : null, life_months: v.life_months ? Number(v.life_months) : null, rate_percent: v.rate_percent || null, salvage_value: v.salvage_value === "" ? null : v.salvage_value } }); reload(); }} />}
      {disp && <FormModal title={tr("Dispose / sell · {0} {1}", disp.code, disp.name)} onClose={() => setDisp(null)} fields={[
        { k: "date", label: tr("Disposal date"), type: "date", required: true, def: today() },
        { k: "proceeds", label: tr("Sale proceeds (0 if scrapped)"), type: "number", step: "0.01", def: 0, hint: tr("Net book value at disposal is compared with the proceeds; the difference is booked as a gain or loss.") },
        { k: "method", label: tr("Received into"), type: "select", def: "bank_transfer", options: [["cash", "Cash"], ["bank_transfer", "Bank"], ["cheque", "Cheque"]] }, bankField(banks),
        { k: "reference", label: tr("Reference") }]}
        onSubmit={async (v) => { await api(`/assets/${disp.id}/dispose/`, { method: "POST", body: v }); reload(); }} />}
      {view && <Modal title={tr("Depreciation · {0} {1}", view.a.code, view.a.name)} onClose={() => setView(null)}>{view.a.revised_months > 0 && <div className="mb-2 text-xs text-muted">{tr("Estimate revised after {0} months: the remaining {1} is depreciated over the remaining life.", view.a.revised_months, money(view.a.revised_base))}</div>}<Table head={[tr("Month end"), tr("Amount")]} empty={!view.rows.length ? tr("Nothing booked yet") : ""}>
        {view.rows.map((r: any) => <tr key={r.id}><Td className="num">{fmtDate(r.period_end)}</Td><Td right>{money(r.amount)}</Td></tr>)}</Table></Modal>}
    </div>
  );
}
