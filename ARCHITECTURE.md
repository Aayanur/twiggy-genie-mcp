# Twiggy Genie architecture

Phase 5 runs Next.js on port 3000, one Genie worker on 8001 and the shared Commerce API, MCP endpoint and simulator on 8000.

```mermaid
flowchart LR
    Browser["Swagger UI or HTTP client"] -->|JSON and bearer token| API
    Remote["External MCP client"] -->|Bearer token| MCP
    subgraph Current["Twiggy Genie"]
        MCP["MCP Server<br/>Streamable HTTP at /mcp"] -->|In-process HTTP requests| API
        API["Commerce API<br/>FastAPI and Pydantic"] -->|Accounts and reads| DB[("PostgreSQL")]
        API -->|Cart and checkout| Rules["Guardrails layer<br/>Diet, allergens, availability and approval"]
        Rules -->|Validated writes| DB
        Worker["Async order simulator"] -->|Advance due orders| DB
        Seed["Catalog import<br/>JSON or CSV"] -->|Upsert by dataset ID| DB
    end
    Web["Web App<br/>Next.js"] <-->|Chat and streamed events| Agent["Genie Agent<br/>LangGraph"]
    Agent <-->|Optional tool planning| Groq["Groq"]
    Agent -->|Authenticated tool calls| MCP
    Web -->|Accounts, cart refresh and order history| API
    Agent -->|Profile, cart and order history| API
    Agent -->|Order status via SSE| Web
    Eval["Evaluation runner"] -->|Chat and simulated approvals| Agent
    Eval -->|Fresh tokens and state checks| API
```

The [Render deployment](deploy/render.md) serves the exported Next.js files and both APIs in one Python process. Genie still uses HTTP over the loopback interface to reach MCP. The simulator checks persisted deadlines on startup and waits on a process-local event when no orders are active. Checkout signals the worker after commit. The platform readiness check avoids database reads so Neon can suspend idle compute.

## Data model

```mermaid
erDiagram
    users ||--o{ access_tokens : authenticates
    users ||--o{ cart_items : owns
    users ||--o| checkout_reviews : reviews
    users ||--o{ orders : places
    restaurants ||--o{ dishes : offers
    restaurants ||--o{ orders : receives
    dishes ||--o{ cart_items : appears_in
    orders ||--|{ order_items : contains
    dishes ||--o{ order_items : identifies
```

Each cart line is unique by user and dish. The review stores one JSONB snapshot per user, a unique confirmation ID, an expiry and the second-approval flag. Order lines preserve quantity and unit price at purchase. See [SQLAlchemy models](apps/commerce/src/twiggy_commerce/models.py).

## Trade-offs

| Choice | Benefit | Cost |
| --- | --- | --- |
| One Genie worker with in-memory conversations | Serializes turns for each session with little setup | A restart loses chat context. Durable carts and orders remain in PostgreSQL. Horizontal scaling needs shared session state. |
| Database locks and short-lived reviews | Concurrent checkouts cannot consume the same cart twice | Writes for a single shopper wait on one another. A cart change requires a new preview. |
| Scheduled database transitions with SSE polling | Delivery resumes after a restart without a queue service | Each active stream makes a read every two seconds and can miss short-lived intermediate states. |
| Rules for common requests and Groq for free-form requests | Limits latency and model cost for known commands | Different routes handle different tasks. Aggregate success alone hides weak purchase completion. |

## Repository layout

| Path | Responsibility | Phase |
| --- | --- | --- |
| `apps/commerce/src/twiggy_commerce/` | Accounts, catalog, cart, checkout, delivery and simulator | 1–3 |
| `apps/commerce/migrations/`, `apps/commerce/tests/` | Alembic revisions and PostgreSQL integration tests | 1–3 |
| `apps/mcp/src/twiggy_mcp/`, `apps/mcp/tests/` | Authenticated transport, typed tools and protocol tests | 3 |
| `apps/genie/`, `apps/web/` | Ordering agent and interactive client | 4 |
| `evals/` | Isolated HTTP evaluation, scoring and offline reports | 5 |

## Follow a chat turn

1. Next.js proxies same-origin calls to FastAPI. The browser stores a bearer token in tab session storage. The agent checks the profile and refreshes the cart. A token digest selects an in-memory conversation with a lock and a 30-minute idle timeout. Restarting the agent clears the conversation and requires a fresh preview.
2. LangGraph routes explicit controls directly. For free-form requests Groq receives six discovered tool schemas, recent conversation, preferences and cart context. Tool calls and response text stream back as newline-delimited JSON. The graph caps planning at seven tool steps. Without a key the local parser handles searches, menu choices, quantity edits and milder swaps.
3. The order preview displays the items, total, address, ETA and expiry. The server holds the Commerce confirmation ID. The browser receives a separate random challenge that identifies the displayed question. Only an exact “yes” after trimming and case folding with the current challenge can reach the approval node. The first high-value confirmation consumes that challenge and issues another for the same Commerce preview. Other messages clear the pending question.
4. The model cannot invoke placement or cancellation. Cancellation uses an explicit command for the last order in the conversation. Swaps are two separate cart edits. A rejected replacement leaves the old item in place, but a failure after addition can leave both dishes. Inspect the cart before retrying.

## Follow a tool call

1. **Connect.** An MCP client sends JSON-RPC to `/mcp`. The gateway in `twiggy_mcp/main.py` checks one bearer header through `GET /api/me`, including on initialization and discovery. The [official Python SDK](https://py.sdk.modelcontextprotocol.io/run/asgi/) handles the stateless Streamable HTTP transport and checks the host and browser origin. The application starts its session manager alongside FastAPI and stops both together.
2. **Discover.** The SDK derives input and output schemas for `tools/list` from the annotated functions in `tools.py`. Each result is an object, including the `restaurants` list wrapper. The read-only hints help clients display tools. The Commerce API enforces permissions.
3. **Call.** For example, `add_to_cart(dish_id="D0001")` calls `POST /api/cart/items`. HTTPX forwards the bearer header directly to FastAPI through an in-process ASGI transport. The client lives for one incoming request. Each Commerce route checks the token again, so the trade-off for reusing the REST boundary is a second authentication lookup. The model supplies neither credentials nor an owner ID.
4. **Respond.** Pydantic validates successful responses before the SDK emits structured content. Commerce conflicts become MCP tool errors with stable codes such as `allergen_conflict`. Invalid credentials fail at the HTTP boundary with 401. Cart, order and preview state live in PostgreSQL across requests and restarts.

## How Commerce handles a request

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

**Why the ID matters.** Every preview replaces the previous one with a fresh UUID, even if the total is unchanged. Both REST and MCP placement require that ID, the matching user, a live database deadline, the same snapshot, the expected total and a true boolean approval. A second tab cannot place the latest cart with an older preview. A high-value second decision uses the same ID. Genie collects the customer's answers in chat. The server can validate the sequence of decisions, but it cannot prove that a human supplied them.

**Lost responses.** Checkout consumes the preview. Replaying its ID cannot buy a second order. If the response was lost after commit, inspect `GET /api/orders` before starting another checkout. The server does not replay the original response for a retry.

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

The seed command verifies the pinned ZIP, validates the catalog and upserts both tables in one transaction. It preserves IDs such as `R001` and `D0001`. The archive contains 430 dishes with spice level zero, so validation accepts 0–5.

## Phase 5 evaluation and chat

The [runner](evals/README.md) reads all 40 intents from the same archive. It runs the services on temporary loopback ports against an isolated PostgreSQL schema and drops that schema on exit. A fresh account per case keeps previous orders out of the next case.

* The agent routes simple catalog filters through deterministic rules. Groq rate limits can trigger two bounded retries before output starts. Tool calls are never replayed by this retry loop. The chat trace shows pending tools and waits.
* An explicit spending limit persists in the chat until checkout or `clear budget`. Commerce rolls back over-limit edits. The profile's default budget remains advisory.
* Genie derives up to three distinct restaurant IDs from the user's recent non-cancelled orders. “My usual” opens the latest menu. Checkout still requires approval.
* The web client opens an authenticated SSE stream at `/genie/orders/{order_id}/events`. Genie polls the owner-checked Commerce endpoint every two seconds and streams changes until cancellation or delivery. The browser buffers incomplete frames. Both chat and order streams use `no-transform` to prevent proxy compression delays.
