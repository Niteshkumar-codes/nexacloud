<h1 align="center">
  <br/>
  🚀 NexaCloud
  <br/>
</h1>

<h3 align="center">AI-Powered Cloud Operations & Observability Platform</h3>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.13-blue?logo=python" />
  <img src="https://img.shields.io/badge/FastAPI-0.115-green?logo=fastapi" />
  <img src="https://img.shields.io/badge/React-18-61DAFB?logo=react" />
  <img src="https://img.shields.io/badge/PostgreSQL-16-336791?logo=postgresql" />
  <img src="https://img.shields.io/badge/Redis-7-DC382D?logo=redis" />
  <img src="https://img.shields.io/badge/Gemini-AI-4285F4?logo=google" />
  <img src="https://img.shields.io/badge/Docker-ready-2496ED?logo=docker" />
</p>

---

## 📌 What is NexaCloud?

NexaCloud is a **cloud-native observability and AI operations platform** that:

- Collects and validates application logs via REST APIs
- Detects anomalies and auto-creates incidents using rule-based logic
- Runs background processing workers via Redis Streams
- Provides AI-powered root-cause analysis using Google Gemini
- Implements Retrieval-Augmented Generation (RAG) with ChromaDB
- Visualises metrics through a React dashboard + Grafana
- Supports Docker Compose and AWS deployment

> Built as a portfolio project demonstrating cloud engineering, AI integration, and distributed systems.

---

## 🏗️ Architecture Overview

```
┌───────────────────────────────────────────────────────────┐
│                        React Dashboard                     │
│            (Vite + TypeScript + Tailwind + Recharts)        │
└────────────────────────────┬──────────────────────────────┘
                             │ REST / WebSocket
┌────────────────────────────▼──────────────────────────────┐
│                      FastAPI Backend                        │
│  Auth │ Log Ingestion │ Incidents │ Metrics │ AI RCA        │
└──┬────────────────────┬────────────────────────────────────┘
   │                    │
   ▼                    ▼
PostgreSQL          Redis Streams
(source of truth)   (async events)
                         │
                         ▼
                   Background Workers
                   (incident detection,
                    anomaly scoring)
                         │
                         ▼
              Gemini AI + ChromaDB (RAG)
```

---

## 📂 Project Structure

```
nexacloud/
├── backend/                # FastAPI application
│   ├── app/
│   │   ├── api/            # Route handlers
│   │   ├── core/           # Config, security, database
│   │   ├── models/         # SQLAlchemy models
│   │   ├── schemas/        # Pydantic schemas
│   │   ├── repositories/   # DB access layer
│   │   ├── services/       # Business logic
│   │   ├── workers/        # Redis Stream consumers
│   │   └── ai/             # Gemini + RAG integration
│   ├── alembic/            # Database migrations
│   ├── tests/              # Pytest test suite
│   └── requirements.txt
├── frontend/               # React + Vite dashboard
├── infrastructure/         # Terraform + Docker
├── docs/                   # Architecture and progress docs
├── scripts/                # Utility scripts
├── .github/workflows/      # GitHub Actions CI/CD
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## 🚀 Quick Start (Local Development)

### Prerequisites

- Python 3.13+
- Node.js 22+
- PostgreSQL 16+
- Redis 7+
- Docker (optional but recommended)

### Backend Setup

```bash
cd backend
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux/macOS
source .venv/bin/activate

pip install -r requirements.txt
cp ../.env.example ../.env
# Edit .env with your database credentials

# Run migrations
alembic upgrade head

# Start the server
uvicorn app.main:app --reload --port 8000
```

### Verify Health Endpoint

```bash
curl http://localhost:8000/health
```

Expected response:
```json
{
  "status": "healthy",
  "version": "0.1.0",
  "environment": "development"
}
```

---

## 📋 Development Phases

| Phase | Topic | Status |
|-------|-------|--------|
| 0 | Repository setup, FastAPI scaffold, health endpoint | ✅ Done |
| 1 | Auth, RBAC, PostgreSQL, Alembic | ⏳ Pending |
| 2 | Log ingestion API, validation, API-key auth | ⏳ Pending |
| 3 | Redis Streams, background workers, incident detection | ⏳ Pending |
| 4 | Incident lifecycle and alert management | ⏳ Pending |
| 5 | React dashboard and WebSocket updates | ⏳ Pending |
| 6 | Prometheus, Grafana and monitoring | ⏳ Pending |
| 7 | Gemini AI, RAG and root-cause analysis | ⏳ Pending |
| 8 | Docker and AWS integration | ⏳ Pending |
| 9 | GitHub Actions, Terraform and CI/CD | ⏳ Pending |
| 10 | Security, testing, docs and release | ⏳ Pending |

---

## 🔗 API Documentation

After starting the backend, visit:

- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc
- **OpenAPI JSON**: http://localhost:8000/openapi.json

---

## 📄 Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Project Progress](docs/PROJECT_PROGRESS.md)
- [Technical Decisions](docs/DECISIONS.md)
- [Learning Notes](docs/LEARNING_NOTES.md)

---

## 👨‍💻 Author

**Nitesh Kumar** — B.Tech CSE 2027<br>
Built as a full-stack portfolio project demonstrating Python backend engineering, cloud operations, and AI integration.


---

## 📜 License

MIT License — see [LICENSE](LICENSE) for details.
