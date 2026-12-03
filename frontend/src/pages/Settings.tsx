import { useState } from "react";
import { Pencil, Plus } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { CalMode, ET_MONTHS, ethiopianToGregorian, etString, getCalMode, isEthiopianLeap, setCalMode } from "../calendar";
import { Badge, Button, Card, ErrorBox, Field, FormModal, PageHeader, Table, Tabs, Td, pretty, useLoad, fmtDate } from "../ui";

function TaxRates() {
  const rates = useLoad(() => fetchAll("/accounting/tax-rates/"), []);
  const accounts = useLoad(() => fetchAll("/accounting/accounts/"), []);
  const [form, setForm] = useState<any>(null);
  const fields: Field[] = [
    { k: "code", label: "Code", required: true, def: "VAT", hint: "VAT is applied to rent, service charges and hotel charges." },
    { k: "name", label: "Name", required: true }, { k: "rate_percent", label: "Rate %", type: "number", step: "0.0001", required: true },
    { k: "effective_from", label: "Effective from", type: "date", required: true }, { k: "effective_to", label: "Effective to (optional)", type: "date" },
    { k: "payable_account", label: "Tax payable account", type: "select", options: accounts.data?.filter((a: any) => a.type === "liability").map((a: any) => [String(a.id), `${a.code} ${a.name}`]) },
  ];
  return (<div>
    <p className="text-sm text-muted mb-3 max-w-2xl">Tax rates are <b>your data</b>, not built into the software. If no rate is configured for a date, no tax is charged. Always confirm the correct rate and effective date with your tax advisor before billing real customers.</p>
    <div className="mb-3"><Button onClick={() => setForm({})}><Plus size={15} />Add tax rate</Button></div>
    <ErrorBox msg={rates.error} />
    <Card><Table head={["Code", "Name", "Rate", "From", "To", "Payable account", ""]} empty={!rates.loading && !rates.data?.length ? "No tax rates configured — invoices will have no tax." : ""}>
      {rates.data?.map((r: any) => <tr key={r.id}><Td className="font-medium">{r.code}</Td><Td>{r.name}</Td><Td right>{r.rate_percent}%</Td><Td className="num">{fmtDate(r.effective_from)}</Td><Td className="num">{r.effective_to ? fmtDate(r.effective_to) : "open"}</Td>
        <Td>{accounts.data?.find((a: any) => a.id === r.payable_account)?.code || "—"}</Td>
        <Td><Button small variant="ghost" onClick={() => setForm({ ...r, payable_account: r.payable_account ? String(r.payable_account) : "" })} aria-label={`Edit ${r.code}`}><Pencil size={13} />Edit</Button></Td></tr>)}</Table></Card>
    {form && <FormModal title={form.id ? `Edit tax rate ${form.code}` : "Add tax rate"} fields={fields} initial={form} onClose={() => setForm(null)}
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
  const [form, setForm] = useState<string | null>(null);
  const bcode = (id: number) => blds.data?.find((b: any) => b.id === id)?.code || "";
  const H = (hotels.data || []).map((h: any): [string, string] => [String(h.id), h.name]);
  const cfg: Record<string, { title: string; fields: Field[]; path: string; map?: (v: any) => any }> = {
    hotel: { title: "Add hotel", path: "/hotel/hotels/", fields: [{ k: "building", label: "Building", type: "select", required: true, options: blds.data?.map((b: any) => [String(b.id), `${b.code} · ${b.name}`]) },
      { k: "floor", label: "Floor (optional)", type: "select", options: floors.data?.map((f: any) => [String(f.id), `${blds.data?.find((b: any) => b.id === f.building)?.code || ""} · ${f.name || f.level}`]) },
      { k: "code", label: "Code", required: true }, { k: "name", label: "Hotel name", required: true }], map: (v) => ({ ...v, building: Number(v.building), floor: v.floor ? Number(v.floor) : null }) },
    type: { title: "Add room type", path: "/hotel/room-types/", fields: [{ k: "hotel", label: "Hotel", type: "select", required: true, options: H, def: H[0]?.[0] },
      { k: "name", label: "Name (Standard, Deluxe…)", required: true }, { k: "base_rate", label: "Base rate / night (before tax)", type: "number", step: "0.01", required: true },
      { k: "max_occupancy", label: "Max guests", type: "number", def: 2 }, { k: "description", label: "Description" }], map: (v) => ({ ...v, hotel: Number(v.hotel) }) },
    room: { title: "Add room", path: "/hotel/rooms/", fields: [{ k: "hotel", label: "Hotel", type: "select", required: true, options: H, def: H[0]?.[0] },
      { k: "floor", label: "Floor", type: "select", required: true, options: floors.data?.map((f: any) => [String(f.id), `${bcode(f.building)} / ${f.name || f.level}`]) },
      { k: "room_type", label: "Room type", type: "select", required: true, options: types.data?.map((x: any) => [String(x.id), x.name]) },
      { k: "number", label: "Room number", required: true }, { k: "bed_configuration", label: "Beds (e.g. 1 King)" }], map: (v) => ({ ...v, hotel: Number(v.hotel), floor: Number(v.floor), room_type: Number(v.room_type) }) },
  };
  const c = form ? cfg[form] : null;
  return (<div className="space-y-5">
    <p className="text-sm text-muted max-w-2xl">Set up in this order: <b>hotel → room types → rooms</b>. Rooms sit on floors you created under Buildings &amp; Floors (use usage “hotel”).</p>
    <div className="flex gap-2 flex-wrap"><Button onClick={() => setForm("hotel")}><Plus size={15} />Hotel</Button>
      <Button variant="ghost" onClick={() => setForm("type")}><Plus size={15} />Room type</Button><Button variant="ghost" onClick={() => setForm("room")}><Plus size={15} />Room</Button></div>
    <div className="grid gap-4 lg:grid-cols-3">
      <Card className="p-4"><h3 className="font-medium mb-2">Hotels</h3><Table head={["Code", "Name"]} empty={!hotels.data?.length ? "None yet" : ""}>
        {hotels.data?.map((h: any) => <tr key={h.id}><Td className="num">{h.code}</Td><Td>{h.name}</Td></tr>)}</Table></Card>
      <Card className="p-4"><h3 className="font-medium mb-2">Room types</h3><Table head={["Type", "Rate", "Guests"]} empty={!types.data?.length ? "None yet" : ""}>
        {types.data?.map((x: any) => <tr key={x.id}><Td>{x.name}</Td><Td right>{money(x.base_rate)}</Td><Td right>{x.max_occupancy}</Td></tr>)}</Table></Card>
      <Card className="p-4"><h3 className="font-medium mb-2">Rooms <Badge>{rooms.data?.length || 0}</Badge></h3><div className="flex flex-wrap gap-1.5">
        {rooms.data?.map((r: any) => <span key={r.id} className="px-2 py-0.5 rounded bg-surface2 border border-line text-xs num" title={r.type_name}>{r.number}</span>)}
        {!rooms.data?.length && <span className="text-muted text-sm">None yet</span>}</div></Card></div>
    {c && <FormModal title={c.title} fields={c.fields} onClose={() => setForm(null)}
      onSubmit={async (v) => { await api(c.path, { method: "POST", body: c.map ? c.map(v) : v }); hotels.reload(); types.reload(); rooms.reload(); }} />}
  </div>);
}

function About() {
  const { user } = useApp();
  return (<Card className="p-5 max-w-xl text-sm space-y-2">
    <div><span className="text-muted">Organization:</span> <b>{user?.organization_name}</b></div>
    <div><span className="text-muted">Signed in as:</span> <b>{user?.username}</b> ({pretty(user?.role || "")})</div>
    <div><span className="text-muted">Licensed modules:</span> <span className="inline-flex flex-wrap gap-1.5 align-middle">{user?.modules?.map((m: string) => <Badge key={m} tone="blue">{pretty(m)}</Badge>)}</span></div>
    <div className="text-muted pt-2">Language and theme are switched from the top bar and remembered per user. Amharic, Afaan Oromoo, Tigrigna and Somali labels are drafts awaiting native-speaker review; untranslated labels show in English.</div></Card>);
}

function CalendarSettings() {
  const [mode, setMode] = useState<CalMode>(getCalMode());
  const [g, setG] = useState(new Date().toISOString().slice(0, 10));
  const [ey, setEy] = useState(""); const [em, setEm] = useState("1"); const [ed, setEd] = useState("1");
  const choose = (m: CalMode) => { setCalMode(m); setMode(m); window.location.reload(); };
  const valid = ey !== "" && Number(ed) >= 1 && Number(ed) <= (Number(em) === 13 ? (isEthiopianLeap(Number(ey)) ? 6 : 5) : 30);
  const back = valid ? ethiopianToGregorian(Number(ey), Number(em), Number(ed)) : null;
  return (<div className="space-y-4 max-w-2xl">
    <p className="text-sm text-muted">Choose how dates are <b>shown</b> in lists and tables. Everything is stored, and date boxes are typed, in the Gregorian calendar, so reports, exports and the accounting periods are not affected. Excel/PDF exports use Gregorian dates.</p>
    <div className="flex gap-2 flex-wrap">{([["gregorian", "Gregorian"], ["ethiopian", "Ethiopian"], ["both", "Both"]] as [CalMode, string][]).map(([m, l]) =>
      <Button key={m} variant={mode === m ? "primary" : "ghost"} onClick={() => choose(m)}>{l}</Button>)}</div>
    <Card className="p-4 space-y-3"><h3 className="font-medium">Date converter</h3>
      <div className="flex flex-wrap items-center gap-2 text-sm"><input type="date" value={g} onChange={(e) => setG(e.target.value)} className="rounded-lg bg-surface2 border border-line px-2 py-1.5" />
        <span>→</span><b>{g ? etString(g) : ""}</b></div>
      <div className="flex flex-wrap items-center gap-2 text-sm"><input type="number" placeholder="Year" value={ey} onChange={(e) => setEy(e.target.value)} className="w-24 rounded-lg bg-surface2 border border-line px-2 py-1.5" />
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
