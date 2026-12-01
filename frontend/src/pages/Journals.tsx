import { FormEvent, Fragment, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { Badge, Button, Card, ErrorBox, Input, Modal, PageHeader, STATUS_TONE, Select, Table, Td, pretty, useLoad, fmtDate } from "../ui";

const blank = () => ({ account: "", debit: "", credit: "", description: "" });

export default function Journals() {
  const { t } = useApp();
  const list = useLoad(() => fetchAll("/accounting/journals/"), []);
  const accts = useLoad(() => fetchAll("/accounting/accounts/"), []);
  const aname = (id: number) => { const a = accts.data?.find((x: any) => x.id === id); return a ? `${a.code} ${a.name}` : id; };
  const [open, setOpen] = useState(false); const [err, setErr] = useState(""); const [rowErr, setRowErr] = useState("");
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10)); const [memo, setMemo] = useState("");
  const [lines, setLines] = useState<any[]>([blank(), blank()]); const [postNow, setPostNow] = useState(true);
  const [expanded, setExpanded] = useState<number | null>(null);
  const td = lines.reduce((s, l) => s + Number(l.debit || 0), 0), tc = lines.reduce((s, l) => s + Number(l.credit || 0), 0);
  const balanced = Math.abs(td - tc) < 0.005 && td > 0;
  const setL = (i: number, k: string, v: string) => setLines(lines.map((l, j) => (j === i ? { ...l, [k]: v } : l)));

  const save = async (e: FormEvent) => {
    e.preventDefault(); setErr("");
    try {
      const body = { date, memo, lines: lines.filter((l) => l.account).map((l) => ({ account: Number(l.account), debit: l.debit || "0", credit: l.credit || "0", description: l.description })) };
      const j = await api("/accounting/journals/", { method: "POST", body });
      if (postNow) await api(`/accounting/journals/${j.id}/post/`, { method: "POST" });
      setOpen(false); setMemo(""); setLines([blank(), blank()]); list.reload();
    } catch (x: any) { setErr(x.message); list.reload(); }
  };
  const act = async (id: number, a: string) => {
    setRowErr("");
    try { await api(`/accounting/journals/${id}/${a}/`, { method: "POST", body: {} }); list.reload(); } catch (x: any) { setRowErr(x.message); }
  };
  const del = async (id: number) => { try { await api(`/accounting/journals/${id}/`, { method: "DELETE" }); list.reload(); } catch (x: any) { setRowErr(x.message); } };

  return (
    <div>
      <PageHeader title={t("nav.journals")}><Button onClick={() => setOpen(true)}><Plus size={16} />{t("acc.newjournal")}</Button></PageHeader>
      <ErrorBox msg={list.error || rowErr} />
      <Card><Table head={[t("acc.number"), t("common.date"), t("acc.memo"), t("common.status"), t("common.actions")]} empty={!list.loading && !list.data?.length ? t("common.none") : ""}>
        {list.data?.map((j: any) => (<Fragment key={j.id}>
          <tr className="hover:bg-surface2/60 cursor-pointer" onClick={() => setExpanded(expanded === j.id ? null : j.id)}>
            <Td className="num font-medium">{j.number || "—"}</Td><Td className="num">{fmtDate(j.date)}</Td><Td className="max-w-xs truncate">{j.memo}</Td>
            <Td><Badge tone={STATUS_TONE[j.status]}>{pretty(j.status)}</Badge></Td>
            <Td><div className="flex gap-1.5" onClick={(e) => e.stopPropagation()}>
              {j.status === "draft" && <><Button small onClick={() => act(j.id, "post")}>{t("acc.post")}</Button>
                <Button small variant="danger" onClick={() => del(j.id)}><Trash2 size={13} /></Button></>}
              {j.status === "posted" && <Button small variant="ghost" onClick={() => act(j.id, "reverse")}>{t("acc.reverse")}</Button>}</div></Td></tr>
          {expanded === j.id && <tr><td colSpan={5} className="bg-surface2/50 px-6 py-3"><table className="w-full text-xs">
            <tbody>{j.lines.map((l: any) => <tr key={l.id}><td className="py-1">{aname(l.account)}</td><td className="text-muted">{l.description}</td>
              <td className="text-right num w-32">{Number(l.debit) ? money(l.debit) : ""}</td><td className="text-right num w-32">{Number(l.credit) ? money(l.credit) : ""}</td></tr>)}</tbody></table></td></tr>}
        </Fragment>))}
      </Table></Card>
      {open && <Modal wide title={t("acc.newjournal")} onClose={() => setOpen(false)}>
        <form onSubmit={save} className="space-y-3">
          <div className="grid grid-cols-3 gap-3"><Input label={t("common.date")} type="date" value={date} onChange={(e: any) => setDate(e.target.value)} required />
            <div className="col-span-2"><Input label={t("acc.memo")} value={memo} onChange={(e: any) => setMemo(e.target.value)} /></div></div>
          <div className="space-y-2">{lines.map((l, i) => (
            <div key={i} className="grid grid-cols-12 gap-2 items-end">
              <div className="col-span-5"><Select label={i === 0 ? t("acc.account") : ""} value={l.account} onChange={(e: any) => setL(i, "account", e.target.value)}>
                <option value="">—</option>{accts.data?.map((a: any) => <option key={a.id} value={a.id}>{a.code} {a.name}</option>)}</Select></div>
              <div className="col-span-3"><Input label={i === 0 ? t("acc.debit") : ""} type="number" step="0.01" min="0" value={l.debit} onChange={(e: any) => setL(i, "debit", e.target.value)} /></div>
              <div className="col-span-3"><Input label={i === 0 ? t("acc.credit") : ""} type="number" step="0.01" min="0" value={l.credit} onChange={(e: any) => setL(i, "credit", e.target.value)} /></div>
              <button type="button" aria-label="Remove line" disabled={lines.length <= 2} onClick={() => setLines(lines.filter((_, j) => j !== i))} className="col-span-1 p-2 text-muted hover:text-danger disabled:opacity-30"><Trash2 size={16} /></button>
            </div>))}</div>
          <div className="flex items-center justify-between text-sm"><Button small variant="ghost" onClick={() => setLines([...lines, blank()])}>{t("acc.addline")}</Button>
            <div className="flex items-center gap-4 num"><span>{t("acc.debit")}: <b>{money(td)}</b></span><span>{t("acc.credit")}: <b>{money(tc)}</b></span>
              <Badge tone={balanced ? "green" : "red"}>{balanced ? t("acc.balanced") : t("acc.unbalanced")}</Badge></div></div>
          <label className="flex items-center gap-2 text-sm text-muted"><input type="checkbox" checked={postNow} onChange={(e) => setPostNow(e.target.checked)} />Post immediately (posted journals can only be reversed)</label>
          <ErrorBox msg={err} />
          <div className="flex justify-end gap-2"><Button variant="ghost" onClick={() => setOpen(false)}>{t("common.cancel")}</Button><Button type="submit" disabled={!balanced}>{t("common.save")}</Button></div>
        </form></Modal>}
    </div>
  );
}
