# Twiggy Genie

**[Open the live demo](https://twiggy-genie-0twm.onrender.com/)** · [API docs](https://twiggy-genie-0twm.onrender.com/docs) · [Database health](https://twiggy-genie-0twm.onrender.com/health)

Twiggy Genie lets AI assistants search restaurants, manage a cart and place simulated orders through eight typed MCP tools. The API and MCP server share one PostgreSQL database and the same checkout rules. No restaurant receives an order or payment. See [the architecture](ARCHITECTURE.md) for the request flow.

## Judge access and feature status

1. Open the live demo in a private window. Allow about a minute for Render Free to wake up after inactivity.
2. Select **Chaat Hub menu**, add the ₹343 dosa and select **Review order**. Check the total and address before approving. Watch the live status and open **Orders** after refreshing to verify the receipt.
3. To test the ₹2,000 threshold, start with an empty cart, add the dosa and send `set D0001 6`. Review the ₹2,058 cart. The first approval requests a second decision. After confirming, you can cancel during PLACED or ACCEPTED.

For remote clients, use Streamable HTTP at `https://twiggy-genie-0twm.onrender.com/mcp`. For the [test login](#test-logins) and Inspector examples below, use these hosted values in place of the local URLs.

```powershell
$api = 'https://twiggy-genie-0twm.onrender.com/api'
$mcp = 'https://twiggy-genie-0twm.onrender.com/mcp'
```

For the free hosted setup, follow [Render, Neon and Groq](deploy/render.md). Set `PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt` in Render for Neon certificate verification. The separate [VM guide](deploy/README.md) covers an always-on Linux host.

Open the web app in a private window and select **Chaat Hub menu**. On the judging instance the first request creates a fresh test account. No shared password or API key is needed. Each new private session starts with an empty cart. For a repeatable email login, see [test logins](#test-logins). The [hosting guide](deploy/README.md) covers HTTPS, restarts and verification.

| Feature | Status |
| --- | --- |
| Accounts, catalog, cart and checkout | Implemented. Orders and delivery are simulated. |
| Remote MCP | Eight typed tools on `/mcp`. Bearer token required. |
| Chat, tool trace, recent restaurants and live tracking | Implemented. Free-form planning requires Groq. History is account-specific. |
| Evaluation | All 40 cases exercised. End-to-end purchase completion remains limited. |

## Run from the repository root

Use [uv](https://docs.astral.sh/uv/), Python 3.12–3.14, and a running PostgreSQL database. For a **new checkout**, create an empty database owned by your development role, copy `.env.example` to `.env`, and set `DATABASE_URL` with the `postgresql+asyncpg://` prefix. Then run the following in PowerShell.

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
uv sync --all-packages --locked
```

The seed command downloads the [v1 ZIP](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip) into `.local/`, verifies its checksum and upserts 120 restaurants and 3,000 dishes by ID. It uses JSON by default. Pass `--format csv` for CSV or `--zip PATH` for a local copy of the same archive.

### Prepare the database

On Windows, if this checkout already has a stopped cluster in `.local/pgdata` and a matching `.env`, start it first.

```powershell
& "$env:ProgramFiles\PostgreSQL\18\bin\pg_ctl.exe" -D .local/pgdata -l .local/postgres.log start
```

Upgrade both new and existing databases. Skip the seed command if the catalog is already loaded.

```powershell
uv run --all-packages alembic upgrade head
uv run --all-packages twiggy-seed
```

### Run the web app

Use Node.js 24 with npm. Build the frontend once and again after frontend changes. From the project root run

```powershell
npm ci --prefix apps/web
npm run build --prefix apps/web
uv run --all-packages python scripts/demo.py
```

Open [Twiggy Genie](http://127.0.0.1:3000) once all three services are ready. Ctrl+C stops the services. For local testing set `ENABLE_EVAL_TOKEN=true`. The first message creates a vegetarian Bengaluru demo profile avoiding peanuts, with a ₹500 budget. The account button also supports existing Commerce logins.

* **Local demo** works without an API key. Select **Chaat Hub menu**, add the dosa, type “make it two”, then “swap the dosa for something less spicy”. Pick a replacement. Select **Review order**, check the preview, then answer “yes” or “no”. Try `set D0001 6` with the dosa in the cart to see the second approval.
* **Groq mode** enables free-form requests. Set `GROQ_API_KEY` in the root `.env` and restart. `GROQ_MODEL` defaults to `llama-3.3-70b-versatile`. Chat, food preferences, cart and relevant tool data go to Groq. Keep credentials out of messages. The key stays on the agent server.

For development, start Commerce below and run `uv run --all-packages uvicorn twiggy_genie.main:app --port 8001` and `npm run dev --prefix apps/web` in separate terminals. The agent uses one local worker.

### Run Commerce and MCP alone

```powershell
uv run --all-packages uvicorn twiggy_mcp.main:create_app --factory --reload --reload-dir apps/commerce/src --reload-dir apps/mcp/src
```

Open [Swagger UI](http://127.0.0.1:8000/docs) or check [database connectivity](http://127.0.0.1:8000/health). Stop Uvicorn with Ctrl+C. To stop the project-local cluster, use the same `pg_ctl.exe` with `-D .local/pgdata stop`.

## Evaluate Phase 5

Start PostgreSQL and run from the repository root. The runner starts its own services and creates a temporary schema. The live command sends benchmark data to Groq and may incur charges. Set `GROQ_API_KEY` and `GROQ_MODEL=openai/gpt-oss-20b` in the root `.env` to reproduce the configuration.

```powershell
uv run --all-packages python -m evals.run
uv run --all-packages python -m evals.run --live
Start-Process .local/evals/live.html
```

| v1 run | Tasks passed | Purchases completed | Detected violations | Tools / intent | Median / p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Local | 25/40 | 0/8 | 0 | 1.30 | 0.087 / 0.156 s |
| Live hybrid | 26/40 | 1/8 | 0 | 1.65 | 0.107 / 33.744 s |

The live run used Groq on 10 intents. It consumed 41,353 tokens at an estimated $0.007865. The checks cover structured output and stored state. Free-form advice can escape them. See the [rubric, failure breakdown and pricing](evals/README.md).

## Test logins

For passwordless testing, set `ENABLE_EVAL_TOKEN=true` in [the environment file](.env.example) before starting the isolated judging instance. This allows anyone with access to create demo accounts. Disable it on ordinary deployments. For a hosted test, replace the local API base with the site's HTTPS origin followed by `/api`.


```powershell
$api = 'http://127.0.0.1:8000/api'
$body = '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
$session = Invoke-RestMethod -Method Post -Uri "$api/eval/token" -ContentType 'application/json' -Body $body
$headers = @{ Authorization = "Bearer $($session.token)" }
Invoke-RestMethod -Uri "$api/me" -Headers $headers
```

Each call returns `{"token":"..."}` for a fresh user. Tokens last 24 hours by default. Regular accounts use `POST /api/auth/signup` and `POST /api/auth/login`. Supply both `lat` and `lng` on signup or evaluation for a specific destination. Otherwise the API estimates from the user's city.

For a reusable test login, run this once after setting `$api` above. Enter the generated email and password in the web account dialog. Keep them private.

```powershell
$email = "judge-$([guid]::NewGuid().ToString('N'))@example.com"
$password = [guid]::NewGuid().ToString('N')
$signup = @{ email=$email; password=$password; city='Bengaluru'; address='Demo address'; diet='veg'; allergens=@('peanut') }
$null = Invoke-RestMethod -Method Post -Uri "$api/auth/signup" -ContentType 'application/json' -Body ($signup | ConvertTo-Json)
Write-Host "Email $email" "Password $password"
```

## Connect an MCP client

Select **Streamable HTTP**, use `http://127.0.0.1:8000/mcp` and set the `Authorization` header to `Bearer <token>`. Keep the token out of chat and tool arguments. In the same PowerShell session, try [MCP Inspector](https://modelcontextprotocol.io/docs/tools/inspector) with Node.js and npm installed.

```powershell
$mcp = 'http://127.0.0.1:8000/mcp'
npx -y @modelcontextprotocol/inspector@2.20.0 --cli $mcp --transport http --header "Authorization: Bearer $($session.token)" --method tools/list
npx -y @modelcontextprotocol/inspector@2.20.0 --cli $mcp --transport http --header "Authorization: Bearer $($session.token)" --method tools/call --tool-name view_cart
```

1. Use `search_restaurants`, then `get_menu` with `restaurant_id`. Try `R001`.
2. Use `add_to_cart` with `dish_id` set to `D0001`, then `view_cart`. The optional `operation` accepts `add`, `set` or `remove`.
3. Call `preview_order` and review the items, total, address and ETA. After approval, pass its `confirmation_id`, `cart.total` as `expected_total` and `confirmed=true` to `place_order`. A new preview, any cart edit or five minutes invalidates the ID.
4. Use the returned `id` as `order_id` for `track_order` or `cancel_order`.

For remote access, set `MCP_PUBLIC_ORIGIN` to the site's exact HTTPS origin without a path and restart. Use that origin with `/mcp` and a bearer token. The default MCP host allowlist is local only.

## Try a simulated order over REST

With the fresh test account above, add one ₹343 dosa and review the cart.

```powershell
$post = @{ Method = 'Post'; Headers = $headers; ContentType = 'application/json' }
Invoke-RestMethod @post -Uri "$api/cart/items" -Body '{"dish_id":"D0001","quantity":1}'
$preview = Invoke-RestMethod @post -Uri "$api/orders/preview"
$preview | ConvertTo-Json -Depth 6
```

After checking the items, address and total, confirm within five minutes and poll the order.

```powershell
$approval = @{ confirmation_id = $preview.confirmation_id; expected_total = $preview.cart.total; confirmed = $true } | ConvertTo-Json
$order = Invoke-RestMethod @post -Uri "$api/orders" -Body $approval
Invoke-RestMethod -Uri "$api/orders/$($order.id)" -Headers $headers
```

- Use `PATCH /api/cart/items/{dish_id}` with `{"quantity":2}` to set a quantity. Use `DELETE` on that path to remove a dish or on `/api/cart` to clear the cart. Every edit invalidates the preview.
- Above ₹2,000 the first confirmation returns `reconfirmation_required` as an MCP tool error or HTTP 409. Ask for a second decision, then repeat the same order request with `"reconfirmed":true` added. Sending both approvals in the first request fails.
- `POST /api/orders/{order_id}/cancel` works during `PLACED` and `ACCEPTED`. The simulator advances every 15 seconds by default. Set `ORDER_STEP_SECONDS` before startup to adjust demo speed.

Run `uv run --all-packages pytest -q` against a development database with schema creation permission. Tests use isolated schemas. Run `uv run --all-packages ruff check apps` for linting.

## AI usage log

| Phase | AI assistance and verification |
| --- | --- |
| 1–2 | Codex assisted with FastAPI, database migrations, authentication, checkout and simulation. PostgreSQL tests exercise isolation, locking and guardrails. |
| 3 | Codex assisted with the MCP adapter and tests for authentication, schemas and confirmation. |
| 4 | Codex assisted with LangGraph, Groq tool calling and Next.js streaming. Browser tests exercise cart edits and approval. |
| 5 | Codex assisted with the evaluation runner, scoring rules, guardrails, reports and documentation. Groq supplied live model responses. The evaluator checks catalog and order records independently. |

At runtime Groq can propose searches and cart operations. The agent handles order approval in code and Commerce enforces the final checks. The local demo works without a model key.
