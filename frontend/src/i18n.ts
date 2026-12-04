// Interface translations. English is the source of truth.
// am / om / ti / so are FIRST DRAFTS and must be reviewed by native speakers with accounting and
// property-management experience before customer delivery. Missing keys fall back to English.
export const LANGS = [
  { code: "en", label: "English" }, { code: "am", label: "አማርኛ" }, { code: "om", label: "Afaan Oromoo" },
  { code: "ti", label: "ትግርኛ" }, { code: "so", label: "Soomaali" },
];

const en: Record<string, string> = {
  "setup.currency": "Base currency (code)", "nav.company": "Company structure", "shell.allbuildings": "All buildings",
  "cash.debit": "Account debited",
  "cash.expense": "Expense",
  "cash.from": "From account",
  "cash.inclusive": "Amount includes tax",
  "cash.income": "Account credited (income or source)",
  "cash.payment": "Payment",
  "cash.posted": "Posted by rule",
  "cash.receipt": "Receipt",
  "cash.rule": "Rule applied",
  "cash.to": "To account",
  "cash.transfer": "Transfer between accounts",
  "cash.vat": "Charge / claim VAT",
  "common.active": "Active",
  "common.all": "All",
  "common.amount": "Amount",
  "common.description": "Description",
  "common.edit": "Edit",
  "common.reference": "Reference",
  "ui.saved": "Saved",
  "cost.actual": "Actual cost",
  "cost.allocate": "Allocate",
  "cost.assetTargets": "asset goes to",
  "cost.byBuilding": "Cost by building",
  "cost.byCategory": "Cost by category",
  "cost.byCode": "Cost by cost code",
  "cost.byContractor": "Cost by contractor",
  "cost.byFloor": "Cost by floor",
  "cost.byPhase": "Cost by phase",
  "cost.capital": "Treatment",
  "cost.capitalize": "Capitalise to fixed assets",
  "cost.category": "Category",
  "cost.codeDefault": "Leave empty to use the cost code's category",
  "cost.committed": "Committed (open orders)",
  "cost.contractor": "Contractor / supplier",
  "cost.etc": "Estimate to complete",
  "cost.forecast": "Forecast final cost",
  "cost.life": "Life (months)",
  "cost.method": "Allocation method",
  "cost.original": "Original budget",
  "cost.project": "Project",
  "cost.record": "Record cost",
  "cost.remaining": "Remaining budget",
  "cost.retention": "Retention %",
  "cost.review": "Review for capitalisation",
  "cost.revised": "Revised budget",
  "cost.setEtc": "Set estimate to complete",
  "cost.settled": "Settlement",
  "cost.target": "Target",
  "cost.unallocated": "Not yet allocated to a building or floor",
  "cost.variance": "Budget variance",
  "nav.cash": "Cash & bank entries",
  "nav.costing": "Project costing",
  "nav.stockops": "Stock operations",
  "setup.capitalizable": "Capitalisable",
  "setup.category": "Category",
  "setup.ccHint": "Cost centres and departments you can attach to postings and rule conditions.",
  "setup.chartHint": "Your own chart of accounts. Accounts with postings cannot change type. Headers (not postable) group accounts for reports.",
  "setup.codesHint": "Cost codes form your work breakdown structure. A code decides the category and whether its costs are capital by default.",
  "setup.costCenters": "Cost centres",
  "setup.costCodes": "Cost codes",
  "setup.from": "From",
  "setup.group": "Group",
  "setup.viewMode": "View mode", "setup.listView": "List", "setup.treeView": "Tree", "setup.expandAll": "Expand all",
  "setup.collapseAll": "Collapse all", "setup.header": "Header", "setup.inactive": "Inactive",
  "setup.inclusive": "Price includes tax",
  "setup.lock": "Lock",
  "setup.methodHint": "Tip: add a key named method_<payment method> (for example method_telebirr) to send that payment method to its own account.",
  "setup.newKey": "New default account",
  "setup.newYear": "New fiscal year (with monthly periods)",
  "setup.open": "Open",
  "setup.parent": "Parent",
  "setup.period": "Period",
  "setup.periods": "Periods & locking",
  "setup.periodsHint": "A locked period or year accepts no new postings.",
  "setup.postable": "Postable",
  "setup.reportClass": "Reporting class",
  "setup.stepCc": "Cost centres created",
  "setup.stepCodes": "Construction cost codes created",
  "setup.stepTax": "Tax rates configured",
  "setup.tax": "Tax",
  "setup.taxHint": "Rates are data with effective dates. Verify them against current Ethiopian requirements before relying on them.",
  "setup.to": "To",
  "setup.unlock": "Unlock",
  "setup.wbs": "Parent cost code",
  "setup.withholding": "Withholding",
  "stock.adjust": "Adjust",
  "stock.advances": "Supplier advances",
  "stock.applied": "Applied",
  "stock.applyAdvance": "Apply to bill",
  "stock.balance": "Balance",
  "stock.bill": "Supplier bill",
  "stock.byWarehouse": "Stock by warehouse",
  "stock.counted": "Counted quantity",
  "stock.countedHint": "The quantity you found. The difference is posted.",
  "stock.from": "From warehouse",
  "stock.fromProject": "Returned from project",
  "stock.grn": "Goods receipt",
  "stock.issue": "Issue",
  "stock.items": "Items",
  "stock.landed": "Landed cost",
  "stock.method": "Method",
  "stock.newAdvance": "New supplier advance",
  "stock.onHand": "On hand",
  "stock.po": "Order",
  "stock.poReturn": "Return to supplier",
  "stock.project": "Project",
  "stock.purchases": "Purchases",
  "stock.purpose": "Used for",
  "stock.qty": "Quantity",
  "stock.reason": "Reason",
  "stock.received": "Received value",
  "stock.return": "Return",
  "stock.supplier": "Supplier",
  "stock.to": "To warehouse",
  "stock.transfer": "Transfer",
  "stock.unitCost": "Unit cost",
  "stock.unitCostHint": "Only needed for a surplus in an empty store",
  "stock.value": "Value",
  "stock.warehouse": "Warehouse",
  "stock.why": "Reason",
  "stock.writeoff": "Write off",
  "nav.sites": "Warehouses & outlets", "sites.title": "Warehouses & outlets", "sites.warehouses": "Warehouses", "sites.outlets": "Outlets (cafe, restaurant…)", "sites.kind": "Kind", "sites.building": "Building", "sites.floor": "Floor",
  "nav.setup": "Accounting rules", "nav.admin": "System Administration", "nav.approvals": "Approvals",
  "setup.title": "Accounting Rules & Transaction Mapping",
  "setup.checklist": "Setup checklist",
  "setup.defaults": "Default accounts",
  "setup.rules": "Posting rules",
  "setup.settings": "Settings",
  "setup.history": "Change history",
  "setup.todo": "To do",
  "setup.accounts": "Accounts",
  "setup.activeRules": "Active rules",
  "setup.pendingRules": "Awaiting approval",
  "setup.openPeriods": "Open periods",
  "setup.stepChart": "Chart of accounts created",
  "setup.stepYear": "Fiscal year and periods created",
  "setup.stepDefaults": "All default accounts assigned",
  "setup.stepRules": "Posting rules active and valid",
  "setup.stepTin": "Company TIN entered",
  "setup.missing": "Missing default accounts",
  "setup.fix": "Fix",
  "setup.defaultsHint": "Changing a default account affects future postings only. Posted entries are never rewritten, and every change is logged.",
  "setup.key": "Purpose",
  "setup.account": "Account",
  "setup.event": "Transaction type",
  "setup.newRule": "New rule",
  "setup.conditions": "Conditions",
  "setup.effective": "Effective",
  "setup.view": "View / test",
  "setup.submit": "Submit",
  "setup.approve": "Approve",
  "setup.reject": "Reject",
  "setup.newVersion": "New version",
  "setup.retire": "Retire",
  "setup.side": "Side",
  "setup.role": "Amount",
  "setup.fromTransaction": "Account supplied by the transaction",
  "setup.simAmount": "Test amount",
  "setup.simulate": "Preview posting",
  "setup.simNote": "Preview only. Nothing was posted.",
  "setup.priority": "Priority",
  "setup.conditionsHint": "Leave conditions empty for a general rule. More specific rules win; then higher priority. Use numeric ids for building, floor, unit, warehouse, project, cost centre.",
  "setup.addLine": "Add line",
  "setup.fixedAccount": "Fixed account",
  "setup.draftNote": "A new rule starts as a draft. Submit it, then a different authorised person approves it.",
  "setup.valuation": "Inventory valuation",
  "setup.fifoNote": "applies to stock movements from now on",
  "setup.reqApproval": "Rules need approval by a second person",
  "setup.reqReview": "Capitalisation needs a review first",
  "setup.assetLife": "Default asset life (months)",
  "setup.pricesIncl": "Prices include tax",
  "setup.who": "By",
  "setup.what": "What",
  "setup.target": "Item",
  "setup.change": "Change",
  "app.name": "Triple Vox", "app.tagline": "Property & Hospitality ERP",
  "nav.dashboard": "Dashboard", "nav.stacking": "Stacking plan", "nav.hotelboard": "Hotel Board", "nav.property": "Property", "nav.properties": "Properties",
  "nav.buildings": "Buildings & Floors", "nav.units": "Units", "nav.accounting": "Accounting",
  "nav.chart": "Chart of Accounts", "nav.journals": "Journals", "nav.trial": "Trial Balance",
  "nav.pl": "Income Statement", "nav.bs": "Balance Sheet", "nav.search": "Search menu…",
  "nav.leasing": "Leasing", "nav.tenants": "Tenants", "nav.leases": "Leases", "nav.billing": "Billing", "nav.invoices": "Invoices",
  "nav.payments": "Payments", "nav.receivables": "Receivables", "nav.hotel": "Hotel", "nav.frontdesk": "Front Desk",
  "nav.reservations": "Reservations", "nav.rooms": "Rooms", "nav.housekeeping": "Housekeeping", "nav.guests": "Guests",
  "nav.hotelreports": "Hotel Reports", "nav.operations": "Operations", "nav.assets": "Fixed Assets", "nav.structure": "Structure (Property → Units)", "nav.users": "Users & Roles", "nav.utilities": "Utilities & Service Charges", "nav.workorders": "Maintenance", "nav.projects": "Construction", "nav.procurement": "Procurement", "nav.suppliers": "Suppliers", "nav.stores": "Stores & Stock", "nav.orders": "Purchase Orders", "nav.bills": "Supplier Bills", "nav.communication": "Communication & Control", "nav.penalties": "Late Penalties", "nav.sms": "SMS", "nav.portals": "Portal Logins", "nav.system": "System", "nav.settings": "Settings",
  "common.add": "Add", "common.save": "Save", "common.cancel": "Cancel", "common.logout": "Sign out",
  "common.loading": "Loading…", "common.status": "Status", "common.name": "Name", "common.code": "Code",
  "common.language": "Language", "common.theme": "Theme", "common.actions": "Actions", "common.date": "Date",
  "common.total": "Total", "common.none": "Nothing here yet.", "common.export": "Export CSV",
  "theme.blue_dark": "Blue Dark", "theme.white_light": "White Light", "theme.system": "Follow System",
  "auth.title": "Sign in to your workspace", "auth.username": "Username", "auth.password": "Password",
  "auth.signin": "Sign in", "auth.failed": "Invalid username or password.",
  "dash.portfolio": "Portfolio", "dash.title": "Executive Dashboard", "dash.units": "Total units", "dash.occupancy": "Occupancy",
  "dash.vacant": "Vacant units", "dash.revenue": "Revenue (YTD)", "dash.expenses": "Expenses (YTD)",
  "dash.net": "Net income (YTD)", "dash.cash": "Cash & bank", "dash.trend": "Revenue vs expenses by month",
  "dash.unitstatus": "Units by status", "dash.usage": "Floors by usage", "dash.recent": "Recent journals",
  "dash.properties": "Properties", "dash.buildings": "Buildings", "dash.floors": "Floors",
  "prop.new": "New property", "prop.kind": "Type", "prop.city": "City", "prop.address": "Address",
  "bld.new": "New building", "bld.select": "Select a building to see its stacking plan",
  "bld.newfloor": "Add floor", "bld.reclassify": "Reclassify", "bld.reason": "Reason for change",
  "bld.usage": "Usage", "bld.level": "Level", "bld.stacking": "Stacking plan",
  "unit.new": "New unit", "unit.area": "Area (m²)", "unit.rate": "Rate / m²", "unit.type": "Type", "unit.floor": "Floor",
  "acc.account": "Account", "acc.type": "Type", "acc.debit": "Debit", "acc.credit": "Credit",
  "acc.newjournal": "New journal", "acc.memo": "Memo", "acc.post": "Post", "acc.reverse": "Reverse",
  "acc.balanced": "Balanced", "acc.unbalanced": "Not balanced", "acc.revenue": "Revenue", "acc.expenses": "Expenses",
  "acc.netincome": "Net income", "acc.assets": "Assets", "acc.liabilities": "Liabilities", "acc.equity": "Equity",
  "acc.asof": "As of", "acc.from": "From", "acc.to": "To", "acc.number": "Number", "acc.addline": "Add line",
};

const am: Record<string, string> = {
  "nav.dashboard": "ዳሽቦርድ", "nav.property": "ንብረት", "nav.properties": "ንብረቶች", "nav.buildings": "ሕንፃዎችና ወለሎች",
  "nav.units": "ክፍሎች", "nav.accounting": "ሂሳብ አያያዝ", "nav.chart": "የሂሳብ ሰንጠረዥ", "nav.journals": "የመዝገብ ግቤቶች",
  "nav.trial": "የሙከራ ሚዛን", "nav.pl": "የትርፍና ኪሳራ መግለጫ", "nav.bs": "የሒሳብ ሚዛን መግለጫ", "nav.search": "ምናሌ ፈልግ…",
  "common.add": "ጨምር", "common.save": "አስቀምጥ", "common.cancel": "ሰርዝ", "common.logout": "ውጣ",
  "common.loading": "በመጫን ላይ…", "common.status": "ሁኔታ", "common.name": "ስም", "common.code": "ኮድ",
  "common.language": "ቋንቋ", "common.theme": "ገጽታ", "common.actions": "ድርጊቶች", "common.date": "ቀን", "common.total": "ጠቅላላ",
  "theme.blue_dark": "ሰማያዊ ጨለማ", "theme.white_light": "ነጭ ብሩህ", "theme.system": "የሲስተም",
  "auth.title": "ወደ የሥራ ቦታዎ ይግቡ", "auth.username": "የተጠቃሚ ስም", "auth.password": "የይለፍ ቃል", "auth.signin": "ግባ",
  "dash.portfolio": "Portfolio", "dash.title": "የአስተዳደር ዳሽቦርድ", "dash.units": "ጠቅላላ ክፍሎች", "dash.occupancy": "የነዋሪነት መጠን", "dash.vacant": "ክፍት ክፍሎች",
  "dash.revenue": "ገቢ (እስከ አሁን)", "dash.expenses": "ወጪ (እስከ አሁን)", "dash.net": "የተጣራ ገቢ", "dash.cash": "ጥሬ ገንዘብና ባንክ",
  "dash.recent": "የቅርብ ጊዜ ግቤቶች", "acc.debit": "ዴቢት", "acc.credit": "ክሬዲት", "acc.revenue": "ገቢ", "acc.expenses": "ወጪ",
  "acc.assets": "ንብረቶች", "acc.liabilities": "ዕዳዎች", "acc.equity": "ካፒታል", "unit.area": "ስፋት (ሜ²)",
};
const om: Record<string, string> = {
  "nav.dashboard": "Daashboordii", "nav.property": "Qabeenya", "nav.properties": "Qabeenyawwan", "nav.buildings": "Ijaarsaa fi Sadarkaalee",
  "nav.units": "Kutaalee", "nav.accounting": "Herrega", "nav.chart": "Tarreeffama Herregaa", "nav.journals": "Galmeewwan",
  "nav.trial": "Madaallii Yaalii", "nav.pl": "Gabaasa Bu'aa fi Kasaaraa", "nav.bs": "Gabaasa Madaallii", "nav.search": "Menu barbaadi…",
  "common.add": "Dabali", "common.save": "Olkaa'i", "common.cancel": "Haqi", "common.logout": "Ba'i",
  "common.loading": "Fe'amaa jira…", "common.status": "Haala", "common.name": "Maqaa", "common.code": "Koodii",
  "common.language": "Afaan", "common.theme": "Bifa", "common.actions": "Gochaalee", "common.date": "Guyyaa", "common.total": "Waliigala",
  "theme.blue_dark": "Cuquliisa Gurraacha", "theme.white_light": "Adii Ifaa", "theme.system": "Sirna hordofi",
  "auth.title": "Gara iddoo hojii keessanii seeni", "auth.username": "Maqaa fayyadamaa", "auth.password": "Jecha darbii", "auth.signin": "Seeni",
  "dash.portfolio": "Portfolio", "dash.title": "Daashboordii Hoggansaa", "dash.units": "Kutaalee waliigala", "dash.occupancy": "Hanga qabamee", "dash.vacant": "Kutaalee duwwaa",
  "dash.revenue": "Galii (hanga ammaa)", "dash.expenses": "Baasii (hanga ammaa)", "dash.net": "Galii qulqulluu", "dash.cash": "Maallaqa fi baankii",
  "dash.recent": "Galmeewwan haaraa", "acc.revenue": "Galii", "acc.expenses": "Baasii",
  "acc.assets": "Qabeenya", "unit.area": "Bal'ina (m²)",
};
const ti: Record<string, string> = {
  "nav.dashboard": "ዳሽቦርድ", "nav.property": "ንብረት", "nav.properties": "ንብረታት", "nav.buildings": "ህንጻታትን ደረጃታትን",
  "nav.units": "ክፍልታት", "nav.accounting": "ሕሳብ", "nav.chart": "ሰንጠረዥ ሕሳብ", "nav.journals": "መዝገብ ሕሳብ",
  "nav.trial": "ናይ ፈተና ሚዛን", "nav.pl": "መግለጺ ረብሓን ክሳራን", "nav.bs": "መግለጺ ሚዛን", "nav.search": "ምናሌ ድለይ…",
  "common.add": "ወስኽ", "common.save": "ኣቐምጥ", "common.cancel": "ሰርዝ", "common.logout": "ውጻእ",
  "common.loading": "ይጽዕን ኣሎ…", "common.status": "ኩነታት", "common.name": "ስም", "common.code": "ኮድ",
  "common.language": "ቋንቋ", "common.theme": "ቅርጺ", "common.actions": "ተግባራት", "common.date": "ዕለት", "common.total": "ጠቕላላ",
  "theme.blue_dark": "ሰማያዊ ጸልማት", "theme.white_light": "ጻዕዳ ብርሃን", "theme.system": "ናይ ሲስተም",
  "auth.title": "ናብ ቦታ ስራሕካ እተው", "auth.username": "ስም ተጠቃሚ", "auth.password": "ቃል ሕለፍ", "auth.signin": "እተው",
  "dash.portfolio": "Portfolio", "dash.title": "ናይ ኣመሓዳሪ ዳሽቦርድ", "dash.units": "ጠቕላላ ክፍልታት", "dash.occupancy": "መጠን ምክራይ", "dash.vacant": "ባዶ ክፍልታት",
  "dash.revenue": "ኣታዊ (ክሳብ ሕጂ)", "dash.expenses": "ወጻኢ (ክሳብ ሕጂ)", "dash.net": "ጽሩይ ኣታዊ", "dash.cash": "ገንዘብን ባንክን",
  "dash.recent": "ናይ ቀረባ እዋን መዝገባት", "acc.debit": "ዴቢት", "acc.credit": "ክረዲት", "acc.revenue": "ኣታዊ", "acc.expenses": "ወጻኢ",
  "acc.assets": "ንብረታት", "acc.liabilities": "ዕዳታት", "acc.equity": "ካፒታል", "unit.area": "ስፍሓት (ሜ²)",
};
const so: Record<string, string> = {
  "nav.dashboard": "Shaashadda Guud", "nav.property": "Hanti", "nav.properties": "Hantida", "nav.buildings": "Dhismayaal iyo Dabaqyo",
  "nav.units": "Qaybaha", "nav.accounting": "Xisaabaadka", "nav.chart": "Liiska Xisaabaadka", "nav.journals": "Diiwaannada",
  "nav.trial": "Miisaaniyadda Tijaabada", "nav.pl": "Warbixinta Faa'iidada iyo Khasaaraha", "nav.bs": "Warqadda Dheelitirka", "nav.search": "Raadi liiska…",
  "common.add": "Ku dar", "common.save": "Kaydi", "common.cancel": "Jooji", "common.logout": "Ka bax",
  "common.loading": "Waa la rarayaa…", "common.status": "Xaalad", "common.name": "Magac", "common.code": "Koodh",
  "common.language": "Luqad", "common.theme": "Muuqaal", "common.actions": "Ficillo", "common.date": "Taariikh", "common.total": "Wadarta",
  "theme.blue_dark": "Buluug Madow", "theme.white_light": "Cadaan Iftiin", "theme.system": "Raac nidaamka",
  "auth.title": "Ku gal goobtaada shaqada", "auth.username": "Magaca isticmaalaha", "auth.password": "Erayga sirta ah", "auth.signin": "Gal",
  "dash.portfolio": "Portfolio", "dash.title": "Shaashadda Maamulka", "dash.units": "Wadarta qaybaha", "dash.occupancy": "Heerka haynta", "dash.vacant": "Qaybaha banaan",
  "dash.revenue": "Dakhli (illaa hadda)", "dash.expenses": "Kharash (illaa hadda)", "dash.net": "Dakhliga saafiga ah", "dash.cash": "Lacag iyo bangi",
  "dash.recent": "Diiwaannada ugu dambeeyay", "acc.revenue": "Dakhli", "acc.expenses": "Kharash",
  "acc.assets": "Hanti", "acc.liabilities": "Dayn", "acc.equity": "Raasumaal", "unit.area": "Cabbirka (m²)",
};

import { extra } from "./i18n_extra";
Object.assign(en, extra("en")); Object.assign(am, extra("am")); Object.assign(om, extra("om")); Object.assign(ti, extra("ti")); Object.assign(so, extra("so"));

const DICT: Record<string, Record<string, string>> = { en, am, om, ti, so };

// ---------------------------------------------------------------------------------------------------------
// Sentence dictionary. The ENGLISH TEXT ITSELF is the key (with {0}, {1}… for the parts that change), so every
// screen can be translated without inventing key names: tr("Delete {0}?", name).
// One file per language in ./lang is loaded on demand; a missing entry falls back to English (never to a blank).
// ---------------------------------------------------------------------------------------------------------
type Dict = Record<string, string>;
const STR: Record<string, Dict> = {};
let CUR = "en";
const listeners = new Set<() => void>();
const norm = (s: string) => s.replace(/\s+/g, " ").trim();

export function currentLang() { return CUR; }
export function onLangLoaded(fn: () => void) { listeners.add(fn); return () => { listeners.delete(fn); }; }

/** Switch the active language and load its sentence file. Resolves when the texts are ready. */
export async function activateLang(lang: string) {
  CUR = lang;
  if (lang !== "en" && !STR[lang]) {
    try { STR[lang] = (await import(`./lang/${lang}.ts`)).default as Dict; } catch { STR[lang] = {}; }
    compiled.delete(lang); reverse.delete(lang);
  }
  if (CUR === lang) listeners.forEach((f) => f());
}

const fill = (s: string, args: any[]) => (args.length ? s.replace(/\{(\d+)\}/g, (m, i) => {
  const v = args[+i];
  if (v === undefined || v === null) return m;
  if (typeof v === "string" && CUR !== "en") return STR[CUR]?.[v] ?? v;         // parts such as a status word are translated too
  return String(v);
}) : s);

/** Translate English UI text. Extra arguments replace {0}, {1}… (their order may differ between languages). */
export function tr(s: any, ...args: any[]): any {
  if (typeof s !== "string" || !s) return s;
  const d = CUR === "en" ? null : STR[CUR];
  const hit = d && (d[s] ?? d[norm(s)] ?? (/^[a-z][a-z_ ]*$/.test(s) ? d[s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())] : undefined));   // "in_progress" finds "In progress"
  return fill(hit ?? s, args);
}

const reverse = new Map<string, Map<string, string>>();
/** The English source of a label that is already translated (used to recognise a button's meaning in any language). */
export function srcOf(s: string): string {
  if (CUR === "en" || !s) return s;
  let m = reverse.get(CUR);
  if (!m) { m = new Map(); for (const [k, v] of Object.entries(STR[CUR] || {})) if (!/\{\d+\}/.test(k) && !m.has(v)) m.set(v, k); reverse.set(CUR, m); }
  return m.get(s) ?? s;
}

type Tpl = { re: RegExp; out: string };
const compiled = new Map<string, Tpl[]>();
function templates(lang: string): Tpl[] {
  let c = compiled.get(lang);
  if (c) return c;
  c = [];
  const d = STR[lang] || {};
  for (const k of Object.keys(d)) {
    if (!/\{\d+\}/.test(k)) continue;
    const re = new RegExp("^" + k.replace(/[.*+?^$()|[\]\\]/g, "\\$&").replace(/\{\d+\}/g, "(.+?)") + "$", "s");
    c.push({ re, out: d[k] });
  }
  c.sort((a, b) => b.re.source.length - a.re.source.length);   // most specific first
  compiled.set(lang, c);
  return c;
}

/** Translate a message that arrives already built (server errors, exception text): exact sentence first, then sentence patterns with {0}. */
export function trMsg(msg: string): string {
  if (typeof msg !== "string" || !msg || CUR === "en") return msg;
  const d = STR[CUR] || {};
  const hit = d[msg] ?? d[norm(msg)];
  if (hit && !/\{\d+\}/.test(hit)) return hit;
  for (const t of templates(CUR)) {
    const m = t.re.exec(msg);
    if (m) return t.out.replace(/\{(\d+)\}/g, (_x, i) => { const a = m[+i + 1] ?? ""; return d[a] ?? a; });
  }
  return msg;
}

/** Old-style keys (t("nav.units")): the reviewed sentence dictionary wins, the older per-key drafts are the fallback, then English. */
export const translate = (lang: string, key: string) => {
  const en_ = en[key];
  if (lang !== "en" && en_ !== undefined) { const h = STR[lang]?.[en_]; if (h) return h; }
  return DICT[lang]?.[key] ?? en_ ?? key;
};
