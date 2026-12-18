# Try the AM Pitch Assistant in GitHub Codespaces

The first start takes about 10 minutes (it builds the images). The app then opens on **port 3000**:
if no browser tab opens, use the **Ports** tab → port 3000 → globe icon.

| Role | Email | Password |
|---|---|---|
| Account Manager | am@example.com | am123456 |
| Account Manager (2nd, demo history) | am2@example.com | am234567 |
| Manager | manager@example.com | manager123 |
| Admin | admin@example.com | admin123 |

Follow the "Demo script" in the main README. The fictional demo client is **PT Maju Bersama Finance**.

**Offline demo mode (default).** No Claude calls: research and pitches use built-in sample answers for the
fictional client, so it is free and no data leaves GitHub. Other client names get a generic template
labelled "Offline demo … (not real research)".

**Real Claude answers.** Add a Codespaces secret named `ANTHROPIC_API_KEY` (GitHub → Settings → Codespaces →
Secrets, select this repository), then create a **new** codespace. The key is read from the environment and is
never written to a file.

**Rules for this demo environment**
- It runs on GitHub's cloud, not on the Telkomsel network: use fictional data only, never real toolkits or client
  information.
- Keep port 3000 **Private** (the default): only you, signed in to GitHub, can open it.
- Stop the codespace when you are done (github.com/codespaces → ⋯ → Stop codespace); it uses your monthly
  Codespaces allowance while it runs. Data stays until you delete the codespace.

Useful commands in the terminal:

```bash
docker compose ps                 # status
docker compose logs -f api worker # logs
docker compose down -v && bash .devcontainer/setup.sh   # reset to fresh demo data
```

For a real installation for the admin and AMs, see `DEPLOYMENT.md`.
