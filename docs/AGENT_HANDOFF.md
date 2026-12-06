# Triple Vox ERP: agent handoff

**Read this file first. Update it on every change (rules in section 1).**
Copy kept in `C:\Users\Dell\Downloads\TRIPLE-VOX-AGENT-HANDOFF.md` and in the repo at `docs/AGENT_HANDOFF.md`. The two must stay identical.

Last updated: batch 84 (2026-12-05).

---

## 1. Rules for every agent (non-negotiable)

1. **After every change to the app (code, config, translations, scripts) update, in the same turn:**
   1. this file: section 6 (what was built, newest first), section 8 (open items) and the "Last updated" line;
   2. **all four guides in `C:\Users\Dell\Downloads`**: `Triple-Vox-Client-Guide`, `Triple-Vox-Developer-Guide`, `Triple-Vox-GitHub-Team-Guide`, `Triple-Vox-Accounting-Setup-Guide`, each as **HTML and PDF** (add a dated section for the change; do not rewrite history);
   3. the tests for the change (`backend/tests/`) and the translations (section 5).
2. **Be honest about what ran.** If you could not run the tests, the migration or the build, say so in the reply and in the guide. Never write "tested" for something that was only read.
3. **The user dislikes being told to do things themselves.** Do the work. Ask only when a wrong guess is expensive. Give exact commands when the user must run something.
4. **Do several things in one go** when the user lists several tasks. Keep minimal back-and-forth.
5. Quality first: no half features. A feature has: backend rule, permission, UI, translation keys, test, guide text.
6. Do not delete or rewrite old guide sections. Do not change posted accounting entries after the fact; correct with reversing entries.
7. Never invent figures, legal rules or tax rates. Ethiopian payroll/VAT/withholding rules are settings, not hard-coded constants, and need a tax adviser to confirm.

## 2. What the app is

"Triple Vox Property & Hospitality ERP" by Triple Vox Engineering PLC. Multi-tenant (one database, many companies; each company = `Organization`). Modules: properties (buildings, floors, units), leasing, billing (invoices, receipts, credit notes, penalties), accounting (chart of accounts, posting rules engine, journals, periods, year-end, tax rates, reports), hotel (rooms, reservations, folios, night audit, housekeeping, outlets), construction (projects, packages, milestones, costs, retention), procurement and stock (suppliers, POs, GRN, bills, warehouses, stock layers), assets and depreciation, utilities, maintenance work orders, HR and payroll (Ethiopian PAYE, pension), SMS and communication, tenant and guest portals, approvals (maker-checker), documents and attachments, exports (Excel/PDF), system administration (users, roles, settings, platform owner).

Languages: English, Amharic (am), Afaan Oromoo (om), Tigrigna (ti), Somali (so). Translations are **first drafts and need native review**.

## 3. Stack and layout

* Backend: Django 6 + Django REST Framework, SQLite in dev, `backend/apps/<module>/` (models, services, views, serializers, urls). API prefix `/api/v1/`.
* Frontend: React 19 + TypeScript + Vite + Tailwind 4, `frontend/src/pages/*.tsx`, shared UI in `frontend/src/ui.tsx`, API client `frontend/src/api.ts`, i18n `frontend/src/i18n.ts` and `frontend/src/lang/<code>.ts`.
* Scripts: `scripts/setup.sh`, `dev.sh` (backend 8010, frontend 5173), `stop.sh`, `test.sh`, `update.sh`, `sync.sh`.
* The project lives in the user's **WSL** at `~/triple-vox-erp`. Agent tools in the cloud workspace usually **cannot reach it**; work happens in a copy and is delivered as a tarball (section 7).
* Tests: `backend/tests/` (pytest, fixtures in `backend/conftest.py`: `org`, `api` (company admin client), `hotel`, `mall`, ...). Helper `make_user(org, Role.X, "name")`, `client_for(user)`.

### Key design rules

* **Everything that posts money goes through the posting engine** `apps/accounting/rules.py`: `rules.post_event(org, "event.name", date, components, ctx=, dims=, ...)`. Rules map event roles to accounts (configurable under Accounting setup). Idempotency keys prevent double posting.
* **Bank account choice**: `rules.method_account(org, method)`: cash -> `cash`; other methods -> the bank account named in the `X-Bank-Account` header (`accounting/bankctx.py` middleware), else the `method_<name>` mapping, else the default `BankAccount`, else the `bank` mapping.
* **Permissions**: `OrgRolePermission` with `read_roles`, `write_roles`, `action_roles`; module read defaults in `apps/core/permissions.py` (`READ_DEFAULT`); company overrides in Roles and permissions; `useReadOnly` hides write buttons in the UI. Roles include COMPANY_ADMIN, MALL_MANAGER, PROPERTY_MANAGER, LEASING_OFFICER, HOTEL_MANAGER, RECEPTIONIST, RESERVATION_OFFICER, HOUSEKEEPING_*, ACCOUNTANT, FINANCE_MANAGER, CASHIER, STOREKEEPER, PROCUREMENT_OFFICER, HR_MANAGER, AUDITOR, TENANT, HOTEL_GUEST and more.
* **Errors the user sees** are `DomainError("English sentence")` (HTTP 400). The sentence is also a translation key.
* **Tenants/guests portal** (`apps/portals`): `PortalAccount`, staff-made logins with forced password change, per-stay guest logins created at check-in and disabled at check-out, printable slip with QR (`frontend/src/qr.ts`, own encoder).
* **Hotel**: `Reservation` (room optional until check-in), `Room.READY` (available/inspected), `Room.NOT_SELLABLE`, `night_audit` charges one room night per checked-in reservation, double-booking guard in `Reservation.save`.
* **HR**: `Employee`, `PayrollRun` (one per month **per HR unit**), `HrUnit` (separate HR per mall/hotel), `unit_scope()` limits what unit managers see.

## 4. Frontend patterns

* String-as-key i18n: `tr("English text {0}", arg)`. Keys are the English sentences. Field labels/hints inside `FormModal` are translated by the modal.
* `Table`, `Td`, `FormModal` (fields: `k,label,type,required,hint,def,options,optionsFor,showIf,disabled,addable`; props `initial,onSubmit,onValues,docs`), `Modal`, `act()`, `useLoad`, `fetchAll`, `api()`.
* `api()` moves a `bank_account` body key into the `X-Bank-Account` header. Use `useBanks()` + `bankField(banks)` on every payment form.
* There is no `node_modules` in the cloud workspace: `tsc` cannot run there. Use `node /home/claude/i18n/syntax.js frontend/src` (syntax only; it does **not** catch duplicate declarations or type errors). The user's `npm run build` is the real check.

## 5. Translation workflow

Dictionaries `frontend/src/lang/{am,om,ti,so}.ts` (about 2,800 keys each). To add keys:
1. collect new `tr("...")` literals and new `DomainError("...")` sentences missing from `am.ts`;
2. write them one per line to `i18n/chunks/in_NN.txt`, write `out_NN.txt` lines `N|am|om|ti|so` (keep `{0}` placeholders);
3. run `python3 build_lang.py` in the i18n folder; it must print `bad 0 missing 0`. Latest chunk: **46**.
(The i18n folder is in the cloud workspace; if it is gone, edit the four `lang/*.ts` files directly, same keys in all four.)

## 6. What has been built (newest first)

Batches are cumulative tarballs; the latest contains all earlier ones from batch 60.

* **Plans (no code, 6 Dec)**: Downloads\Jomi-Foods-BRD, Jomi-Foods-Execution-Plan-and-Questions, Triple-Vox-Plan-Requests-Portals-and-FnB (requests engine B1, portals B2, outlet operator/lease F&B annex B3, F&B core B4-B7). Next build order agreed in plan: B1 then B2.
* **Batch 96**: **Demo cafe/restaurant data** (`core/management/commands/seed_demo_fnb.py`: Lobby Cafe, Rooftop Restaurant, tenant coffee house with lease annex and declarations, recipes+stock, 10 days of shifts/orders, live kitchen order, sample requests; idempotent, demo companies only; hooked into `seed_demo` and `scripts/update.sh|setup.sh|dev.sh`). **Requests moved into the Operations nav group** (`Layout.tsx`). Demo requests cover every status/kind. Seed is split into guarded parts, auto-rebuilds a half-made run, `--redo`; dev 500s name the fault when DEBUG. Sidebar: compact by default, 'Large labels' toggle button in the user icon row (`tv_nav_roomy`). Sidebar made slimmer with a fade and gap above the user card (end of index.css, Layout.tsx). Sign-in is per browser tab (`api.ts` sessionStorage + `tv_seed_*` in localStorage for new tabs); portal forms restyled (`pf-form` in index.css). Tenant detail gained a Portal tab (create/print/reset/disable portal logins). `GET/POST fnb/sample-data/` + banner button loads demo data from the screen; kitchen demo has orders in several stages; translations chunk 47 (3,239). (The POS 500 was `no such table: fnb_fnborder`: apps fnb and reqs had no `migrations/__init__.py`, so makemigrations skipped them; fixed in batch 99. New migrations: fnb and reqs initial. ALWAYS add migrations/__init__.py to a new app.) Fixed stale prefetch in `reqs.services` (`_refresh` etc. now use fresh queries) and test helper `_cafe(code=...)`. No migrations, no new translations (Latest chunk 49). Tests `test_batch96.py`; batch94/95 failures from the user's run fixed, rerun pending.
* **Batch 95**: completes what batch 94 scoped out. **Portal files** (`portal/files/`, Attachment targets `reqs.Request` and `maintenance.WorkOrder`; staff access via `reqs.services.visible_to`; photos on Report a problem, slip on I have paid). **Invoice from declared sales** (`fnb.services.invoice_declaration`: top-up over lease rent + fees; `POST fnb/declarations/{id}/invoice/`). **Receipts** (gap-free `FnbOrder.receipt_no`, COPY on reprint, 80 mm print in `FnbPos.tsx printReceipt`) and **fiscal-ready** (`Outlet.fiscal_mode=manual` requires the machine's number; no device protocol integration). **Offline till** (`OfflineTill`, localStorage cache and queue, idempotent `POST fnb/orders/sync/` by `client_ref`; existing `public/sw.js` serves the shell). Translations chunk 46 (3,239). Tests `test_batch95.py`; not run. New migrations: fnb, hotel. Still not done: real fiscal device (ERCA/EFDMS) integration, offline room charges/discounts/kitchen screen.
* **Batch 94**: **Requests engine** (new app `apps.reqs`: one request document, types purchase/material/transfer/payment/service/asset/custom, own status machine, approver from `policy_for(org,"request.<kind>")` else `DEFAULT_APPROVER`, conversions to PO / stock issue / transfer / work order with RequestLink + timeline, low-stock proposals, portal source; screen `pages/Requests.tsx`, route `/requests`). **Cafes & restaurants** (new app `apps.fnb`, `module_key="hotel"`: operator per outlet owner/tenant/concession on `hotel.Outlet`, lease F&B annex `LeaseFnbTerms` with fixed/percent/greater-of rent, declared sales -> rent, licence alerts, menu, recipes, tables, orders, kitchen screen, shifts and cash close, tips, tenders cash/card/mobile/room; company outlets post via `record_outlet_sale` / `add_charge` and recipe stock via `stock.cogs`; tenant outlets post nothing; pages `Fnb.tsx`, `FnbPos.tsx`, route `/fnb`). **Portal redesign** (`PortalApp.tsx` card home; `portal/home|service-requests|menu|sales`). **Date-range filter** on every smart `Table` (`ui.tsx`). Translations chunks 44-45 (3,193 per language). Tests `test_batch94.py`. Not run on the build machine; new migrations for reqs, fnb, hotel. Docs now live in `Downloads\Rental docs`. Scoped out: portal photo/slip upload, automatic rent invoicing from declarations, offline POS, fiscal printing.
* **Batch 93**: HR tab "Payroll settings" (pension %, taxable switch) replaces the Payroll group in System admin Settings; chunk 43.
* **Batch 92**: rules.build_lines: transaction account beats rule key only with component flag `override` (deposit refund by cash); batch 91 change was too broad and broke stock issue postings.
* **Batch 91**: build_lines prefers the transaction-supplied account over rule account_key (cash deposit refund fix); approve_run marks run approved before posting (pension upgrade timing). Previously open tests should now pass.
* **Batch 90**: Amharic/Tigrinya sidebar label sharpness (CSS), leave report field fix (employee__full_name, 2nd occurrence), test repairs. Open: test_batch58 pension upgrade, test_batch66 deposit refund cash account.
* **Batch 89**: workflow event / request case lists grouped by area; fixes: hr attendance report field, DomainError import in accounting services, payroll unit code upper-cased; stale tests updated. Open: test_batch58 pension upgrade, test_batch66 `project` fixture.
* **Batch 88**: cost codes grouped: serializer `group`, `GroupedSelect` (Field.groups) in project cost form, Group column in setup list; chunk 42.
* **Batch 87**: classic sidebar default, one-time reset of saved floating (`default_classic_sidebar`, marker setting).
* **Batch 86**: default construction cost codes (`apps/construction/seed.py`, post_migrate + new companies, idempotent), `test_batch77` import fixed (`tests.test_batch74`), `test_batch85.py`. Not run by the author.
* **Batch 84 (sidebar shape fix)**: `side_shape=floating` now works (rules emitted in `appearance.ts styleRules`); classic is the CSS default.
* **Batch 84**: approval cases: 10 more automatic cases gated in views (supplier payment, journal reverse, invoice void/credit note, penalty waive, deposit settle, lease terminate, payroll approve/pay, asset dispose), 25 built-in manual cases (`MANUAL_EVENTS`), company-defined cases (`ApprovalCase`), requests opened by hand (`approvals/new/`, `done/`). Tests `test_batch84.py`, chunk 41. **Not run by the author.**
* **Batch 83**: Appearance setting "Menu text intensity" (`label_alpha` 40-100, default 85) for sidebar label strength; backend validation + test; chunk 40.
* **Batch 82**: sidebar a little narrower (220) with smaller rows and a gap above the user block. Front end only.
* **Batch 81**: readable sidebar (13px, 232 wide); glass forms/dialogs (`.tv-modal`, `.fld-label`, sticky actions); bulk sheets (`.sheet`, progress, Enter-down); universal `Table` upgrade in `ui.tsx` (paging 10/25/50/100 for every table, sort menu, column filters, pinned total rows, non-tr tables paged). Chunk 39. Front end only; **not type-checked**. Not done: per-page audit that every list shows all essential columns.
* **Batch 80**: compact square sidebar; theme toggle dark/light only; notifications bell moved from top bar into the sidebar icon row (key icon removed; click user opens My account); account circle hidden on desktop header; header order breadcrumb / scope / clock / + New / language; `.shell-side` overflow visible. Front end only.
* **Batch 79**: sidebar is a plain rectangle (no radius/margin); date/time moved to the top bar (`HeadClock`); header search box and theme switch removed (sidebar icons and Ctrl+K remain); smaller menu labels. Front end only.
* **Batch 78**: sidebar layout fix: flush to the left edge and full height, brand card sized so the name is not clipped, user + quick icons moved to the bottom above a compact clock, colours made theme-aware for light/white sidebars. Front end only.
* **Batch 77**: sidebar refinement (SideBrand / SideUser / SideClock, narrower, edge collapse handle, hidden scrollbar); HR `leaves/report/`, `attendance/report/`, unit-scoped bulk marking and summary; **bank reconciliation per bank account** (`BankReconciliation`, `ClearedLine`, `bank-accounts/{id}/reconcile/`, tab in Accounting setup); `BankAccount.show_on_invoices` and a "Pay to" block on invoices. Tests `tests/test_batch77.py`, chunk 38. **Not run by the author.**
* **Batch 76**: **floating glass sidebar** (Layout.tsx `SideFooter`: live clock, Gregorian + Ethiopian date, user card, Home/Search/Theme/Account/Sign-out icons; group icons; collapsed variant; styles in index.css) and **transparency options** in Appearance (`side_alpha`, `side_blur`, `card_alpha`, `side_shape` in `StyleCfg`, validated in `core/platform.py` `clean_style`). Chunk 37. Not run or type-checked by the author.
* **Batch 75**: **utility bills as a second billing method** for tenant meters (`utilities.MeterBill`, `utilities/bills/` + sheet/bulk/import/template, Add bill / Enter utility bills / Import utility bills in Operations). Tenant is charged the exact office bill for a meter and period; readings still work; a reading is saved without a charge for time a bill already covers; bills can be deleted until invoiced. Tests `tests/test_batch75_utility_bills.py`, chunk 36. **Not run by the author.**
* **Batch 74**: hotel exact room optional at booking, carried to check-in with change; **extend stay** (`POST hotel/reservations/{id}/extend/`, Extend buttons on Front desk and Reservations); free-rooms list (`hotel/rooms/free/`); **several bank accounts** (`BankAccount`, Accounting setup -> Bank accounts, Bank account pick on payment forms, header + middleware); **HR units** (separate HR and payroll per mall/hotel, unit managers, property-tagged payroll journals). Tests `tests/test_batch74.py`. Chunk 35. **Not run by the author (no Django in the cloud workspace).**
* **Batch 73**: QR code on portal login slips (`qr.ts`). Decoding verified with OpenCV; **real phone scan not yet tested**.
* **Batch 72**: edit buttons for hotel setup (room types, rooms), reservations, penalty policies, work orders, construction packages and milestones.
* **Batch 71**: guest stay logins created automatically at check-in, disabled at check-out; history kept per stay.
* **Batch 70**: staff-made tenant/guest portal logins with printable slip (site URL, username, temporary password, property name, short code); tenants must change password.
* **Batch 69**: list speed (N+1 queries removed on invoices, payments and other lists).
* **Batch 68**: housekeeping sync (dirty rooms always have a task; default "open" filter) after the blank "Start cleaning" page bug.
* **Batches 61-67**: PAYE 2025 table, withholding made settings-based, voids (invoice, receipt, supplier payment), year-end closing, journal approval (maker-checker), deposit refund method, report-date fixes, mobile document opening, penalty explanation, many test-failure corrections.
* **Earlier (before 60)**: the full module set in section 2, 5-language UI, guides, demo seed, platform owner login (`Administrator`/`admin`, change it), roles and permissions.

Details of each version are in the Developer Guide (one section per batch).

## 7. How work is delivered and applied

1. Work in a copy of the project (cloud workspace `/home/claude/full`). Never overwrite the user's files except through the delivery steps.
2. Before packaging: `python3 -m py_compile` on changed Python, the frontend syntax check, translation build with `bad 0 missing 0`, new tests written.
3. Package: from the project root, `find . -type f -newer <batch60 tarball> -not -path "*/node_modules/*" -not -name "*.pyc" -not -path "*/__pycache__/*" | tar czf batchNN.tar.gz -T -` (**new batch number every time**, cumulative from batch60).
4. Deliver to `C:\Users\Dell\Documents\triple-vox-erp\batchNN.tar.gz` (device bridge) or as a file in the chat if the bridge is down.
5. The user applies it in WSL: `bash ~/triple-vox-erp/scripts/update.sh batchNN.tar.gz --fast && bash ~/triple-vox-erp/scripts/test.sh` (update.sh runs makemigrations, migrate, seed_demo_hr, remove_demo_admin). **New migrations must be committed to git.** The user reports failures; fix them in the next batch.
6. Guides and this file go to `C:\Users\Dell\Downloads` (HTML + PDF; guides built by `pdfbuild.py Name html pdf "Title"` in the cloud workspace; PDFs overwrite older ones: stage them first to get the modified time, then commit with the expected time).

## 8. Open items (keep this list current)

* **Never run by the author**: batches 66-77 backend tests, migrations and frontend build. First thing after the user's apply: read their failures.
* "Unknown reservation." toast on the guest-key button: root cause not found; lookup made robust and the message now includes the value received. If it comes back, ask for the message text.
* Not done: T10.8b, T10.9, T10.9b, T10.11 (inventory / landed-cost design), T6.7b (construction payables in AP aging), T2.3 (overpayment to advance), voiding a deposit settlement, recalculating old payrolls, leave-request and attendance edits, per-lease penalty rates.
* Native-speaker review of all drafted translations.
* Real-phone test of the QR slip.
* Bank reconciliation (batch 77) covers clearing lines against a statement balance; not built: importing a bank statement file, auto-matching, a printable reconciliation report. The bank list is printed on invoices only (not on hotel folios, receipts or quotations).
* HR units: leave and attendance reports and the summary are unit-scoped (batch 77); pension reports and leave balances are still company-wide; payroll posting uses the unit's property only as a dimension.
* Utility bills: common-area meters cannot take a bill (use Shared costs); no per-month "estimate vs actual" true-up report yet; bill amount is entered before VAT (company VAT is added at invoicing).
* Hotel extend: nights between the old check-out and today are charged by the night audit only for dates the audit is run for; for an overstay the desk should run the audit for the missing dates.
* **New client plan** (bakery / injera / stew production, shops, distribution; from the "Internal control" documents): see `Triple-Vox-Production-Client-Plan` (document delivered with batch 74). Nothing of it is implemented yet.

## 9. Standing preferences of the user

* High-quality, tested, honest work; say what ran and what did not.
* All guides updated with every change, HTML and PDF, in Downloads.
* New batch file name every time; cumulative.
* Short answers in chat; details live in the guides and this file.
* Wants the app to work for Ethiopian businesses (Birr, Amharic and other local languages, local tax rules as settings).
