# NexaCloud — Architecture Document

> Last updated: Phase 0 — Foundation Setup

---

## System Architecture

NexaCloud follows a **modular monolith** pattern that evolves into independently running background workers without jumping to microservices.

```
┌───────────────────────────────────────────────────────────────────────┐
│                           Client Layer                                 │
│                React Dashboard (Vite + TypeScript + Tailwind)          │
└──────────────────────────────────┬────────────────────────────────────┘
                                   │ HTTPS / WebSocket
┌──────────────────────────────────▼────────────────────────────────────┐
│                           API Gateway Layer                            │
│                      FastAPI (Python 3.13)                             │
│  ┌──────────┐ ┌──────────┐ ┌───────────┐ ┌──────────┐ ┌──────────┐  │
│  │  Auth    │ │  Logs    │ │ Incidents │ │ Metrics  │ │  AI RCA  │  │
│  │  Routes  │ │  Routes  │ │  Routes   │ │  Routes  │ │  Routes  │  │
│  └──────────┘ └──────────┘ └───────────┘ └──────────┘ └──────────┘  │
│                                                                        │
│  ┌──────────────────────────────────────────────────────────────────┐ │
│  │                       Service Layer                               │ │
│  │  AuthService │ LogService │ IncidentService │ MetricsService      │ │
│  └──────────────────────────────────────────────────────────────────┘ │
│                                                                        │
│  ┌──────────────────────────────────────────────────────────────────┐ │
│  │                     Repository Layer                              │ │
│  │  UserRepo │ LogRepo │ IncidentRepo │ AlertRepo                   │ │
│  └──────────────────────────────────────────────────────────────────┘ │
└──────┬──────────────────────────────────────────────────┬─────────────┘
       │                                                  │
       ▼                                                  ▼
┌──────────────┐                               ┌──────────────────────┐
│  PostgreSQL  │                               │   Redis Streams      │
│  (Source of  │                               │   (Async Event Bus)  │
│    Truth)    │                               └──────────┬───────────┘
└──────────────┘                                          │
                                               ┌──────────▼───────────┐
                                               │  Background Workers   │
                                               │  - Log Processor      │
                                               │  - Incident Detector  │
                                               │  - Alert Publisher    │
                                               └──────────┬───────────┘
                                                          │
                                               ┌──────────▼───────────┐
                                               │   AI Layer            │
                                               │  - Gemini API         │
                                               │  - ChromaDB (RAG)     │
                                               │  - LangGraph Agents   │
                                               └──────────────────────┘
```

---

## Layer Responsibilities

| Layer | Responsibility |
|-------|---------------|
| API Routes | HTTP handling, request validation, auth enforcement |
| Services | Business logic, orchestration, no DB access |
| Repositories | All database queries, no business logic |
| Models | SQLAlchemy table definitions |
| Schemas | Pydantic request/response validation |
| Workers | Redis Stream consumers, async processing |
| AI | Gemini RCA, ChromaDB RAG, LangGraph agents |

---

## Data Flow — Log Ingestion (Phase 2+)

```
Client App
    │
    │  POST /api/v1/logs  (with API key)
    ▼
FastAPI (validate schema + API key)
    │
    ├── Write raw log → PostgreSQL (immediately)
    │
    └── Publish event → Redis Stream "logs:raw"
                              │
                        Log Processor Worker
                              │
                    ┌─────────┴──────────┐
                    │                    │
              Error detected?      No error
                    │                    │
              Create Incident      Update log status
              in PostgreSQL             │
                    │                   │
              Publish alert        Stream ends
              → Redis "alerts"
                    │
              Alert Handler Worker
                    │
              Notify subscribers
              via WebSocket
```

---

## Database Schema Overview (Phase 1+)

```sql
users           → id, email, password_hash, role, api_key, created_at
applications    → id, name, owner_id, created_at
log_events      → id, app_id, level, message, metadata, timestamp, processed
incidents       → id, app_id, title, severity, status, root_cause, created_at
alerts          → id, incident_id, channel, status, sent_at
```

---

## Technology Decisions

See [DECISIONS.md](DECISIONS.md) for detailed reasoning behind each technology choice.
