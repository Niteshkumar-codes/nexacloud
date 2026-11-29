# NexaCloud — Technical Decisions Log

Each entry records: **What** was decided, **Why**, and **What alternatives were considered**.

---

## D-001 — FastAPI over Django/Flask

**Decision**: Use FastAPI as the web framework.

**Why**:
- Native async support (required for Redis Streams, WebSockets)
- Automatic OpenAPI documentation generation
- Pydantic integration for request/response validation
- Type-safety throughout the codebase
- Much higher throughput than Flask for I/O-bound workloads

**Alternatives considered**:
- Django REST Framework — too heavy, sync-first
- Flask — no native async, manual validation
- Starlette (raw) — too low-level for a portfolio project

---

## D-002 — Modular Monolith over Microservices

**Decision**: Start with a modular monolith, evolve background workers gradually.

**Why**:
- Zero-budget project — microservices require expensive orchestration (Kubernetes, service mesh)
- Easier to debug, test and understand
- Clean module boundaries now make extraction to services possible later
- Portfolio projects benefit from clear, navigable codebases

**Alternatives considered**:
- Full microservices from day 1 — too complex, too expensive
- Kafka instead of Redis Streams — over-engineered for this scale

---

## D-003 — PostgreSQL as Source of Truth

**Decision**: PostgreSQL stores all durable data.

**Why**:
- ACID transactions — essential for incident management
- Rich querying for log analytics
- Alembic migrations for schema evolution
- Free and open source, runs everywhere

**Alternatives considered**:
- MongoDB — no ACID for incident state; not suitable for relational incident data
- SQLite — not suitable for concurrent async workers

---

## D-004 — Redis Streams for Async Processing

**Decision**: Use Redis Streams as the async event bus.

**Why**:
- Consumer groups for competing workers
- Persistent (unlike Pub/Sub)
- Already using Redis for caching/sessions
- Much simpler than Kafka for this scale

**Alternatives considered**:
- Kafka — operational overhead, overkill for <10k events/s
- RabbitMQ — requires additional infrastructure

---

## D-005 — Pydantic-settings for Configuration

**Decision**: Use `pydantic-settings` for environment management.

**Why**:
- Type validation at startup (fail fast if config is wrong)
- `.env` file support out of the box
- `lru_cache` singleton pattern — efficient
- IDE autocompletion for all config fields

---

## D-006 — asyncpg over psycopg2

**Decision**: Use `asyncpg` as the PostgreSQL driver (via SQLAlchemy asyncio).

**Why**:
- Fully async — won't block the event loop
- Required by SQLAlchemy's `asyncio` extension
- Significantly higher throughput than `psycopg2`

---

## D-007 — React + Vite + Tailwind for Frontend

**Decision**: React with Vite bundler and Tailwind CSS.

**Why**:
- Vite: fastest dev server, modern ESM-first bundling
- Tailwind: utility-first, rapid UI development
- Recharts: React-native charting library for metrics
- Strong ecosystem alignment with TypeScript and component-based UI development

---

## D-008 — Gemini Flash for AI RCA

**Decision**: Use `gemini-1.5-flash` (not Pro) for root-cause analysis.

**Why**:
- 15 RPM free tier — sufficient for portfolio demo
- Faster response than Pro — better UX
- Flash is capable enough for log analysis tasks

---

## D-009 — ChromaDB for RAG Vector Store

**Decision**: Use ChromaDB as the local vector database.

**Why**:
- Runs in-process or as a server — zero extra infrastructure locally
- Python-native API
- Free and open source
- Integrates easily with LangGraph

**Alternatives considered**:
- Pinecone — requires paid account
- pgvector — adds complexity to PostgreSQL setup
- Weaviate — heavier infrastructure
