import { useState } from "react";
import { Download, Plus } from "lucide-react";
import { api, fetchAll } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, FormModal, PageHeader, Table, Td, act, toast, useLoad } from "../ui";
import { tr } from "../i18n";

const METHODS: [string, string][] = [
  ["straight_line", "Straight-line (same amount every month)"],
  ["declining_balance", "Declining balance (fixed annual rate on the remaining value)"],
  ["double_declining", "Double-declining balance (twice the straight-line rate, switches to straight-line)"],
  ["sum_of_years", "Sum-of-the-years' digits (large first, smaller later)"],
  ["none", "Not depreciated (land, work in progress)"],
];

export default function DepreciationSetup() {
  const { t } = useApp();
  const list = useLoad(() => fetchAll("/asset-classes/"), []);
  const [form, setForm] = useState<any>(null);
  const fields = [
    { k: "code", label: tr("Class code (e.g. VEH)"), required: true }, { k: "name", label: tr("Class name (e.g. Vehicles)"), required: true },
    { k: "method", label: tr("Depreciation method"), type: "select", def: "straight_line", options: METHODS },
    { k: "life_months", label: tr("Useful life (months)"), type: "number", hint: tr("Needed for straight-line (or give a rate instead), double-declining and sum-of-years.") },
    { k: "rate_percent", label: tr("Annual rate % (declining balance; for straight-line it can replace the life)"), type: "number", step: "0.001" },
    { k: "salvage_percent", label: tr("Residual (salvage) value, % of cost"), type: "number", step: "0.001", def: 0 },
    { k: "is_active", label: tr("Active (can be chosen for new assets)"), type: "checkbox", def: true }];
  const clean = (v: any) => ({ ...v, life_months: v.life_months ? Number(v.life_months) : null, rate_percent: v.rate_percent ? v.rate_percent : null, salvage_percent: v.salvage_percent || 0 });
  return (
    <div>
      <PageHeader title={tr("Depreciation setup")}><Button variant="ghost" onClick={() => act(() => api("/asset-classes/load-standard/", { method: "POST" }), () => { list.reload(); toast(tr("Standard classes loaded (missing ones only)"), "success"); })}><Download size={15} />{tr("Load standard classes")}</Button><Button onClick={() => setForm({})}><Plus size={15} />{tr("New asset class")}</Button></PageHeader>
      <div className="text-sm text-muted mb-3 max-w-3xl">{tr("Define each class of asset once: the method, the life or annual rate and the residual value. A new asset takes these values when it is registered (changing a class later does")}{" "}<b>not</b>{" "}{tr("rewrite assets already registered). A new company starts with standard classes (straight-line over the usual useful life, land and work in progress not depreciated). They are a starting point only:")}{" "}<b>edit</b>{" "}{tr("any class, switch it to inactive, delete it (if no asset uses it) or add your own. Tax depreciation rates differ by country, so have your accountant confirm the lives and rates.")}{" "}<b>{tr("Load standard classes")}</b>{" "}{tr("adds any standard class that is missing and never changes the ones you edited.")}</div>
      <ErrorBox msg={list.error} />
      <Card><Table head={[tr("Code"), tr("Class"), tr("Method"), tr("Life"), tr("Annual rate"), tr("Residual"), tr("Assets"), tr("Status"), ""]} empty={!list.loading && !list.data?.length ? tr("No asset classes yet. Add one to start.") : ""}>
        {list.data?.map((c: any) => <tr key={c.id} className="hover:bg-surface2/60"><Td className="num font-medium">{tr(c.code)}</Td><Td>{tr(c.name)}</Td><Td>{tr(c.method_label)}</Td>
          <Td right>{c.life_months ? tr("{0} mo", c.life_months) : "—"}</Td><Td right>{c.rate_percent ? `${Number(c.rate_percent)} %` : "—"}</Td><Td right>{Number(c.salvage_percent)} %</Td><Td right>{tr(c.asset_count)}</Td>
          <Td>{c.is_active ? <Badge tone="green">{tr("Active")}</Badge> : <Badge tone="gray">{tr("Inactive")}</Badge>}</Td>
          <Td><div className="flex gap-1.5 justify-end"><Button small variant="ghost" onClick={() => setForm(c)}>{t("common.edit")}</Button>
            {!c.asset_count && <Button small variant="ghost" onClick={() => act(() => api(`/asset-classes/${c.id}/`, { method: "DELETE" }), list.reload)}>{tr("Delete")}</Button>}</div></Td></tr>)}</Table></Card>
      <div className="mt-3 text-xs text-muted max-w-3xl">{tr("Units-of-production depreciation is not offered because it needs usage readings (hours, kilometres) that the system does not collect. Every method books whole months only, from the in-service month, and ends exactly at the residual value (declining balance stops at it).")}</div>
      {form && <FormModal title={form.id ? tr("Edit class {0}", form.code) : tr("New asset class")} initial={form.id ? form : undefined} fields={fields} onClose={() => setForm(null)}
        onSubmit={async (v) => { await api(form.id ? `/asset-classes/${form.id}/` : "/asset-classes/", { method: form.id ? "PATCH" : "POST", body: clean(v) }); list.reload(); }} />}
    </div>
  );
}
