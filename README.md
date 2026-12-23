# Twiggy Genie

Twiggy Genie is a food ordering backend for AI assistants. Phase 2 supports accounts, catalog search, delivery estimates, protected carts, checkout and simulated delivery. All orders stay in PostgreSQL. No restaurant receives an order or payment. See [ARCHITECTURE.md](ARCHITECTURE.md) for the request flow and planned MCP integration.

## Run from the repository root

Use [uv](https://docs.astral.sh/uv/), Python 3.12–3.14, and a running PostgreSQL database. For a **new checkout**, create an empty database owned by your development role, copy `.env.example` to `.env`, and set `DATABASE_URL` with the `postgresql+asyncpg://` prefix. Then run the following in PowerShell.

```powershell
uv sync --all-packages --locked
```

The seed command downloads the [v1 ZIP](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip) into `.local/`, verifies its checksum and upserts 120 restaurants and 3,000 dishes by ID. It uses JSON by default. Pass `--format csv` for CSV or `--zip PATH` for a local copy of the same archive.

### Start the API

On Windows, if this checkout already has a stopped cluster in `.local/pgdata` and a matching `.env`, start it first.

```powershell
& "$env:ProgramFiles\PostgreSQL\18\bin\pg_ctl.exe" -D .local/pgdata -l .local/postgres.log start
```

Run the following for both fresh and Phase 1 databases. Skip the seed command if the catalog is already loaded.

```powershell
uv run --all-packages alembic upgrade head
uv run --all-packages twiggy-seed
uv run --all-packages uvicorn twiggy_commerce.main:create_app --factory --reload --reload-dir apps/commerce/src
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
Invoke-RestMethod -Uri "$api/restaurants?diet=veg&max_price=350&max_eta_minutes=35" -Headers $headers
Invoke-RestMethod -Uri "$api/restaurants/R001/menu" -Headers $headers
```

Each call returns `{"token":"..."}` for a fresh user. Tokens last 24 hours by default. Regular accounts use `POST /api/auth/signup` and `POST /api/auth/login`. Supply both `lat` and `lng` on signup or evaluation for a specific destination. Otherwise the API estimates from the user's city.

## Try a simulated order

With the fresh test account above, add one ₹343 dosa and review the cart.

```powershell
$post = @{ Method = 'Post'; Headers = $headers; ContentType = 'application/json' }
Invoke-RestMethod @post -Uri "$api/cart/items" -Body '{"dish_id":"D0001","quantity":1}'
$preview = Invoke-RestMethod @post -Uri "$api/orders/preview"
$preview | ConvertTo-Json -Depth 6
```

After checking the items, address and total, confirm within five minutes and poll the order.

```powershell
$approval = @{ expected_total = $preview.cart.total; confirmed = $true } | ConvertTo-Json
$order = Invoke-RestMethod @post -Uri "$api/orders" -Body $approval
Invoke-RestMethod -Uri "$api/orders/$($order.id)" -Headers $headers
```

- Use `PATCH /api/cart/items/{dish_id}` with `{"quantity":2}` to set a quantity. Use `DELETE` on that path to remove a dish or on `/api/cart` to clear the cart. Every edit invalidates the preview.
- Above ₹2,000 the first confirmation returns HTTP 409 with `detail.code=reconfirmation_required`. Ask for a second decision, then repeat the same order request with `"reconfirmed":true` added. Sending both approvals in the first request fails.
- `POST /api/orders/{order_id}/cancel` works during `PLACED` and `ACCEPTED`. The simulator advances every 15 seconds by default. Set `ORDER_STEP_SECONDS` before startup to adjust demo speed.

Run `uv run --all-packages pytest -q` against a development database with schema creation permission. Tests use isolated schemas. Run `uv run --all-packages ruff check apps` for linting.
