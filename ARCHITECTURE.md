# Twiggy Genie architecture

Solid arrows show the working Phase 2 backend. Dashed arrows show the planned assistant integrations. The simulator runs inside the API process.

```mermaid
flowchart LR
    Browser["Swagger UI or HTTP client"] -->|JSON and bearer token| API
    subgraph Current["Commerce service"]
        API["Commerce API<br/>FastAPI and Pydantic"] -->|Accounts and reads| DB[("PostgreSQL")]
        API -->|Cart and checkout| Rules["Guardrails layer<br/>Diet, allergens, availability and approval"]
        Rules -->|Validated writes| DB
        Worker["Async order simulator"] -->|Advance due orders| DB
        Seed["Catalog import<br/>JSON or CSV"] -->|Upsert by dataset ID| DB
    end
    Web["Web App<br/>Next.js"] -.->|Streaming chat| Agent["Genie Agent<br/>LangGraph and Groq"]
    Agent -.->|Tool calls| MCP["MCP Server<br/>Streamable HTTP at /mcp"]
    Remote["External MCP client"] -.->|Bearer token| MCP
    MCP -.->|Authenticated requests| API
```

## Repository layout

| Path | Responsibility | Phase |
| --- | --- | --- |
| `apps/commerce/src/twiggy_commerce/` | Accounts, catalog, cart, checkout, delivery and simulator | 1–2 |
| `apps/commerce/migrations/`, `apps/commerce/tests/` | Alembic revisions and PostgreSQL integration tests | 1–2 |
| `apps/mcp/` | Official Python MCP SDK and typed tools | 3, planned |
| `apps/genie/`, `apps/web/` | Ordering agent and interactive client | 4, planned |
| `evals/` | End-to-end evaluation against sample intents | 5, planned |

## How a request works

1. **Create an identity.** Signup hashes the password with Argon2id. Login verifies it. The optional eval route skips passwords and creates a distinct user on each call. It uses the supplied city as a placeholder address and maps `budget` to `default_budget`, defaulting to ₹500.
2. **Authenticate each request.** The API returns a random bearer token once. PostgreSQL stores its SHA-256 digest, expiry and user ID. FastAPI resolves the digest against unexpired rows. Cart and order queries take the owner ID exclusively from that lookup.
3. **Browse the catalog.** Restaurant search defaults to the user's city. When filtering by diet and maximum price, a single dish must satisfy both. Amounts are whole rupees. Menu responses include original dish IDs and allergen labels. Free-text restaurant descriptions stay in a deferred database column and are excluded from response schemas.
4. **Estimate delivery.** `delivery.py` computes the Haversine distance from restaurant to delivery coordinates. Travel minutes equal `ceil(distance_km × 60 / 25)`. Without coordinates, the average restaurant location in the user's city gives a labeled `city_estimate`. An unknown city without coordinates has no estimate and cannot check out. No street geocoding or live traffic is used.

Search adds the fastest matching dish's prep time to travel time. Menus use each dish's prep time. A cart assumes parallel cooking and uses its slowest dish. For example, the city-only Bengaluru profile and `D0001` have a 31-minute estimate in the v1 data, made up of 10 minutes of preparation and 21 minutes of travel.

## Walk through a checkout

1. **Edit the cart.** `cart.py` locks the authenticated user's row before any edit or checkout. Even an empty cart has a row to lock. Concurrent additions for the same user run in sequence. Each cart holds dishes from one restaurant, with 1–99 units per dish. POST increments and PATCH replaces the quantity. Removal stays available if the restaurant closes.
2. **Check the dish.** `guardrails.py` checks the dataset's `is_open` flag, diet and allergen tags on writes, preview and placement. `open_hours` is informational. Jain requires a vegetarian dish with `jain_friendly=true`. Eggetarian permits vegetarian and egg dishes. The catalog labels dairy, egg, gluten, peanut, shellfish, soy and tree nuts. Unknown profile allergens block ordering because the catalog cannot verify them. All checks depend on the dataset's labels.
3. **Review and confirm.** `orders.py` stores one five-minute preview per user, including item details, quantities, prices and destination. Edits discard it. Placement reloads the catalog under shared locks, repeats the rules and checks both the snapshot and the expected total. The default budget triggers a warning. Above ₹2,000 the first approval records a pending second decision and returns HTTP 409. Only a later explicit reconfirmation can place the order. A new preview resets both decisions.
4. **Commit once.** The order, line items at their original unit prices, cart removal and preview removal commit in one transaction. If the transaction fails, the cart survives. Two simultaneous checkouts of one cart produce one order. The second request sees an empty cart.

Phase 2 checks explicit API inputs. The current preview belongs to the account, so two clients on the same account share the latest preview. Phase 3 will require a specific `confirmation_id` for MCP placement. Phase 4 will collect the human's answer in chat.

## Simulated delivery

```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED
    ACCEPTED --> PREPARING
    PREPARING --> OUT_FOR_DELIVERY
    OUT_FOR_DELIVERY --> DELIVERED
    PLACED --> CANCELLED
    ACCEPTED --> CANCELLED
    DELIVERED --> [*]
    CANCELLED --> [*]
```

`main.py` starts and stops `simulator.py` with the FastAPI lifespan. PostgreSQL stores each order's next deadline. Workers use `FOR UPDATE SKIP LOCKED` to take due rows in short transactions. They advance one state per poll and resume overdue orders after restarts. Cancellation locks the same row and clears the deadline. Both terminal states stop advancing. The demo clock defaults to 15 seconds per stage and runs independently of the customer-facing ETA.

## Data lifecycle

The seed command verifies the pinned ZIP, reads only the restaurant and dish members, validates rows, then upserts both tables in one transaction. It preserves IDs such as `R001` and `D0001`. The archive contains 430 dishes with spice level zero, so validation accepts 0–5. The 40 intents remain in the local ZIP for Phase 5.
