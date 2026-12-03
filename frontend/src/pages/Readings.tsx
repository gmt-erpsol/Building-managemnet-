import { useEffect, useState } from "react";
import { Download, Upload } from "lucide-react";
import { api, downloadFile, money, upload } from "../api";
import { Button, ErrorBox, Input, Modal, fmtDate, toast, today } from "../ui";

/** Result box shared by the sheet and the import: what was saved, what was skipped and which rows have a problem (with the reason). */
function ResultBox({ r }: { r: any }) {
  return (
    <div className="rounded-xl border border-line p-3 text-sm space-y-2">
      <div><b>{r.saved}</b> reading(s) saved{r.skipped ? <> · {r.skipped} empty row(s) skipped</> : null}
        {r.charges ? <> · <b>{r.charges}</b> tenant charge(s) created, total <b>{money(r.charges_total)}</b></> : null}</div>
      {r.errors?.length > 0 && <div>
        <div className="text-danger font-medium">{r.errors.length} row(s) not saved:</div>
        <ul className="mt-1 space-y-1">{r.errors.map((e: any, i: number) => <li key={i} className="text-xs"><b>Row {e.row} · {e.meter}</b>: {e.message}</li>)}</ul>
        <div className="text-xs text-muted mt-1">Fix these and save or upload them again. The rows above were already saved.</div></div>}
    </div>
  );
}

/** Monthly readings sheet: every meter on one screen, one Save. Each row is checked like a reading typed on its own. */
export function ReadingSheet({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [rows, setRows] = useState<any[] | null>(null);
  const [val, setVal] = useState<Record<number, string>>({});
  const [date, setDate] = useState(today());
  const [bad, setBad] = useState<Record<string, string>>({});
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const load = () => api("/utilities/readings/sheet/").then((r: any) => setRows(r)).catch((x: any) => setErr(x.message));
  useEffect(() => { load(); }, []);  // eslint-disable-line
  const filled = Object.entries(val).filter(([, v]) => v !== "" && v !== undefined);
  const save = async () => {
    setErr(""); setBusy(true); setBad({});
    try {
      const r = await api("/utilities/readings/bulk/", { method: "POST", body: { date, rows: filled.map(([id, v], i) => ({ row: i + 1, meter_id: Number(id), reading: v })) } });
      setRes(r);
      const badCodes: Record<string, string> = {}; r.errors.forEach((e: any) => { badCodes[e.meter] = e.message; });
      setBad(badCodes);
      setVal((o) => Object.fromEntries(Object.entries(o).filter(([id]) => badCodes[rows?.find((m: any) => m.id === Number(id))?.code] !== undefined)));   // keep only the rows that failed
      if (r.saved) { onDone(); await load(); toast(`${r.saved} reading(s) saved.`, "success"); }
    } catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  };
  return (
    <Modal title="Enter all meter readings" onClose={onClose} wide>
      <div className="space-y-3">
        <p className="text-xs text-muted">Type the new reading for each meter you read, leave the others empty, and press Save. A reading must be dated after the last one and not lower than it. The first reading of a meter is only its starting point.</p>
        <div className="max-w-xs"><Input label="Date of these readings" type="date" value={date} onChange={(e: any) => setDate(e.target.value)} /></div>
        <ErrorBox msg={err} />
        <div className="overflow-x-auto max-h-[55vh]">
          <table className="tv-stack w-full text-sm">
            <thead><tr className="text-left text-xs text-muted"><th className="py-1.5 pr-3">Meter</th><th className="pr-3">Unit</th><th className="pr-3">Type</th><th className="pr-3">Last date</th><th className="pr-3 text-right">Last reading</th><th className="pr-3 w-36">New reading</th><th className="text-right">Change</th></tr></thead>
            <tbody>{rows?.map((m: any) => {
              const v = val[m.id]; const n = v === undefined || v === "" ? null : Number(v);
              const diff = n === null || m.last_reading === null ? null : n - Number(m.last_reading);
              const low = diff !== null && diff < 0; const problem = bad[m.code] || (low ? "Lower than the last reading." : "");
              return (<tr key={m.id} className="border-t border-line align-top">
                <td className="py-1.5 pr-3 font-medium num" data-label="Meter">{m.code}</td>
                <td className="pr-3" data-label="Unit">{m.unit || <span className="text-muted">common area</span>}</td>
                <td className="pr-3" data-label="Type">{m.kind} ({m.uom})</td>
                <td className="pr-3 num" data-label="Last date">{m.last_date ? fmtDate(m.last_date) : "—"}</td>
                <td className="pr-3 text-right num" data-label="Last reading">{m.last_reading ?? "—"}</td>
                <td className="pr-3" data-label="New reading">
                  <input type="number" step="any" min="0" inputMode="decimal" aria-label={`New reading for ${m.code}`} value={v ?? ""} onChange={(e) => setVal((o) => ({ ...o, [m.id]: e.target.value }))}
                    className={`w-full rounded-lg bg-surface2 border px-2 py-1.5 text-sm ${problem ? "border-danger" : "border-line"}`} />
                  {problem && <div className="text-[11px] text-danger mt-0.5">{problem}</div>}</td>
                <td className="text-right num" data-label="Change">{diff === null ? (m.last_reading === null && n !== null ? <span className="text-muted">starting point</span> : "") : <>{diff.toLocaleString()}{m.billed && diff > 0 && <div className="text-[11px] text-muted">≈ {money(diff * Number(m.rate_per_unit))}</div>}</>}</td>
              </tr>);
            })}</tbody>
          </table>
          {rows && !rows.length && <div className="text-sm text-muted py-4">No meters yet. Add a meter first.</div>}
        </div>
        {res && <ResultBox r={res} />}
        <div className="flex items-center justify-between gap-2">
          <div className="text-xs text-muted">{filled.length} reading(s) typed</div>
          <div className="flex gap-2"><Button variant="ghost" onClick={onClose}>Close</Button><Button disabled={busy || !filled.length} onClick={save}>{busy ? "Saving…" : `Save ${filled.length || ""} reading(s)`}</Button></div>
        </div>
      </div>
    </Modal>
  );
}

/** Import readings from an Excel (.xlsx) or CSV file. Good rows are saved; rows with a problem are listed with the reason. */
export function ReadingImport({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [date, setDate] = useState(today());
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const get = (fmt: string) => downloadFile(`/utilities/readings/template/?fmt=${fmt}`, `meter-readings-template.${fmt}`).catch((x: any) => setErr(x.message));
  const send = async () => {
    if (!file) return;
    setErr(""); setBusy(true); setRes(null);
    try {
      const fd = new FormData(); fd.append("file", file); fd.append("date", date);
      const r = await upload("/utilities/readings/import/", fd);
      setRes(r); if (r.saved) { onDone(); toast(`${r.saved} reading(s) saved.`, "success"); }
    } catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  };
  return (
    <Modal title="Import meter readings from Excel / CSV" onClose={onClose}>
      <div className="space-y-3">
        <ol className="text-sm text-muted list-decimal pl-5 space-y-1">
          <li>Download the template. It has one line per meter with the previous reading.</li>
          <li>Fill the <b>Reading</b> column (and <b>Date</b> if it is not the date below). Leave a reading empty for a meter you did not read.</li>
          <li>Choose the file and press Import.</li></ol>
        <div className="flex flex-wrap gap-2">
          <Button variant="ghost" small onClick={() => get("xlsx")}><Download size={14} className="inline mr-1" />Template (Excel)</Button>
          <Button variant="ghost" small onClick={() => get("csv")}><Download size={14} className="inline mr-1" />Template (CSV)</Button></div>
        <div className="max-w-xs"><Input label="Date for rows without a Date" type="date" value={date} onChange={(e: any) => setDate(e.target.value)} /></div>
        <label className="block text-sm"><span className="text-muted">File (.xlsx or .csv)</span>
          <input type="file" accept=".xlsx,.csv,.txt" onChange={(e) => { setFile(e.target.files?.[0] || null); setRes(null); }} className="block mt-1 w-full text-sm" /></label>
        <ErrorBox msg={err} />
        {res && <ResultBox r={res} />}
        <div className="flex justify-end gap-2"><Button variant="ghost" onClick={onClose}>Close</Button>
          <Button disabled={!file || busy} onClick={send}><Upload size={14} className="inline mr-1" />{busy ? "Importing…" : "Import"}</Button></div>
      </div>
    </Modal>
  );
}
