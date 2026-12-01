import { DocsBtn } from "../Attachments";
import { FormEvent, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Plus } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, Input, Modal, PageHeader, STATUS_TONE, Select, Table, Td, pretty, toast, useLoad } from "../ui";

const STATUSES = ["available", "reserved", "under_negotiation", "occupied", "under_construction", "under_renovation", "under_maintenance", "unavailable", "closed"];
const TYPES = ["shop", "office", "kiosk", "restaurant", "food_court", "warehouse", "hotel_room", "conference", "parking", "storage", "common"];

export default function Units() {
  const { t } = useApp();
  const [status, setStatus] = useState(""); const [q, setQ] = useState("");
  const floors = useLoad(() => fetchAll("/floors/"), []);
  const blds = useLoad(() => fetchAll("/buildings/"), []);
  const [sp, setSp] = useSearchParams();
  const fBld = sp.get("building") || "", fFloor = sp.get("floor") || "";
  const setFilter = (k: string, v: string) => { const n = new URLSearchParams(sp); if (v) n.set(k, v); else n.delete(k);
    if (k === "building") n.delete("floor"); setSp(n); };
  const allUnits = useLoad(() => fetchAll(`/units/?${status ? "status=" + status : ""}${q ? "&search=" + encodeURIComponent(q) : ""}`), [status, q]);
  const units = useMemo(() => {
    const fB: any = {}; (floors.data || []).forEach((f: any) => (fB[f.id] = String(f.building)));
    const data = (allUnits.data || []).filter((u: any) => (!fFloor || String(u.floor) === fFloor) && (!fBld || fB[u.floor] === fBld));
    return { ...allUnits, data };
  }, [allUnits, blds.data, floors.data, fBld, fFloor]);
  const bOpts = blds.data || [];
  const fOpts = (floors.data || []).filter((x: any) => !fBld ? bOpts.some((b: any) => b.id === x.building) : String(x.building) === fBld);
  const label = useMemo(() => {
    const b: any = {}; (blds.data || []).forEach((x: any) => (b[x.id] = x.code));
    const m: any = {}; (floors.data || []).forEach((x: any) => (m[x.id] = `${b[x.building] || ""} / ${x.name || x.level}`)); return m;
  }, [floors.data, blds.data]);
  const [open, setOpen] = useState(false); const [f, setF] = useState<any>({}); const [err, setErr] = useState("");
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  const save = async (e: FormEvent) => {
    e.preventDefault(); setErr("");
    try { await api("/units/", { method: "POST", body: { floor: Number(f.floor), code: f.code, unit_type: f.unit_type || "shop", area_sqm: f.area, base_rate_per_sqm: f.rate || 0, status: f.status || "available" } });
      setOpen(false); allUnits.reload(); } catch (x: any) { setErr(x.message); }
  };
  const change = async (u: any, s: string) => { try { await api(`/units/${u.id}/`, { method: "PATCH", body: { status: s } }); allUnits.reload(); } catch (x: any) { toast(x.message, "error"); } };
  return (
    <div>
      <PageHeader title={t("nav.units")}>
        <select value={fBld} onChange={(e) => setFilter("building", e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-2 text-sm"><option value="">All buildings</option>{bOpts.map((b: any) => <option key={b.id} value={b.id}>{b.code}</option>)}</select>
        <select value={fFloor} onChange={(e) => setFilter("floor", e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-2 text-sm"><option value="">All floors</option>{fOpts.map((x: any) => <option key={x.id} value={x.id}>{x.name || x.level}</option>)}</select>
        <input placeholder="Search code…" value={q} onChange={(e) => setQ(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-2 text-sm w-40" />
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-2 text-sm">
          <option value="">All statuses</option>{STATUSES.map((s) => <option key={s} value={s}>{pretty(s)}</option>)}</select>
        <Button onClick={() => { setF({ floor: fFloor || fOpts[0]?.id || floors.data?.[0]?.id }); setOpen(true); }}><Plus size={16} />{t("unit.new")}</Button>
      </PageHeader>
      <ErrorBox msg={units.error} />
      <Card><Table head={[t("common.code"), t("unit.floor"), t("unit.type"), t("unit.area"), t("unit.rate"), t("common.status")]} empty={!units.loading && !units.data?.length ? t("common.none") : ""}>
        {units.data?.map((u: any) => (<tr key={u.id} className="hover:bg-surface2/60">
          <Td className="font-medium num">{u.code}</Td><Td>{label[u.floor]}</Td><Td>{pretty(u.unit_type)}</Td>
          <Td right>{money(u.area_sqm)}</Td><Td right>{money(u.base_rate_per_sqm)}</Td>
          <Td><select value={u.status} onChange={(e) => change(u, e.target.value)} aria-label="status"
            className="bg-transparent rounded-md border border-line px-1.5 py-1 text-xs">
            {STATUSES.map((s) => <option key={s} value={s} className="text-black">{pretty(s)}</option>)}</select>
            <span className="ml-2"><Badge tone={STATUS_TONE[u.status]}>{pretty(u.status)}</Badge></span><DocsBtn target="properties.Unit" id={u.id} /></Td></tr>))}
      </Table></Card>
      {open && <Modal title={t("unit.new")} onClose={() => setOpen(false)}>
        <form onSubmit={save} className="space-y-3">
          <Select label={t("unit.floor")} value={f.floor} onChange={set("floor")}>{floors.data?.map((x: any) => <option key={x.id} value={x.id}>{label[x.id]}</option>)}</Select>
          <div className="grid grid-cols-2 gap-3"><Input label={t("common.code")} value={f.code || ""} onChange={set("code")} required />
            <Select label={t("unit.type")} value={f.unit_type || "shop"} onChange={set("unit_type")}>{TYPES.map((x) => <option key={x} value={x}>{pretty(x)}</option>)}</Select></div>
          <div className="grid grid-cols-2 gap-3"><Input label={t("unit.area")} type="number" step="0.01" min="0.01" value={f.area || ""} onChange={set("area")} required />
            <Input label={t("unit.rate")} type="number" step="0.01" min="0" value={f.rate || ""} onChange={set("rate")} /></div>
          <ErrorBox msg={err} />
          <div className="flex justify-end gap-2"><Button variant="ghost" onClick={() => setOpen(false)}>{t("common.cancel")}</Button><Button type="submit">{t("common.save")}</Button></div>
        </form></Modal>}
    </div>
  );
}
