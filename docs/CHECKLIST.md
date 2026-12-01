# Completion checklist (honest status)

Legend: [x] implemented + automated tests, [~] partial, [ ] not started

## Phase 1 - Foundation
- [x] Django/DRF project, JWT auth, OpenAPI docs (/api/docs/)
- [x] Organizations, users, 22 roles, role-based write permissions
- [x] Server-side module licensing (disabled/expired modules blocked at API)
- [x] Append-only audit log (create/update/delete, journal post/reverse, floor reclassify)
- [x] Per-user language + theme preference stored server-side
- [~] Organization isolation in API layer (tested); [ ] PostgreSQL row-level security (defence in depth)
- [ ] 2FA, rate limiting beyond DRF throttles, encrypted secrets store
- [ ] Docker/Compose/Nginx (Docker not installed on dev machine yet)

## Phase 2 - Property
- [x] Property/Building/Floor/Zone/Unit, mixed-use floors, unit statuses
- [x] Floor reclassification workflow (blocked while units committed), history
- [x] Stacking-plan data endpoint
- [ ] Photos, documents, valuations, ownership records, floor-plan editor UI

## Phase 5 - Accounting (engine first)
- [x] Chart of accounts + configurable account mappings
- [x] Journals: balanced-only, immutable once posted, reversals, idempotency keys, sequential numbers
- [x] Fiscal years/periods, period locking
- [x] Trial balance, income statement, balance sheet (from ledger only)
- [x] Deposits modelled as liabilities (tested)
- [~] Tax rate table (configurable, effective-dated) - calculation engine not yet written
- [ ] AR/AP subledgers, bank reconciliation, cash flow, cost-center reports UI, period-close workflow

## Batch 2 - Visible app
- [x] React + TypeScript + Tailwind frontend (Vite), JWT login, protected routes
- [x] Blue Dark and White Light themes (separately designed), Follow System, saved per user on the server
- [x] Language switcher: en complete; am/om/ti/so are DRAFT translations covering navigation, dashboard, auth, accounting
      headings only - native review required; untranslated keys fall back to English
- [x] Dashboard from live data (/dashboard/summary/), stacking plan, units, journals editor, ledger reports, CSV export
- [~] Responsive layout (sidebar drawer on mobile) - not yet tested on real devices
- [ ] Excel/PDF exports, accessibility audit, remaining screens

## Batch 3 - Leasing, billing, hotel (written, tests included - run `scripts/update.sh` to verify)
- [x] Tenants with approval workflow; unique TIN per organization
- [x] Leases: draft -> active -> terminated/expired; overlap prevention; rent schedule generated on activation
      (monthly/quarterly/annual, % escalation every N months, rent-free months, pro-rated final period)
- [x] Renewals (draft starting the day after the old lease ends), termination with reason, expiry job
- [x] Billing run (idempotent), invoices posted to the ledger, configurable tax (no hard-coded rate)
- [x] Receipts with unique numbers, oldest-first allocation, overpayment credit, duplicate-reference rejection
- [x] Security deposits as liabilities; settlement split into refund / arrears / kept deduction
- [x] Credit notes, tenant statements, receivable aging (current, 1-30, 31-60, 61-90, 90+)
- [x] Hotel: hotels, room types, rooms, guests, reservations (no double booking, no overbooking by type)
- [x] Front desk: check-in (ready room only), room transfer, folio charges, payments, deposits, check-out (balance enforced)
- [x] Night audit (idempotent) posting room revenue + tax to the ledger; no-show marking
- [x] Housekeeping tasks (dirty -> cleaning -> available), room map
- [x] Hotel KPIs: occupancy, ADR, RevPAR, by room type, by source, cancellation/no-show rates
- [x] Dashboard extended (leasing, receivables, hotel); narrower sidebar and tighter UI
- [x] Daily job (`manage.py run_daily` / celery task): expire leases, bill due periods
- [~] Everything above was written without being able to run it on the authoring side: the test-suite output on
      your machine is the proof. Failures are expected to be small and are fixed from the pasted output.

## Batch 4 - Operations, procurement, control (written, tests included - run `scripts/update.sh batch4.tar.gz` to verify)
- [x] Utilities: meters, readings (must increase), tenant recovery charges billed on invoices, service-charge pools split by area/equal with exact-sum rounding
- [x] Maintenance: work orders (open -> assigned -> in progress -> completed -> closed), costs posted to the ledger, optional tenant re-billing, preventive schedules
- [x] Construction / vertical expansion: projects, budget control, costs (paid / payable / retention), progress log, capitalization, hand-over of new floor + units
- [x] Procurement & stores: suppliers, stock items (weighted-average cost), purchase orders with separation-of-duties approval, goods receipts, supplier bills (cannot exceed received value), payments, payables aging, stock issue, stock valuation equal to the ledger
- [x] Late-payment penalties: configurable policy (no default), idempotent per invoice per period, cap, waive via credit note
- [x] SMS: recorded messages + rent reminders through a MOCK provider only (nothing is delivered)
- [x] Tenant & guest portals: separate logins that see only their own invoices, statement, leases, maintenance requests / stays and bill
- [x] Demo data for all of the above (`seed_demo` -> `seed_demo_ops`)
- [~] Not run on the authoring side: your pytest output is the proof.

## Batch 5 - Administration, structure, stock entry, SMS gateway (written, tests included)
- [x] Users & Roles screen (company admin): create staff logins, assign roles, edit, disable/enable, reset password; last-admin and self-lock protections
- [x] Property -> Buildings -> Floors -> Units: Structure page (tree with + buttons at each level), cascading Property/Building/Floor filters on Units, property links
- [x] Stock entry: opening stock (finance) and count surplus, weighted average, posted to the ledger; movements list shows all stock in/out
- [x] SMS: generic HTTP gateway adapter configured through backend/.env (NOT tested against any real gateway), status banner, test SMS, failures recorded
- [x] Daily job now also assesses late penalties (if a policy exists), creates due preventive work orders and optionally sends rent reminders (SMS_AUTO_REMINDERS=1)
- [x] Dashboard cards for maintenance, construction and procurement
- [~] Not run on the authoring side: your pytest output is the proof.

## Batch 6 - Tax completeness and fixed assets (written, tests included)
- [x] Input VAT on supplier bills (direct, against a PO, against a construction project); PO cap applies to the goods part
- [x] Withholding tax on supplier payments (cash/bank paid net, tax kept as payable) and remittance to the tax authority; tax summary report
- [x] Fixed assets: register (opening / from a capitalized project), straight-line monthly depreciation, idempotent run, exact final month
- [~] Not run on the authoring side: your pytest output is the proof.

## Batch 7 - Tenant withholding, asset disposal, construction payments, exports, Ethiopian calendar (written, tests included)
- [x] Tax withheld by tenants: payment `withheld` field (rent only, must be below the amount); cash received = amount - withheld; the withheld part is held as prepaid tax (account 1150, created on first use); summary at `billing/tenant-withholding/`
- [x] Asset disposal: depreciation to the month before disposal, then removal of cost and accumulated depreciation, proceeds to cash/bank, gain (4950) or loss (5960); cannot dispose twice; disposed assets leave the register totals
- [x] Construction: pay contractors (`pay-cost`), release retention, revise budget (reason required, not below spent), cancel an empty project; budget cannot be changed through PATCH
- [x] Excel (.xlsx) and PDF export: trial balance, income statement, balance sheet, receivables aging, tenant statement, invoices, payables aging, stock valuation, asset register
- [x] Ethiopian calendar: display setting (Gregorian / Ethiopian / both) and a converter in Settings; conversion checked by a 50-year round trip
- [x] update.sh fixed (runs makemigrations for every app, so the assets tables are created)
- [~] Not run on the authoring side: your pytest output is the proof.

## Batch 9 - UI transformation + planning features (written, NOT built/run/screenshotted; see docs/UI_REPORT.md)
- [x] Atmosphere with skyline + parallax; premium login; glass shell; header (breadcrumbs, palette, property scope, Create, notifications, theme, profile)
- [x] Dashboard v2 on real data (`dashboard/insights/`): filters, collection rate, billed vs collected, revenue/occupancy by property, expense mix, approvals, tasks, milestones, reservations
- [x] Building explorer (isometric stack + unit map + tenant/lease/balance); Hotel Board (rooms, calendar, housekeeping, analytics); construction command centre + Gantt + milestones
- [x] Table system on every table (sort, filter, pages, columns, selection, CSV); tenant detail page; draft translations for new text
- [x] Backend: WorkPackage, Milestone, timeline, notifications, insights; fixed stale-project bug in asset registration (batch 6 test)
- [ ] Not built: bespoke layouts for the other modules, detail pages except tenants, column resizing/virtualisation, bulk business actions, native-reviewed translations, screenshots/measurements

## Known limits (stated honestly)
- PDF uses a built-in Latin font: Amharic/Tigrigna text does not print in PDF (use Excel).
- The Ethiopian calendar is display only: date boxes, exports and accounting periods stay Gregorian.
- Construction costs payable directly (not through a supplier bill) are not in the payables aging report; supplier-bill costs are paid under Supplier Bills.

## Still NOT built (be honest with clients)
Bank reconciliation, PostgreSQL row-level security, 2FA, Docker/Nginx, backups/restore tooling, human-reviewed Amharic / Oromo / Tigrigna / Somali
translations, automated browser (E2E) tests. A real SMS gateway still needs the provider's documentation and credentials.
SQLite does not enforce row locks: concurrency behaviour must be tested on PostgreSQL before go-live.

## Batch 10 (v0.10) — configurable accounting
- [ ] pytest: tests/test_batch10_accounting.py (written, NOT yet executed) and the 181 earlier tests
- [ ] npm run build (new pages: AccountingSetup, Sites; Structure/Buildings no longer ask for a property)
- [ ] Walk through Accounting → Accounting rules: checklist, default accounts, create/submit/approve a rule, preview posting
- [ ] Accountant review of default rules against Ethiopian requirements
- [ ] Not built: FIFO; UI for stock transfer/adjust/write-off, cost codes, allocation, project costing (API only)

## Batch 11 (v0.11) — written, NOT yet executed
- [x] Remaining postings through the rules engine (supplier bill/advance/return, advance rent, hotel discount, assets, general entries, COGS) — 45 events
- [x] Setup UI: chart, periods, cost centres, tax, cost codes, settings, history (AccountingSetup.tsx); StockOps, ProjectCosting, CashEntries, Sites
- [x] Company → building → floor in the UI; Properties page removed (hidden company-site table kept internally)
- [x] FIFO valuation (StockLayer)
- [ ] Run pytest / npm run build and fix failures
- [ ] Lease activation postings, FX, manufacturing, PO commitments, Ethiopian tax validation, translations, 2FA, Docker, RLS

## Batch 12 (v0.12) — written, NOT yet executed
- [x] System Administration page: overview, users (+custom roles), roles & permission levels per module, approval workflows (4 actions), approvals inbox, settings (footer, colours, idle timeout, password length, sidebar), audit trail viewer
- [x] Sidebar groups collapsed by default (company setting); configurable footer on every page and the login page
- [x] GitHub + team setup guide, improved setup.sh, .gitignore/.gitattributes, README
- [x] Client guide rewritten: 51 screens, ~300 field explanations, animated
- [ ] Run pytest / npm run build and fix failures
- [ ] Per-action permissions, workflows for more actions, 2FA, login lockout, audit export
