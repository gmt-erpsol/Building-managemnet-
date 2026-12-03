import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ChevronDown, ChevronRight, Pencil, Plus } from "lucide-react";
import { api, fetchAll } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, FormModal, PageHeader, STATUS_COLOR, pretty, useLoad, DeleteBtn } from "../ui";

const USAGES = ["retail", "office", "hotel", "restaurant", "parking", "warehouse", "common", "mixed", "future"];
const TYPES = ["shop", "office", "kiosk", "restaurant", "food_court", "warehouse", "hotel_room", "conference", "parking", "storage", "common"];

export default function Structure() {
  const { t, user } = useApp();
  const blds = useLoad(() => fetchAll("/buildings/"), []);
  const floors = useLoad(() => fetchAll("/floors/"), []);
  const units = useLoad(() => fetchAll("/units/"), []);
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [form, setForm] = useState<any>(null);
  const reload = () => { blds.reload(); floors.reload(); units.reload(); };
  const tree = useMemo(() => {
    const uByFloor: Record<number, any[]> = {}; (units.data || []).forEach((u: any) => (uByFloor[u.floor] ||= []).push(u));
    const fByB: Record<number, any[]> = {}; (floors.data || []).forEach((f: any) => (fByB[f.building] ||= []).push({ ...f, units: uByFloor[f.id] || [] }));
    Object.values(fByB).forEach((a) => a.sort((x: any, y: any) => y.level - x.level));
    const all = (blds.data || []).map((b: any) => ({ ...b, floors: fByB[b.id] || [] }));
    return [{ id: 0, name: user?.organization_name || "Company", kind: "company", city: "", buildings: all }];  // company -> buildings -> floors -> units
  }, [blds.data, floors.data, units.data, user]);
  const sum = (floorsArr: any[]) => {
    const us = floorsArr.flatMap((f) => f.units); const occ = us.filter((u) => u.status === "occupied").length;
    return { floors: floorsArr.length, units: us.length, occupied: occ, area: us.reduce((a, u) => a + Number(u.area_sqm), 0) };
  };
  const tog = (k: string) => setOpen({ ...open, [k]: !open[k] });
  const err = blds.error || floors.error || units.error;
  return (
    <div>
      <PageHeader title={t("nav.structure")}><Button onClick={() => setForm({ k: "building" })}><Plus size={15} />New building</Button></PageHeader>
      <div className="text-sm text-muted mb-3">Company → Buildings → Floors → Units. Click a floor or building to see its units. Use the + buttons to add the next level down.</div>
      <ErrorBox msg={err} />
      <div className="space-y-3">
        {tree.map((p: any) => {
          const all = p.buildings.flatMap((b: any) => b.floors); const s = sum(all); const k = `p${p.id}`;
          return (
            <Card key={p.id}>
              <div className="p-3 flex items-center gap-2 flex-wrap">
                <button className="flex items-center gap-1.5 font-semibold" onClick={() => tog(k)}>{open[k] === false ? <ChevronRight size={16} /> : <ChevronDown size={16} />}{p.name}</button>
                <Badge tone="blue">{pretty(p.kind)}</Badge><span className="text-xs text-muted">{p.city}</span>
                <span className="ml-auto text-xs text-muted">{p.buildings.length} buildings · {s.floors} floors · {s.units} units · {s.units ? Math.round((s.occupied / s.units) * 100) : 0}% occupied · {s.area.toLocaleString()} m²</span>
                <Button small variant="ghost" onClick={() => setForm({ k: "building" })}><Plus size={13} />Building</Button>
                <Link className="text-xs text-primary hover:underline" to="/units">All units</Link>
              </div>
              {open[k] !== false && p.buildings.map((b: any) => {
                const bs = sum(b.floors); const bk = `b${b.id}`;
                return (
                  <div key={b.id} className="border-t border-line">
                    <div className="px-3 py-2 pl-8 flex items-center gap-2 flex-wrap bg-surface2/40">
                      <button className="flex items-center gap-1.5 font-medium text-sm" onClick={() => tog(bk)}>{open[bk] === false ? <ChevronRight size={14} /> : <ChevronDown size={14} />}{b.code} · {b.name}</button>
                      <span className="ml-auto text-xs text-muted">{bs.floors} floors · {bs.units} units · {bs.occupied} occupied</span>
                      <Button small variant="ghost" onClick={() => setForm({ k: "building", ...b })} aria-label="Edit building"><Pencil size={13} />Edit</Button><DeleteBtn path={`/buildings/${b.id}/`} what={`building ${b.code}`} onDone={reload} />
                      <Button small variant="ghost" onClick={() => setForm({ k: "floor", building: b.id, level: (b.floors[0]?.level ?? -1) + 1 })}><Plus size={13} />Floor</Button>
                      <Link className="text-xs text-primary hover:underline" to={`/units?building=${b.id}`}>Units</Link>
                      <Link className="text-xs text-primary hover:underline" to="/buildings">Stacking plan</Link>
                    </div>
                    {open[bk] !== false && b.floors.map((f: any) => (
                      <div key={f.id} className="px-3 py-2 pl-14 border-t border-line/60 flex items-start gap-3 flex-wrap">
                        <div className="w-44"><div className="text-sm font-medium">{f.name || `Floor ${f.level}`} <span className="text-muted text-xs">(level {f.level})</span></div>
                          <Badge tone="gray">{pretty(f.intended_usage)}</Badge>
                          <button className="ml-2 text-xs text-primary hover:underline inline-flex items-center gap-0.5" onClick={() => setForm({ k: "floor", ...f, units: undefined })}><Pencil size={11} />Edit</button><span className="ml-1"><DeleteBtn path={`/floors/${f.id}/`} what={`floor ${f.name || f.level}`} onDone={reload} /></span></div>
                        <div className="flex-1 flex flex-wrap gap-1.5 min-w-[200px]">
                          {f.units.map((u: any) => <button key={u.id} type="button" onClick={() => setForm({ k: "unit", ...u })} title={`${pretty(u.status)} · ${u.area_sqm} m² · click to edit`}
                            className="text-[11px] px-1.5 py-0.5 rounded border border-line num hover:bg-surface2" style={{ borderLeft: `3px solid ${STATUS_COLOR[u.status] || "#888"}` }}>{u.code}</button>)}
                          {!f.units.length && <span className="text-xs text-muted">No units yet</span>}</div>
                        <Button small variant="ghost" onClick={() => setForm({ k: "unit", floor: f.id })}><Plus size={13} />Unit</Button>
                      </div>))}
                    {open[bk] !== false && !b.floors.length && <div className="px-3 py-2 pl-14 text-xs text-muted border-t border-line/60">No floors yet — add the first floor.</div>}
                  </div>);
              })}
              {open[k] !== false && !p.buildings.length && <div className="px-3 py-2 pl-8 text-xs text-muted border-t border-line">No buildings yet — add one.</div>}
            </Card>);
        })}
        {false && <Card className="p-8 text-center text-muted">No buildings yet. <Button small onClick={() => setForm({ k: "building" })}><Plus size={13} />Add the first building</Button></Card>}
      </div>
      {form?.k === "building" && <FormModal title={form.id ? `Edit building ${form.code}` : "New building"} initial={form.id ? form : undefined} docs={form.id ? "properties.Building" : undefined} onClose={() => setForm(null)} fields={[
        { k: "code", label: "Code", required: true }, { k: "name", label: "Name", required: true }]}
        onSubmit={async (v) => { if (form.id) await api(`/buildings/${form.id}/`, { method: "PATCH", body: { code: v.code, name: v.name } }); else await api("/buildings/", { method: "POST", body: { ...v, ...(form.property ? { property: Number(form.property) } : {}) } }); reload(); }} />}
      {form?.k === "floor" && <FormModal title={form.id ? `Edit floor ${form.name || form.level}` : "New floor"} initial={form.id ? form : undefined} onClose={() => setForm(null)} fields={[
        { k: "level", label: "Level (0 = ground, negative = basement)", type: "number", required: true, def: form.level }, { k: "name", label: "Name" },
        ...(form.id ? [{ k: "gross_area_sqm", label: "Gross area m² (optional)", type: "number" as const, step: "0.01", hint: "To change the usage of an existing floor use Stacking plan → Reclassify, which keeps a history." }]
          : [{ k: "intended_usage", label: "Usage", type: "select" as const, def: "retail", options: USAGES.map((u) => [u, pretty(u)] as [string, string]) }]),
        { k: "status", label: "Status", type: "select", def: "operational", options: ["operational", "planned", "under_construction", "closed"].map((u) => [u, pretty(u)] as [string, string]) }]}
        onSubmit={async (v) => { if (form.id) await api(`/floors/${form.id}/`, { method: "PATCH", body: { level: Number(v.level), name: v.name, status: v.status, gross_area_sqm: v.gross_area_sqm === "" ? null : v.gross_area_sqm } });
          else await api("/floors/", { method: "POST", body: { ...v, building: form.building, level: Number(v.level) } }); reload(); }} />}
      {form?.k === "unit" && <FormModal title={form.id ? `Edit unit ${form.code}` : "New unit"} initial={form.id ? form : undefined} docs={form.id ? "properties.Unit" : undefined} onClose={() => setForm(null)} fields={[
        { k: "code", label: "Code", required: true }, { k: "unit_type", label: "Type", type: "select", def: "shop", addable: "unit_type", options: TYPES.map((u) => [u, pretty(u)] as [string, string]) },
        { k: "area_sqm", label: "Area m²", type: "number", step: "0.01", required: true }, { k: "base_rate_per_sqm", label: "Base rate per m²", type: "number", step: "0.01", def: 0 }]}
        onSubmit={async (v) => { if (form.id) await api(`/units/${form.id}/`, { method: "PATCH", body: { code: v.code, unit_type: v.unit_type, area_sqm: v.area_sqm, base_rate_per_sqm: v.base_rate_per_sqm } });
          else await api("/units/", { method: "POST", body: { ...v, floor: form.floor } }); reload(); }} />}
    </div>
  );
}
