# Twiggy Genie on Render Free, Neon Free and Groq

Use this option when a cold start is acceptable. The service can sleep after 15 idle minutes. An incoming request wakes it and can take about a minute. Open the home page before connecting a time-sensitive MCP client. The free plan cannot guarantee uninterrupted availability. See [Render limits](https://render.com/docs/free) and [Neon quotas](https://neon.com/pricing).

## Before deployment

1. Publish the reviewed Phase 5 source including `render.yaml`, `Dockerfile`, `.dockerignore` and `scripts/hosted.py` to your repository. Keep `.env`, reports and notes private.
2. Create a dedicated [Neon](https://console.neon.tech/) Free project named `twiggy-genie`. Choose Singapore if offered. Under **Connect**, disable pooling and copy the direct PostgreSQL connection URI. Keep the URI private. Use an empty database. Startup migrates its schema and seeds the catalog if the dishes table is empty.
3. Verify [Groq](https://console.groq.com/settings/organization/limits) is on Free and permits `openai/gpt-oss-20b`. Use a dedicated API key for this public demo.
4. In the [Render dashboard](https://dashboard.render.com/), select **New → Blueprint**. Connect your GitHub repository and select the reviewed branch. Leave the path as `render.yaml`. The [Blueprint](https://render.com/docs/infrastructure-as-code) requests one Free web service in Singapore.
5. Enter the direct Neon URI as `DATABASE_URL` and the key as `GROQ_API_KEY` in the secret fields. Check that the service is Free and the total is zero. Stop if asked for payment details or an upgrade. Select **Deploy Blueprint**. No Render database is required.

## Verify the public URL

Use the actual HTTPS origin displayed by Render. Open it in a private browser window and wait for the first page to load. Check the mode says Groq. Select **Chaat Hub menu**, add a dosa, review the order, approve and watch for a status change. Also try a free-form request and verify model use in the Groq dashboard.

```powershell
uv run --all-packages python scripts/check_submission.py https://YOUR-SERVICE.onrender.com
```

The MCP address is the same origin with `/mcp` appended. Issue a fresh bearer token via `POST /api/eval/token` as described in the [README](../README.md#test-logins). The demo enables public account creation. Use simulated data only. Keep all three accounts on free plans, check quotas regularly, and disable demo signup after judging.

## Operations

* The Docker build exports the Next.js client. A single Python process serves the UI, API, Genie, and MCP. This deployment needs neither a VM nor the separate Caddy configuration.
* The database holds orders and deadlines. Checkout wakes the simulator. The worker checks for pending orders on startup and waits without database queries after the last deadline clears. A restart loses in-memory chat context. Refresh the cart and request another preview if needed.
* Render checks `/ready` without touching Neon. Use `/health` manually to verify database connectivity. Avoid frequent external probes or artificial keep-alive traffic. Free services can be suspended if quotas run out.
* Recheck the URL from a cold start before submission and through 31 January. Publish the tested origin in the README once available. If judges require an instant response or continuous background processing, use an always-on host instead.
