# GitHub and team setup guide

## Part A - Publish the project on GitHub (you do this once)

### 1. Prepare
1. Create a free account at https://github.com and (recommended) create an **Organization** for Triple Vox so the company, not one person, owns the code.
2. In the Ubuntu/WSL terminal install and introduce Git:
   ```bash
   sudo apt update && sudo apt install -y git
   git config --global user.name  "Your Name"
   git config --global user.email "you@example.com"
   git config --global init.defaultBranch main
   ```
3. Install the GitHub command line (makes login easy): `sudo apt install -y gh` then `gh auth login`
   (choose GitHub.com -> HTTPS -> "Login with a web browser" and follow the code shown).

### 2. Check nothing secret will be uploaded
```bash
cd ~/triple-vox-erp
cat .gitignore                 # must list .env, *.sqlite3, node_modules/, .venv/, logs/
ls -a | grep -E "^\.env$"      # .env exists locally but is IGNORED - this is correct
```
**Never** commit `.env`, `db.sqlite3` or real customer data. If a password or key was ever committed, change it - deleting the file later does not remove it from history.

### 3. Create the repository and push
```bash
cd ~/triple-vox-erp
git init
git add .
git status                     # read the list: no .env, no db.sqlite3, no node_modules
git commit -m "Initial commit: Triple Vox ERP v0.12"
gh repo create <your-org>/triple-vox-erp --private --source=. --remote=origin --push
```
Without `gh`: create an empty **private** repository on github.com (no README), then
```bash
git remote add origin https://github.com/<your-org>/triple-vox-erp.git
git push -u origin main
```
GitHub asks for a username and a **Personal Access Token** (not your password): GitHub -> Settings -> Developer settings -> Personal access tokens -> Fine-grained -> repository access to this repo, permission "Contents: read and write".

### 4. Add your team
GitHub -> repository -> Settings -> Collaborators (or Organization -> Teams) -> invite each member by GitHub username/email. Give **Write** to developers, **Read** to reviewers.

### 5. Protect the main branch (recommended)
Settings -> Branches -> Add rule for `main`: require a pull request before merging, require 1 approval. This stops accidental direct changes.

## Part B - A teammate sets up their PC

### Windows (recommended: WSL Ubuntu)
1. Open PowerShell as administrator: `wsl --install -d Ubuntu`, restart, create the Ubuntu user.
2. In Ubuntu:
   ```bash
   sudo apt update && sudo apt install -y git python3 python3-venv python3-pip curl
   curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt install -y nodejs
   git config --global user.name "Their Name" && git config --global user.email "them@example.com"
   ```
3. Get the code and start it:
   ```bash
   cd ~
   git clone https://github.com/<your-org>/triple-vox-erp.git
   cd triple-vox-erp
   bash scripts/setup.sh
   bash scripts/dev.sh
   ```
4. Open http://localhost:5173 in the Windows browser. Sign in as `Administrator` / `admin` and open the Demo Mall Co company.

**Important:** clone inside the Ubuntu home folder (`~`), not under `/mnt/c/...` - it is much faster and avoids file-permission problems.

### macOS / Linux
Install Git, Python 3.12+, Node 20+ (macOS: `brew install git python node`), then the same `git clone`, `bash scripts/setup.sh`, `bash scripts/dev.sh`.

### If something fails
| Message | Fix |
|---|---|
| `python3 -m venv` fails | `sudo apt install python3-venv` |
| `npm: command not found` | install Node.js (step 2) |
| Port already in use | `bash scripts/stop.sh` then `bash scripts/dev.sh` |
| `bad interpreter: /bin/bash^M` | Windows line endings: `sed -i 's/\r$//' scripts/*.sh` |
| Frontend page cannot be reached | wait for "frontend: OK" in the dev.sh output; look at `logs/frontend.log` |

## Part C - Daily teamwork

```bash
git checkout main && git pull                 # start the day with the latest code
git checkout -b feature/short-name            # one branch per task
# ... change code ...
cd backend && pytest -q && cd ../frontend && npm run build   # both must pass
git add -A && git commit -m "Clear sentence about what changed"
git push -u origin feature/short-name         # then open a Pull Request on GitHub
```
After the Pull Request is approved and merged, everyone runs `git pull` and, if the backend changed, `bash scripts/setup.sh` (installs new packages and applies new migrations).

### Database migrations - the one rule teams trip on
When you change a Django model, run `python manage.py makemigrations` and **commit the new file** in `backend/apps/<app>/migrations/`. If two people change models at the same time, Git shows a conflict or Django reports "multiple leaf nodes": run `python manage.py makemigrations --merge`, test, and commit the merge file.

### Releases
Tag a version when something goes to a client: `git tag -a v0.12 -m "Client demo" && git push origin v0.12`.

### Secrets for real deployments
Real passwords, the Django secret key and database URL live only in `.env` on the server (see `.env.example`). For GitHub Actions or hosting, use GitHub -> Settings -> Secrets, never the code.
