import { DocsBtn } from "../Attachments";
import { useEffect, useMemo, useState } from "react";
import { BedDouble, KeyRound, LogIn, LogOut, Moon, Plus } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, Field, FormModal, Modal, PageHeader, STATUS_TONE, Stat, Table, Tabs, Td, act, addDays, pretty, today, useLoad, fmtDate, useQuickNew, DeleteBtn, useBanks, bankField } from "../ui";
import { tr, trMsg } from "../i18n";
import { SlipModal } from "../PortalSlip";

const METHODS: [string, string][] = [["cash", "Cash"], ["bank_transfer", "Bank transfer"], ["cheque", "Cheque"], ["pos", "POS"], ["telebirr", "Telebirr"], ["other", "Other"]];
export const ROOM_COLOR: Record<string, string> = { available: "#23865d", inspected: "#23865d", occupied: "#3e6a8a", dirty: "#d49b35", cleaning: "#5ba3b0",
  maintenance: "#c9763f", out_of_order: "#c74f4f", blocked: "#8a9490" };

/** Remember the chosen hotel across hotel pages. */
export function useHotel() {
  const hotels = useLoad(() => fetchAll("/hotel/hotels/"), []);
  const [id, setId] = useState(localStorage.getItem("tv_hotel") || "");
  useEffect(() => { if (hotels.data?.length && !hotels.data.some((h: any) => String(h.id) === id)) setId(String(hotels.data[0].id)); }, [hotels.data]);
  useEffect(() => { if (id) localStorage.setItem("tv_hotel", id); }, [id]);
  const picker = hotels.data && hotels.data.length > 1 ? (
    <select value={id} onChange={(e) => setId(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm">
      {hotels.data.map((h: any) => <option key={h.id} value={h.id}>{tr(h.name)}</option>)}</select>) : null;
  return { hotels: hotels.data, id, picker, loading: hotels.loading };
}
export const NoHotel = () => <Card className="p-8 text-center text-muted">{tr("No hotel is set up yet. Go to")}{" "}<b>{tr("Settings → Hotel setup")}</b>{" "}{tr("to add your hotel, room types and rooms.")}</Card>;

function Folio({ id, onClose, onChange }: { id: number; onClose: () => void; onChange: () => void }) {
  const banks = useBanks();
  const f = useLoad(() => api(`/hotel/reservations/${id}/folio/`), [id]);
  const [form, setForm] = useState<"charge" | "payment" | "deposit" | "discount" | null>(null);
  const d = f.data; const r = d?.reservation;
  const refresh = () => { f.reload(); onChange(); };
  return (
    <Modal title={r ? `${r.number} · ${r.guest_name}` : tr("Folio")} onClose={onClose} wide>
      <ErrorBox msg={f.error} />
      {d && <>
        <div className="flex flex-wrap gap-2 items-center mb-3 text-sm">
          <Badge tone={STATUS_TONE[r.status]}>{pretty(r.status)}</Badge>
          <span className="text-muted">{tr("{0}{1} · {2} → {3} ({4} nights) @ {5}", r.room_type_name, r.room_number ? tr(" · Room {0}", r.room_number) : "", r.check_in, r.check_out, r.nights, money(r.rate))}</span></div>
        <div className="grid grid-cols-3 gap-3 mb-3">
          <Stat label={tr("Charges (incl. tax)")} value={money(d.charges_total)} /><Stat label={tr("Paid / deposit")} value={`${money(d.paid)} / ${money(d.deposit_balance)}`} />
          <Stat label={tr("Balance due")} value={money(d.balance_due)} tone={Number(d.balance_due) > 0 ? "text-warning" : "text-success"} /></div>
        <Table head={[tr("Date"), tr("Charge"), tr("Amount"), tr("Tax"), tr("Total")]} empty={!d.charges.length ? tr("No charges yet — room nights post at night audit.") : ""}>
          {d.charges.map((c: any) => <tr key={c.id}><Td className="num">{fmtDate(c.date)}</Td><Td>{tr(c.description)}</Td><Td right>{money(c.amount)}</Td><Td right>{money(c.tax_amount)}</Td><Td right>{money(c.total)}</Td></tr>)}</Table>
        {d.payments.length > 0 && <div className="mt-3"><Table head={[tr("Date"), tr("Payment"), tr("Method"), tr("Receipt"), tr("Amount")]}>
          {d.payments.map((p: any) => <tr key={p.id}><Td className="num">{fmtDate(p.date)}</Td><Td>{pretty(p.kind)}</Td><Td>{pretty(p.method)}</Td><Td className="num">{tr(p.receipt_no)}</Td><Td right>{money(p.amount)}</Td></tr>)}</Table></div>}
        {["reserved", "checked_in"].includes(r.status) && <div className="flex flex-wrap gap-2 mt-4">
          {r.status === "checked_in" && <Button small variant="ghost" onClick={() => setForm("charge")}><Plus size={13} />{tr("Add charge")}</Button>}
          <Button small variant="ghost" onClick={() => setForm("payment")}>{tr("Take payment")}</Button>
          {r.status === "checked_in" && <Button small variant="ghost" onClick={() => setForm("discount")}>{tr("Give discount")}</Button>}
          {r.status === "reserved" && <Button small variant="ghost" onClick={() => setForm("deposit")}>{tr("Take deposit")}</Button>}</div>}
      </>}
      {form === "charge" && <FormModal title={tr("Add charge")} onClose={() => setForm(null)} fields={[
        { k: "kind", label: tr("Type"), type: "select", def: "food_beverage", options: [["food_beverage", "Food & beverage"], ["laundry", "Laundry"], ["minibar", "Minibar"], ["parking", "Parking"], ["conference", "Conference"], ["spa", "Spa"], ["other", "Other"]] },
        { k: "description", label: tr("Description"), required: true }, { k: "amount", label: tr("Amount (before tax)"), type: "number", step: "0.01", required: true }, { k: "date", label: tr("Date"), type: "date", def: today() }]}
        onSubmit={async (v) => { await api(`/hotel/reservations/${id}/charge/`, { method: "POST", body: v }); refresh(); }} />}
      {form === "discount" && <FormModal title={tr("Give discount")} onClose={() => setForm(null)} fields={[
        { k: "amount", label: tr("Discount (before tax)"), type: "number", step: "0.01", required: true }, { k: "reason", label: tr("Reason"), required: true }, { k: "date", label: tr("Date"), type: "date", def: today() }]}
        onSubmit={async (v) => { await api(`/hotel/reservations/${id}/discount/`, { method: "POST", body: v }); refresh(); }} />}
      {(form === "payment" || form === "deposit") && <FormModal title={form === "deposit" ? tr("Take deposit") : tr("Take payment")} onClose={() => setForm(null)} fields={[
        { k: "amount", label: tr("Amount"), type: "number", step: "0.01", required: true, def: form === "payment" && d ? Math.max(0, Number(d.balance_due)) : undefined },
        { k: "method", label: tr("Method"), type: "select", options: METHODS, def: "cash" }, bankField(banks), { k: "date", label: tr("Date"), type: "date", def: today() }, { k: "reference", label: tr("Reference") }]}
        onSubmit={async (v) => { await api(`/hotel/reservations/${id}/payment/`, { method: "POST", body: { ...v, kind: form } }); refresh(); }} />}
    </Modal>
  );
}

export function FrontDesk() {
  const { t } = useApp();
  const { id, picker, hotels, loading } = useHotel();
  const [date, setDate] = useState(today());
  const fd = useLoad(() => (id ? api(`/hotel/frontdesk/?hotel=${id}&date=${date}`) : Promise.resolve(null)), [id, date]);
  const rooms = useLoad(() => (id ? fetchAll(`/hotel/rooms/?hotel=${id}`) : Promise.resolve([])), [id]);
  const [folio, setFolio] = useState<number | null>(null); const [msg, setMsg] = useState(""); const [assign, setAssign] = useState<any>(null); const [extend, setExtend] = useState<any>(null); const [slip, setSlip] = useState<any>(null);
  if (!loading && !hotels?.length) return <div><PageHeader title={t("nav.frontdesk")} /><NoHotel /></div>;
  const d = fd.data;
  const reload = () => { fd.reload(); rooms.reload(); };
  const list = (title: string, rows: any[], kind: "in" | "out" | "house") => (
    <Card className="p-4"><h3 className="font-medium mb-2 flex items-center gap-2">{tr(title)}<Badge tone="blue">{tr(rows.length)}</Badge></h3>
      <ul className="divide-y divide-line text-sm">
        {rows.map((r: any) => (<li key={r.id} className="py-2 flex items-center gap-2 flex-wrap">
          <div className="flex-1 min-w-40"><button className="font-medium text-left hover:text-primary" onClick={() => setFolio(r.id)}>{tr(r.guest_name)}</button>
            <div className="text-xs text-muted">{r.room_number ? tr("Room {0} · ", r.room_number) : ""}{tr(r.room_type_name)} · {tr(r.check_in)} → {tr(r.check_out)}</div></div>
          {kind === "out" && Number(r.balance_due) > 0 && <Badge tone="amber">{tr("Due {0}", money(r.balance_due))}</Badge>}
          {kind === "in" && <Button small onClick={() => setAssign(r)}><LogIn size={13} />{tr("Check in")}</Button>}
          {kind !== "in" && <Button small variant="ghost" onClick={() => setExtend(r)}>{tr("Extend")}</Button>}
          {kind !== "in" && <Button small variant="ghost" title={tr("Guest portal login")} onClick={() => act(async () => { const x = await api("/portals/accounts/stay-login/", { method: "POST", body: { reservation: r.id } }); setSlip(x.slip); })}><KeyRound size={13} /></Button>}
          {kind === "out" && <Button small variant="ghost" onClick={() => act(() => api(`/hotel/reservations/${r.id}/check-out/`, { method: "POST", body: { date } }), reload)}><LogOut size={13} />{tr("Check out")}</Button>}
        </li>))}
        {!rows.length && <li className="py-5 text-center text-muted">{t("common.none")}</li>}</ul></Card>);
  return (
    <div>
      <PageHeader title={t("nav.frontdesk")}>{tr(picker)}
        <input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm" />
        <Button variant="ghost" onClick={() => act(async () => { const r = await api("/hotel/night-audit/", { method: "POST", body: { hotel: Number(id), date } }); setMsg(tr("Night audit {0}: {1} room night(s) charged{2}{3}.", date, r.rooms_charged, r.already_charged ? `, ${r.already_charged} already charged` : "", r.no_shows ? `, ${r.no_shows} no-show(s)` : "")); }, reload)}><Moon size={15} />{tr("Run night audit")}</Button>
      </PageHeader>
      {msg && <div className="mb-3 text-sm rounded-lg bg-success/10 text-success px-3 py-2 border border-success/30">{tr(msg)}</div>}
      <ErrorBox msg={fd.error} />
      <div className="grid gap-4 lg:grid-cols-3">{list("Arrivals", d?.arrivals || [], "in")}{list("Departures", d?.departures || [], "out")}{list("In house", d?.in_house || [], "house")}</div>
      {assign && (() => {
        const ready = (rooms.data || []).filter((r: any) => !r.occupied && ["available", "inspected"].includes(r.status));
        const mine = assign.room && ready.some((r: any) => r.id === assign.room) ? String(assign.room) : "";
        return <FormModal title={tr("Check in {0}", assign.guest_name)} onClose={() => setAssign(null)}
          initial={{ room: mine }}
          fields={[{ k: "room", label: tr("Room (clean & ready only)"), type: "select", required: true,
            hint: assign.room ? (mine ? tr("Reserved room {0}. You can pick a different one.", assign.room_number) : tr("Reserved room {0} is not ready. Pick another room.", assign.room_number)) : tr("No room was chosen at booking. Pick one now."),
            options: [...ready.filter((r: any) => r.room_type === assign.room_type), ...ready.filter((r: any) => r.room_type !== assign.room_type)].map((r: any) => [String(r.id), `${r.number} (floor ${r.floor_level})${r.room_type === assign.room_type ? "" : " · " + (r.type_name || "other type")}`]) }]}
          onSubmit={async (v) => { const x = await api(`/hotel/reservations/${assign.id}/check-in/`, { method: "POST", body: { room: Number(v.room), date } }); if (x?.portal_login) setSlip(x.portal_login); reload(); }} />; })()}
      {extend && <FormModal title={tr("Extend stay of {0}", extend.guest_name)} onClose={() => setExtend(null)}
        fields={[{ k: "check_out", label: tr("New check-out date"), type: "date", required: true, def: addDays(extend.check_out, 1), hint: tr("Now ends {0}. The same room is kept if nobody else has it.", extend.check_out) }]}
        onSubmit={async (v) => { await api(`/hotel/reservations/${extend.id}/extend/`, { method: "POST", body: { check_out: v.check_out } }); reload(); }} />}
      {slip && <SlipModal slip={slip} onClose={() => setSlip(null)} />}
      {folio && <Folio id={folio} onClose={() => setFolio(null)} onChange={reload} />}
    </div>
  );
}

export function Reservations() {
  useQuickNew(() => setForm({}));
  const { t } = useApp();
  const { id, picker, hotels, loading } = useHotel();
  const [status, setStatus] = useState(""); const [q, setQ] = useState("");
  const list = useLoad(() => (id ? fetchAll(`/hotel/reservations/?hotel=${id}${status ? "&status=" + status : ""}&search=${encodeURIComponent(q)}`) : Promise.resolve([])), [id, status, q]);
  const types = useLoad(() => (id ? fetchAll(`/hotel/room-types/?hotel=${id}`) : Promise.resolve([])), [id]);
  const guests = useLoad(() => fetchAll("/hotel/guests/"), []);
  const [form, setForm] = useState<any>(null); const [folio, setFolio] = useState<number | null>(null);
  const [avail, setAvail] = useState<any[]>([]); const [freeRooms, setFreeRooms] = useState<any[]>([]); const [vals, setVals] = useState<any>({});
  const [ext, setExt] = useState<any>(null);
  useEffect(() => { const ci = vals.check_in || form?.check_in || today(), co = vals.check_out || form?.check_out || addDays(today(), 1);
    if (form && co > ci && id) {
      api(`/hotel/availability/?hotel=${id}&check_in=${ci}&check_out=${co}`).then(setAvail).catch(() => setAvail([]));
      api(`/hotel/rooms/free/?hotel=${id}&check_in=${ci}&check_out=${co}`).then(setFreeRooms).catch(() => setFreeRooms([])); } }, [vals.check_in, vals.check_out, form?.id, !!form, id]);
  if (!loading && !hotels?.length) return <div><PageHeader title={t("nav.reservations")} /><NoHotel /></div>;
  const inHouse = form?.status === "checked_in";                                  // a guest in the house keeps room, dates and rate
  const fields: Field[] = [
    { k: "check_in", label: "Check-in", type: "date", required: true, def: today(), disabled: inHouse }, { k: "check_out", label: "Check-out", type: "date", required: true, def: addDays(today(), 1), disabled: inHouse },
    { k: "room_type", label: tr("Room type"), type: "select", required: true, disabled: inHouse, options: types.data?.map((x: any) => [String(x.id), `${x.name} — ${money(x.base_rate)}${avail.find((a) => a.room_type === x.id) ? ` (${avail.find((a) => a.room_type === x.id).available} free)` : ""}`]) },
    { k: "room", label: tr("Exact room (optional)"), type: "select", disabled: inHouse, hint: tr("Leave blank to choose the room at check-in."),
      optionsFor: (v: any) => { const cur = form?.room ? [[String(form.room), `${form.room_number} (current)`]] : [];
        const rows = freeRooms.filter((r: any) => String(r.room_type) === String(v.room_type)).map((r: any) => [String(r.id), tr("{0} (floor {1})", r.number, r.floor_level)] as [string, string]);
        return [...cur.filter((c) => !rows.some((r: any) => r[0] === c[0]) && String(form?.room_type) === String(v.room_type)), ...rows] as [string, string][]; } },
    ...(form?.id ? [] : [{ k: "guest", label: tr("Existing guest"), type: "select", options: guests.data?.map((g: any) => [String(g.id), `${g.full_name}${g.phone ? " · " + g.phone : ""}`]), hint: tr("…or enter a new guest below") } as Field,
    { k: "g_name", label: tr("New guest name") } as Field, { k: "g_phone", label: tr("Phone") } as Field]),
    { k: "adults", label: tr("Adults"), type: "number", def: 1 }, { k: "children", label: tr("Children"), type: "number", def: 0 },
    { k: "source", label: tr("Source"), type: "select", def: "direct", options: [["direct", "Direct"], ["walk_in", "Walk-in"], ["phone", "Phone"], ["corporate", "Corporate"], ["agency", "Travel agency"]] },
    { k: "company", label: tr("Company") }, { k: "rate", label: tr("Rate per night (blank = standard)"), type: "number", step: "0.01", disabled: inHouse }, { k: "notes", label: tr("Notes"), type: "textarea" },
  ];
  return (
    <div>
      <PageHeader title={t("nav.reservations")}>{tr(picker)}
        <input placeholder={tr("Search guest, number…")} value={q} onChange={(e) => setQ(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm w-44" />
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm">
          <option value="">{tr("All")}</option>{["reserved", "checked_in", "checked_out", "cancelled", "no_show"].map((s) => <option key={s} value={s}>{pretty(s)}</option>)}</select>
        <Button onClick={() => setForm({})}><Plus size={15} />{tr("New reservation")}</Button>
      </PageHeader>
      <ErrorBox msg={list.error} />
      <Card><Table head={[tr("Number"), tr("Guest"), tr("Room"), tr("Stay"), tr("Nights"), tr("Source"), tr("Status"), ""]} empty={!list.loading && !list.data?.length ? t("common.none") : ""}>
        {list.data?.map((r: any) => (<tr key={r.id} className="hover:bg-surface2/60">
          <Td className="num font-medium"><button className="text-primary hover:underline" onClick={() => setFolio(r.id)}>{tr(r.number)}</button></Td>
          <Td>{tr(r.guest_name)}</Td><Td>{r.room_number ? `${r.room_number} · ` : ""}{tr(r.room_type_name)}</Td><Td className="num whitespace-nowrap">{fmtDate(r.check_in)} → {tr(r.check_out)}</Td>
          <Td right>{tr(r.nights)}</Td><Td>{pretty(r.source)}</Td><Td><Badge tone={STATUS_TONE[r.status]}>{pretty(r.status)}</Badge></Td>
          <Td><div className="flex gap-1.5 justify-end"><Button small variant="ghost" onClick={() => setFolio(r.id)}>{tr("Open")}</Button>{["reserved", "checked_in"].includes(r.status) && <Button small variant="ghost" onClick={() => setExt(r)}>{tr("Extend")}</Button>}{["reserved", "checked_in"].includes(r.status) && <Button small variant="ghost" onClick={() => setForm({ ...r, room_type: String(r.room_type), room: r.room ? String(r.room) : "", rate: r.rate })}>{tr("Edit")}</Button>}{r.status === "reserved" && <>
            <Button small variant="ghost" onClick={() => act(async () => { try { await api(`/hotel/reservations/${r.id}/cancel/`, { method: "POST", body: {} }); } catch (e: any) { if (!String(e.message).includes("deposit of")) throw e; const forfeit = window.confirm(trMsg(String(e.message)) + "\n\n" + tr("OK = keep the deposit (cancellation policy, booked as income)") + "\n" + tr("Cancel = refund it to the guest in cash")); await api(`/hotel/reservations/${r.id}/cancel/`, { method: "POST", body: { deposit: forfeit ? "forfeit" : "refund" } }); } }, list.reload)}>{tr("Cancel")}</Button></>}</div><DocsBtn target="hotel.Reservation" id={r.id} /></Td></tr>))}
      </Table></Card>
      {form && <FormModal onValues={setVals} title={form.id ? tr("Edit reservation {0}", form.number) : tr("New reservation")} fields={fields} initial={form} wide onClose={() => setForm(null)} onSubmit={async (v) => {
        if (form.id) {
          const common: any = { adults: Number(v.adults || 1), children: Number(v.children || 0), source: v.source || "direct", company: v.company || "", notes: v.notes || "" };
          const body = inHouse ? common : { ...common, room_type: Number(v.room_type), check_in: v.check_in, check_out: v.check_out, ...(v.rate ? { rate: v.rate } : {}), room: v.room ? Number(v.room) : null };
          await api(`/hotel/reservations/${form.id}/`, { method: "PATCH", body }); list.reload(); return; }
        const body: any = { hotel: Number(id), ...(v.room ? { room: Number(v.room) } : {}), room_type: Number(v.room_type), check_in: v.check_in, check_out: v.check_out, adults: Number(v.adults || 1), children: Number(v.children || 0), source: v.source || "direct", company: v.company || "", notes: v.notes || "" };
        if (v.rate) body.rate = v.rate;
        if (v.guest) body.guest = Number(v.guest); else body.guest_data = { full_name: v.g_name || "", phone: v.g_phone || "" };
        await api("/hotel/reservations/", { method: "POST", body }); list.reload(); guests.reload(); }} />}
      {ext && <FormModal title={tr("Extend stay of {0}", ext.guest_name)} onClose={() => setExt(null)}
        fields={[{ k: "check_out", label: tr("New check-out date"), type: "date", required: true, def: addDays(ext.check_out, 1), hint: tr("Now ends {0}. The same room is kept if nobody else has it.", ext.check_out) }]}
        onSubmit={async (v) => { await api(`/hotel/reservations/${ext.id}/extend/`, { method: "POST", body: { check_out: v.check_out } }); list.reload(); }} />}
      {folio && <Folio id={folio} onClose={() => setFolio(null)} onChange={list.reload} />}
    </div>
  );
}

export function Rooms() {
  const { t } = useApp();
  const { id, picker, hotels, loading } = useHotel();
  const map = useLoad(() => (id ? api(`/hotel/rooms/map/?hotel=${id}`) : Promise.resolve([])), [id]);
  const avail = useMemo(() => Object.entries(ROOM_COLOR), []);
  if (!loading && !hotels?.length) return <div><PageHeader title={t("nav.rooms")} /><NoHotel /></div>;
  const setStatus = (rm: any, status: string) => act(() => api(`/hotel/rooms/${rm.id}/`, { method: "PATCH", body: { status } }), map.reload);
  return (
    <div>
      <PageHeader title={t("nav.rooms")}>{tr(picker)}</PageHeader>
      <div className="flex flex-wrap gap-3 mb-3 text-xs text-muted">{avail.map(([k, c]) => <span key={k} className="flex items-center gap-1.5"><i className="w-2.5 h-2.5 rounded-sm" style={{ background: c }} />{pretty(k)}</span>)}</div>
      <ErrorBox msg={map.error} />
      <div className="space-y-4">{map.data?.map((f: any) => (
        <Card key={f.floor_id} className="p-4"><h3 className="font-medium mb-3 text-sm">{f.name || tr("Floor {0}", f.level)} <span className="text-muted">{tr("· level {0}", f.level)}</span></h3>
          <div className="grid gap-2.5 grid-cols-3 sm:grid-cols-4 md:grid-cols-6 xl:grid-cols-8">{f.rooms.map((rm: any) => (
            <div key={rm.id} className="rounded-lg border border-line p-2 bg-surface2/50" style={{ borderTop: `3px solid ${ROOM_COLOR[rm.display_status] || "#94a3b8"}` }}>
              <div className="flex items-center gap-1 font-semibold num"><BedDouble size={13} className="text-muted" />{tr(rm.number)}</div>
              <div className="text-[11px] text-muted truncate">{tr(rm.type)}</div>
              <select value={rm.status} disabled={rm.occupied} onChange={(e) => setStatus(rm, e.target.value)} aria-label={tr("status {0}", rm.number)}
                className="mt-1 w-full bg-transparent text-[11px] rounded border border-line px-1 py-0.5">
                {["available", "dirty", "cleaning", "inspected", "maintenance", "out_of_order", "blocked"].map((s) => <option key={s} value={s} className="text-black">{rm.occupied && s === rm.status ? tr("Occupied") : pretty(s)}</option>)}</select>
            </div>))}</div></Card>))}
        {!map.loading && !map.data?.length && <Card className="p-8 text-center text-muted">{tr("No rooms yet. Add them in Settings → Hotel setup.")}</Card>}</div>
    </div>
  );
}

export function Housekeeping() {
  const { t } = useApp();
  const [status, setStatus] = useState("open");           // to clean + in progress: a task that was just started stays on screen
  const all = useLoad(() => fetchAll(`/hotel/housekeeping/${status === "open" ? "" : `?status=${status}`}`), [status]);
  const list = { ...all, data: status === "open" ? (all.data || []).filter((x: any) => x.status !== "done") : all.data };
  return (
    <div>
      <PageHeader title={t("nav.housekeeping")}>
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm">
          <option value="open">{tr("To clean and in progress")}</option><option value="pending">{tr("To clean")}</option><option value="in_progress">{tr("In progress")}</option><option value="done">{tr("Done")}</option></select></PageHeader>
      <ErrorBox msg={list.error} />
      <Card><Table head={[tr("Room"), tr("Floor"), tr("Date"), tr("Notes"), tr("Status"), ""]} empty={!list.loading && !list.data?.length ? tr("No tasks here.") : ""}>
        {list.data?.map((x: any) => (<tr key={x.id}><Td className="font-semibold num">{tr(x.room_number)}</Td><Td>{tr(x.floor_level)}</Td><Td className="num">{fmtDate(x.date)}</Td><Td className="text-muted">{tr(x.notes)}</Td>
          <Td><Badge tone={STATUS_TONE[x.status]}>{pretty(x.status)}</Badge></Td>
          <Td><div className="flex gap-1.5 justify-end">
            {x.status === "pending" && <Button small onClick={() => act(() => api(`/hotel/housekeeping/${x.id}/start/`, { method: "POST" }), list.reload)}>{tr("Start cleaning")}</Button>}
            {x.status === "in_progress" && <Button small onClick={() => act(() => api(`/hotel/housekeeping/${x.id}/complete/`, { method: "POST" }), list.reload)}>{tr("Mark clean")}</Button>}</div></Td></tr>))}
      </Table></Card>
    </div>
  );
}

export function Guests() {
  const { t } = useApp();
  const [q, setQ] = useState("");
  const list = useLoad(() => fetchAll(`/hotel/guests/?search=${encodeURIComponent(q)}`), [q]);
  const [form, setForm] = useState<any>(null);
  const fields: Field[] = [{ k: "full_name", label: tr("Full name"), required: true }, { k: "phone", label: tr("Phone") }, { k: "email", label: tr("Email"), type: "email" },
    { k: "nationality", label: tr("Nationality") }, { k: "id_type", label: tr("ID type (passport, national ID…)") }, { k: "id_number", label: tr("ID number") },
    { k: "address", label: tr("Address") }, { k: "emergency_contact", label: tr("Emergency contact") }, { k: "preferences", label: tr("Preferences / notes"), type: "textarea" }];
  return (
    <div>
      <PageHeader title={t("nav.guests")}>
        <input placeholder={tr("Search name, phone…")} value={q} onChange={(e) => setQ(e.target.value)} className="rounded-lg bg-surface2 border border-line px-3 py-1.5 text-sm w-52" />
        <Button onClick={() => setForm({})}><Plus size={15} />{tr("New guest")}</Button></PageHeader>
      <ErrorBox msg={list.error} />
      <Card><Table head={[tr("Name"), tr("Phone"), tr("Email"), tr("Nationality"), tr("ID"), ""]} empty={!list.loading && !list.data?.length ? t("common.none") : ""}>
        {list.data?.map((g: any) => (<tr key={g.id} className="hover:bg-surface2/60"><Td className="font-medium">{tr(g.full_name)}</Td><Td>{g.phone || "—"}</Td><Td>{g.email || "—"}</Td><Td>{g.nationality || "—"}</Td>
          <Td>{g.id_type ? `${g.id_type} ${g.id_number}` : "—"}</Td><Td><Button small variant="ghost" onClick={() => setForm(g)}>{tr("Edit")}</Button><DeleteBtn path={`/hotel/guests/${g.id}/`} what={tr("guest {0}", g.full_name)} onDone={list.reload} /><DocsBtn target="hotel.Guest" id={g.id} /></Td></tr>))}</Table></Card>
      {form && <FormModal docs="hotel.Guest" title={form.id ? tr("Edit guest") : tr("New guest")} fields={fields} initial={form} wide onClose={() => setForm(null)}
        onSubmit={async (v) => { const rec = await api(form.id ? `/hotel/guests/${form.id}/` : "/hotel/guests/", { method: form.id ? "PATCH" : "POST", body: v }); list.reload(); return rec; }} />}
    </div>
  );
}

export function HotelReports() {
  const { t } = useApp();
  const { id, picker, hotels, loading } = useHotel();
  const [start, setStart] = useState(today().slice(0, 8) + "01"); const [end, setEnd] = useState(today());
  const s = useLoad(() => (id ? api(`/hotel/stats/?hotel=${id}&start=${start}&end=${end}`) : Promise.resolve(null)), [id, start, end]);
  if (!loading && !hotels?.length) return <div><PageHeader title={t("nav.hotelreports")} /><NoHotel /></div>;
  const d = s.data;
  return (
    <div>
      <PageHeader title={t("nav.hotelreports")}>{tr(picker)}
        <input type="date" value={start} onChange={(e) => setStart(e.target.value)} className="rounded-lg bg-surface2 border border-line px-2 py-1.5 text-sm" />
        <input type="date" value={end} onChange={(e) => setEnd(e.target.value)} className="rounded-lg bg-surface2 border border-line px-2 py-1.5 text-sm" /></PageHeader>
      <ErrorBox msg={s.error} />
      {d && <div className="space-y-4">
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <Stat label={tr("Occupancy")} value={`${d.occupancy_percent}%`} sub={tr("{0} of {1} room-nights", d.room_nights_sold, d.room_nights_available)} tone="text-primary" />
          <Stat label={tr("ADR (avg daily rate)")} value={money(d.adr)} /><Stat label={tr("RevPAR")} value={money(d.revpar)} /><Stat label={tr("Room revenue")} value={money(d.room_revenue)} /></div>
        <div className="grid gap-4 lg:grid-cols-2">
          <Card className="p-4"><h3 className="font-medium mb-2">{tr("By room type")}</h3><Table head={[tr("Type"), tr("Nights"), tr("Revenue")]} empty={!d.by_room_type.length ? t("common.none") : ""}>
            {d.by_room_type.map((r: any) => <tr key={r.name}><Td>{tr(r.name)}</Td><Td right>{tr(r.nights)}</Td><Td right>{money(r.revenue)}</Td></tr>)}</Table></Card>
          <Card className="p-4"><h3 className="font-medium mb-2">{tr("By booking source")}</h3><Table head={[tr("Source"), tr("Revenue")]} empty={!d.by_source.length ? t("common.none") : ""}>
            {d.by_source.map((r: any) => <tr key={r.source}><Td>{pretty(r.source)}</Td><Td right>{money(r.revenue)}</Td></tr>)}</Table>
            <div className="mt-3 text-xs text-muted">{tr("Reservations {0} · cancellations {1}% · no-shows {2}%", d.reservations, d.cancellation_rate, d.no_show_rate)}</div></Card></div></div>}
    </div>
  );
}
