import type { ReactNode } from "react";
import { DocsBtn } from "./Attachments";
import { Button, Modal, Table, Td, useReadOnly } from "./ui";
import { tr } from "./i18n";

/** The same "Open" screen for every saved document: its details, its lines, what it is linked to, its attachments, and (when allowed) an Edit button.
 *  Pass what the list row already has; nothing here changes data. */
export function DocOpen({ title, onClose, fields, linesHead, lines, totals, docs, onEdit, editHint, children }: {
  title: string; onClose: () => void;
  fields: [string, ReactNode][];                      // label, value
  linesHead?: string[]; lines?: ReactNode[][];        // one array of cells per line
  totals?: [string, ReactNode][];
  docs?: { target: string; id: number };
  onEdit?: () => void; editHint?: string; children?: ReactNode;
}) {
  const ro = useReadOnly();
  return (
    <Modal title={title} onClose={onClose} wide>
      <div className="grid gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-3 text-sm mb-4">
        {fields.map(([k, v]) => <div key={k} className="min-w-0"><div className="text-[11px] uppercase tracking-wide text-muted">{tr(k)}</div>
          <div className="font-medium break-words">{v === undefined || v === null || v === "" ? "—" : v}</div></div>)}
      </div>
      {lines && linesHead && <Table head={linesHead} empty={lines.length ? "" : tr("No lines.")}>
        {lines.map((cells, i) => <tr key={i}>{cells.map((c, j) => <Td key={j} right={j > 0 && typeof c === "string" && /^[\d,.\-\s%]+$/.test(c)} className={j === 0 ? "font-medium" : ""}>{c}</Td>)}</tr>)}</Table>}
      {totals && totals.length > 0 && <div className="mt-3 ml-auto max-w-xs text-sm space-y-1">{totals.map(([k, v], i) => <div key={k} className={`flex justify-between gap-6 ${i === totals.length - 1 ? "font-semibold border-t border-line pt-1" : ""}`}><span className="text-muted">{tr(k)}</span><span className="num">{v}</span></div>)}</div>}
      {children}
      <div className="flex flex-wrap items-center justify-end gap-2 mt-4">
        {docs && <DocsBtn target={docs.target} id={docs.id} />}
        {onEdit && !ro && <Button onClick={onEdit}>{tr("Edit")}</Button>}
        {!onEdit && editHint && <span className="text-xs text-muted mr-auto max-w-md">{editHint}</span>}
        <Button variant="ghost" onClick={onClose}>{tr("Close")}</Button>
      </div>
    </Modal>
  );
}

/** A small section heading inside an Open screen. */
export const Sub = ({ children }: { children: ReactNode }) => <div className="section-title mt-4 mb-1">{children}</div>;
