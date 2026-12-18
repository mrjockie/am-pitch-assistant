# Run the AM Pitch Assistant on a Windows laptop

This runs the full tool on your own laptop for testing and demos, at `http://localhost:3000`, with
fictional demo data. It is the same setup as the GitHub Codespaces demo. Only you can open it, on that laptop.
To give the admin and AMs access, use the internal server instead ([DEPLOYMENT.md](DEPLOYMENT.md)).

**Time:** about 30 minutes, most of it downloads and the first build.

## 1. Check the laptop

| Need | How to check |
|---|---|
| Windows 10 (22H2) or Windows 11, 64-bit | Settings → System → About |
| **16 GB RAM** (8 GB works, but slowly) | Settings → System → About |
| 20 GB free disk | File Explorer → This PC |
| Virtualization switched on | Task Manager → Performance → CPU → "Virtualization: Enabled" (if Disabled: enable VT-x / AMD-V in the BIOS, or ask IT) |
| Administrator rights to install software | On a company laptop, IT may have to install steps 2–3 for you |

## 2. Install Docker

You have two options. Use **A** if your company has a Docker subscription or the laptop is personal.
Otherwise use **B**, which is free.

> **Licence note.** Docker Desktop is free only for personal use, education and small companies
> (fewer than 250 employees *and* less than USD 10 million revenue). For work use at a company of Telkomsel's size,
> it needs a paid Docker subscription. Ask IT whether one exists, or use option B.

### A. Docker Desktop (easiest)
1. Download Docker Desktop for Windows from docker.com and install it. Keep **"Use WSL 2"** ticked.
2. Restart Windows when asked, then start **Docker Desktop**. Wait until it shows *"Engine running"*.
3. Install **Git for Windows** (git-scm.com) with the default options. This also installs **Git Bash**.
4. Continue with step 3 below, typing the commands in **Git Bash** (Start menu → "Git Bash").

### B. Free: Docker Engine inside Ubuntu on WSL
1. Open **PowerShell as Administrator** and run `wsl --install -d Ubuntu`. Restart Windows.
2. Open **Ubuntu** from the Start menu. Choose a username and password. This is a Linux user, not your Windows login.
3. In the Ubuntu window, install Docker and Git:
   ```bash
   sudo apt-get update && sudo apt-get install -y git curl
   curl -fsSL https://get.docker.com | sudo sh
   sudo usermod -aG docker $USER
   ```
4. Close the Ubuntu window and open it again. This applies the new Docker permission.
5. Check that Docker works: `docker run --rm hello-world`. It should print "Hello from Docker!".
6. Continue with step 3 below, typing the commands in the **Ubuntu** window.

## 3. Get the code and start it

```bash
git clone -b claude/clever-fermat-37d5vd https://github.com/mrjockie/am-pitch-assistant.git
cd am-pitch-assistant
bash .devcontainer/setup.sh
```

- **`git clone`** asks you to sign in to GitHub, because the repository is private.
  - Git Bash opens a browser window for this.
  - In Ubuntu, use your GitHub username, and a *personal access token* as the password (GitHub → Settings → Developer settings → Personal access tokens).
- **`setup.sh`** does the rest:
  1. writes a local `.env` in demo mode;
  2. builds and starts the containers (10–20 minutes the first time);
  3. adds the demo data.

  It ends with a box that lists the accounts.

Open **http://localhost:3000** in your browser and sign in:

| Role | Email | Password |
|---|---|---|
| Account Manager | am@example.com | am123456 |
| Account Manager (2nd, demo history) | am2@example.com | am234567 |
| Manager | manager@example.com | manager123 |
| Admin | admin@example.com | admin123 |

Then follow the "Demo script" in [README.md](README.md). The fictional demo client is **PT Maju Bersama Finance**.

## 4. Daily use

Run these commands in the `am-pitch-assistant` folder:

| What | Command |
|---|---|
| Stop (frees memory; data is kept) | `docker compose stop` |
| Start again | `docker compose up -d`, then open http://localhost:3000 after about 30 seconds |
| Status | `docker compose ps` |
| Logs, if something looks wrong | `docker compose logs -f api worker` (press Ctrl+C to leave) |
| Back to fresh demo data | `docker compose down -v && bash .devcontainer/setup.sh` |
| Get the latest version | `git pull && docker compose up -d --build` |
| Remove everything | `docker compose down -v --rmi local`, then delete the folder |

With option A, Docker Desktop must be running. With option B, Docker starts when you open the Ubuntu window.

## 5. Real Claude answers (optional)

The demo mode uses built-in sample answers. To try real research and pitches:

1. Open the file `.env` in the `am-pitch-assistant` folder.
   - Option A: open it with Notepad.
   - Option B: run `nano .env` in the Ubuntu window.
2. Set `ANTHROPIC_API_KEY=` to your key, and change `LLM_PROVIDER=fake` to `LLM_PROVIDER=anthropic`.
3. Run `docker compose up -d`.

`.env` stays on your laptop and is never uploaded to GitHub (it is git-ignored). Real answers send the client name,
your notes and toolkit passages to the Claude API. Use only fictional or approved data until Information Security
has approved this flow.

## Troubleshooting

| Problem | Fix |
|---|---|
| `$'\r': command not found` when running `setup.sh` | The folder was cloned with Windows line endings before this was fixed. Delete the folder and clone again. |
| `Cannot connect to the Docker daemon` / `docker: command not found` | A: start Docker Desktop and wait for "Engine running". B: close and reopen the Ubuntu window (step B4). |
| `port is already allocated` (3000, 8000 or 5432) | Another program uses that port, e.g. a local PostgreSQL on 5432. Stop that program, then `docker compose up -d`. |
| Build fails with `certificate verify failed` | The company network inspects HTTPS traffic. Put the company root CA as a `.crt` file in `deploy/ca/` and run `docker compose up -d --build` (see `deploy/ca/README.md`). |
| Downloads fail or time out on the company network | Set the company proxy. A: Docker Desktop → Settings → Resources → Proxies. B: ask IT for the proxy settings for WSL. |
| Very slow, or the laptop freezes | Close other heavy programs; with 8 GB RAM, stop the stack when you are not using it (`docker compose stop`). |
| Page shows an error right after starting | The API needs about 30 seconds; reload the page. |
