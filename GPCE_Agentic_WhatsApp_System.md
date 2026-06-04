# 🛡️ GPCE Insurance — Agentic WhatsApp AI System

> **Group of Policy and Claim Expert | PolicyBazaar PoSP Partner**
> Full-stack agentic AI bot built on Meta WhatsApp Cloud API + Claude + Redis + SQLite

---

## 📐 High-Level Architecture

```
Customer (WhatsApp)
        │
        ▼
Meta WhatsApp Cloud API
        │  POST /webhook/meta
        ▼
┌─────────────────────────────────┐
│  Layer 1 — Webhook Server       │  FastAPI · signature verify · dedup
│  webhook_server.py              │
└────────────────┬────────────────┘
                 │  enqueue()
                 ▼
┌─────────────────────────────────┐
│  Layer 2 — Message Queue        │  Redis (fallback: asyncio.Queue)
│  message_queue.py               │  FIFO · DLQ · dedup window
└────────────────┬────────────────┘
                 │  dequeue()
                 ▼
┌─────────────────────────────────┐
│  Layer 3 — Bot Engine           │  Async worker · Intent router
│  bot_engine.py                  │  Human handoff · Retry logic
└────────────────┬────────────────┘
                 │  generate()
                 ▼
┌─────────────────────────────────┐
│  Layer 4 — AI Layer             │  Claude Sonnet · Tool use loop
│  ai_layer.py                    │  Quote calc · Claim guide · Lead save
└────────────────┬────────────────┘
                 │  update/query
                 ▼
┌─────────────────────────────────┐
│  Layer 5 — CRM Layer            │  SQLite (→ PostgreSQL ready)
│  crm_layer.py                   │  Contacts · Leads · Messages · Score
└────────────────┬────────────────┘
                 │  REST API
                 ▼
┌─────────────────────────────────┐
│  Layer 6 — Agent Dashboard      │  HTML UI · Basic Auth · Manual send
│  dashboard.py + dashboard_ui.py │  Analytics · Lead pipeline · Test AI
└─────────────────────────────────┘
```

---

## 📁 Project Structure

```
gpce-agentic/
│
├── main.py                  ← Entry point · wires all layers · CLI modes
├── config.py                ← All settings from environment variables
│
├── webhook_server.py        ← Layer 1: FastAPI app · Meta webhook handler
├── message_queue.py         ← Layer 2: Redis queue · DLQ · dedup
├── bot_engine.py            ← Layer 3: Async worker · intent router · sender
├── ai_layer.py              ← Layer 4: Claude AI · tool use · agentic loop
├── crm_layer.py             ← Layer 5: SQLite CRM · contacts · leads · history
├── dashboard.py             ← Layer 6: REST API routes for agent dashboard
├── dashboard_ui.py          ← Layer 6: Embedded HTML single-page dashboard
│
├── requirements.txt         ← Python dependencies
├── .env.example             ← Environment variable template
├── Procfile                 ← Render / Railway deployment
└── gpce_agent.log           ← Auto-created runtime log
```

---

## ⚙️ Setup & Installation

### Prerequisites
- Python 3.11+
- Redis (optional — falls back to in-memory queue)
- Anthropic API key
- Meta WhatsApp Cloud API credentials

### Step 1 — Clone & install

```bash
git clone https://github.com/YOUR_USERNAME/gpce-agentic-whatsapp.git
cd gpce-agentic-whatsapp

python -m venv venv
source venv/bin/activate      # Linux / Mac
venv\Scripts\activate         # Windows

pip install -r requirements.txt
```

### Step 2 — Configure environment

```bash
cp .env.example .env
# Edit .env with your credentials
```

### Step 3 — Start Redis (optional but recommended)

```bash
# macOS
brew install redis && brew services start redis

# Ubuntu / Debian
sudo apt install redis-server && sudo systemctl start redis

# Docker
docker run -d -p 6379:6379 redis:alpine
```

### Step 4 — Run & test

```bash
# Interactive terminal test (no WhatsApp needed)
python main.py --test

# Scripted demo conversation
python main.py --demo

# Start production server
python main.py
```

---

## 🚀 Run Modes

| Command | Description |
|---|---|
| `python main.py` | Start full production server on port 8000 |
| `python main.py --test` | Interactive Hindi/English terminal chat |
| `python main.py --demo` | Scripted 7-message demo conversation |
| `uvicorn main:app --reload` | Dev mode with hot reload |

---

## 🌐 API Endpoints

### Webhook (Meta)

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/webhook/meta` | Meta webhook verification (hub.challenge) |
| `POST` | `/webhook/meta` | Inbound WhatsApp messages |

### System

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | Health check + queue depth |
| `GET` | `/health` | Redis, DB, worker status |
| `GET` | `/docs` | Auto-generated OpenAPI docs |

### Agent Dashboard (Basic Auth required)

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/dashboard/` | HTML dashboard UI |
| `GET` | `/dashboard/analytics` | Aggregate CRM + queue stats |
| `GET` | `/dashboard/contacts` | List contacts (filter by status) |
| `GET` | `/dashboard/contacts/{phone}` | Contact detail + history |
| `PATCH` | `/dashboard/contacts/{phone}` | Update contact fields |
| `GET` | `/dashboard/leads` | Lead pipeline (filter by stage) |
| `PATCH` | `/dashboard/leads/{id}` | Update lead stage/notes |
| `POST` | `/dashboard/leads/{phone}/create` | Create lead from contact |
| `GET` | `/dashboard/conversations/{phone}` | Full conversation history |
| `POST` | `/dashboard/message/send` | Send manual message as agent |
| `POST` | `/dashboard/test/ai` | Test AI without WhatsApp |
| `GET` | `/dashboard/queue/stats` | Queue + DLQ stats |
| `POST` | `/dashboard/queue/clear-dlq` | Clear dead letter queue |

---

## 🧩 Layer Details

### Layer 1 — Webhook Server (`webhook_server.py`)

- Built on **FastAPI** for native async and auto-generated docs
- Validates Meta's `X-Hub-Signature-256` HMAC signature on every request
- Returns `200 OK` immediately — processes payload in `BackgroundTask` to avoid Meta retries
- Parses text, interactive buttons, media, and location message types
- Deduplicates message IDs via Redis `SETEX` (60-second window)

### Layer 2 — Message Queue (`message_queue.py`)

- **Primary**: Redis `RPUSH`/`BLPOP` for distributed queue
- **Fallback**: Python `asyncio.Queue` if Redis is unavailable
- **Dead Letter Queue (DLQ)**: Failed messages moved to `gpce:dlq` key for inspection
- Tracks `processed` and `failed` counters for monitoring
- `is_duplicate()` check prevents double-processing Meta retries

### Layer 3 — Bot Engine (`bot_engine.py`)

- Runs as an **async worker loop** — continuously polls the queue
- **Intent detection** via regex patterns across 13 intent categories
- Routes simple intents (greeting, thanks, menu) to instant template replies
- Routes complex intents (health, car, life, claim, quote) to AI layer
- **Lead extraction**: parses name, city, and interest from natural language
- **Human escalation**: triggers Slack notification and marks contact for follow-up
- **WhatsApp Sender**: async httpx with 3 retries and exponential backoff

### Layer 4 — AI Layer (`ai_layer.py`)

Agentic Claude integration with **tool use**:

| Tool | Trigger | Output |
|---|---|---|
| `calculate_health_premium` | "quote", "premium", health insurance ask | Annual + monthly premium estimate |
| `calculate_motor_premium` | Car / bike insurance premium query | OD + TP + GST breakdown |
| `get_claim_process` | "claim", "file a claim" | Step-by-step claim guide |
| `save_lead` | Customer expresses purchase intent | CRM lead record created |

**Agentic loop**: Claude may call multiple tools sequentially (e.g., calculate quote → save lead) before returning a final text response. Loop runs max 5 iterations.

### Layer 5 — CRM Layer (`crm_layer.py`)

SQLite database with 4 tables:

| Table | Purpose |
|---|---|
| `contacts` | One row per WhatsApp number · name, city, interest, status, lead score |
| `messages` | Every inbound and outbound message logged with timestamp |
| `leads` | Qualified lead pipeline · stage tracking (new → contacted → qualified → converted) |
| `activities` | Audit timeline · every action by bot or human agent |

**Lead Scoring** (0–100):
- Name captured: +15
- City captured: +10
- Interest identified: +20
- Status = interested: +25
- Escalated to human: +10
- 5+ messages: +10

### Layer 6 — Agent Dashboard (`dashboard.py` + `dashboard_ui.py`)

- **Protected** by HTTP Basic Auth (configure via `DASHBOARD_USERNAME` / `DASHBOARD_PASSWORD`)
- **Single-page HTML UI** embedded in Python — no frontend build step needed
- **Live analytics**: auto-refreshes every 15 seconds
- **Manual messaging**: agent can send messages directly to any contact
- **Conversation viewer**: full chat history per user with inbound/outbound bubbles
- **Lead pipeline**: view and update lead stages
- **AI tester**: test bot responses without sending WhatsApp messages
- **Queue inspector**: view DLQ for failed messages

---

## 🔧 Configuration Reference (`.env`)

| Variable | Required | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | ✅ | Claude API key from console.anthropic.com |
| `META_ACCESS_TOKEN` | ✅ | WhatsApp Cloud API access token |
| `META_PHONE_NUMBER_ID` | ✅ | Phone Number ID from Meta Developers |
| `META_VERIFY_TOKEN` | ✅ | Your custom string for webhook verification |
| `META_APP_SECRET` | ✅ | App Secret for HMAC signature validation |
| `REDIS_URL` | ⬜ | Redis connection URL (falls back to in-memory) |
| `DATABASE_URL` | ⬜ | SQLite (default) or PostgreSQL URL |
| `DASHBOARD_USERNAME` | ⬜ | Dashboard login username (default: admin) |
| `DASHBOARD_PASSWORD` | ⬜ | Dashboard login password |
| `SLACK_WEBHOOK_URL` | ⬜ | Slack incoming webhook for human escalation alerts |
| `PORT` | ⬜ | Server port (default: 8000) |
| `ENV` | ⬜ | `production` or `development` (enables hot reload) |

---

## 🎯 Intent Routing

| Intent | Keywords | Handling |
|---|---|---|
| `greeting` | hi, hello, start, namaste | Template quick reply |
| `health` | health, insurance, plan, coverage | AI + health premium tool |
| `car` | car, motor, vehicle, third-party | AI + motor premium tool |
| `bike` | bike, motorcycle, two-wheeler | AI + motor premium tool |
| `life` | life, term, death, nominee | AI response |
| `travel` | travel, visa, abroad, trip | AI response |
| `claim` | claim, settlement, cashless, TPA | AI + claim process tool |
| `renewal` | renew, expire, premium due | AI response |
| `quote` | quote, premium, how much, calculate | AI + quote tools |
| `human` | human, agent, escalate, call | Template + Slack alert |
| `menu` | menu, help, options, list | Template quick reply |
| `complaint` | complaint, problem, issue, bad | Template + CRM flag |
| `thanks` | thanks, thank you, perfect, done | Template quick reply |

---

## 🚀 Deployment (Render — Free Tier)

```bash
# 1. Push to GitHub
git init && git add . && git commit -m "GPCE Agentic System"
git remote add origin https://github.com/YOUR/gpce-agentic.git
git push -u origin main
```

**Render Dashboard:**
1. New → Web Service → Connect repo
2. Build command: `pip install -r requirements.txt`
3. Start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
4. Add all environment variables from `.env`
5. Add Redis: New → Redis → copy `REDIS_URL` to env vars

**Your URLs after deploy:**
```
Webhook:   https://gpce-agent.onrender.com/webhook/meta
Dashboard: https://gpce-agent.onrender.com/dashboard/
Health:    https://gpce-agent.onrender.com/health
API Docs:  https://gpce-agent.onrender.com/docs
```

---

## 🧪 Testing

### Test AI without WhatsApp
```bash
curl -X POST http://localhost:8000/dashboard/test/ai \
  -H "Content-Type: application/json" \
  -u admin:gpce@admin123 \
  -d '{"message": "What health insurance plans do you have?", "phone": "test_1"}'
```

### Test vector/quote tool
```bash
curl -X POST http://localhost:8000/dashboard/test/ai \
  -H "Content-Type: application/json" \
  -u admin:gpce@admin123 \
  -d '{"message": "Calculate health premium for age 35, 10 lakh coverage", "phone": "test_2"}'
```

### Check system health
```bash
curl http://localhost:8000/health
```

### View leads
```bash
curl http://localhost:8000/dashboard/leads \
  -u admin:gpce@admin123
```

### Send manual message
```bash
curl -X POST http://localhost:8000/dashboard/message/send \
  -H "Content-Type: application/json" \
  -u admin:gpce@admin123 \
  -d '{"phone": "+919876543210", "message": "Hi! This is Priya from GPCE. How can I help?"}'
```

---

## 🔒 Security

| Concern | Solution |
|---|---|
| Meta spoofing | HMAC-SHA256 signature validation on every webhook POST |
| Dashboard access | HTTP Basic Auth with `secrets.compare_digest` (timing-safe) |
| API key leakage | All secrets via environment variables — never in code |
| Message replay | 60-second deduplication window per `msg_id` in Redis |
| Queue poisoning | Dead Letter Queue isolates failed messages |
| Data encryption | Enable HTTPS on Render/Railway/Fly (automatic) |

---

## 📈 Scaling Path

| Scale | Change |
|---|---|
| Multi-instance | Redis queue already supports horizontal scaling |
| Heavy load | Replace `aiosqlite` with `asyncpg + PostgreSQL` |
| Multiple agents | Add `assigned_to` field + Celery workers per region |
| Analytics | Connect to Metabase / Grafana via PostgreSQL |
| RAG knowledge base | Add LangChain + ChromaDB layer in `ai_layer.py` |
| Appointment booking | Add Google Calendar tool in `ai_layer.py` TOOLS list |

---

## 🤝 Human Handoff Flow

```
Customer types "human" / "agent" / "speak to someone"
        │
        ▼
Bot Engine detects intent = "human"
        │
        ├─→ Sends template reply with support hours + email
        ├─→ Updates CRM: status = "escalated", needs_human = True
        └─→ Posts Slack alert with customer phone + last message
                │
                ▼
        Human agent sees alert → goes to Dashboard
                │
                ▼
        Opens /dashboard/conversations/{phone}
        Reads full history → types manual reply
        Sends via "Send Manual Message" → delivered on WhatsApp
```

---

## 📋 Lead Pipeline Stages

```
new  →  contacted  →  qualified  →  converted
                                         ↓
                                       lost (if deal falls through)
```

| Stage | Meaning |
|---|---|
| `new` | Just joined / first message |
| `interested` | Expressed interest in a product |
| `escalated` | Requested human agent |
| `contacted` | Human agent reached out |
| `qualified` | Budget + need confirmed |
| `converted` | Policy purchased |
| `lost` | Did not convert |

---

## 🛡️ GPCE Insurance · gpceinsurance.com · PolicyBazaar PoSP

*Built with Claude Sonnet · FastAPI · Redis · SQLite · Meta WhatsApp Cloud API*
