# Twiggy Genie

Twiggy Genie lets AI assistants search restaurants, manage a cart and place simulated orders through eight typed MCP tools. The API and MCP server share one PostgreSQL database and the same checkout rules. No restaurant receives an order or payment. See [the architecture](ARCHITECTURE.md) for the request flow.

## Run from the repository root

Use [uv](https://docs.astral.sh/uv/), Python 3.12–3.14, and a running PostgreSQL database. For a **new checkout**, create an empty database owned by your development role, copy `.env.example` to `.env`, and set `DATABASE_URL` with the `postgresql+asyncpg://` prefix. Then run the following in PowerShell.

```powershell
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

### Run the Phase 4 web app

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

## Get a test token

Set `ENABLE_EVAL_TOKEN=true` in `.env` before starting the API for local evaluation. Disable it outside testing because anyone with access to this endpoint can create accounts.

```powershell
$api = 'http://127.0.0.1:8000/api'
$body = '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
$session = Invoke-RestMethod -Method Post -Uri "$api/eval/token" -ContentType 'application/json' -Body $body
$headers = @{ Authorization = "Bearer $($session.token)" }
Invoke-RestMethod -Uri "$api/me" -Headers $headers
```

Each call returns `{"token":"..."}` for a fresh user. Tokens last 24 hours by default. Regular accounts use `POST /api/auth/signup` and `POST /api/auth/login`. Supply both `lat` and `lng` on signup or evaluation for a specific destination. Otherwise the API estimates from the user's city.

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

For remote access, put the service behind an HTTPS proxy that preserves the host and authorization headers. Set `MCP_PUBLIC_ORIGIN=https://orders.example.org` to your actual origin without a path and `ENABLE_EVAL_TOKEN=false`. Restart and use `https://orders.example.org/mcp` with a regular login token. The default MCP host allowlist is local only.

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
