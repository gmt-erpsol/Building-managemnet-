import { useRef, useState } from "react";
import { Download, FileText, Paperclip, Trash2, Upload } from "lucide-react";
import { api, download, upload } from "./api";
import { Button, Modal, act, fmtDate, toast, useLoad } from "./ui";

/** Documents attached to any record. `target` is 'app.Model' (see apps/core/attachments.py TARGETS), `id` the record id. */
const CATS: Record<string, string[]> = {
  "leasing.Tenant": ["Trade licence", "TIN certificate", "ID / passport", "Authorisation letter", "Other"],
  "leasing.Lease": ["Signed contract", "Amendment", "Deposit receipt", "Handover note", "Other"],
  "properties.Unit": ["Floor plan", "Photo", "Certificate", "Other"],
  "properties.Building": ["Floor plan", "Permit", "Photo", "Other"],
  "properties.Property": ["Title deed", "Permit", "Photo", "Other"],
  "procurement.Supplier": ["Trade licence", "TIN certificate", "Contract", "Other"],
  "procurement.PurchaseOrder": ["Quotation", "Signed order", "Other"],
  "procurement.SupplierBill": ["Supplier invoice", "Delivery note", "Other"],
  "construction.Project": ["Drawing", "Permit", "Contract", "BOQ", "Site report", "Inspection", "Other"],
  "construction.CostEntry": ["Invoice", "Receipt", "Payment certificate", "Other"],
  "hotel.Guest": ["ID / passport", "Visa", "Other"],
  "hotel.Reservation": ["Booking confirmation", "Other"],
  "maintenance.WorkOrder": ["Photo", "Quotation", "Completion report", "Other"],
  "assets.FixedAsset": ["Purchase invoice", "Warranty", "Photo", "Other"],
};
const kb = (n: number) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

export function Attachments({ target, id }: { target: string; id: number }) {
  const list = useLoad(() => api(`/attachments/?target=${target}&id=${id}`), [target, id]);
  const [cat, setCat] = useState(""); const [title, setTitle] = useState(""); const [busy, setBusy] = useState(false); const file = useRef<HTMLInputElement>(null);
  const cats = CATS[target] || ["Document", "Other"];
  const send = async () => {
    const f = file.current?.files?.[0];
    if (!f) { toast("Choose a file first", "error"); return; }
    setBusy(true);
    const fd = new FormData(); fd.append("target", target); fd.append("id", String(id)); fd.append("file", f); fd.append("title", title || f.name); fd.append("category", cat);
    await act(() => upload("/attachments/", fd), () => { toast("Document attached", "success"); setTitle(""); setCat(""); if (file.current) file.current.value = ""; list.reload(); });
    setBusy(false);
  };
  const inp = "rounded-lg bg-surface2 border border-line px-2.5 py-1.5 text-sm";
  return (<div className="space-y-4">
    <div className="rounded-xl border border-dashed border-line p-3 grid gap-2 sm:grid-cols-[1fr_1fr] ">
      <input ref={file} type="file" className={inp + " sm:col-span-2"} aria-label="File" />
      <select className={inp} value={cat} onChange={(e) => setCat(e.target.value)} aria-label="Document type"><option value="">Document type…</option>{cats.map((c) => <option key={c}>{c}</option>)}</select>
      <input className={inp} placeholder="Title (optional)" value={title} onChange={(e) => setTitle(e.target.value)} />
      <div className="sm:col-span-2 flex items-center justify-between"><span className="text-xs text-muted">PDF, images, Word, Excel, CSV, text, drawings · max 10 MB</span>
        <Button onClick={send} disabled={busy}><Upload size={14} className="inline mr-1" />{busy ? "Uploading…" : "Attach"}</Button></div>
    </div>
    {list.error && <p className="text-sm text-danger">{list.error}</p>}
    <ul className="divide-y divide-line">{(list.data || []).map((a: any) => (
      <li key={a.id} className="py-2.5 flex items-center gap-3"><FileText size={18} className="text-accent shrink-0" />
        <div className="min-w-0 flex-1"><div className="text-sm font-medium truncate">{a.title}</div>
          <div className="text-xs text-muted truncate">{a.category ? a.category + " · " : ""}{a.name} · {kb(a.size)} · {fmtDate(String(a.created_at).slice(0, 10))} · {a.uploaded_by}</div></div>
        <button aria-label={`Download ${a.name}`} className="p-2 rounded-lg hover:bg-surface2" onClick={() => act(() => download(a.url, a.name))}><Download size={16} /></button>
        <button aria-label={`Delete ${a.name}`} className="p-2 rounded-lg hover:bg-surface2 text-danger" onClick={() => confirm(`Delete "${a.title}"? This cannot be undone.`) && act(() => api(`/attachments/${a.id}/`, { method: "DELETE" }), list.reload)}><Trash2 size={16} /></button></li>))}
      {list.data && !list.data.length && <li className="py-6 text-center text-sm text-muted">No documents attached yet.</li>}</ul>
  </div>);
}

/** A paperclip button for table rows and toolbars: opens the record's documents. */
export function DocsBtn({ target, id, label }: { target: string; id: number; label?: string }) {
  const [open, setOpen] = useState(false);
  return (<>
    <button type="button" onClick={(e) => { e.stopPropagation(); setOpen(true); }} aria-label="Documents" title="Documents"
      className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs text-muted hover:text-fg hover:bg-surface2 transition"><Paperclip size={14} />{label}</button>
    {open && <Modal title="Documents" onClose={() => setOpen(false)}><Attachments target={target} id={id} /></Modal>}
  </>);
}

export type Pending = { file: File; cat: string };
export const catsFor = (target: string) => CATS[target] || ["Document", "Other"];

/** File picker used inside "new record" forms: files are chosen now and uploaded right after the record is saved. */
export function DocPicker({ target, items, setItems }: { target: string; items: Pending[]; setItems: (p: Pending[]) => void }) {
  const ref = useRef<HTMLInputElement>(null);
  const cats = catsFor(target);
  const inp = "rounded-lg bg-surface2 border border-line px-2 py-1 text-xs";
  return (<div className="rounded-xl border border-dashed border-line p-3">
    <div className="flex items-center justify-between gap-2"><div className="text-sm font-medium flex items-center gap-2"><Paperclip size={15} className="text-accent" />Attach documents</div>
      <button type="button" onClick={() => ref.current?.click()} className="text-xs rounded-lg border border-line px-2.5 py-1 hover:bg-surface2 flex items-center gap-1"><Upload size={13} />Choose files</button></div>
    <input ref={ref} type="file" multiple className="hidden" onChange={(e) => { const fs = Array.from(e.target.files || []) as File[]; setItems([...items, ...fs.map((file) => ({ file, cat: "" }))]); e.target.value = ""; }} />
    {items.length === 0 && <p className="text-xs text-muted mt-1.5">e.g. {cats.slice(0, 3).join(", ")}. PDF, images, Word, Excel · max 10 MB each. They are saved with the record.</p>}
    <ul className="mt-2 space-y-1.5">{items.map((p, i) => (<li key={i} className="flex items-center gap-2 text-xs">
      <FileText size={14} className="text-accent shrink-0" /><span className="truncate flex-1" title={p.file.name}>{p.file.name} <span className="text-muted">· {kb(p.file.size)}</span></span>
      <select className={inp} value={p.cat} aria-label="Document type" onChange={(e) => setItems(items.map((x, k) => (k === i ? { ...x, cat: e.target.value } : x)))}><option value="">Type…</option>{cats.map((c) => <option key={c}>{c}</option>)}</select>
      <button type="button" aria-label="Remove" className="p-1 rounded hover:bg-surface2 text-danger" onClick={() => setItems(items.filter((_, k) => k !== i))}><Trash2 size={13} /></button></li>))}</ul>
  </div>);
}

/** Upload the chosen files for a saved record. Returns how many failed (the record itself is already saved). */
export async function uploadPending(target: string, id: number, items: Pending[]): Promise<number> {
  let failed = 0;
  for (const p of items) {
    const fd = new FormData(); fd.append("target", target); fd.append("id", String(id)); fd.append("file", p.file); fd.append("title", p.file.name); fd.append("category", p.cat);
    try { await upload("/attachments/", fd); } catch (e: any) { failed++; toast(`${p.file.name}: ${e.message}`, "error"); }
  }
  return failed;
}
