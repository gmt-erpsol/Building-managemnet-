import { useState } from "react";
import { Download } from "lucide-react";
import { api, money } from "../api";
import { useApp } from "../auth";
import { isoLocal, Badge, Button, Card, ErrorBox, PageHeader, Table, Td, ExportButtons, downloadCsv, useLoad } from "../ui";
import { tr } from "../i18n";

const today = isoLocal(new Date());
const jan1 = today.slice(0, 4) + "-01-01";

export default function Reports({ kind }: { kind: "trial" | "pl" | "bs" }) {
  const { t } = useApp();
  const [asOf, setAsOf] = useState(today); const [from, setFrom] = useState(jan1); const [to, setTo] = useState(today);
  const url = kind === "trial" ? `/accounting/reports/trial-balance/?as_of=${asOf}` : kind === "bs"
    ? `/accounting/reports/balance-sheet/?as_of=${asOf}` : `/accounting/reports/income-statement/?start=${from}&end=${to}`;
  const { data: d, error, loading } = useLoad(() => api(url), [url]);
  const title = t(kind === "trial" ? "nav.trial" : kind === "pl" ? "nav.pl" : "nav.bs");
  const dateInput = (v: string, set: (s: string) => void, label: string) => (
    <label className="text-sm flex items-center gap-2 text-muted">{tr(label)}<input type="date" value={v} onChange={(e) => set(e.target.value)}
      className="rounded-lg bg-surface2 border border-line px-2 py-1.5 text-sm text-fg" /></label>);

  const section = (name: string, rows: any[], total: any) => (<>
    <tr className="bg-surface2/60"><Td className="font-semibold" colSpan={2}>{tr(name)}</Td><Td right className="font-semibold">{money(total)}</Td></tr>
    {rows.map((r: any) => <tr key={r.code}><Td className="num text-muted">{tr(r.code)}</Td><Td>{tr(r.name)}</Td><Td right>{money(r.amount)}</Td></tr>)}</>);

  const exportCsv = () => {
    if (!d) return;
    if (kind === "trial") downloadCsv("trial-balance.csv", [["Code", "Account", "Debit", "Credit"], ...d.rows.map((r: any) => [r.code, r.name, r.debit, r.credit]), ["", "Total", d.total_debit, d.total_credit]]);
    if (kind === "pl") downloadCsv("income-statement.csv", [["Code", "Account", "Amount"], ...d.revenue.map((r: any) => [r.code, r.name, r.amount]), ["", "Total revenue", d.total_revenue], ...d.expenses.map((r: any) => [r.code, r.name, r.amount]), ["", "Total expenses", d.total_expenses], ["", "Net income", d.net_income]]);
    if (kind === "bs") downloadCsv("balance-sheet.csv", [["Code", "Account", "Amount"], ...d.assets.map((r: any) => [r.code, r.name, r.amount]), ["", "Total assets", d.total_assets], ...d.liabilities.map((r: any) => [r.code, r.name, r.amount]), ...d.equity.map((r: any) => [r.code, r.name, r.amount]), ["", "Current earnings", d.current_earnings], ["", "Total liabilities + equity", Number(d.total_liabilities) + Number(d.total_equity)]]);
  };

  return (
    <div>
      <PageHeader title={tr(title)}>
        {kind === "pl" ? <>{dateInput(from, setFrom, t("acc.from"))}{dateInput(to, setTo, t("acc.to"))}</> : dateInput(asOf, setAsOf, t("acc.asof"))}
        <Button variant="ghost" onClick={exportCsv}><Download size={16} />{tr("CSV")}</Button>
        <ExportButtons kind={kind === "trial" ? "trial-balance" : kind === "pl" ? "income-statement" : "balance-sheet"} params={kind === "pl" ? { start: from, end: to } : { as_of: asOf }} />
      </PageHeader>
      <ErrorBox msg={error} />
      {loading && <p className="text-muted">{t("common.loading")}</p>}
      {d && !loading && (<Card className="p-2">
        {kind === "trial" && (<><Table head={[t("common.code"), t("common.name"), t("acc.debit"), t("acc.credit")]} empty={!d.rows.length ? t("common.none") : ""}>
          {d.rows.map((r: any) => <tr key={r.account_id}><Td className="num text-muted">{tr(r.code)}</Td><Td>{tr(r.name)}</Td><Td right>{Number(r.debit) ? money(r.debit) : ""}</Td><Td right>{Number(r.credit) ? money(r.credit) : ""}</Td></tr>)}
          <tr className="font-semibold bg-surface2/60"><Td colSpan={2}>{t("common.total")}</Td><Td right>{money(d.total_debit)}</Td><Td right>{money(d.total_credit)}</Td></tr></Table>
          <div className="p-3"><Badge tone={d.balanced ? "green" : "red"}>{d.balanced ? t("acc.balanced") : t("acc.unbalanced")}</Badge></div></>)}
        {kind === "pl" && (<Table head={[t("common.code"), t("common.name"), ""]}>
          {section(t("acc.revenue"), d.revenue, d.total_revenue)}{section(t("acc.expenses"), d.expenses, d.total_expenses)}
          <tr className="font-semibold"><Td colSpan={2}>{t("acc.netincome")}</Td><Td right className={Number(d.net_income) >= 0 ? "text-success" : "text-danger"}>{money(d.net_income)}</Td></tr></Table>)}
        {kind === "bs" && (<><Table head={[t("common.code"), t("common.name"), ""]}>
          {section(t("acc.assets"), d.assets, d.total_assets)}{section(t("acc.liabilities"), d.liabilities, d.total_liabilities)}
          {section(t("acc.equity"), [...d.equity, { code: "—", name: "Current earnings", amount: d.current_earnings }], d.total_equity)}</Table>
          <div className="p-3"><Badge tone={d.balanced ? "green" : "red"}>{d.balanced ? tr("Assets = Liabilities + Equity") : tr("Out of balance")}</Badge></div></>)}
      </Card>)}
    </div>
  );
}
