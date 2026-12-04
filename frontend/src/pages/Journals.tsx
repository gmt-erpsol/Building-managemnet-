import { FormEvent, Fragment, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { api, fetchAll, money } from "../api";
const PAGE = 50;
import { useApp } from "../auth";
import { isoLocal, Badge, Button, Card, ErrorBox, Input, Modal, PageHeader, STATUS_TONE, Select, Table, Td, pretty, useLoad, fmtDate } from "../ui";
import { DocOpen } from "../DocOpen";
import { tr } from "../i18n";

const blank = () => ({ account: "", debit: "", credit: "", description: "" });

export default function Journals() {
  const { t } = useApp();
  const [page, setPage] = useState(1); const [q, setQ] = useState(""); const [qIn, setQIn] = useState(""); const [st, setSt] = useState("");
  // one page at a time from the server (search and status are filtered there): a company with thousands of entries opens instantly
  const res = useLoad(() => api(`/accounting/journals/?page=${page}${q ? `&search=${encodeURIComponent(q)}` : ""}${st ? `&status=${st}` : ""}`), [page, q, st]);
  const list = { ...res, data: res.data?.results as any[] | undefined };
  const total: number = res.data?.count || 0;
  const accts = useLoad(() => fetchAll("/accounting/accounts/"), []);
  const aname = (id: number) => { const a = accts.data?.find((x: any) => x.id === id); return a ? `${a.code} ${a.name}` : id; };
  const [open, setOpen] = useState(false); const [err, setErr] = useState(""); const [rowErr, setRowErr] = useState("");
  const [date, setDate] = useState(isoLocal(new Date())); const [memo, setMemo] = useState("");
  const [lines, setLines] = useState<any[]>([blank(), blank()]); const [postNow, setPostNow] = useState(true);
  const [expanded, setExpanded] = useState<number | null>(null); const [view, setView] = useState<any>(null); const [editId, setEditId] = useState<number | null>(null);
  const editable = (j: any) => j.status === "draft" && (j.source_type === "" || j.source_type === "manual" || !j.source_type);
  const startEdit = (j: any) => { setEditId(j.id); setDate(j.date); setMemo(j.memo || ""); setLines(j.lines.map((l: any) => ({ account: String(l.account), debit: Number(l.debit) ? String(l.debit) : "", credit: Number(l.credit) ? String(l.credit) : "", description: l.description || "" }))); setPostNow(false); setErr(""); setOpen(true); setView(null); };
  const close = () => { setOpen(false); setEditId(null); };
  const td = lines.reduce((s, l) => s + Number(l.debit || 0), 0), tc = lines.reduce((s, l) => s + Number(l.credit || 0), 0);
  const balanced = Math.abs(td - tc) < 0.005 && td > 0;
  const setL = (i: number, k: string, v: string) => setLines(lines.map((l, j) => (j === i ? { ...l, [k]: v } : l)));

  const save = async (e: FormEvent) => {
    e.preventDefault(); setErr("");
    try {
      const body = { date, memo, lines: lines.filter((l) => l.account).map((l) => ({ account: Number(l.account), debit: l.debit || "0", credit: l.credit || "0", description: l.description })) };
      const j = editId ? await api(`/accounting/journals/${editId}/`, { method: "PUT", body }) : await api("/accounting/journals/", { method: "POST", body });
      if (postNow) await api(`/accounting/journals/${j.id}/post/`, { method: "POST" });
      setOpen(false); setEditId(null); setMemo(""); setLines([blank(), blank()]); list.reload();
    } catch (x: any) { setErr(x.message); list.reload(); }
  };
  const act = async (id: number, a: string) => {
    setRowErr("");
    try { await api(`/accounting/journals/${id}/${a}/`, { method: "POST", body: {} }); list.reload(); } catch (x: any) { setRowErr(x.message); }
  };
  const del = async (id: number) => { try { await api(`/accounting/journals/${id}/`, { method: "DELETE" }); list.reload(); } catch (x: any) { setRowErr(x.message); } };

  return (
    <div>
      <PageHeader title={t("nav.journals")}><Button onClick={() => { setEditId(null); setMemo(""); setLines([blank(), blank()]); setPostNow(true); setOpen(true); }}><Plus size={16} />{t("acc.newjournal")}</Button></PageHeader>
      <form className="flex flex-wrap items-center gap-2 mb-3" onSubmit={(e) => { e.preventDefault(); setPage(1); setQ(qIn.trim()); }}>
        <input className="tv-input max-w-xs" placeholder={tr("Search number or memo…")} value={qIn} onChange={(e) => setQIn(e.target.value)} aria-label={tr("Search journals")} />
        <select className="tv-input max-w-[10rem]" value={st} onChange={(e) => { setPage(1); setSt(e.target.value); }} aria-label={tr("Status")}><option value="">{tr("All statuses")}</option><option value="draft">{tr("Draft")}</option><option value="posted">{tr("Posted")}</option><option value="reversed">{tr("Reversed")}</option></select>
        <Button type="submit" variant="ghost">{tr("Search")}</Button>
        <span className="ml-auto text-xs text-muted num">{tr("{0} entries · page {1} of {2}", total, page, Math.max(1, Math.ceil(total / PAGE)))}</span>
        <Button small variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>{tr("Newer")}</Button><Button small variant="ghost" disabled={page * PAGE >= total} onClick={() => setPage(page + 1)}>{tr("Older")}</Button>
      </form>
      <ErrorBox msg={list.error || rowErr} />
      <Card><Table head={[t("acc.number"), t("common.date"), t("acc.memo"), t("common.status"), t("common.actions")]} empty={!list.loading && !list.data?.length ? t("common.none") : ""}>
        {list.data?.map((j: any) => (<Fragment key={j.id}>
          <tr className="hover:bg-surface2/60 cursor-pointer" onClick={() => setExpanded(expanded === j.id ? null : j.id)}>
            <Td className="num font-medium">{j.number || "—"}</Td><Td className="num">{fmtDate(j.date)}</Td><Td className="max-w-xs truncate">{tr(j.memo)}</Td>
            <Td><Badge tone={STATUS_TONE[j.status]}>{pretty(j.status)}</Badge></Td>
            <Td><div className="flex gap-1.5" onClick={(e) => e.stopPropagation()}>
              <Button small variant="ghost" onClick={() => setView(j)}>{tr("Open")}</Button>
              {editable(j) && <Button small variant="ghost" onClick={() => startEdit(j)}>{tr("Edit")}</Button>}
              {j.status === "draft" && <><Button small onClick={() => act(j.id, "post")}>{t("acc.post")}</Button>
                <Button small variant="danger" onClick={() => del(j.id)}><Trash2 size={13} /></Button></>}
              {j.status === "posted" && <Button small variant="ghost" onClick={() => act(j.id, "reverse")}>{t("acc.reverse")}</Button>}</div></Td></tr>
          {expanded === j.id && <tr><td colSpan={5} className="bg-surface2/50 px-6 py-3"><table className="w-full text-xs">
            <tbody>{j.lines.map((l: any) => <tr key={l.id}><td className="py-1">{aname(l.account)}</td><td className="text-muted">{tr(l.description)}</td>
              <td className="text-right num w-32">{Number(l.debit) ? money(l.debit) : ""}</td><td className="text-right num w-32">{Number(l.credit) ? money(l.credit) : ""}</td></tr>)}</tbody></table></td></tr>}
        </Fragment>))}
      </Table></Card>
      {view && <DocOpen title={tr("Journal {0}", view.number || tr("(draft)"))} onClose={() => setView(null)} docs={{ target: "accounting.JournalEntry", id: view.id }}
        onEdit={editable(view) ? () => startEdit(view) : undefined} editHint={editable(view) ? undefined : view.status === "posted" ? tr("Only a draft journal that was typed by hand can be edited. A posted journal can only be reversed.") : tr("This journal was created by a document. Change the document instead.")}
        fields={[[tr("Date"), fmtDate(view.date)], [tr("Status"), <Badge tone={STATUS_TONE[view.status]}>{pretty(view.status)}</Badge>], [tr("Note"), tr(view.memo)],
          [tr("Created by"), view.source_type && view.source_type !== "manual" ? pretty(String(view.source_type).split(".").pop() || "") : tr("Typed by hand")], [tr("Posting rule"), view.rule_id ? `#${view.rule_id}` : ""], [tr("Reverses"), view.reversal_of ? `#${view.reversal_of}` : ""]]}
        linesHead={[tr("Account"), tr("Description"), tr("Debit"), tr("Credit")]}
        lines={view.lines.map((l: any) => [String(aname(l.account)), tr(l.description) || "—", Number(l.debit) ? money(l.debit) : "", Number(l.credit) ? money(l.credit) : ""])}
        totals={[[tr("Debit"), money(view.lines.reduce((a: number, l: any) => a + Number(l.debit || 0), 0))], [tr("Credit"), money(view.lines.reduce((a: number, l: any) => a + Number(l.credit || 0), 0))]]} />}
      {open && <Modal wide title={editId ? tr("Edit journal") : t("acc.newjournal")} onClose={close}>
        <form onSubmit={save} className="space-y-3">
          <div className="grid grid-cols-3 gap-3"><Input label={t("common.date")} type="date" value={date} onChange={(e: any) => setDate(e.target.value)} required />
            <div className="col-span-2"><Input label={t("acc.memo")} value={memo} onChange={(e: any) => setMemo(e.target.value)} /></div></div>
          <div className="space-y-2">{lines.map((l, i) => (
            <div key={i} className="grid grid-cols-12 gap-2 items-end max-sm:rounded-xl max-sm:border max-sm:border-line max-sm:p-2">
              <div className="col-span-12 sm:col-span-5"><Select label={<span className={i ? "sm:hidden" : ""}>{t("acc.account")}</span>} value={l.account} onChange={(e: any) => setL(i, "account", e.target.value)}>
                <option value="">—</option>{accts.data?.map((a: any) => <option key={a.id} value={a.id}>{tr(a.code)} {tr(a.name)}</option>)}</Select></div>
              <div className="col-span-6 sm:col-span-3"><Input label={<span className={i ? "sm:hidden" : ""}>{t("acc.debit")}</span>} type="number" step="0.01" min="0" value={l.debit} onChange={(e: any) => setL(i, "debit", e.target.value)} /></div>
              <div className="col-span-6 sm:col-span-3"><Input label={<span className={i ? "sm:hidden" : ""}>{t("acc.credit")}</span>} type="number" step="0.01" min="0" value={l.credit} onChange={(e: any) => setL(i, "credit", e.target.value)} /></div>
              <button type="button" aria-label={tr("Remove line")} disabled={lines.length <= 2} onClick={() => setLines(lines.filter((_, j) => j !== i))} className="col-span-12 sm:col-span-1 max-sm:justify-self-end p-2 text-muted hover:text-danger disabled:opacity-30"><Trash2 size={16} /></button>
            </div>))}</div>
          <div className="flex items-center justify-between text-sm"><Button small variant="ghost" onClick={() => setLines([...lines, blank()])}>{t("acc.addline")}</Button>
            <div className="flex items-center gap-4 num"><span>{t("acc.debit")}: <b>{money(td)}</b></span><span>{t("acc.credit")}: <b>{money(tc)}</b></span>
              <Badge tone={balanced ? "green" : "red"}>{balanced ? t("acc.balanced") : t("acc.unbalanced")}</Badge></div></div>
          <label className="flex items-center gap-2 text-sm text-muted"><input type="checkbox" checked={postNow} onChange={(e) => setPostNow(e.target.checked)} />{tr("Post immediately (posted journals can only be reversed)")}</label>
          <ErrorBox msg={err} />
          <div className="flex justify-end gap-2"><Button variant="ghost" onClick={close}>{t("common.cancel")}</Button><Button type="submit" disabled={!balanced}>{t("common.save")}</Button></div>
        </form></Modal>}
    </div>
  );
}
