# ResearchDex: Developer Setup

This guide gets you from a fresh laptop to a running ResearchDex stack: the database, Redis and the API, with all checks passing.

- **Who:** Yousaf (Windows) follows **Part A**. Azaan (Mac) follows **Part B**. Then both follow **Parts C and D**.
- **Time:** about 45–90 minutes. Most of it is downloads.
- **You need:**
  - a GitHub account
  - about 10 GB of free disk space
  - 8 GB of RAM (16 GB is more comfortable)
  - admin rights on your laptop
- **Done means:** `make check` ends with **`80 passed`** (the number grows as we add tests) and `/health/ready` returns **`"status":"ok"`**.

If you're stuck for more than 15 minutes, check **Part E (Troubleshooting)**. If that doesn't fix it, post the **exact error text** in the group chat.

---

## Part 0: GitHub access (both)

1. Open the invitation email from GitHub ("mhassanhameed invited you to collaborate on researchdex").
   - Or, while logged in to GitHub, go to **https://github.com/mhassanhameed/researchdex/invitations**.
2. Click **Accept invitation**.
3. Check that you can see **https://github.com/mhassanhameed/researchdex** in your browser.
4. Send Hassan your **GitHub username** (needed for code-review routing).

Invitations expire after 7 days. If the link says it expired, ask Hassan to re-send it.

---

## Part A: Windows 10/11 with WSL2 (Yousaf)

You'll do all development **inside Ubuntu running in WSL2**, not in Windows itself. Windows is only used to install WSL and Docker Desktop.

### A1. Install WSL2 and Ubuntu

1. Open **PowerShell as Administrator** (Start → type "PowerShell" → right-click → *Run as administrator*).
2. Run:
   ```powershell
   wsl --install -d Ubuntu-24.04
   ```
3. **Restart Windows** when it asks.
4. After the restart, an Ubuntu window opens. Choose a **Linux username and password**. Remember the password, because `sudo` asks for it.
5. Back in **PowerShell (Admin)**, check that it's WSL **version 2**:
   ```powershell
   wsl --update
   wsl -l -v
   ```
   You should see `Ubuntu-24.04   Running   2`. The last column must be **2**.

From now on, "**Ubuntu terminal**" means: Start menu → **Ubuntu 24.04**. Windows Terminal also has an Ubuntu tab.

### A2. Install Docker Desktop and connect it to Ubuntu

1. Download **Docker Desktop for Windows** from https://www.docker.com/products/docker-desktop/ and install it.
   - Keep **"Use WSL 2 instead of Hyper-V"** checked.
   - Docker Desktop is free for personal and educational use.
2. Start Docker Desktop. Wait until the bottom-left corner shows **Engine running**.
3. In Docker Desktop, open **Settings**:
   - **General**: make sure **"Use the WSL 2 based engine"** is on.
   - **Resources → WSL integration**: turn on **Ubuntu-24.04**.
   - Click **Apply & restart**.
4. **Close and reopen** your Ubuntu terminal, then check that Docker works:
   ```bash
   docker --version
   docker compose version        # must be v2.24 or newer
   docker run --rm hello-world   # prints "Hello from Docker!"
   ```

### A3. Install the developer tools (Ubuntu terminal)

```bash
sudo apt update
sudo apt install -y git git-lfs make curl ca-certificates gh

# uv: the Python package and project manager we use
curl -LsSf https://astral.sh/uv/install.sh | sh
exec $SHELL -l                 # reload the shell so `uv` is on PATH

# check everything
git --version
git lfs version
make --version | head -1
uv --version                   # 0.11.x or newer
gh --version | head -1
```

### A4. Sign in to GitHub and configure Git (Ubuntu terminal)

```bash
gh auth login
```

Answer the prompts:
- **GitHub.com**
- **HTTPS**
- **Authenticate Git with your GitHub credentials?** → **Yes**
- **Login with a web browser**

If the browser doesn't open from Ubuntu, copy the one-time code it shows, then open https://github.com/login/device in your Windows browser and paste the code.

Then configure Git. Use the **same email as your GitHub account**:

```bash
git config --global user.name  "Your Full Name"
git config --global user.email "you@example.com"
git config --global init.defaultBranch main
git config --global pull.ff only
git lfs install
gh auth status                 # shows "Logged in to github.com account <you>"
```

### A5. Clone the repository into your Linux home folder (Ubuntu terminal)

> **Important:** clone into `~/` (the Linux filesystem), **not** `/mnt/c/...` or `/mnt/d/...`. Code on the Windows drives is 5–10× slower inside WSL. It also breaks auto-reload and causes permission and line-ending errors.

```bash
mkdir -p ~/code && cd ~/code
gh repo clone mhassanhameed/researchdex
cd researchdex
pwd                            # must start with /home/<you>/
git log --oneline -3           # shows the merged foundation PR
```

### A6. Editor (choose one)

- **VS Code:**
  1. On Windows, install VS Code and the **WSL** extension.
  2. Open it from the repo folder in the Ubuntu terminal with `code .`
  3. Install the **Python** extension when VS Code asks.
- **PyCharm** (what Hassan uses):
  1. Open the project at `\\wsl$\Ubuntu-24.04\home\<you>\code\researchdex`.
  2. **After Part C1**, set the interpreter: *Settings → Project → Python Interpreter → Add Interpreter → On WSL*. The path is `/home/<you>/code/researchdex/backend/.venv/bin/python`.
  3. Set PyCharm's Git executable to the **WSL** Git (*Settings → Version Control → Git*), so the commit hooks run.

**Now go to Part C.**

---

## Part B: macOS (Azaan)

### B1. Command-line tools and Homebrew

Open **Terminal** (Applications → Utilities → Terminal).

```bash
xcode-select --install         # installs git and make; click "Install" in the popup
```

If it says the tools are already installed, that's fine. Next, install **Homebrew** (the Mac package manager):

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

When it finishes, it prints **"Next steps"**. Run those two commands. On Apple Silicon Macs (M1, M2, M3, M4) they are:

```bash
echo 'eval "$(/opt/homebrew/bin/brew shellenv)"' >> ~/.zprofile
eval "$(/opt/homebrew/bin/brew shellenv)"
```

Check: `brew --version`

### B2. Install Docker Desktop

1. Check your chip: Apple menu → **About This Mac**. It says either "Apple M…" or "Intel".
2. Download **Docker Desktop for Mac** (the Apple chip or Intel version to match) from https://www.docker.com/products/docker-desktop/. Drag it to Applications and open it. Accept the prompts.
3. Wait until Docker Desktop shows **Engine running**.
4. In Terminal:
   ```bash
   docker --version
   docker compose version        # must be v2.24 or newer
   docker run --rm hello-world   # prints "Hello from Docker!"
   ```

### B3. Install the developer tools

```bash
brew install git git-lfs uv gh

git --version
git lfs version
make --version | head -1
uv --version                   # 0.11.x or newer
gh --version | head -1
```

### B4. Sign in to GitHub and configure Git

```bash
gh auth login
```

Answer the prompts:
- **GitHub.com**
- **HTTPS**
- **Authenticate Git with your GitHub credentials?** → **Yes**
- **Login with a web browser**

Then configure Git. Use the **same email as your GitHub account**:

```bash
git config --global user.name  "Your Full Name"
git config --global user.email "you@example.com"
git config --global init.defaultBranch main
git config --global pull.ff only
git lfs install
gh auth status                 # shows "Logged in to github.com account <you>"
```

### B5. Clone the repository

```bash
mkdir -p ~/code && cd ~/code
gh repo clone mhassanhameed/researchdex
cd researchdex
git log --oneline -3           # shows the merged foundation PR
```

### B6. Editor (choose one)

- **VS Code:**
  1. Install the **Python** extension.
  2. Open the folder with `code .` (or *File → Open Folder*).
  3. **After Part C1**, run *Python: Select Interpreter* and choose `backend/.venv/bin/python`.
- **PyCharm:** **after Part C1**, go to *Settings → Project → Python Interpreter → Add Interpreter → Add Local Interpreter → Existing* and choose `<repo>/backend/.venv/bin/python`.

**Now go to Part C.**

---

## Part C: Set up and run the project (both)

Run everything **from the repository root** (`~/code/researchdex`).
- Yousaf: in the **Ubuntu terminal**.
- Azaan: in **Terminal**.

### C1. Set up

```bash
make setup
```

This does three things:
- creates your personal `.env` from `.env.example`
- installs the exact Python version and libraries from `backend/uv.lock`
- installs the Git commit hooks

The first run takes a few minutes. **You should see** these lines near the end:

```
created .env from .env.example
pre-commit installed at .git/hooks/pre-commit
```

> Leave the API keys in `.env` **empty** for now. Real keys are handled separately and are **never** posted in chat or committed.

### C2. Start the stack

Docker Desktop must be running.

```bash
make up
```

This starts Postgres and Redis, then runs the **database migrations** (a one-shot `migrate` service that creates all the tables and then exits), then starts the API. The first run downloads images and builds the API, so it takes 3–10 minutes. After that, it takes seconds. When it finishes:

```bash
make ps
```

**You should see three running services**, all with `(healthy)` in the STATUS column after about 20 seconds:

```
NAME                     SERVICE    STATUS
researchdex-api-1        api        Up 25 seconds (healthy)
researchdex-postgres-1   postgres   Up 31 seconds (healthy)
researchdex-redis-1      redis      Up 31 seconds (healthy)
```

If `api` shows `(health: starting)`, wait 20 seconds and run `make ps` again. To see the finished migration job too, run `docker compose ps -a`: `researchdex-migrate-1` should show **`Exited (0)`** (0 means success).

### C3. Run every quality check

The stack must be running (C2), because some tests use the real Postgres and Redis. They use a separate test database, so your local data is never touched.

```bash
make check
```

This runs exactly what GitHub CI runs: lint, formatting, strict type checks, the contract check, and all the tests. **It must end with `80 passed`.** Timings will differ.

```
All checks passed!
51 files already formatted
Success: no issues found in 51 source files
contract schemas up to date (4 files, v0.2.0)
...
============================== 80 passed in 10.19s ==============================
```

If you see `55 passed, 25 skipped` instead, Postgres or Redis wasn't reachable: run `make up` (or `make up-deps`) and try again. The skip message names the service.

---

## Part D: Verify everything works (both)

Run these from the repository root.

```bash
# 1. The API process is alive
curl -s localhost:8000/health/live; echo
# expect: {"status":"ok","service":"researchdex-api","version":"0.1.0","environment":"local"}

# 2. The API can reach Postgres AND Redis
curl -s localhost:8000/health/ready; echo
# expect: {"status":"ok","checks":{"postgres":{"status":"ok",...},"redis":{"status":"ok",...}}}

# 3. Every response carries a request ID
curl -s -D - -o /dev/null localhost:8000/health/live | grep -i x-request-id
# expect: x-request-id: 3f0c...(32 hex characters)

# 4. Errors use our standard error shape
curl -s localhost:8000/does-not-exist; echo
# expect: {"error":{"code":"not_found","message":"Not Found","request_id":"..."}}

# 5. Postgres has the pgvector extension
docker compose exec postgres psql -U researchdex -c "select extname from pg_extension;"
# expect a list containing: vector, pgcrypto

# 6. The API container is NOT running as root
docker compose exec api id -u
# expect: 10001

# 7. Commit hooks are installed
ls .git/hooks/pre-commit
# expect: .git/hooks/pre-commit
```

8. Open **http://localhost:8000/docs** in your browser. Yousaf, use your normal Windows browser; it works. You should see the "ResearchDex API" documentation page.

**When you're finished for the day**, stop the stack. Your data is kept:

```bash
make down
```

### When you're done, post this in the group chat

- [ ] Your **GitHub username**
- [ ] The **last line** of `make check` (`80 passed in …`)
- [ ] The output of `curl -s localhost:8000/health/ready`
- [ ] Your OS, plus the output of `docker compose version` and `uv --version`

---

## Part E: Troubleshooting

Find your symptom below. Always read the **first error line**: it usually names the problem.

### GitHub and cloning

- **`Repository not found`, or `Authentication failed` when cloning.**
  - You haven't accepted the invite yet (Part 0), or `gh` is logged in as a different account. Run `gh auth status`.
  - Fix: `gh auth logout` then `gh auth login`, and clone again.
- **Git asks for a password.** GitHub doesn't accept account passwords for Git. Run `gh auth login` and answer **Yes** to "Authenticate Git with your GitHub credentials".

### Tools

- **`uv: command not found`.** Open a new terminal, or run `source $HOME/.local/bin/env` on Windows/WSL.
- **`No interpreter found for Python >=3.12,<3.13`.** Run `uv python install 3.12`, then `make setup` again.
- **`The lockfile at uv.lock needs to be updated`.** You've changed `backend/pyproject.toml` by accident, or you're not on the latest `main`.
  - Run `git status`, then `git restore backend/pyproject.toml` and `git pull`.
  - **Don't** run `uv lock` unless you're deliberately adding a library.
- **Mac: `xcrun: error: invalid active developer path`.** Run `xcode-select --install`.
- **`make setup` fails while "Installing environment for https://github.com/pre-commit/..."** This is a network hiccup while downloading hooks. Run `make setup` again.

### Docker

- **Windows: `docker: command not found` in Ubuntu**, or **`The command 'docker' could not be found in this WSL 2 distro`.**
  1. Make sure Docker Desktop is running.
  2. Check **Settings → Resources → WSL integration → Ubuntu-24.04** is on.
  3. Click **Apply & restart**, then close and reopen the Ubuntu terminal.
  4. Still failing? In PowerShell run `wsl --shutdown`, then reopen Ubuntu.
- **`Cannot connect to the Docker daemon` / `Is the docker daemon running?`** Docker Desktop isn't running. Start it and wait for **Engine running**.
- **`permission denied while trying to connect to the Docker daemon socket`.**
  - With Docker Desktop: restart Docker Desktop, and on Windows run `wsl --shutdown` too.
  - If you installed Docker Engine directly inside Ubuntu instead of Docker Desktop: run `sudo usermod -aG docker $USER`, then close all Ubuntu windows and run `wsl --shutdown` in PowerShell.
- **`additional properties 'required' not allowed`**, or an error about `env_file`. Your Docker Compose is older than v2.24. Update Docker Desktop (Settings → Software updates).
- **Mac: `no matching manifest for linux/arm64`.** This is unexpected, so tell Hassan. Temporary workaround: Docker Desktop → Settings → General → turn on **"Use Rosetta for x86_64/amd64 emulation"**.
- **The laptop gets very slow while Docker runs.**
  - Mac: Docker Desktop → Settings → Resources → set Memory to about 6 GB.
  - Windows: create `C:\Users\<you>\.wslconfig` containing the two lines `[wsl2]` and `memory=6GB`, then run `wsl --shutdown`.

### Ports already in use

The error looks like `Bind for 127.0.0.1:5432 failed: port is already allocated` or `address already in use`. Another program, usually a locally installed PostgreSQL or Redis, is using port 5432, 6379 or 8000.

1. **Find what's using the port:**
   - Mac: `lsof -nP -iTCP:5432 -sTCP:LISTEN`
   - Ubuntu/WSL: `sudo ss -ltnp | grep 5432`
   - Windows PowerShell: `netstat -ano | findstr :5432`
2. **Option A: stop the other program.**
   - Mac/Homebrew: `brew services stop postgresql@16` or `brew services stop redis`
   - Windows: open `services.msc` and stop "postgresql-x64-…"
3. **Option B: move our port.** Edit `.env`. If you change a port, change it in **both** lines that use it:
   ```
   POSTGRES_PORT=5433
   DATABASE_URL=postgresql+asyncpg://researchdex:researchdex@localhost:5433/researchdex
   ```
   For Redis, do the same with `REDIS_PORT` and `REDIS_URL`. For the API, `API_PORT=8001`; then use `localhost:8001` in the Part D checks.

   Then run `make down && make up`.

**Windows only: `An attempt was made to access a socket in a way forbidden by its access permissions`.** Windows has reserved that port range. In **PowerShell (Admin)** run `net stop winnat`, then `net start winnat`, then `make up` again. Or use Option B.

### `make up` or the health checks

- **The `api` service is `unhealthy` or keeps restarting.** Run `docker compose logs api --tail=50` and read the error.
  - A **validation error** usually means a typo in `.env`, for example `LOG_LEVEL=LOUD`. Compare it with `.env.example`.
- **`/health/ready` returns `"status":"error"`.** The JSON shows which check failed. Run `make ps`. If Postgres or Redis isn't healthy, run `docker compose restart postgres redis`, wait 10 seconds, and try again.
- **`password authentication failed for user "researchdex"`.** You changed `POSTGRES_PASSWORD` after the database was first created. Reset local data with `make nuke` (answer `y`), then `make up`. This only deletes your local test data.
- **`curl: (7) Failed to connect to localhost port 8000`.** The stack isn't running, or the API is still starting. Run `make ps`.
- **The first `make up` hangs while pulling images.** It's a slow connection: the first download is about 1 GB. Leave it running, or run `docker compose pull` on its own to watch progress.
- **Windows: `Temporary failure in name resolution` inside Ubuntu.** Usually a VPN is interfering. Disconnect the VPN, or run `wsl --shutdown` in PowerShell and reopen Ubuntu.
- **`api` never starts and `docker compose ps -a` shows `researchdex-migrate-1  Exited (1)`.** The migrations failed. Read why with `docker compose logs migrate`. Usually Postgres wasn't ready or the database has a half-applied schema from an old experiment. Reset local data with `make nuke`, then `make up`.

---

## Part F: Rules from day one

- **Never commit to `main`.** A hook blocks it, and GitHub rejects it. Always create a branch first: `git switch -c <yourname>/<area>-<description>`, for example `azaan/sandbox-image`.
- **Never commit `.env` or any key.** Only `.env.example` is committed.
- **Run `make check` before every push.** CI runs the same checks.
- **Every PR needs one approval.** You two review each other's backend PRs. Anything touching `backend/app/contracts/` also needs Hassan.
- Read **`CONTRIBUTING.md`** once (10 minutes). It explains branches, commit messages, reviews and the engineering rules.

## Daily commands

| I want to… | Command |
|---|---|
| Get the latest code | `git switch main && git pull` |
| Start everything | `make up` |
| See status / logs | `make ps` / `make logs` (Ctrl+C to exit) |
| Stop (keep data) | `make down` |
| Run the API with auto-reload | `make up-deps`, then `make migrate`, then `make dev` |
| Apply new database migrations | `make migrate` (or just `make up`) |
| Run all checks | `make check` |
| Auto-fix formatting | `make format` |
| Add a Python library | `cd backend && uv add <package>` (commit `pyproject.toml` and `uv.lock`) |
| Wipe local data and start fresh | `make nuke` |
