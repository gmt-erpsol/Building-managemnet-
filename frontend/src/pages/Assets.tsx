import { DocsBtn } from "../Attachments";
import { useState } from "react";
import { Calculator, Plus } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, FormModal, Modal, PageHeader, Stat, Table, Td, ExportButtons, act, fmtDate, today, useLoad, DeleteBtn } from "../ui";

const DEP_METHODS: [string, string][] = [["straight_line", "Straight-line"], ["declining_balance", "Declining balance (needs annual rate)"], ["double_declining", "Double-declining balance"], ["sum_of_years", "Sum-of-the-years' digits"], ["none", "Not depreciated"]];

export default function Assets() {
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
        <Button variant="ghost" onClick={() => act(async () => { const r = await api("/assets/run/", { method: "POST", body: { as_of: today() } }); setMsg(`Depreciation booked: ${r.entries} entries, total ${money(r.total)} (completed months only).`); }, reload)}><Calculator size={15} />Run depreciation</Button>
        <Button onClick={() => setForm(true)}><Plus size={15} />Register asset</Button></PageHeader>
      {msg && <div className="mb-3 text-sm rounded-lg bg-success/10 text-success px-3 py-2 border border-success/30">{msg}</div>}
      <div className="grid grid-cols-3 gap-3 mb-4"><Stat label="Cost" value={money(reg.data?.total_cost || 0)} /><Stat label="Accumulated depreciation" value={money(reg.data?.total_accumulated || 0)} /><Stat label="Net book value" value={money(reg.data?.total_nbv || 0)} tone="text-primary" /></div>
      <ErrorBox msg={list.error} />
      <Card><Table head={["Code", "Asset", "Building / floor", "In service", "Life", "Cost", "Accumulated", "Net book value", ""]} empty={!list.loading && !list.data?.length ? t("common.none") : ""}>
        {list.data?.map((a: any) => <tr key={a.id} className="hover:bg-surface2/60"><Td className="num font-medium">{a.code}</Td><Td>{a.name}{a.project_code && <span className="ml-2"><Badge tone="blue">{a.project_code}</Badge></span>}</Td><Td>{blds.data?.find((b: any) => b.id === a.building)?.name || "—"}{a.floor ? ` · ${flrs.data?.find((f: any) => f.id === a.floor)?.name || ""}` : ""}</Td>
          <Td className="num">{fmtDate(a.in_service_date)}</Td><Td right>{a.life_months} mo · {String(a.method || "straight_line").replace(/_/g, " ")}</Td><Td right>{money(a.cost)}</Td><Td right>{money(a.accumulated)}</Td><Td right>{a.is_active ? money(a.net_book_value) : "—"}</Td>
          <Td><div className="flex gap-1.5 justify-end"><Button small variant="ghost" onClick={async () => setView({ a, rows: await api(`/assets/${a.id}/entries/`) })}>Schedule</Button>
            {a.is_active && <Button small variant="ghost" onClick={() => setEdit(a)}>Edit</Button>}{a.is_active && <DeleteBtn path={`/assets/${a.id}/`} what={`asset ${a.code} (its purchase and depreciation entries are reversed)`} onDone={reload} />}
            {a.is_active ? <Button small variant="ghost" onClick={() => setDisp(a)}>Dispose</Button> : <Badge tone="gray">{`Disposed ${fmtDate(a.disposed_on)} · ${Number(a.disposal_gain) >= 0 ? "gain" : "loss"} ${money(Math.abs(Number(a.disposal_gain)))}`}</Badge>}</div><DocsBtn target="assets.FixedAsset" id={a.id} /></Td></tr>)}</Table></Card>
      <div className="mt-2 text-xs text-muted">Method per asset class (see Depreciation setup), full-month convention: depreciation starts in the in-service month and is booked only for completed months. Disposal books depreciation up to the month before the disposal month, then removes the asset and records the gain or loss.</div>
      {form && <FormModal title="Register fixed asset" wide onClose={() => setForm(false)} fields={[
        { k: "code", label: "Asset code", required: true }, { k: "name", label: "Name", required: true },
        { k: "asset_category", label: "Asset class (depreciation method, life and residual % come from Depreciation setup)", type: "select", options: classes.data?.filter((c: any) => c.is_active).map((c: any) => [String(c.id), `${c.code} · ${c.name} · ${c.method_label}`]) },
        { k: "building", label: "Building", type: "select", options: blds.data?.map((b: any) => [String(b.id), `${b.code} · ${b.name}`]) },
        { k: "floor", label: "Floor", type: "select", options: flrs.data?.map((f: any) => [String(f.id), `${blds.data?.find((b: any) => b.id === f.building)?.code || ""} · ${f.name || f.level}`]) },
        { k: "purchase_method", label: "Bought now? How was it paid (leave empty if already in the books)", type: "select", options: [["bank_transfer", "Bank transfer"], ["cash", "Cash"], ["cheque", "Cheque"], ["payable", "Owed to supplier (not yet paid)"]] },
        { k: "cost", label: "Cost", type: "number", step: "0.01", required: true }, { k: "salvage_value", label: "Salvage (residual) value", type: "number", step: "0.01", def: 0 },
        { k: "life_months", label: "Useful life (months) – leave empty to take it from the class", type: "number" }, { k: "in_service_date", label: "In service from", type: "date", required: true, def: today() },
        { k: "project", label: "From capitalized construction project (cost already in the books)", type: "select", options: projects.data?.filter((p: any) => p.status === "capitalized").map((p: any) => [String(p.id), `${p.code} · ${p.name}`]) },
        { k: "in_ledger", label: "Already in the books (cost was posted by a journal or project, nothing to post now)", type: "checkbox" },
        { k: "opening", label: "Opening asset (already owned before using the system – posts its cost against opening balances)", type: "checkbox" },
        { k: "depreciated_through", label: "Opening only: depreciation already booked up to", type: "date", hint: "The accumulated depreciation to date is calculated from the schedule." }]}
        onSubmit={async (v) => { await api("/assets/create/", { method: "POST", body: { ...v, building: v.building ? Number(v.building) : null, floor: v.floor ? Number(v.floor) : null, purchase_method: v.opening ? null : v.purchase_method || null, asset_category: v.asset_category ? Number(v.asset_category) : null, life_months: v.life_months ? Number(v.life_months) : null, in_ledger: !!v.in_ledger, project: v.project ? Number(v.project) : null, opening: !!v.opening, depreciated_through: v.depreciated_through || null } }); reload(); }} />}
      {edit && <FormModal title={`Edit asset · ${edit.code}`} wide onClose={() => setEdit(null)}
        initial={{ name: edit.name, category: edit.category, building: edit.building ? String(edit.building) : "", floor: edit.floor ? String(edit.floor) : "", method: edit.method, life_months: edit.life_months, rate_percent: edit.rate_percent ?? "", salvage_value: edit.salvage_value }}
        fields={[
        { k: "name", label: "Name", required: true },
        { k: "building", label: "Building", type: "select", options: blds.data?.map((b: any) => [String(b.id), `${b.code} · ${b.name}`]) },
        { k: "floor", label: "Floor", type: "select", options: flrs.data?.map((f: any) => [String(f.id), `${blds.data?.find((b: any) => b.id === f.building)?.code || ""} · ${f.name || f.level}`]) },
        { k: "method", label: "Depreciation method", type: "select", options: DEP_METHODS, hint: Number(edit.accumulated) > 0 ? `Depreciation of ${money(edit.accumulated)} is already booked. A change applies from the next unbooked month: the booked months stay as they are, and the remaining net book value (${money(edit.net_book_value)}) less the residual is spread over the remaining months.` : "Nothing is booked yet, so the new terms apply from the first month." },
        { k: "life_months", label: "Total useful life (months, counted from the in-service date)", type: "number" },
        { k: "rate_percent", label: "Annual rate % (declining balance)", type: "number", step: "0.001" },
        { k: "salvage_value", label: "Residual (salvage) value", type: "number", step: "0.01", hint: "Cost and in-service date cannot be edited here because they are already in the ledger; correct them with a journal." }]}
        onSubmit={async (v) => { await api(`/assets/${edit.id}/edit/`, { method: "POST", body: { ...v, building: v.building ? Number(v.building) : null, floor: v.floor ? Number(v.floor) : null, life_months: v.life_months ? Number(v.life_months) : null, rate_percent: v.rate_percent || null, salvage_value: v.salvage_value === "" ? null : v.salvage_value } }); reload(); }} />}
      {disp && <FormModal title={`Dispose / sell · ${disp.code} ${disp.name}`} onClose={() => setDisp(null)} fields={[
        { k: "date", label: "Disposal date", type: "date", required: true, def: today() },
        { k: "proceeds", label: "Sale proceeds (0 if scrapped)", type: "number", step: "0.01", def: 0, hint: "Net book value at disposal is compared with the proceeds; the difference is booked as a gain or loss." },
        { k: "method", label: "Received into", type: "select", def: "bank_transfer", options: [["cash", "Cash"], ["bank_transfer", "Bank"], ["cheque", "Cheque"]] },
        { k: "reference", label: "Reference" }]}
        onSubmit={async (v) => { await api(`/assets/${disp.id}/dispose/`, { method: "POST", body: v }); reload(); }} />}
      {view && <Modal title={`Depreciation · ${view.a.code} ${view.a.name}`} onClose={() => setView(null)}>{view.a.revised_months > 0 && <div className="mb-2 text-xs text-muted">Estimate revised after {view.a.revised_months} months: the remaining {money(view.a.revised_base)} is depreciated over the remaining life.</div>}<Table head={["Month end", "Amount"]} empty={!view.rows.length ? "Nothing booked yet" : ""}>
        {view.rows.map((r: any) => <tr key={r.id}><Td className="num">{fmtDate(r.period_end)}</Td><Td right>{money(r.amount)}</Td></tr>)}</Table></Modal>}
    </div>
  );
}
