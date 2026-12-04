import { useState } from "react";
import { Pencil } from "lucide-react";
import { api, fetchAll } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, FormModal, PageHeader, Table, Tabs, Td, pretty, useLoad, DeleteBtn } from "../ui";
import { tr } from "../i18n";

/** Warehouses (stores) and service outlets (cafe, restaurant, ...) — each tied to a building and floor so postings carry those dimensions. */
export default function Sites() {
  const { t } = useApp();
  const [tab, setTab] = useState("wh");
  const [form, setForm] = useState<any>(false);   // false = closed, true = new, a record = edit
  const wh = useLoad(() => fetchAll("/procurement/warehouses/"), []);
  const ou = useLoad(() => fetchAll("/hotel/outlets/"), []);
  const refs = useLoad(async () => ({ b: await fetchAll("/buildings/"), f: await fetchAll("/floors/") }), []);
  const bn = (id: any) => refs.data?.b.find((x: any) => x.id === id)?.name || "—";
  const fn = (id: any) => { const f = refs.data?.f.find((x: any) => x.id === id); return f ? f.name || `Level ${f.level}` : "—"; };
  const isWh = tab === "wh";
  return (<div><PageHeader title={t("sites.title")}><Button onClick={() => setForm(true)}>{t("common.add")}</Button></PageHeader>
    <Tabs value={tab} onChange={setTab} tabs={[["wh", t("sites.warehouses")], ["out", t("sites.outlets")]]} />
    <ErrorBox msg={wh.error || ou.error} />
    <Card><Table head={[t("common.code"), t("common.name"), ...(isWh ? [] : [t("sites.kind")]), t("sites.building"), t("sites.floor"), ""]}>
      {(isWh ? wh.data : ou.data)?.map((r: any) => (<tr key={r.id}><Td className="num">{tr(r.code)}</Td><Td className="font-medium">{tr(r.name)} {r.is_default && <Badge tone="blue">default</Badge>}</Td>
        {!isWh && <Td>{pretty(r.kind)}</Td>}<Td>{bn(r.building)}</Td><Td>{fn(r.floor)}</Td>
        <Td><Button small variant="ghost" onClick={() => setForm({ ...r, building: r.building ? String(r.building) : "", floor: r.floor ? String(r.floor) : "" })} aria-label={tr("Edit {0}", r.code)}><Pencil size={13} />{tr("Edit")}</Button><DeleteBtn path={(isWh ? "/procurement/warehouses/" : "/hotel/outlets/") + r.id + "/"} what={`${r.code}`} onDone={isWh ? wh.reload : ou.reload} /></Td></tr>))}</Table></Card>
    {form && <FormModal title={(form.id ? "Edit · " : "") + (isWh ? t("sites.warehouses") : t("sites.outlets"))} initial={form.id ? form : undefined} onClose={() => setForm(false)}
      fields={[{ k: "code", label: t("common.code"), required: true }, { k: "name", label: t("common.name"), required: true },
        ...(isWh ? [] : [{ k: "kind", label: t("sites.kind"), type: "select" as const, addable: "outlet_kind", options: [["cafe", "Cafe"], ["restaurant", "Restaurant"], ["shop", "Shop"], ["spa", "Spa"], ["other", "Other"]] as [string, string][] }]),
        { k: "building", label: t("sites.building"), type: "select", required: !isWh, options: (refs.data?.b || []).map((b: any) => [String(b.id), b.name]) },
        { k: "floor", label: t("sites.floor"), type: "select", options: (refs.data?.f || []).map((f: any) => [String(f.id), `${bn(f.building)} · ${f.name || "Level " + f.level}`]) }]}
      onSubmit={async (v) => { const body: any = { ...v, building: v.building ? Number(v.building) : null, floor: v.floor ? Number(v.floor) : null };
        await api((isWh ? "/procurement/warehouses/" : "/hotel/outlets/") + (form.id ? `${form.id}/` : ""), { method: form.id ? "PATCH" : "POST", body }); (isWh ? wh : ou).reload(); }} />}
  </div>);
}
