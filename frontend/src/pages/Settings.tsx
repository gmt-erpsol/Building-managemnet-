import { useState } from "react";
import { Pencil, Plus } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { CalMode, ET_MONTHS, ethiopianToGregorian, etString, getCalMode, isEthiopianLeap, setCalMode } from "../calendar";
import { isoLocal, Badge, Button, Card, ErrorBox, Field, FormModal, PageHeader, Table, Tabs, Td, pretty, useLoad, fmtDate } from "../ui";
import { tr } from "../i18n";

function TaxRates() {
  const rates = useLoad(() => fetchAll("/accounting/tax-rates/"), []);
  const accounts = useLoad(() => fetchAll("/accounting/accounts/"), []);
  const [form, setForm] = useState<any>(null);
  const fields: Field[] = [
    { k: "code", label: tr("Code"), required: true, def: "VAT", hint: tr("VAT is applied to rent, service charges and hotel charges.") },
    { k: "name", label: tr("Name"), required: true }, { k: "rate_percent", label: tr("Rate %"), type: "number", step: "0.0001", required: true },
    { k: "effective_from", label: tr("Effective from"), type: "date", required: true }, { k: "effective_to", label: tr("Effective to (optional)"), type: "date" },
    { k: "payable_account", label: tr("Tax payable account"), type: "select", options: accounts.data?.filter((a: any) => a.type === "liability").map((a: any) => [String(a.id), `${a.code} ${a.name}`]) },
  ];
  return (<div>
    <p className="text-sm text-muted mb-3 max-w-2xl">{tr("Tax rates are")}{" "}<b>{tr("your data")}</b>{tr(", not built into the software. If no rate is configured for a date, no tax is charged. Always confirm the correct rate and effective date with your tax advisor before billing real customers.")}</p>
    <div className="mb-3"><Button onClick={() => setForm({})}><Plus size={15} />{tr("Add tax rate")}</Button></div>
    <ErrorBox msg={rates.error} />
    <Card><Table head={[tr("Code"), tr("Name"), tr("Rate"), tr("From"), tr("To"), tr("Payable account"), ""]} empty={!rates.loading && !rates.data?.length ? tr("No tax rates configured — invoices will have no tax.") : ""}>
      {rates.data?.map((r: any) => <tr key={r.id}><Td className="font-medium">{tr(r.code)}</Td><Td>{tr(r.name)}</Td><Td right>{tr(r.rate_percent)}%</Td><Td className="num">{fmtDate(r.effective_from)}</Td><Td className="num">{r.effective_to ? fmtDate(r.effective_to) : tr("open")}</Td>
        <Td>{accounts.data?.find((a: any) => a.id === r.payable_account)?.code || "—"}</Td>
        <Td><Button small variant="ghost" onClick={() => setForm({ ...r, payable_account: r.payable_account ? String(r.payable_account) : "" })} aria-label={tr("Edit {0}", r.code)}><Pencil size={13} />{tr("Edit")}</Button></Td></tr>)}</Table></Card>
    {form && <FormModal title={form.id ? tr("Edit tax rate {0}", form.code) : tr("Add tax rate")} fields={fields} initial={form} onClose={() => setForm(null)}
      onSubmit={async (v) => { const body = { ...v, payable_account: v.payable_account ? Number(v.payable_account) : null, effective_to: v.effective_to || null };
        await api(form.id ? `/accounting/tax-rates/${form.id}/` : "/accounting/tax-rates/", { method: form.id ? "PATCH" : "POST", body }); rates.reload(); }} />}
  </div>);
}

export function HotelSetup() {
  const hotels = useLoad(() => fetchAll("/hotel/hotels/"), []);
  const types = useLoad(() => fetchAll("/hotel/room-types/"), []);
  const rooms = useLoad(() => fetchAll("/hotel/rooms/"), []);
  const floors = useLoad(() => fetchAll("/floors/"), []);
  const blds = useLoad(() => fetchAll("/buildings/"), []);
  const [form, setForm] = useState<string | null>(null); const [rec, setRec] = useState<any>(null);              // rec = the record being edited
  const open = (k: string, r?: any) => { setRec(r ? Object.fromEntries(Object.entries(r).map(([a, b]) => [a, ["building", "floor", "hotel", "room_type"].includes(a) && b != null ? String(b) : b])) : null); setForm(k); };
  const close = () => { setForm(null); setRec(null); };
  const bcode = (id: number) => blds.data?.find((b: any) => b.id === id)?.code || "";
  const H = (hotels.data || []).map((h: any): [string, string] => [String(h.id), h.name]);
  const cfg: Record<string, { title: string; editTitle: string; fields: Field[]; path: string; map?: (v: any) => any }> = {
    hotel: { title: tr("Add hotel"), editTitle: tr("Edit hotel"), path: "/hotel/hotels/", fields: [{ k: "building", label: tr("Building"), type: "select", required: true, options: blds.data?.map((b: any) => [String(b.id), `${b.code} · ${b.name}`]) },
      { k: "floor", label: tr("Floor (optional)"), type: "select", options: floors.data?.map((f: any) => [String(f.id), `${blds.data?.find((b: any) => b.id === f.building)?.code || ""} · ${f.name || f.level}`]) },
      { k: "code", label: tr("Code"), required: true }, { k: "name", label: tr("Hotel name"), required: true }], map: (v) => ({ ...v, building: Number(v.building), floor: v.floor ? Number(v.floor) : null }) },
    type: { title: tr("Add room type"), editTitle: tr("Edit room type"), path: "/hotel/room-types/", fields: [{ k: "hotel", label: tr("Hotel"), type: "select", required: true, options: H, def: H[0]?.[0], disabled: !!rec },
      { k: "name", label: tr("Name (Standard, Deluxe…)"), required: true }, { k: "base_rate", label: tr("Base rate / night (before tax)"), type: "number", step: "0.01", required: true },
      { k: "max_occupancy", label: tr("Max guests"), type: "number", def: 2 }, { k: "description", label: tr("Description") }], map: (v) => ({ ...v, hotel: Number(v.hotel) }) },
    room: { title: tr("Add room"), editTitle: tr("Edit room"), path: "/hotel/rooms/", fields: [{ k: "hotel", label: tr("Hotel"), type: "select", required: true, options: H, def: H[0]?.[0], disabled: !!rec },
      { k: "floor", label: tr("Floor"), type: "select", required: true, options: floors.data?.map((f: any) => [String(f.id), `${bcode(f.building)} / ${f.name || f.level}`]) },
      { k: "room_type", label: tr("Room type"), type: "select", required: true, options: types.data?.map((x: any) => [String(x.id), x.name]) },
      { k: "number", label: tr("Room number"), required: true }, { k: "bed_configuration", label: tr("Beds (e.g. 1 King)") }], map: (v) => ({ ...v, hotel: Number(v.hotel), floor: Number(v.floor), room_type: Number(v.room_type) }) },
  };
  const c = form ? cfg[form] : null;
  return (<div className="space-y-5">
    <p className="text-sm text-muted max-w-2xl">{tr("Set up in this order:")}{" "}<b>{tr("hotel → room types → rooms")}</b>{tr(". Rooms sit on floors you created under Buildings & Floors (use usage “hotel”).")}</p>
    <div className="flex gap-2 flex-wrap"><Button onClick={() => open("hotel")}><Plus size={15} />{tr("Hotel")}</Button>
      <Button variant="ghost" onClick={() => open("type")}><Plus size={15} />{tr("Room type")}</Button><Button variant="ghost" onClick={() => open("room")}><Plus size={15} />{tr("Room")}</Button></div>
    <div className="grid gap-4 lg:grid-cols-3">
      <Card className="p-4"><h3 className="font-medium mb-2">{tr("Hotels")}</h3><Table head={[tr("Code"), tr("Name"), ""]} empty={!hotels.data?.length ? tr("None yet") : ""}>
        {hotels.data?.map((h: any) => <tr key={h.id}><Td className="num">{tr(h.code)}</Td><Td>{tr(h.name)}</Td><Td right><Button small variant="ghost" onClick={() => open("hotel", h)}>{tr("Edit")}</Button></Td></tr>)}</Table></Card>
      <Card className="p-4"><h3 className="font-medium mb-2">{tr("Room types")}</h3><Table head={[tr("Type"), tr("Rate"), tr("Guests"), ""]} empty={!types.data?.length ? tr("None yet") : ""}>
        {types.data?.map((x: any) => <tr key={x.id}><Td>{tr(x.name)}</Td><Td right>{money(x.base_rate)}</Td><Td right>{tr(x.max_occupancy)}</Td><Td right><Button small variant="ghost" onClick={() => open("type", x)}>{tr("Edit")}</Button></Td></tr>)}</Table></Card>
      <Card className="p-4"><h3 className="font-medium mb-2">{tr("Rooms")}{" "}<Badge>{rooms.data?.length || 0}</Badge></h3><div className="flex flex-wrap gap-1.5">
        {rooms.data?.map((r: any) => <button key={r.id} type="button" onClick={() => open("room", r)} className="px-2 py-0.5 rounded bg-surface2 border border-line text-xs num hover:border-primary" title={tr("Edit room {0}", r.number)}>{tr(r.number)}</button>)}
        {!rooms.data?.length && <span className="text-muted text-sm">{tr("None yet")}</span>}</div></Card></div>
    {c && <FormModal title={rec ? c.editTitle : c.title} fields={c.fields} initial={rec || undefined} onClose={close}
      onSubmit={async (v) => { const body = c.map ? c.map(v) : v; if (rec) delete body.hotel; await api(rec ? `${c.path}${rec.id}/` : c.path, { method: rec ? "PATCH" : "POST", body }); hotels.reload(); types.reload(); rooms.reload(); }} />}
  </div>);
}

function About() {
  const { user } = useApp();
  return (<Card className="p-5 max-w-xl text-sm space-y-2">
    <div><span className="text-muted">{tr("Organization:")}</span> <b>{tr(user?.organization_name)}</b></div>
    <div><span className="text-muted">{tr("Signed in as:")}</span> <b>{tr(user?.username)}</b> ({pretty(user?.role || "")})</div>
    <div><span className="text-muted">{tr("Licensed modules:")}</span> <span className="inline-flex flex-wrap gap-1.5 align-middle">{user?.modules?.map((m: string) => <Badge key={m} tone="blue">{pretty(m)}</Badge>)}</span></div>
    <div className="text-muted pt-2">{tr("Language and theme are switched from the top bar and remembered per user. Amharic, Afaan Oromoo, Tigrigna and Somali labels are drafts awaiting native-speaker review; untranslated labels show in English.")}</div></Card>);
}

function CalendarSettings() {
  const [mode, setMode] = useState<CalMode>(getCalMode());
  const [g, setG] = useState(isoLocal(new Date()));
  const [ey, setEy] = useState(""); const [em, setEm] = useState("1"); const [ed, setEd] = useState("1");
  const choose = (m: CalMode) => { setCalMode(m); setMode(m); window.location.reload(); };
  const valid = ey !== "" && Number(ed) >= 1 && Number(ed) <= (Number(em) === 13 ? (isEthiopianLeap(Number(ey)) ? 6 : 5) : 30);
  const back = valid ? ethiopianToGregorian(Number(ey), Number(em), Number(ed)) : null;
  return (<div className="space-y-4 max-w-2xl">
    <p className="text-sm text-muted">{tr("Choose how dates are")}{" "}<b>shown</b>{" "}{tr("in lists and tables. Everything is stored, and date boxes are typed, in the Gregorian calendar, so reports, exports and the accounting periods are not affected. Excel/PDF exports use Gregorian dates.")}</p>
    <div className="flex gap-2 flex-wrap">{([["gregorian", "Gregorian"], ["ethiopian", "Ethiopian"], ["both", "Both"]] as [CalMode, string][]).map(([m, l]) =>
      <Button key={m} variant={mode === m ? "primary" : "ghost"} onClick={() => choose(m)}>{tr(l)}</Button>)}</div>
    <Card className="p-4 space-y-3"><h3 className="font-medium">{tr("Date converter")}</h3>
      <div className="flex flex-wrap items-center gap-2 text-sm"><input type="date" value={g} onChange={(e) => setG(e.target.value)} className="rounded-lg bg-surface2 border border-line px-2 py-1.5" />
        <span>→</span><b>{g ? etString(g) : ""}</b></div>
      <div className="flex flex-wrap items-center gap-2 text-sm"><input type="number" placeholder={tr("Year")} value={ey} onChange={(e) => setEy(e.target.value)} className="w-24 rounded-lg bg-surface2 border border-line px-2 py-1.5" />
        <select value={em} onChange={(e) => setEm(e.target.value)} className="rounded-lg bg-surface2 border border-line px-2 py-1.5">{ET_MONTHS.map((n, i) => <option key={n} value={i + 1}>{n}</option>)}</select>
        <input type="number" min={1} max={30} value={ed} onChange={(e) => setEd(e.target.value)} className="w-16 rounded-lg bg-surface2 border border-line px-2 py-1.5" />
        <span>→</span><b>{back ? `${back[0]}-${String(back[1]).padStart(2, "0")}-${String(back[2]).padStart(2, "0")}` : "—"}</b></div></Card></div>);
}

export default function Settings() {
  const { t, has } = useApp();
  const tabs: [string, string][] = [["about", "General"], ["calendar", "Calendar"]];
  if (has("accounting")) tabs.push(["tax", "Tax rates"]);
  const [tab, setTab] = useState("about");
  return (<div><PageHeader title={t("nav.settings")} /><Tabs tabs={tabs} value={tab} onChange={setTab} />
    {tab === "about" && <About />}{tab === "calendar" && <CalendarSettings />}{tab === "tax" && <TaxRates />}</div>);
}
