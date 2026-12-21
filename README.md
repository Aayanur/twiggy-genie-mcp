# Twiggy Genie

A food ordering backend for AI assistants. Phase 1 runs the FastAPI commerce service with PostgreSQL. It supports accounts, catalog search, menus, and private cart and order reads. Ordering and MCP come later. See [ARCHITECTURE.md](ARCHITECTURE.md) for the plan.

## Run from the repository root

Use [uv](https://docs.astral.sh/uv/), Python 3.12–3.14, and a running PostgreSQL database. For a **new checkout**, create an empty database owned by your development role, copy `.env.example` to `.env`, and set `DATABASE_URL` with the `postgresql+asyncpg://` prefix. Then run the following in PowerShell.

```powershell
uv sync --all-packages --locked
uv run --all-packages alembic upgrade head
uv run --all-packages twiggy-seed
```

The seed command downloads the [v1 ZIP](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip) into `.local/`, verifies its checksum and upserts 120 restaurants and 3,000 dishes by ID. It uses JSON by default. Pass `--format csv` for CSV or `--zip PATH` for a local copy of the same archive.

### Start the API

On Windows, if this checkout **already has** a stopped cluster in `.local/pgdata` and a matching `.env`, skip the new checkout steps and start that cluster.

```powershell
& "$env:ProgramFiles\PostgreSQL\18\bin\pg_ctl.exe" -D .local/pgdata -l .local/postgres.log start
```

```powershell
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
Invoke-RestMethod -Uri "$api/restaurants?diet=veg&max_price=350" -Headers $headers
Invoke-RestMethod -Uri "$api/restaurants/R001/menu" -Headers $headers
```

Each call to `POST /api/eval/token` returns `{"token":"..."}` for a fresh user. Tokens last 24 hours by default. Regular accounts use `POST /api/auth/signup` and `POST /api/auth/login`. Search defaults to the profile city. Diet and price filters are optional browsing filters. Cart and order routes are read-only.

Run `uv run --all-packages pytest -q` with PostgreSQL running. Tests migrate temporary schemas inside rolled-back transactions and require permission to create schemas. Run `uv run --all-packages ruff check apps` for linting.
