import { useState } from "react";
import { api, fetchAll, money } from "../api";
import { useApp } from "../auth";
import { Button, Card, ErrorBox, FormModal, PageHeader, Table, Td, fmtDate, today, toast, useLoad, useBanks, bankField } from "../ui";
import { DocOpen } from "../DocOpen";
import { tr } from "../i18n";

/** Cash and bank receipts, payments, expenses and transfers that are not tenant, guest or supplier documents. The posting rule decides the entry. */
export default function CashEntries() {
  const banks = useBanks();
  const { t } = useApp();
  const [kind, setKind] = useState(""); const [view, setView] = useState<any>(null);
  const accts = useLoad(() => fetchAll("/accounting/accounts/"), []);
  const blds = useLoad(() => fetchAll("/buildings/"), []);
  const recent = useLoad(() => fetchAll("/accounting/journals/?ordering=-id&page_size=30"), []);
  const opts = (accts.data || []).filter((a: any) => a.is_active && a.is_postable).map((a: any) => [String(a.id), `${a.code} ${a.name}`] as [string, string]);
  const n = (v: any) => (v === "" || v === undefined ? undefined : Number(v));
  const KINDS: [string, string][] = [["receipt", t("cash.receipt")], ["payment", t("cash.payment")], ["expense", t("cash.expense")], ["transfer", t("cash.transfer")]];
  const fields = kind === "transfer"
    ? [{ k: "from_account", label: t("cash.from"), type: "select" as const, required: true, options: opts }, { k: "to_account", label: t("cash.to"), type: "select" as const, required: true, options: opts }]
    : [{ k: "account", label: kind === "receipt" ? t("cash.income") : t("cash.debit"), type: "select" as const, required: true, options: opts },
      { k: "method", label: t("stock.method"), type: "select" as const, def: "bank_transfer", options: [["bank_transfer", "Bank transfer"], ["cash", "Cash"], ["cheque", "Cheque"], ["telebirr", "Telebirr"], ["pos", "POS"], ["other", "Other"]] as [string, string][] }, bankField(banks),
      { k: "vat", label: t("cash.vat"), type: "checkbox" as const }, { k: "inclusive", label: t("cash.inclusive"), type: "checkbox" as const }];
  return (<div><PageHeader title={t("nav.cash")} />
    <ErrorBox msg={accts.error || recent.error} />
    <div className="flex flex-wrap gap-2 mb-4">{KINDS.map(([k, l]) => <Button key={k} onClick={() => setKind(k)}>{tr(l)}</Button>)}</div>
    <Card><Table head={[t("common.date"), tr("No."), t("common.description"), t("cash.rule"), ""]} empty={!recent.data?.length ? t("common.none") : ""}>
      {recent.data?.map((j: any) => <tr key={j.id}><Td>{fmtDate(j.date)}</Td><Td className="num">{tr(j.number)}</Td><Td>{tr(j.memo)}</Td><Td>{j.posting_trace?.rule?.name || "—"}</Td><Td><Button small variant="ghost" onClick={() => setView(j)}>{tr("Open")}</Button></Td></tr>)}</Table></Card>
    {view && <DocOpen title={tr("Journal {0}", view.number || "")} onClose={() => setView(null)} editHint={tr("A posted entry can only be reversed, from Accounting → Journals.")}
      fields={[[tr("Date"), fmtDate(view.date)], [tr("Description"), tr(view.memo)], [tr("Rule"), view.posting_trace?.rule?.name]]}
      linesHead={[tr("Account"), tr("Debit"), tr("Credit")]} lines={(view.lines || []).map((l: any) => [String((accts.data || []).find((a: any) => a.id === l.account)?.name || l.account), Number(l.debit) ? money(l.debit) : "", Number(l.credit) ? money(l.credit) : ""])} />}
    {kind && <FormModal title={KINDS.find(([k]) => k === kind)![1]} onClose={() => setKind("")} fields={[{ k: "amount", label: t("common.amount"), type: "number", step: "0.01", required: true }, ...fields,
      { k: "building", label: t("sites.building"), type: "select", options: (blds.data || []).map((b: any) => [String(b.id), b.name] as [string, string]) },
      { k: "memo", label: t("common.description"), required: true }, { k: "date", label: t("common.date"), type: "date", def: today() }]}
      onSubmit={async (v) => { const r = await api("/accounting/transactions/", { method: "POST", body: { ...v, kind, amount: n(v.amount), building: n(v.building), account: n(v.account), from_account: n(v.from_account), to_account: n(v.to_account), vat: !!v.vat, inclusive: v.vat ? !!v.inclusive : undefined } }); toast(`${t("cash.posted")}: ${r.rule}`, "success"); recent.reload(); }} />}
  </div>);
}
