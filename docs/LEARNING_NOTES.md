# NexaCloud — Learning Notes

> These notes explain key concepts in simple Hinglish for revision and interviews.

---

## Phase 0 Concepts

---

### 1. FastAPI App Factory Pattern (`app/main.py`)

**Kya hai?**
App ko seedha module level pe create karne ke bajaay, ek `create_app()` function mein wrap karte hain.

**Kyun?**
- Testing mein alag config ke saath alag app instance bana sakte hain
- Circular import avoid hota hai
- Flask se borrow kiya pattern — industry standard hai

**Interview mein bolna:**
> "We use the app factory pattern to separate app creation from app instantiation. This makes testing easier because we can pass different configurations to `create_app()` without module-level side effects."

---

### 2. Pydantic-settings — Configuration Management

**Kya hai?**
Environment variables ko Python class ke form mein type-safe tarike se read karta hai.

**Kyun important hai?**
- Agar koi required env variable missing ho, toh app start hote hi crash kar deta hai — better than silent failures at runtime
- `.env` file se automatically values load karta hai
- `lru_cache` se ek hi baar `.env` read hoti hai

**Real-world use:**
AWS Lambda, Kubernetes pods, Docker containers — sab jagah environment variables se config inject hoti hai. Yahi pattern use hota hai.

---

### 3. Health vs Readiness Probes

**Liveness probe** (`/health`):
- Question: "Kya process zinda hai?"
- Agar return 200 → process alive
- Kubernetes isko fail hone par container restart karta hai

**Readiness probe** (`/health/ready`):
- Question: "Kya app traffic handle karne ke liye ready hai?"
- Database connected? Redis connected? External APIs reachable?
- Agar fail → load balancer traffic send karna band kar deta hai (without restarting)

**Interview mein bolna:**
> "Liveness tells if the process is alive. Readiness tells if it can serve traffic. The difference matters during startup — the process may be alive but still loading configs or running migrations."

---

### 4. CORS — Cross-Origin Resource Sharing

**Kya hai?**
Browser security feature. Jab frontend (`localhost:5173`) backend (`localhost:8000`) ko call kare — different ports hain, isliye browser block karta hai unless backend explicitly allow kare.

**Kyun important hai?**
Production mein frontend aur backend alag domains pe hote hain. CORS properly configure na hone par API calls fail ho jaati hain.

---

### 5. Async Python in FastAPI

**Kya hai?**
`async def` endpoints event loop ko block nahi karte. Database ya external API ka wait karte waqt dusre requests handle ho sakte hain.

**Analogy:**
> Ek waiter jo ek table ka order deke doosre table pe chala jaata hai, instead of khade khade kitchen mein khaana banana dekhne ke (synchronous waiter).

**When to use `async def`:**
- Database queries
- Redis calls
- HTTP calls to external APIs
- File I/O

---

### 6. Repository Pattern

**Kya hai?**
Database access code ko service layer se alag rakhna. Repository sirf database se data laata/dalta hai. Business logic service mein hoti hai.

**Kyun?**
- Database change karo (PostgreSQL → MongoDB) → sirf repository change hoti hai
- Services unit test karna easy ho jaata hai (mock repository inject karo)
- Code clearly separated and readable

---

### 7. Redis Streams vs Pub/Sub

**Pub/Sub:**
- Message publish karo → jo currently subscribed hai usse milega
- Agar consumer offline tha → message lost

**Streams:**
- Messages durable hain (disk pe stored)
- Consumer groups: multiple workers ek stream read kar sakte hain
- Agar worker crash ho → message reprocess ho sakta hai
- Idempotency implement kar sakte hain

**Use case in NexaCloud:**
Log ingestion → Redis Stream → Worker processes → Incident created

---

## Upcoming Concepts (Phase 1+)

- JWT token structure and validation
- bcrypt password hashing — why not MD5/SHA
- SQLAlchemy async session management
- Alembic migrations — why not raw SQL
- RBAC roles and permissions
