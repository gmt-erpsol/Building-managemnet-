import { Navigate, Route, Routes } from "react-router-dom";
import { useApp } from "./auth";
import Layout from "./Layout";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Buildings from "./pages/Buildings";
import Units from "./pages/Units";
import AccountingSetup from "./pages/AccountingSetup";
import Sites from "./pages/Sites";
import Requests from "./pages/Requests";
import Fnb from "./pages/Fnb";
import StockOps from "./pages/StockOps";
import ProjectCosting from "./pages/ProjectCosting";
import CashEntries from "./pages/CashEntries";
import Chart from "./pages/Chart";
import Journals from "./pages/Journals";
import Reports from "./pages/Reports";
import { Tenants, Leases } from "./pages/Leasing";
import { Invoices, Payments, Receivables } from "./pages/Billing";
import { FrontDesk, Reservations, Rooms, Housekeeping, Guests, HotelReports } from "./pages/Hotel";
import Settings from "./pages/Settings";
import { Meters, WorkOrders } from "./pages/Operations";
import Hr from "./pages/Hr";
import Portfolio from "./pages/Portfolio";
import { StockEntry } from "./pages/StockEntry";
import { HotelSetup } from "./pages/Settings";
import { ProjectPage, Projects } from "./pages/Projects";
import { Suppliers, Stores, PurchaseOrders, SupplierBills } from "./pages/Procurement";
import { Sms, Penalties, PortalAccounts } from "./pages/Communication";
import PortalApp from "./pages/PortalApp";
import Structure from "./pages/Structure";
import Users from "./pages/Users";
import Assets from "./pages/Assets";
import DepreciationSetup from "./pages/DepreciationSetup";
import Stacking from "./pages/Stacking";
import TenantDetail from "./pages/TenantDetail";
import SystemAdmin, { ApprovalsList, CompanyProfile, Companies } from "./pages/SystemAdmin";
import { PlatformHome, OwnAccount } from "./pages/Platform";
import { AppearanceEditor } from "./pages/Appearance";
import { PageHeader } from "./ui";
import HotelBoard from "./pages/HotelBoard";
import { tr } from "./i18n";

export default function App() {
  const { user, ready, t } = useApp();
  if (!ready) return <div className="h-full grid place-items-center text-muted">{t("common.loading")}</div>;
  if (!user) return <Routes><Route path="*" element={<Login />} /></Routes>;
  if (user.role === "tenant" || user.role === "hotel_guest") return <PortalApp />;
  if (user.is_platform_owner && !user.acting_company) return (          // platform owner, no company open: the platform console
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<PlatformHome />} />
        <Route path="companies" element={<><PageHeader title={tr("Companies")} /><Companies /></>} />
        <Route path="users" element={<Users />} />
        <Route path="appearance" element={<><PageHeader title={tr("Appearance")} /><AppearanceEditor /></>} />
        <Route path="account" element={<OwnAccount />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>);
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="account" element={<OwnAccount />} />
        {user.is_platform_owner && <Route path="companies" element={<><PageHeader title={tr("Companies")} /><Companies /></>} />}
        {user.is_platform_owner && <Route path="appearance" element={<><PageHeader title={tr("Appearance")} /><AppearanceEditor /></>} />}
        <Route path="structure" element={<Structure />} />
        <Route path="users" element={<Users />} />
        <Route path="admin" element={<SystemAdmin />} />
        <Route path="company" element={<><PageHeader title={tr("Company profile")} /><CompanyProfile /></>} />
        <Route path="approvals" element={<div><h1 className="text-xl md:text-2xl font-semibold mb-4">{tr("Approvals")}</h1><ApprovalsList /></div>} />
        <Route path="portfolio" element={<Portfolio />} />
        <Route path="stacking" element={<Stacking />} />
        <Route path="properties" element={<Navigate to="/structure" replace />} />
        <Route path="buildings" element={<Buildings />} />
        <Route path="units" element={<Units />} />
        <Route path="tenants" element={<Tenants />} />
        <Route path="tenants/:id" element={<TenantDetail />} />
        <Route path="leases" element={<Leases />} />
        <Route path="invoices" element={<Invoices />} />
        <Route path="payments" element={<Payments />} />
        <Route path="receivables" element={<Receivables />} />
        <Route path="hotel/frontdesk" element={<FrontDesk />} />
        <Route path="hotel/reservations" element={<Reservations />} />
        <Route path="hotel/rooms" element={<Rooms />} />
        <Route path="hotel/board" element={<HotelBoard />} />
        <Route path="hotel/housekeeping" element={<Housekeeping />} />
        <Route path="hotel/guests" element={<Guests />} />
        <Route path="hotel/setup" element={<><PageHeader title={tr("Hotel setup")} /><HotelSetup /></>} />
        <Route path="hotel/reports" element={<HotelReports />} />
        <Route path="utilities" element={<Meters />} />
        <Route path="hr" element={<Hr />} />
        <Route path="maintenance" element={<WorkOrders />} />
        <Route path="construction" element={<Projects />} />
        <Route path="construction/:id" element={<ProjectPage />} />
        <Route path="procurement/suppliers" element={<Suppliers />} />
        <Route path="procurement/stores" element={<Stores />} />
        <Route path="procurement/orders" element={<PurchaseOrders />} />
        <Route path="procurement/bills" element={<SupplierBills />} />
        <Route path="penalties" element={<Penalties />} />
        <Route path="sms" element={<Sms />} />
        <Route path="portal-accounts" element={<PortalAccounts />} />
        <Route path="settings" element={<Settings />} />
        <Route path="accounting/assets" element={<Assets />} />
        <Route path="accounting/depreciation-setup" element={<DepreciationSetup />} />
        <Route path="stock/entry" element={<StockEntry />} />
        <Route path="stock-operations" element={<StockOps />} />
        <Route path="construction-costing" element={<ProjectCosting />} />
        <Route path="accounting/cash" element={<CashEntries />} />
        <Route path="sites" element={<Sites />} />
        <Route path="requests" element={<Requests />} />
        <Route path="fnb" element={<Fnb />} />
        <Route path="accounting/setup" element={<AccountingSetup />} />
        <Route path="accounting/chart" element={<Chart />} />
        <Route path="accounting/journals" element={<Journals />} />
        <Route path="accounting/trial-balance" element={<Reports kind="trial" />} />
        <Route path="accounting/income-statement" element={<Reports kind="pl" />} />
        <Route path="accounting/balance-sheet" element={<Reports kind="bs" />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
