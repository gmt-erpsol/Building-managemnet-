import { fetchAll } from "../api";
import { useApp } from "../auth";
import { Badge, Card, ErrorBox, PageHeader, Table, Td, pretty, useLoad } from "../ui";
import { tr } from "../i18n";

const TONE: any = { asset: "blue", liability: "amber", equity: "gray", revenue: "green", expense: "red" };
export default function Chart() {
  const { t } = useApp();
  const { data, error, loading } = useLoad(() => fetchAll("/accounting/accounts/"), []);
  return (<div><PageHeader title={t("nav.chart")} /><ErrorBox msg={error} />
    <Card><Table head={[t("common.code"), t("common.name"), t("acc.type"), t("common.status")]} empty={!loading && !data?.length ? t("common.none") : ""}>
      {data?.map((a: any) => (<tr key={a.id} className="hover:bg-surface2/60"><Td className="num font-medium">{tr(a.code)}</Td><Td>{tr(a.name)}</Td>
        <Td><Badge tone={TONE[a.type]}>{pretty(a.type)}</Badge></Td><Td>{a.is_active ? tr("Active") : tr("Inactive")}</Td></tr>))}</Table></Card></div>);
}
