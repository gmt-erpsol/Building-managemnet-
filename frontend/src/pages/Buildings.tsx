import { FormEvent, useEffect, useState } from "react";
import { Plus, Repeat } from "lucide-react";
import { api, fetchAll } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, Input, Modal, PageHeader, Select, STATUS_COLOR, TextArea, pretty, useLoad } from "../ui";
import { tr } from "../i18n";

const USAGES = ["retail", "office", "hotel", "restaurant", "parking", "warehouse", "common", "mixed", "future"];
const USAGE_TONE: Record<string, string> = { retail: "blue", office: "green", hotel: "amber", future: "gray", parking: "gray" };

export default function Buildings() {
  const { t } = useApp();
  const blds = useLoad(() => fetchAll("/buildings/"), []);
  const [sel, setSel] = useState<number | null>(null);
  useEffect(() => { if (sel === null && blds.data?.length) setSel(blds.data[0].id); }, [blds.data]);
  const plan = useLoad(() => (sel ? api(`/buildings/${sel}/stacking/`) : Promise.resolve(null)), [sel]);
  const [modal, setModal] = useState<"" | "building" | "floor" | "reclass">("");
  const [floor, setFloor] = useState<any>(null);
  const [f, setF] = useState<any>({}); const [err, setErr] = useState("");
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  const close = () => { setModal(""); setErr(""); setF({}); };

  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr("");
    try {
      if (modal === "building") { const b = await api("/buildings/", { method: "POST", body: { code: f.code, name: f.name } }); setSel(b.id); blds.reload(); }
      if (modal === "floor") await api("/floors/", { method: "POST", body: { building: sel, level: Number(f.level), name: f.name || "", intended_usage: f.usage || "retail", status: f.status || "operational" } });
      if (modal === "reclass") await api(`/floors/${floor.id}/reclassify/`, { method: "POST", body: { usage: f.usage, reason: f.reason } });
      close(); plan.reload();
    } catch (x: any) { setErr(x.message); }
  };

  return (
    <div>
      <PageHeader title={t("nav.buildings")}>
        <Select aria-label="building" value={sel ?? ""} onChange={(e: any) => setSel(Number(e.target.value))}>
          {blds.data?.map((b: any) => <option key={b.id} value={b.id}>{tr(b.code)} — {tr(b.name)}</option>)}</Select>
        <Button variant="ghost" onClick={() => { setF({}); setModal("building"); }}><Plus size={16} />{t("bld.new")}</Button>
        {sel && <Button onClick={() => { setF({ level: (plan.data?.floors?.[0]?.level ?? -1) + 1, usage: "retail" }); setModal("floor"); }}><Plus size={16} />{t("bld.newfloor")}</Button>}
      </PageHeader>
      <ErrorBox msg={blds.error || plan.error} />
      {!blds.loading && !blds.data?.length && <Card className="p-8 text-center text-muted">{t("common.none")}</Card>}
      {plan.data && (
        <Card className="p-5">
          <h3 className="font-medium mb-4">{t("bld.stacking")} · {tr(plan.data.building)}</h3>
          <div className="space-y-2">
            {plan.data.floors.map((fl: any) => {
              const counts = fl.unit_status_counts as Record<string, number>;
              return (
                <div key={fl.id} className="flex flex-wrap md:flex-nowrap items-center gap-3 rounded-xl border border-line bg-surface2/60 p-3">
                  <div className="w-14 text-center"><div className="text-lg font-semibold num">{tr(fl.level)}</div><div className="text-[10px] text-muted uppercase">level</div></div>
                  <div className="w-52"><div className="text-sm font-medium truncate">{fl.name || tr("Floor {0}", fl.level)}</div>
                    <div className="flex gap-1.5 mt-1"><Badge tone={USAGE_TONE[fl.usage] || "blue"}>{pretty(fl.usage)}</Badge>
                      {fl.status !== "operational" && <Badge tone="amber">{pretty(fl.status)}</Badge>}</div></div>
                  <div className="flex-1 min-w-[160px]">
                    {fl.unit_count ? (<>
                      <div className="flex h-6 rounded-md overflow-hidden gap-px bg-line">
                        {Object.entries(counts).map(([k, v]) => <div key={k} title={`${pretty(k)}: ${v}`} style={{ flex: v, background: STATUS_COLOR[k] }} />)}</div>
                      <div className="text-xs text-muted mt-1">{tr("{0} units · {1}", fl.unit_count, Object.entries(counts).map(([k, v]) => `${v} ${pretty(k).toLowerCase()}`).join(" · "))}</div>
                    </>) : <div className="text-xs text-muted">{tr("No units yet")}</div>}
                  </div>
                  <Button small variant="ghost" onClick={() => { setFloor(fl); setF({ usage: fl.usage, reason: "" }); setModal("reclass"); }}><Repeat size={14} />{t("bld.reclassify")}</Button>
                </div>);
            })}
          </div>
        </Card>
      )}
      {modal && (
        <Modal title={modal === "building" ? t("bld.new") : modal === "floor" ? t("bld.newfloor") : `${t("bld.reclassify")} — ${floor?.name || floor?.level}`} onClose={close}>
          <form onSubmit={submit} className="space-y-3">
            {modal === "building" && (<>
              <div className="grid grid-cols-3 gap-3"><Input label={t("common.code")} value={f.code || ""} onChange={set("code")} required />
                <div className="col-span-2"><Input label={t("common.name")} value={f.name || ""} onChange={set("name")} required /></div></div></>)}
            {modal === "floor" && (<>
              <div className="grid grid-cols-3 gap-3"><Input label={t("bld.level")} type="number" value={f.level} onChange={set("level")} required />
                <div className="col-span-2"><Input label={t("common.name")} value={f.name || ""} onChange={set("name")} /></div></div>
              <div className="grid grid-cols-2 gap-3">
                <Select label={t("bld.usage")} value={f.usage} onChange={set("usage")}>{USAGES.map((u) => <option key={u} value={u}>{pretty(u)}</option>)}</Select>
                <Select label={t("common.status")} value={f.status || "operational"} onChange={set("status")}>
                  {["operational", "planned", "under_construction", "closed"].map((u) => <option key={u} value={u}>{pretty(u)}</option>)}</Select></div></>)}
            {modal === "reclass" && (<>
              <p className="text-sm text-muted">{tr("Floors with reserved, negotiated or occupied units cannot be reclassified — existing tenant contracts are protected.")}</p>
              <Select label={t("bld.usage")} value={f.usage} onChange={set("usage")}>{USAGES.map((u) => <option key={u} value={u}>{pretty(u)}</option>)}</Select>
              <TextArea label={t("bld.reason")} value={f.reason} onChange={set("reason")} required /></>)}
            <ErrorBox msg={err} />
            <div className="flex justify-end gap-2"><Button variant="ghost" onClick={close}>{t("common.cancel")}</Button><Button type="submit">{t("common.save")}</Button></div>
          </form>
        </Modal>)}
    </div>
  );
}
