# Triple Vox Property & Hospitality ERP

Multi-tenant ERP for malls, leases, billing, accounting, hotel, construction, procurement and utilities
(Triple Vox Engineering PLC). Django + Django REST Framework backend, React + TypeScript + Vite + Tailwind frontend.
Languages: English, Amharic, Afaan Oromoo, Tigrigna, Somali.

## Quick start (Ubuntu, WSL or macOS)
```bash
git clone https://github.com/<your-org>/triple-vox-erp.git
cd triple-vox-erp
bash scripts/setup.sh        # installs Python + Node packages, prepares the database
bash scripts/dev.sh          # starts backend (8010) and frontend (5173); add --demo to also create the DEMO company
```
Open http://localhost:5173 - platform owner login `Administrator` / `admin` (created automatically on install; you can change the password any time under your name → Change password). With `--demo`, the demo company is created without its own administrator login: sign in as Administrator and open the company.
Stop with `bash scripts/stop.sh`. API documentation: http://localhost:8010/api/docs/

## Every day: start the app after a PC restart
Open the Ubuntu (WSL) terminal and run, from anywhere:
```bash
cd ~/triple-vox-erp && bash scripts/dev.sh      # starts backend AND frontend; wait for "backend : OK" and "frontend: OK"
```
Then open http://localhost:5173. Stop with `cd ~/triple-vox-erp && bash scripts/stop.sh`. Always run it from the project folder (`~/triple-vox-erp`), not from `frontend/`.
Nothing is reinstalled and the database is kept. First time on a new PC: `git clone`, `bash scripts/setup.sh`, then the command above.

## Everyday commands
| Task | Command |
|---|---|
| Run backend tests | `bash scripts/test.sh` (or `cd backend && . .venv/bin/activate && pytest -q`) |
| Build the frontend | `cd frontend && npm run build` |
| Reset the demo database | `bash scripts/stop.sh; rm backend/db.sqlite3; bash scripts/dev.sh` |
| After changing a model | `cd backend && python manage.py makemigrations && python manage.py migrate` then **commit the new migration files** |

## Documentation
* `docs/GITHUB_AND_TEAM_GUIDE.md` - how to publish this project on GitHub and set up a teammate's PC
* `docs/CHECKLIST.md` - honest status of every feature (what is built, what is not)
* The Client Guide and Developer Guide (HTML) are produced alongside each release.

## What changed in version 0.16
Depreciation setup (asset classes with method, life/rate, residual %), payroll tax table with effective dates, a VAT decision before the first invoice, deny-by-default reads, and the fixes from the code review (see the Client Guide, chapter 13, and the Developer Guide, section 14h). After updating run `bash scripts/test.sh` and report any failure.

## Rules for contributors
1. Never commit `.env`, `db.sqlite3` or anything with real customer data.
2. Always commit Django migration files (`backend/apps/*/migrations/0*.py`).
3. Work on a branch, open a pull request, and make sure `pytest` and `npm run build` pass before merging.
