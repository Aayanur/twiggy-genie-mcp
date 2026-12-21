# Twiggy Genie architecture

Solid arrows show working Phase 1 paths. Dashed arrows show planned work. Only the Commerce API and seed command currently access PostgreSQL.

```mermaid
flowchart LR
    Browser["Swagger UI or HTTP client"] -->|JSON and bearer token| API
    subgraph Current["Phase 1"]
        API["Commerce API<br/>FastAPI and Pydantic"] -->|SQLAlchemy and asyncpg| DB[("PostgreSQL")]
        Seed["Catalog import<br/>JSON or CSV"] -->|Upsert by dataset ID| DB
    end
    Web["Web App<br/>Next.js"] -.->|Streaming chat| Agent["Genie Agent<br/>LangGraph and Groq"]
    Agent -.->|Tool calls| MCP["MCP Server<br/>Streamable HTTP at /mcp"]
    Remote["External MCP client"] -.->|Bearer token| MCP
    MCP -.->|Authenticated requests| API
    API -.->|Cart and order writes| Rules["Guardrails layer<br/>inside Commerce API"]
    Rules -.->|Validated changes| DB
```

## Repository layout

| Path | Responsibility | Phase |
| --- | --- | --- |
| `apps/commerce/src/twiggy_commerce/` | API, database models, authentication and seed command | 1 |
| `apps/commerce/migrations/`, `apps/commerce/tests/` | Alembic revisions and PostgreSQL integration tests | 1 |
| `apps/mcp/` | Official Python MCP SDK and typed tools | 3, planned |
| `apps/genie/`, `apps/web/` | Ordering agent and interactive client | 4, planned |
| `evals/` | End-to-end evaluation against sample intents | 5, planned |

## How a request works

1. **Create an identity.** Signup hashes the password with Argon2id. Login verifies it. The optional eval route skips passwords and creates a distinct user on each call. It uses the supplied city as a placeholder address and maps `budget` to `default_budget`, defaulting to ₹500.
2. **Authenticate each request.** The API returns a random bearer token once. PostgreSQL stores its SHA-256 digest, expiry and user ID. FastAPI resolves the digest against unexpired rows. Cart and order queries take the owner ID exclusively from that lookup.
3. **Browse the catalog.** Restaurant search defaults to the user's city. When filtering by diet and maximum price, a single dish must satisfy both. Amounts are whole rupees. Menu responses include original dish IDs and allergen labels. Free-text restaurant descriptions stay in a deferred database column and are excluded from response schemas.
4. **Keep checkout unavailable.** Phase 1 exposes no cart or order mutations. Phase 2 will enforce diet, allergy, availability and high-value rules in commerce code and add ETA and order progression. Phase 3 will add preview-bound confirmation IDs and expose the same capabilities through MCP.

## Data lifecycle

The seed command verifies the pinned ZIP, reads only the restaurant and dish members, validates rows, then upserts both tables in one transaction. It preserves IDs such as `R001` and `D0001`. The archive contains 430 dishes with spice level zero, so validation accepts 0–5. The 40 intents remain in the local ZIP for Phase 5.
