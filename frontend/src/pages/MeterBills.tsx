import { useEffect, useState } from "react";
import { Download, Upload } from "lucide-react";
import { api, downloadFile, money, upload } from "../api";
import { Button, ErrorBox, Input, Modal, fmtDate, toast, today, SheetProgress, sheetKeys } from "../ui";
import { tr } from "../i18n";

/** Utility bills: charge the tenant the exact amount of the utility office bill for a meter and period, instead of readings.
 *  Used when the office did not read the meter and billed an estimate. One by one (Operations), on one screen, or from a file. */
function ResultBox({ r }: { r: any }) {
  return (
    <div className="rounded-xl border border-line p-3 text-sm space-y-2">
      <div><b>{tr(r.saved)}</b>{" "}{tr("bill(s) saved")}{r.skipped ? <>{" "}{tr("· {0} empty row(s) skipped", r.skipped)}</> : null}
        {r.saved ? <> · {tr("tenant charges total")}{" "}<b>{money(r.charges_total)}</b></> : null}</div>
      {r.errors?.length > 0 && <div>
        <div className="text-danger font-medium">{tr("{0} row(s) not saved:", r.errors.length)}</div>
        <ul className="mt-1 space-y-1">{r.errors.map((e: any, i: number) => <li key={i} className="text-xs"><b>{tr("Row {0} · {1}", e.row, e.meter)}</b>: {tr(e.message)}</li>)}</ul>
        <div className="text-xs text-muted mt-1">{tr("Fix these and save or upload them again. The rows above were already saved.")}</div></div>}
    </div>
  );
}

function monthStart(d: string) { return d.slice(0, 8) + "01"; }
function monthEnd(d: string) { const x = new Date(Number(d.slice(0, 4)), Number(d.slice(5, 7)), 0); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`; }

export function BillSheet({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [rows, setRows] = useState<any[] | null>(null);
  const [amt, setAmt] = useState<Record<number, string>>({}); const [ref, setRef] = useState<Record<number, string>>({});
  const prev = new Date(); prev.setDate(0);                                               // last day of the previous month
  const pe = prev.toISOString().slice(0, 10);
  const [start, setStart] = useState(monthStart(pe)); const [end, setEnd] = useState(pe);
  const [bad, setBad] = useState<Record<string, string>>({}); const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const load = () => api("/utilities/bills/sheet/").then((r: any) => setRows(r)).catch((x: any) => setErr(x.message));
  useEffect(() => { load(); }, []);  // eslint-disable-line
  const filled = Object.entries(amt).filter(([, v]) => v !== "" && v !== undefined);
  const save = async () => {
    setErr(""); setBusy(true); setBad({});
    try {
      const r = await api("/utilities/bills/bulk/", { method: "POST", body: { start, end, rows: filled.map(([id, v], i) => ({ row: i + 1, meter_id: Number(id), amount: v, reference: ref[Number(id)] || "" })) } });
      setRes(r);
      const badCodes: Record<string, string> = {}; r.errors.forEach((e: any) => { badCodes[e.meter] = e.message; });
      setBad(badCodes);
      setAmt((o) => Object.fromEntries(Object.entries(o).filter(([id]) => badCodes[rows?.find((m: any) => m.id === Number(id))?.code] !== undefined)));
      if (r.saved) { onDone(); await load(); toast(tr("{0} bill(s) saved.", r.saved), "success"); }
    } catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  };
  return (
    <Modal title={tr("Enter utility bills for all meters")} onClose={onClose} wide>
      <div className="space-y-3">
        <p className="text-xs text-muted">{tr("Use this when the utility office did not read the meters and billed an estimate. Type the exact amount you want to charge each tenant for the period, leave the others empty, and press Save. Each amount becomes a tenant charge for the period; it is not worked out from readings.")}</p>
        <div className="grid gap-3 sm:grid-cols-2 max-w-md"><Input label={tr("Period from")} type="date" value={start} onChange={(e: any) => setStart(e.target.value)} /><Input label={tr("Period to")} type="date" value={end} onChange={(e: any) => setEnd(e.target.value)} /></div>
        <ErrorBox msg={err} />
        <SheetProgress done={filled.length} total={rows?.length || 0} label={tr("Bills typed")} />
        <div className="overflow-x-auto max-h-[55vh] sheet-wrap">
          <table className="sheet tv-stack w-full text-sm" onKeyDown={sheetKeys}>
            <thead><tr className="text-left text-xs text-muted"><th className="py-1.5 pr-3">{tr("Meter")}</th><th className="pr-3">{tr("Unit")}</th><th className="pr-3">{tr("Type")}</th><th className="pr-3">{tr("Last billed to")}</th><th className="pr-3">{tr("Amount to charge")}</th><th>{tr("Bill no.")}</th></tr></thead>
            <tbody>{rows?.map((m: any) => (
              <tr key={m.id} className={`border-t border-line align-top ${amt[m.id] ? "is-filled" : ""} ${bad[m.code] ? "is-bad" : ""}`}>
                <td className="py-1.5 pr-3 font-medium num" data-label="Meter">{tr(m.code)}</td><td className="pr-3" data-label="Unit">{m.unit}</td><td className="pr-3" data-label="Type">{tr(m.kind)}</td>
                <td className="pr-3 num" data-label="Last billed to">{m.last_end ? <>{fmtDate(m.last_end)} · {money(m.last_amount)}</> : "—"}</td>
                <td className="pr-3" data-label="Amount"><input type="number" step="0.01" min="0" inputMode="decimal" aria-label={tr("Bill amount for {0}", m.code)} value={amt[m.id] ?? ""} onChange={(e) => setAmt((o) => ({ ...o, [m.id]: e.target.value }))}
                  className={`sheet-in ${bad[m.code] ? "is-bad" : ""}`} />
                  {bad[m.code] && <div className="text-[11px] text-danger mt-0.5">{tr(bad[m.code])}</div>}</td>
                <td data-label="Bill no."><input value={ref[m.id] ?? ""} onChange={(e) => setRef((o) => ({ ...o, [m.id]: e.target.value }))} className="sheet-in" /></td>
              </tr>))}</tbody>
          </table>
          {rows && !rows.length && <div className="text-sm text-muted py-4">{tr("No meters with a tenant unit yet. Add a meter and choose its unit first.")}</div>}
        </div>
        {res && <ResultBox r={res} />}
        <div className="flex items-center justify-between gap-2">
          <div className="text-xs text-muted">{tr("{0} bill(s) typed", filled.length)}</div>
          <div className="flex gap-2"><Button variant="ghost" onClick={onClose}>{tr("Close")}</Button><Button disabled={busy || !filled.length} onClick={save}>{busy ? tr("Saving…") : tr("Save {0} bill(s)", filled.length || "")}</Button></div>
        </div>
      </div>
    </Modal>
  );
}

export function BillImport({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const prev = new Date(); prev.setDate(0); const pe = prev.toISOString().slice(0, 10);
  const [start, setStart] = useState(monthStart(pe)); const [end, setEnd] = useState(pe);
  const [res, setRes] = useState<any>(null); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const get = (fmt: string) => downloadFile(`/utilities/bills/template/?fmt=${fmt}`, `utility-bills-template.${fmt}`).catch((x: any) => setErr(x.message));
  const send = async () => {
    if (!file) return;
    setErr(""); setBusy(true); setRes(null);
    try {
      const fd = new FormData(); fd.append("file", file); fd.append("start", start); fd.append("end", end);
      const r = await upload("/utilities/bills/import/", fd);
      setRes(r); if (r.saved) { onDone(); toast(tr("{0} bill(s) saved.", r.saved), "success"); }
    } catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  };
  return (
    <Modal title={tr("Import utility bills from Excel / CSV")} onClose={onClose}>
      <div className="space-y-3">
        <ol className="text-sm text-muted list-decimal pl-5 space-y-1">
          <li>{tr("Download the template. It has one line per tenant meter.")}</li>
          <li>{tr("Fill the")}{" "}<b>{tr("Amount")}</b>{" "}{tr("column (and the period and bill number if they differ from below). Leave Amount empty for a meter you do not bill.")}</li>
          <li>{tr("Choose the file and press Import.")}</li></ol>
        <div className="flex flex-wrap gap-2">
          <Button variant="ghost" small onClick={() => get("xlsx")}><Download size={14} className="inline mr-1" />{tr("Template (Excel)")}</Button>
          <Button variant="ghost" small onClick={() => get("csv")}><Download size={14} className="inline mr-1" />{tr("Template (CSV)")}</Button></div>
        <div className="grid gap-3 sm:grid-cols-2"><Input label={tr("Period from (rows without one)")} type="date" value={start} onChange={(e: any) => setStart(e.target.value)} /><Input label={tr("Period to (rows without one)")} type="date" value={end} onChange={(e: any) => setEnd(e.target.value)} /></div>
        <label className="block text-sm"><span className="text-muted">{tr("File (.xlsx or .csv)")}</span>
          <input type="file" accept=".xlsx,.csv,.txt" onChange={(e) => { setFile(e.target.files?.[0] || null); setRes(null); }} className="block mt-1 w-full text-sm" /></label>
        <ErrorBox msg={err} />
        {res && <ResultBox r={res} />}
        <div className="flex justify-end gap-2"><Button variant="ghost" onClick={onClose}>{tr("Close")}</Button>
          <Button disabled={!file || busy} onClick={send}><Upload size={14} className="inline mr-1" />{busy ? tr("Importing…") : tr("Import")}</Button></div>
      </div>
    </Modal>
  );
}
