import { useState } from "react";
import { Printer } from "lucide-react";
import { Button, Input, Modal } from "./ui";
import { tr } from "./i18n";
import { qrSvg } from "./qr";

const esc = (s: any) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" } as any)[c]);

/** The address the QR code opens: the sign-in page with the username and password already filled in (after the #, so the server never sees them). */
export const loginLink = (s: any, url: string) => `${url.replace(/\/+$/, "")}/login#u=${encodeURIComponent(s.username)}&p=${encodeURIComponent(s.password)}`;

/** Prints the login slip through a hidden frame (no pop-up window to be blocked). */
export function printSlip(s: any, url: string) {
  const rows: [string, string][] = [[tr("Website"), url], [tr("Username"), s.username], [tr("Temporary password"), s.password], [s.kind === "guest" ? tr("Hotel") : tr("Mall"), s.place], [tr("Your code"), s.code], ...(s.valid_until ? [[tr("Valid until check-out on"), s.valid_until] as [string, string]] : [])];
  const html = `<!doctype html><html><head><meta charset="utf-8"><title>${esc(tr("Portal login"))}</title><style>
    body{font-family:Arial,Helvetica,sans-serif;margin:0;padding:24px;color:#111}.slip{width:340px;border:2px dashed #555;border-radius:10px;padding:16px}
    h1{font-size:16px;margin:0 0 2px}.sub{font-size:12px;color:#444;margin-bottom:12px}table{width:100%;border-collapse:collapse}
    td{padding:5px 0;vertical-align:top;font-size:13px}td:first-child{color:#555;width:42%}td:last-child{font-weight:bold;word-break:break-all;font-family:Consolas,monospace;font-size:14px}
    .qr{text-align:center;margin:12px 0 4px}.qr small{display:block;font-size:11px;color:#444;margin-top:2px}.note{font-size:11px;color:#444;margin-top:10px;border-top:1px solid #bbb;padding-top:8px}</style></head><body><div class="slip">
    <h1>${esc(s.place)}</h1><div class="sub">${esc(s.kind === "guest" ? tr("Guest portal login") : tr("Tenant portal login"))} · ${esc(s.name)}</div>
    <table>${rows.map(([a, b]) => `<tr><td>${esc(a)}</td><td>${esc(b)}</td></tr>`).join("")}</table>
    <div class="qr">${qrSvg(loginLink(s, url), 150)}<small>${esc(tr("Scan with your phone camera to sign in"))}</small></div>
    <div class="note">${esc(s.kind === "guest" ? tr("This login is for your stay only and stops working when you check out. Keep this slip safe and quote your code when you ask us for help.") : tr("This is a temporary password. You will be asked to choose your own the first time you sign in. Keep this slip safe and quote your code when you ask us for help."))}</div></div></body></html>`;
  const f = document.createElement("iframe");
  f.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0";
  document.body.appendChild(f);
  const d = f.contentWindow!.document; d.open(); d.write(html); d.close();
  setTimeout(() => { f.contentWindow!.focus(); f.contentWindow!.print(); setTimeout(() => f.remove(), 2000); }, 250);
}

/** Shows the new login once, with the site address filled in from the address bar (editable), and a Print button. */
export function SlipModal({ slip, onClose }: { slip: any; onClose: () => void }) {
  const [url, setUrl] = useState(window.location.origin);
  const row = (a: string, b: string, big = false) => <div className="flex justify-between gap-3 py-1.5 border-b border-line text-sm"><span className="text-muted">{a}</span><b className={big ? "num text-base tracking-wider" : "num"}>{b}</b></div>;
  return (
    <Modal title={tr("Portal login ready to print")} onClose={onClose}>
      <div className="text-sm text-muted mb-3">{slip.kind === "guest" ? tr("This login is kept with the stay and stops working at check-out. You can print it again from the front desk at any time during the stay.") : tr("The password is shown only now: it is not stored in readable form. Print the slip and hand it over, or use Print slip on the list later to issue a new temporary password.")}</div>
      <div className="mb-3"><Input label={tr("Website")} value={url} onChange={(e: any) => setUrl(e.target.value)} /></div>
      <div className="flex flex-col items-center mb-3"><div className="rounded-lg overflow-hidden border border-line" dangerouslySetInnerHTML={{ __html: qrSvg(loginLink(slip, url), 150) }} /><div className="text-xs text-muted mt-1">{tr("Scan with your phone camera to sign in")}</div></div>
      {row(slip.kind === "guest" ? tr("Hotel") : tr("Mall"), slip.place)}{row(tr("Name"), slip.name)}{row(tr("Username"), slip.username, true)}{row(tr("Temporary password"), slip.password, true)}{row(tr("Your code"), slip.code, true)}{slip.valid_until && row(tr("Valid until check-out on"), slip.valid_until)}
      <div className="flex justify-end gap-2 mt-4"><Button variant="ghost" onClick={onClose}>{tr("Close")}</Button><Button onClick={() => printSlip(slip, url)}><Printer size={15} />{tr("Print")}</Button></div>
    </Modal>
  );
}
