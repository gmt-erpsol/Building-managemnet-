import { useMemo, useState } from "react";
import { BedDouble, ChevronLeft, ChevronRight, User } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { Ring } from "../charts";
import { HBars } from "../charts";
import { Badge, Button, Card, ErrorBox, Modal, PageHeader, Skeleton, Stat, Tabs, act, addDays, fmtDate, pretty, today, useLoad } from "../ui";
import { NoHotel, ROOM_COLOR, useHotel } from "./Hotel";
import { tr } from "../i18n";

/** Display colours for the six states the brief names. "reserved" is derived: an assigned reservation arriving today and not yet checked in. */
const COLORS: Record<string, string> = { ...ROOM_COLOR, reserved: "#c49a55" };
const STATES = ["available", "occupied", "reserved", "cleaning", "maintenance", "out_of_order"];
const group = (s: string) => (s === "inspected" ? "available" : s === "dirty" ? "cleaning" : s === "blocked" ? "out_of_order" : s);

/** Occupancy history of one room: who stayed, when, and their folio, filtered by date. */
function RoomHistory({ room, onClose }: { room: any; onClose: () => void }) {
  const [start, setStart] = useState(addDays(today(), -60)); const [end, setEnd] = useState(addDays(today(), 30));
  const h = useLoad(() => api(`/hotel/rooms/${room.id}/history/?start=${start}&end=${end}`), [room.id, start, end]);
  const [open, setOpen] = useState<number | null>(null);
  const D = h.data, col: Record<string, string> = { occupied: COLORS.occupied, reserved: COLORS.reserved, vacant: "var(--c-line)" };
  const inp = "rounded-lg bg-surface2 border border-line px-2.5 py-1.5 text-sm";
  return (<Modal title={tr("Room {0} · status history", room.number)} onClose={onClose} wide>
    <div className="flex flex-wrap items-end gap-3 mb-4">
      <label className="text-xs text-muted">{tr("From")}<input type="date" className={inp + " block mt-0.5"} value={start} onChange={(e) => e.target.value && setStart(e.target.value)} /></label>
      <label className="text-xs text-muted">{tr("To")}<input type="date" className={inp + " block mt-0.5"} value={end} onChange={(e) => e.target.value && setEnd(e.target.value)} /></label>
      {[["Last 30 days", -30, 0], ["This month", 0, 0], ["Next 30 days", 0, 30]].map(([l, a, b]: any) => (
        <Button key={l} small variant="ghost" onClick={() => { if (l === "This month") { const n = new Date(); setStart(today().slice(0, 8) + "01"); setEnd(new Date(Date.UTC(n.getFullYear(), n.getMonth() + 1, 0)).toISOString().slice(0, 10)); } else { setStart(addDays(today(), a)); setEnd(addDays(today(), b || 0)); } }}>{tr(l)}</Button>))}
    </div>
    <ErrorBox msg={h.error} />
    {h.loading && !D && <Skeleton h="h-40" />}
    {D && <div className="space-y-4">
      <div className="grid grid-cols-3 gap-3 text-center">
        <div className="rounded-xl border border-line p-3"><div className="text-xs text-muted">{tr("Stays")}</div><div className="text-xl font-semibold num">{tr(D.summary.stays)}</div></div>
        <div className="rounded-xl border border-line p-3"><div className="text-xs text-muted">{tr("Nights occupied")}</div><div className="text-xl font-semibold num" style={{ color: COLORS.occupied }}>{tr(D.summary.nights_occupied)}</div></div>
        <div className="rounded-xl border border-line p-3"><div className="text-xs text-muted">{tr("Nights reserved")}</div><div className="text-xl font-semibold num" style={{ color: COLORS.reserved }}>{tr(D.summary.nights_reserved)}</div></div></div>
      <div><div className="section-title mb-1.5">{tr("Day by day")}</div>
        <div className="flex flex-wrap gap-[3px]">{D.days.map((x: any) => (
          <i key={x.date} title={`${fmtDate(x.date)} · ${pretty(x.state)}${x.guest ? " · " + x.guest : ""}`} className="w-3.5 h-5 rounded-[3px] border border-line/60" style={{ background: col[x.state] }} />))}</div>
        <div className="flex gap-4 text-xs text-muted mt-1.5"><span><i className="inline-block w-2.5 h-2.5 rounded-sm mr-1" style={{ background: COLORS.occupied }} />{tr("Occupied")}</span><span><i className="inline-block w-2.5 h-2.5 rounded-sm mr-1" style={{ background: COLORS.reserved }} />{tr("Reserved")}</span><span><i className="inline-block w-2.5 h-2.5 rounded-sm mr-1 border border-line" />{tr("Vacant")}</span></div></div>
      <div><div className="section-title mb-1.5">{tr("Stays")}</div>
        {!D.stays.length && <p className="text-sm text-muted py-3">{tr("No stays or bookings for this room in the selected dates.")}</p>}
        <ul className="space-y-2">{D.stays.map((s: any) => (<li key={s.id} className="rounded-xl border border-line">
          <button className="w-full text-left p-3 flex flex-wrap items-center gap-x-4 gap-y-1" onClick={() => setOpen(open === s.id ? null : s.id)} aria-expanded={open === s.id}>
            <b className="text-sm">{tr(s.guest.name)}</b><span className="num text-xs text-muted">{tr(s.number)}</span>
            <Badge tone={s.status === "checked_in" ? "green" : s.status === "reserved" ? "blue" : "gray"}>{pretty(s.status)}</Badge>
            <span className="text-xs num">{tr("{0} → {1} · {2} night(s)", fmtDate(s.check_in), fmtDate(s.check_out), s.nights)}</span>
            <span className={`ml-auto text-xs num font-medium ${Number(s.folio.balance_due) > 0 ? "text-warning" : "text-success"}`}>{tr("Balance {0}", money(s.folio.balance_due))}</span></button>
          {open === s.id && <div className="border-t border-line p-3 space-y-3 text-sm fade-in">
            <dl className="grid grid-cols-2 md:grid-cols-4 gap-3">
              {[["Phone", s.guest.phone], ["Email", s.guest.email], ["Nationality", s.guest.nationality], ["ID", s.guest.id_type ? `${s.guest.id_type} ${s.guest.id_number || ""}` : ""], ["Guests", `${s.adults} adult(s), ${s.children} child(ren)`],
                ["Rate / night", money(s.rate)], ["Source", pretty(s.source)], ["Company", s.company], ["Checked in", s.actual_check_in ? String(s.actual_check_in).slice(0, 16).replace("T", " ") : ""], ["Checked out", s.actual_check_out ? String(s.actual_check_out).slice(0, 16).replace("T", " ") : ""]].map(([k, v]) => (
                <div key={k as string}><dt className="text-xs text-muted">{tr(k)}</dt><dd>{(v as string) || "—"}</dd></div>))}</dl>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-2 text-xs">
              {[["Charges (incl. tax)", s.folio.charges_total], ["Paid", s.folio.paid], ["Deposit held", s.folio.deposit_balance], ["Balance due", s.folio.balance_due]].map(([k, v]) => (
                <div key={k as string} className="rounded-lg bg-surface2 p-2"><div className="text-muted">{tr(k)}</div><b className="num text-sm">{money(v)}</b></div>))}</div>
            {s.charges.length > 0 && <div><div className="section-title mb-1">{tr("Folio charges")}</div><ul className="text-xs divide-y divide-line">{s.charges.map((c: any, i: number) => (
              <li key={i} className="py-1 flex gap-3"><span className="num w-24 shrink-0">{fmtDate(c.date)}</span><span className="flex-1">{tr(c.description)}</span><span className="num">{money(Number(c.amount) + Number(c.tax))}</span></li>))}</ul></div>}
            {s.payments.length > 0 && <div><div className="section-title mb-1">{tr("Payments")}</div><ul className="text-xs divide-y divide-line">{s.payments.map((p: any, i: number) => (
              <li key={i} className="py-1 flex gap-3"><span className="num w-24 shrink-0">{fmtDate(p.date)}</span><span className="flex-1">{pretty(p.kind)} · {pretty(p.method)} · {tr(p.receipt_no)}</span><span className="num">{money(p.amount)}</span></li>))}</ul></div>}
          </div>}</li>))}</ul></div>
      {D.housekeeping.length > 0 && <div><div className="section-title mb-1.5">{tr("Housekeeping")}</div><ul className="text-xs divide-y divide-line">{D.housekeeping.map((t: any, i: number) => (
        <li key={i} className="py-1 flex gap-3"><span className="num w-24 shrink-0">{fmtDate(t.date)}</span><Badge tone={t.status === "done" ? "green" : "amber"}>{pretty(t.status)}</Badge><span className="text-muted truncate">{tr(t.notes)}</span></li>))}</ul></div>}
      <p className="text-xs text-muted">{tr("Shows the room’s current assignment. A stay that was moved to another room appears under the room it is in now.")}</p>
    </div>}
  </Modal>);
}

export default function HotelBoard() {
  const { t } = useApp();
  const LABEL: Record<string, string> = Object.fromEntries(STATES.map((s) => [s, t("st." + s)]));
  const { id, picker, hotels, loading } = useHotel();
  const [hist, setHist] = useState<any>(null); const [tab, setTab] = useState("rooms"); const [only, setOnly] = useState(""); const [room, setRoom] = useState<any>(null);
  const [from, setFrom] = useState(today());
  const map = useLoad(() => (id ? api(`/hotel/rooms/map/?hotel=${id}`) : Promise.resolve([])), [id]);
  const res = useLoad(() => (id ? fetchAll(`/hotel/reservations/?hotel=${id}`) : Promise.resolve([])), [id]);
  const stats = useLoad(() => (id ? api(`/hotel/stats/?hotel=${id}&start=${addDays(today(), -29)}&end=${today()}`) : Promise.resolve(null)), [id]);
  const td = today();
  const rooms = useMemo(() => (map.data || []).flatMap((f: any) => f.rooms.map((r: any) => ({ ...r, floor: f.name || `Floor ${f.level}`, level: f.level }))), [map.data]);
  const live = (res.data || []).filter((r: any) => ["reserved", "checked_in"].includes(r.status));
  const guestOf = (rm: any) => live.find((r: any) => r.room === rm.id && r.status === "checked_in");
  const arrivingToday = (rm: any) => live.find((r: any) => r.room === rm.id && r.status === "reserved" && r.check_in <= td && r.check_out > td);
  const stateOf = (rm: any) => (rm.occupied ? "occupied" : arrivingToday(rm) && ["available", "inspected"].includes(rm.status) ? "reserved" : group(rm.display_status || rm.status));
  const counts: Record<string, number> = {}; rooms.forEach((r: any) => { const s = stateOf(r); counts[s] = (counts[s] || 0) + 1; });
  const setStatus = (rm: any, status: string) => act(() => api(`/hotel/rooms/${rm.id}/`, { method: "PATCH", body: { status } }), () => { map.reload(); setRoom(null); });
  if (!loading && !hotels?.length) return <div><PageHeader title={t("nav.hotelboard")} /><NoHotel /></div>;
  const days = Array.from({ length: 14 }, (_, i) => addDays(from, i));
  const sorted = [...rooms].sort((a, b) => b.level - a.level || String(a.number).localeCompare(String(b.number), undefined, { numeric: true }));
  const unassigned = (res.data || []).filter((r: any) => ["reserved", "checked_in"].includes(r.status) && !r.room && r.check_out > days[0] && r.check_in <= days[13]);
  const S = stats.data;
  return (
    <div>
      <PageHeader title={t("nav.hotelboard")}>{tr(picker)}</PageHeader>
      <Tabs tabs={[["rooms", t("hb.rooms")], ["calendar", t("hb.calendar")], ["housekeeping", t("hb.housekeeping")], ["analytics", t("hb.analytics")]]} value={tab} onChange={setTab} />
      <ErrorBox msg={map.error || res.error} />
      {(map.loading && !map.data) && <Skeleton h="h-64" />}

      {tab === "rooms" && <div className="space-y-4 fade-in">
        <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">{STATES.map((s) => (
          <button key={s} onClick={() => setOnly(only === s ? "" : s)} aria-pressed={only === s} className={`hover-lift room-tile text-left rounded-2xl p-4 transition ${only === s ? "ring-2 ring-white/70" : ""}`}
            style={{ ["--tile" as any]: COLORS[s], background: `linear-gradient(145deg, color-mix(in srgb, ${COLORS[s]} 92%, white), color-mix(in srgb, ${COLORS[s]} 62%, #0b1230))` }}>
            <div className="text-xs font-medium opacity-90">{tr(LABEL[s])}</div><div className="text-3xl font-bold num mt-1">{counts[s] || 0}</div></button>))}</div>
        {(map.data || []).map((f: any) => (<Card key={f.floor_id} className="p-4"><h3 className="font-medium mb-3 text-sm">{f.name || tr("Floor {0}", f.level)} <span className="text-muted">{tr("· level {0}", f.level)}</span></h3>
          <div className="grid gap-2.5 grid-cols-2 sm:grid-cols-3 md:grid-cols-5 xl:grid-cols-8">{f.rooms.map((rm: any) => {
            const s = stateOf(rm), g = guestOf(rm), dim = only && s !== only;
            return (<button key={rm.id} onClick={() => setRoom({ ...rm, state: s })} aria-label={tr("Room {0}, {1}", rm.number, LABEL[s])} className={`hover-lift text-left rounded-xl border border-line p-2.5 transition ${dim ? "opacity-20" : ""}`}
              style={{ background: `linear-gradient(160deg, color-mix(in srgb, ${COLORS[s]} 20%, var(--c-surface)), var(--c-surface))`, borderTop: `3px solid ${COLORS[s]}` }}>
              <div className="flex items-center justify-between"><b className="num flex items-center gap-1"><BedDouble size={13} className="text-muted" />{tr(rm.number)}</b></div>
              <div className="text-[11px] text-muted truncate">{tr(rm.type)}</div>
              <div className="text-[11px] mt-1 truncate font-medium" style={{ color: COLORS[s] }}>{g ? g.guest_name : LABEL[s]}</div></button>);
          })}</div></Card>))}
        {!map.loading && !rooms.length && <Card className="p-8 text-center text-muted">{tr("No rooms yet. Add them in Settings → Hotel setup.")}</Card>}
      </div>}

      {tab === "calendar" && <Card className="p-4 fade-in">
        <div className="flex items-center gap-2 mb-3"><Button small variant="ghost" onClick={() => setFrom(addDays(from, -7))}><ChevronLeft size={14} /></Button><Button small variant="ghost" onClick={() => setFrom(today())}>{tr("Today")}</Button><Button small variant="ghost" onClick={() => setFrom(addDays(from, 7))}><ChevronRight size={14} /></Button>
          <span className="text-sm text-muted ml-2">{fmtDate(days[0])} → {fmtDate(days[13])}</span>
          <span className="ml-auto flex gap-3 text-xs text-muted"><span className="flex items-center gap-1"><i className="w-2.5 h-2.5 rounded-sm" style={{ background: COLORS.occupied }} />{tr("In house")}</span><span className="flex items-center gap-1"><i className="w-2.5 h-2.5 rounded-sm" style={{ background: COLORS.reserved }} />{tr("Reserved")}</span></span></div>
        <div className="overflow-x-auto"><table className="text-xs border-separate border-spacing-0 min-w-full">
          <thead><tr><th className="sticky left-0 bg-surface z-10 text-left px-2 py-1.5 w-28">{tr("Room")}</th>{days.map((d) => <th key={d} className={`px-1 py-1.5 font-medium num min-w-9 ${d === td ? "text-primary" : "text-muted"}`}>{d.slice(8)}<div className="text-[9px] opacity-70">{new Date(d + "T00:00").toLocaleDateString("en-GB", { weekday: "short" })}</div></th>)}</tr></thead>
          <tbody>{sorted.map((rm) => (<tr key={rm.id}><td className="sticky left-0 bg-surface z-10 px-2 py-1 border-t border-line whitespace-nowrap"><b className="num">{tr(rm.number)}</b> <span className="text-muted">{tr(rm.type)}</span></td>
            {days.map((d) => { const r = (res.data || []).find((x: any) => x.room === rm.id && ["reserved", "checked_in", "checked_out"].includes(x.status) && x.check_in <= d && x.check_out > d);
              const c = r ? (r.status === "reserved" ? COLORS.reserved : r.status === "checked_in" ? COLORS.occupied : "#8a9490") : "";
              const startCell = r && (r.check_in === d || d === days[0]);
              return <td key={d} className="border-t border-line p-0.5" title={r ? `${r.guest_name} · ${r.number} · ${r.check_in} → ${r.check_out}` : ""}>
                <div className="h-6 rounded text-[10px] px-1 truncate leading-6 text-white" style={{ background: c || "transparent", opacity: r?.status === "checked_out" ? .5 : 1 }}>{startCell ? r.guest_name.split(" ")[0] : ""}</div></td>; })}</tr>))}
            {unassigned.length > 0 && <tr><td className="sticky left-0 bg-surface z-10 px-2 py-1 border-t border-line text-warning whitespace-nowrap">{tr("No room yet")}</td>{days.map((d) => { const n = unassigned.filter((x: any) => x.check_in <= d && x.check_out > d).length; return <td key={d} className="border-t border-line p-0.5"><div className="h-6 rounded text-[10px] text-center leading-6" style={{ background: n ? "color-mix(in srgb, var(--c-warning) 30%, transparent)" : "transparent" }}>{n || ""}</div></td>; })}</tr>}
          </tbody></table></div>
        {!sorted.length && <p className="text-sm text-muted py-6 text-center">{tr("No rooms yet.")}</p>}
      </Card>}

      {tab === "housekeeping" && <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4 fade-in">
        {[["dirty", "Needs cleaning", "cleaning", "Start cleaning"], ["cleaning", "Cleaning", "inspected", "Mark inspected"], ["inspected", "Ready to sell", "", ""], ["maintenance", "Maintenance / out of service", "available", "Return to service"]].map(([k, title, next, label]) => {
          const list = rooms.filter((r: any) => !r.occupied && (k === "maintenance" ? ["maintenance", "out_of_order", "blocked"].includes(r.status) : k === "inspected" ? ["inspected", "available"].includes(r.status) : r.status === k));
          return (<Card key={k} className="p-3.5"><div className="flex items-center justify-between mb-3"><h3 className="font-medium text-sm flex items-center gap-2"><i className="w-2.5 h-2.5 rounded-full" style={{ background: COLORS[k] }} />{tr(title)}</h3><Badge>{tr(list.length)}</Badge></div>
            <ul className="space-y-2">{list.map((r: any) => (<li key={r.id} className="rounded-lg border border-line px-3 py-2 flex items-center gap-2 hover-lift"><b className="num">{tr(r.number)}</b><span className="text-xs text-muted flex-1 truncate">{tr(r.floor)}</span>
              {next && <Button small variant="ghost" onClick={() => setStatus(r, next)}>{tr(label)}</Button>}</li>))}{!list.length && <li className="text-xs text-muted py-3 text-center">{tr("Nothing here.")}</li>}</ul></Card>);
        })}
      </div>}

      {tab === "analytics" && <div className="space-y-4 fade-in">{stats.loading && !S ? <Skeleton h="h-48" /> : S && <>
        <p className="text-xs text-muted">{tr("Last 30 days · {0} to {1}", fmtDate(addDays(today(), -29)), fmtDate(today()))}</p>
        <div className="grid gap-4 lg:grid-cols-[auto_1fr]"><Card className="p-5 flex items-center gap-5"><Ring value={Number(S.occupancy_percent)} label="hocc" sub={tr("Occupancy")} tone="var(--c-cyan)" /><div className="text-sm text-muted">{tr("{0} of {1} room-nights sold", S.room_nights_sold, S.room_nights_available)}</div></Card>
          <div className="grid grid-cols-3 gap-3"><Stat label={tr("ADR")} value={money(S.adr)} /><Stat label={tr("RevPAR")} value={money(S.revpar)} /><Stat label={tr("Room revenue")} value={money(S.room_revenue)} tone="text-primary" /></div></div>
        <div className="grid gap-4 lg:grid-cols-2"><Card className="p-5"><h3 className="font-medium mb-3">{tr("Revenue by room type")}</h3><HBars rows={S.by_room_type.map((r: any) => ({ label: r.name, value: Number(r.revenue), sub: `${r.nights} nights` }))} format={money} /></Card>
          <Card className="p-5"><h3 className="font-medium mb-3">{tr("Revenue by source")}</h3><HBars color="var(--c-cyan)" rows={S.by_source.map((r: any) => ({ label: pretty(r.source), value: Number(r.revenue) }))} format={money} />
            <div className="text-xs text-muted mt-3">{tr("Cancellations {0}% · no-shows {1}%", S.cancellation_rate, S.no_show_rate)}</div></Card></div></>}</div>}

      {room && <Modal title={tr("Room {0}", room.number)} onClose={() => setRoom(null)}>
        <div className="flex items-center gap-2 mb-3"><i className="w-3 h-3 rounded-full" style={{ background: COLORS[room.state] }} /><b>{tr(LABEL[room.state])}</b><span className="text-sm text-muted">· {tr(room.type)} · {tr(room.floor)}</span></div>
        {guestOf(room) && <div className="rounded-xl border border-line p-3 text-sm mb-3 flex items-center gap-3"><User size={16} className="text-primary" /><div><b>{tr(guestOf(room).guest_name)}</b><div className="text-xs text-muted">{tr("{0} · out {1}", tr(guestOf(room).number), fmtDate(guestOf(room).check_out))}</div></div></div>}
        {arrivingToday(room) && !room.occupied && <div className="rounded-xl border border-line p-3 text-sm mb-3">{tr("Arriving:")}{" "}<b>{tr(arrivingToday(room).guest_name)}</b> <span className="text-muted">({tr(arrivingToday(room).number)})</span></div>}
        {!room.occupied ? <label className="block text-sm"><span className="text-muted">{tr("Set room status")}</span>
          <select value={room.status} onChange={(e) => setStatus(room, e.target.value)} className="mt-1 w-full rounded-lg bg-surface2 border border-line px-3 py-2 text-sm">
            {["available", "dirty", "cleaning", "inspected", "maintenance", "out_of_order", "blocked"].map((s) => <option key={s} value={s}>{pretty(s)}</option>)}</select></label>
          : <p className="text-sm text-muted">{tr("The room is occupied; check the guest out at the Front Desk to change its status.")}</p>}
        <div className="mt-4 pt-3 border-t border-line"><Button variant="ghost" onClick={() => { setHist(room); setRoom(null); }}>{tr("Status history & guest folios")}</Button></div></Modal>}
      {hist && <RoomHistory room={hist} onClose={() => setHist(null)} />}
    </div>
  );
}
