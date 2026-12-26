# Host the judging instance

This configuration targets one always-on Linux VM with systemd, Caddy 2, PostgreSQL, Python 3.12–3.14, uv, Node.js 24 and npm. Use a dedicated database and a non-root service account named `twiggy`. The repository checkout belongs in `/srv/twiggy`. Keep Node on the system service PATH. Configure a DNS name pointing to the VM and allow inbound HTTP and HTTPS. Keep ports 3000, 8000, 8001 and PostgreSQL private.

## Install and update

As the service account, copy `.env.example` to `.env` on first install and restrict it with `chmod 600 .env`. Set the real database URL, `MCP_PUBLIC_ORIGIN=https://your-hostname` without a path, and `ENABLE_EVAL_TOKEN=true` for judging. Use a dedicated Groq key with a usage cap and `GROQ_MODEL=openai/gpt-oss-20b` for live planning. Keep credentials outside Git. Protect account creation and chat with edge rate limits because anyone can request a demo token.

Run from the repository root before first start. On upgrades, stop the service before replacing its build.

```sh
uv sync --all-packages --locked
.venv/bin/alembic upgrade head
.venv/bin/twiggy-seed
npm ci --prefix apps/web
npm run build --prefix apps/web
```

Install [twiggy.service](twiggy.service) in `/etc/systemd/system/` as root. Add the [Caddy site block](Caddyfile) to the host's Caddy configuration, replacing `{$TWIGGY_SITE}` with the bare DNS name matching the HTTPS origin. Preserve other sites. Then run as root.

```sh
systemctl daemon-reload
systemctl enable --now twiggy
caddy validate --config /etc/caddy/Caddyfile
systemctl enable --now caddy
systemctl reload caddy
systemctl is-active twiggy caddy
```

Caddy routes `/api/*`, `/health` and exactly `/mcp` to Commerce. It streams `/genie/*` from Genie and serves the rest through Next.js. The service supervisor exits if any child exits so systemd restarts all three. Enable automatic startup for the database too.

## Verify before submission

From a separate machine with the project installed, replace the example origin with the deployed one.

```sh
uv run --all-packages python scripts/check_submission.py https://your-hostname
```

The check creates a fresh demo account, verifies anonymous MCP rejection, discovers all eight tools, reads the cart and requests a menu. It does not place an order. Also open a private browser window on a separate network. Select **Chaat Hub menu**, add a dosa, review and approve the simulated order. Verify a live status change, then cancel while still accepted. Test a restart before sharing the URL.

## Keep it available

Use a host and database with no idle suspension or expiry through the end of 31 January in the judging time zone. Verify DNS, TLS renewal, billing, disk space and model quota. Configure an external monitor to run the same check with `--health-only` every five minutes and alert on failures. That mode makes no accounts and checks the web, database, agent mode and MCP authentication. It does not test model availability. Inspect `journalctl -u twiggy` after failures. Disable evaluation account creation after judging.
