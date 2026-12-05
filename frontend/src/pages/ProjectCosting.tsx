import { useState } from "react";
import { api, fetchAll } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, FormModal, PageHeader, Select, Stat, Table, Td, fmtDate, pretty, today, toast, useLoad } from "../ui";
import { DocOpen } from "../DocOpen";
import { tr } from "../i18n";

const money = (v: any) => Number(v || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const n = (v: any) => (v === "" || v === undefined || v === null ? undefined : Number(v));

/** Construction costing: budget, committed, actual, forecast; costs by code/category/contractor/phase/building/floor; record and allocate costs;
 *  review and capitalise to fixed assets. */
export default function ProjectCosting() {
  const { t } = useApp();
  const [pid, setPid] = useState("");
  const [modal, setModal] = useState<string>("");
  const [target, setTarget] = useState<any>(null); const [costView, setCostView] = useState<any>(null);
  const projects = useLoad(() => fetchAll("/construction/projects/"), []);
  const rep = useLoad(() => (pid ? api(`/construction/projects/${pid}/costing/`) : Promise.resolve(null)), [pid]);
  const costs = useLoad(() => (pid ? api(`/construction/projects/${pid}/cost/`) : Promise.resolve([])), [pid]);
  const codes = useLoad(() => fetchAll("/construction/cost-codes/"), []);
  const ccs = useLoad(() => fetchAll("/accounting/cost-centers/"), []);
  const blds = useLoad(() => fetchAll("/buildings/"), []);
  const floors = useLoad(() => fetchAll("/floors/"), []);
  const project = projects.data?.find((p: any) => String(p.id) === pid);
  const reload = () => { rep.reload(); costs.reload(); projects.reload(); };
  const post = (path: string, body: any) => api(`/construction/projects/${pid}/${path}/`, { method: "POST", body }).then(reload);
  const r = rep.data;
  const targets: [string, string][] = [...(blds.data || []).map((b: any) => [`building:${b.id}`, `Building ${b.name}`] as [string, string]),
    ...(floors.data || []).map((f: any) => [`floor:${f.id}`, `Floor ${f.name || f.level}`] as [string, string]), ...(ccs.data || []).map((c: any) => [`cost_center:${c.id}`, `Cost centre ${c.code}`] as [string, string])];
  const parseTarget = (s: string) => { const [k, id] = s.split(":"); return { [k]: Number(id) }; };
  const Break = ({ title, rows }: { title: string; rows: any[] }) => (<Card><div className="p-3 text-sm font-semibold">{tr(title)}</div><Table head={[t("common.name"), t("common.amount")]} empty={!rows?.length ? t("common.none") : ""}>
    {rows?.map((x: any) => <tr key={x.name}><Td>{pretty(x.name)}</Td><Td right>{money(x.amount)}</Td></tr>)}</Table></Card>);

  return (<div><PageHeader title={t("nav.costing")} />
    <ErrorBox msg={projects.error || rep.error} />
    <div className="max-w-sm mb-4"><Select label={t("cost.project")} value={pid} onChange={(e: any) => setPid(e.target.value)}><option value="">—</option>{projects.data?.map((p: any) => <option key={p.id} value={p.id}>{tr(p.code)} {tr(p.name)}</option>)}</Select></div>
    {r && <>
      <div className="grid gap-3 sm:grid-cols-4 mb-3">
        <Stat label={t("cost.original")} value={money(r.original_budget)} /><Stat label={t("cost.revised")} value={money(r.revised_budget)} /><Stat label={t("cost.committed")} value={money(r.committed_open)} />
        <Stat label={t("cost.actual")} value={money(r.actual)} /><Stat label={t("cost.remaining")} value={money(r.remaining_budget)} /><Stat label={t("cost.etc")} value={money(r.estimate_to_complete)} sub={r.etc_is_manual ? tr("manual") : tr("automatic")} />
        <Stat label={t("cost.forecast")} value={money(r.forecast_final_cost)} /><Stat label={t("cost.variance")} value={money(r.budget_variance)} tone={Number(r.budget_variance) < 0 ? "red" : "green"} /></div>
      <div className="flex flex-wrap gap-2 mb-4"><Button onClick={() => setModal("cost")}>{t("cost.record")}</Button><Button variant="ghost" onClick={() => setModal("etc")}>{t("cost.setEtc")}</Button>
        {project && ["completed"].includes(project.status) && <Button variant="ghost" onClick={() => api(`/construction/projects/${pid}/review-capitalization/`, { method: "POST", body: {} }).then(() => { toast(t("ui.saved"), "success"); reload(); }).catch((e) => toast(e.message, "error"))}>{t("cost.review")}</Button>}
        {project && ["completed"].includes(project.status) && <Button variant="ghost" onClick={() => setModal("capitalize")}>{t("cost.capitalize")}</Button>}
        {project && <Badge>{pretty(project.status)}</Badge>}</div>
      <div className="grid gap-3 md:grid-cols-2">
        <Break title={t("cost.byCode")} rows={r.by_cost_code} /><Break title={t("cost.byCategory")} rows={r.by_category} /><Break title={t("cost.byContractor")} rows={r.by_contractor} />
        <Break title={t("cost.byPhase")} rows={r.by_phase} /><Break title={t("cost.byBuilding")} rows={r.by_building} /><Break title={t("cost.byFloor")} rows={r.by_floor} /></div>
      <div className="text-xs text-muted my-2">{t("cost.unallocated")}: {money(r.unallocated)}</div>
      <Card><Table head={[t("common.date"), t("common.description"), t("cost.category"), t("common.amount"), t("cost.capital"), ""]} empty={!costs.data?.length ? t("common.none") : ""}>
        {costs.data?.map((c: any) => <tr key={c.id}><Td>{fmtDate(c.date)}</Td><Td>{tr(c.description)}</Td><Td>{pretty(c.category)}</Td><Td right>{money(c.amount)}</Td><Td>{c.capitalizable ? tr("Capital") : tr("Expense")}</Td>
          <Td right><Button small variant="ghost" onClick={() => setCostView(c)}>{tr("Open")}</Button><Button small variant="ghost" onClick={() => { setTarget(c); setModal("allocate"); }}>{t("cost.allocate")}</Button></Td></tr>)}</Table></Card>
    {costView && <DocOpen title={tr("Cost {0}", costView.description)} onClose={() => setCostView(null)} docs={{ target: "construction.CostEntry", id: costView.id }} editHint={tr("A recorded cost is in the books. To correct it, reverse it from Accounting → Journals and enter it again.")}
      fields={[[tr("Date"), fmtDate(costView.date)], [tr("Description"), tr(costView.description)], [tr("Category"), pretty(costView.category)], [tr("Treatment"), costView.capitalizable ? tr("Capital") : tr("Expense")]]}
      totals={[[tr("Amount"), money(costView.amount)]]} />}</>}
    {modal === "cost" && <FormModal title={t("cost.record")} onClose={() => setModal("")} fields={[{ k: "description", label: t("common.description"), required: true }, { k: "amount", label: t("common.amount"), type: "number", step: "0.01", required: true },
      { k: "cost_code", label: t("setup.costCodes"), type: "select", options: (codes.data || []).filter((c: any) => c.is_active).map((c: any) => [String(c.id), `${c.code} ${c.name}`] as [string, string]), groups: Object.fromEntries((codes.data || []).map((c: any) => [String(c.id), c.group])) }, { k: "category", label: t("cost.category"), type: "select", options: ["materials", "labour", "equipment", "contractor", "professional", "permits", "transport", "site_overhead", "general_overhead", "contingency", "other"].map((x) => [x, pretty(x)] as [string, string]), hint: t("cost.codeDefault") },
      { k: "cost_center", label: t("setup.costCenters"), type: "select", options: (ccs.data || []).map((c: any) => [String(c.id), `${c.code} ${c.name}`]) }, { k: "supplier", label: t("cost.contractor") }, { k: "retention_percent", label: t("cost.retention"), type: "number", def: 0 },
      { k: "settled_by", label: t("cost.settled"), type: "select", def: "payable", options: [["payable", "Owed (pay later)"], ["bank", "Paid from bank"], ["cash", "Paid in cash"]] }, { k: "date", label: t("common.date"), type: "date", def: today() }]}
      onSubmit={(v) => post("cost", { ...v, amount: n(v.amount), cost_code: n(v.cost_code), cost_center: n(v.cost_center), category: v.category || undefined, retention_percent: n(v.retention_percent) || 0 })} />}
    {modal === "etc" && <FormModal title={t("cost.setEtc")} onClose={() => setModal("")} fields={[{ k: "amount", label: t("cost.etc"), type: "number", step: "0.01", required: true }]} onSubmit={(v) => post("etc", { amount: n(v.amount) })} />}
    {modal === "allocate" && target && <FormModal title={`${t("cost.allocate")} — ${target.description}`} onClose={() => setModal("")} fields={[
      { k: "method", label: t("cost.method"), type: "select", def: "direct", options: [["direct", "Direct (one target)"], ["percent", "Percentage"], ["quantity", "Quantity"], ["area", "By area"]] },
      { k: "t1", label: `${t("cost.target")} 1`, type: "select", required: true, options: targets }, { k: "p1", label: tr("% / qty 1"), type: "number", step: "0.01" },
      { k: "t2", label: `${t("cost.target")} 2`, type: "select", options: targets }, { k: "p2", label: tr("% / qty 2"), type: "number", step: "0.01" }]}
      onSubmit={(v) => { const key = v.method === "quantity" ? "quantity" : "percent"; const al = [{ ...parseTarget(v.t1), [key]: n(v.p1) }, ...(v.t2 ? [{ ...parseTarget(v.t2), [key]: n(v.p2) }] : [])];
        return post("allocate", { cost: target.id, method: v.method, allocations: al }); }} />}
    {modal === "capitalize" && <FormModal title={t("cost.capitalize")} onClose={() => setModal("")} fields={[{ k: "date", label: t("common.date"), type: "date", def: today() },
      { k: "t1", label: `${t("cost.target")} 1 (${t("cost.assetTargets")})`, type: "select", options: targets.filter(([k]) => !k.startsWith("cost_center")) }, { k: "p1", label: "%", type: "number", step: "0.01" }, { k: "life1", label: t("cost.life"), type: "number", def: 240 },
      { k: "t2", label: `${t("cost.target")} 2`, type: "select", options: targets.filter(([k]) => !k.startsWith("cost_center")) }, { k: "p2", label: "%", type: "number", step: "0.01" }, { k: "life2", label: t("cost.life"), type: "number", def: 240 }]}
      onSubmit={(v) => { const al = [v.t1 ? { ...parseTarget(v.t1), percent: n(v.p1), life_months: n(v.life1), in_service: v.date } : null, v.t2 ? { ...parseTarget(v.t2), percent: n(v.p2), life_months: n(v.life2), in_service: v.date } : null].filter(Boolean);
        return post("capitalize", { date: v.date, allocations: al.length ? al : undefined }); }} />}
  </div>);
}
