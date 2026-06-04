"""
webhook_server.py — Layer 1: Meta WhatsApp Cloud API Webhook
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Receives all inbound WhatsApp events from Meta, validates
signature, deduplicates, and pushes messages into the queue.

FastAPI chosen for:
  - Native async/await
  - Auto OpenAPI docs at /docs
  - Pydantic request validation
  - Background tasks without blocking webhook response
"""

import hmac
import hashlib
import logging
import httpx
import asyncio
from datetime import datetime
from fastapi import FastAPI, Request, HTTPException, BackgroundTasks, Query, Depends
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel
import secrets

from config import config
from message_queue import MessageQueue
from crm_layer import CRMLayer
from bot_engine import BotEngine

log = logging.getLogger("gpce.webhook")


# ─────────────────────────────────────────────────────────────
#  APP INIT
# ─────────────────────────────────────────────────────────────

app = FastAPI(
    title="GPCE Insurance WhatsApp Agent",
    description="Agentic AI system for GPCE Insurance — PolicyBazaar PoSP",
    version=config.APP_VERSION,
    docs_url="/docs",
    redoc_url="/redoc"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Shared instances (initialized on startup)
mq:     MessageQueue = None
crm:    CRMLayer     = None
engine: BotEngine    = None
security = HTTPBasic()


# ─────────────────────────────────────────────────────────────
#  STARTUP / SHUTDOWN
# ─────────────────────────────────────────────────────────────

@app.on_event("startup")
async def startup():
    global mq, crm, engine
    log.info("🚀 GPCE WhatsApp Agent starting up...")
    mq     = MessageQueue()
    crm    = CRMLayer()
    engine = BotEngine(mq=mq, crm=crm)
    await mq.connect()
    await crm.init_db()
    asyncio.create_task(engine.start_worker())
    log.info("✅ All layers initialized — webhook ready")


@app.on_event("shutdown")
async def shutdown():
    log.info("🛑 Shutting down GPCE agent...")
    if mq:
        await mq.disconnect()


# ─────────────────────────────────────────────────────────────
#  HELPERS
# ─────────────────────────────────────────────────────────────

def verify_meta_signature(payload: bytes, signature: str) -> bool:
    """Verify X-Hub-Signature-256 from Meta to prevent spoofing."""
    if not config.META_APP_SECRET:
        return True
    expected = "sha256=" + hmac.new(
        config.META_APP_SECRET.encode(),
        payload,
        hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature or "")


def require_dashboard_auth(credentials: HTTPBasicCredentials = Depends(security)):
    """HTTP Basic Auth for dashboard endpoints."""
    ok_user = secrets.compare_digest(credentials.username, config.DASHBOARD_USERNAME)
    ok_pass = secrets.compare_digest(credentials.password, config.DASHBOARD_PASSWORD)
    if not (ok_user and ok_pass):
        raise HTTPException(status_code=401, detail="Unauthorized",
                            headers={"WWW-Authenticate": "Basic"})
    return credentials.username


# ─────────────────────────────────────────────────────────────
#  LAYER 1 — META WHATSAPP WEBHOOK
# ─────────────────────────────────────────────────────────────

@app.get("/webhook/meta")
async def meta_verify(
    hub_mode:         str = Query(None, alias="hub.mode"),
    hub_challenge:    str = Query(None, alias="hub.challenge"),
    hub_verify_token: str = Query(None, alias="hub.verify_token"),
):
    """Meta sends GET to verify webhook endpoint."""
    if hub_mode == "subscribe" and hub_verify_token == config.META_VERIFY_TOKEN:
        log.info("✅ Meta webhook verified")
        return int(hub_challenge)
    raise HTTPException(status_code=403, detail="Forbidden")


@app.post("/webhook/meta")
async def meta_webhook(request: Request, background_tasks: BackgroundTasks):
    """
    Receives all WhatsApp events from Meta.
    Validates signature → deduplicates → enqueues for async processing.
    Returns 200 immediately so Meta doesn't retry.
    """
    body      = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")

    if not verify_meta_signature(body, signature):
        log.warning("❌ Invalid Meta signature — rejected")
        raise HTTPException(status_code=401, detail="Invalid signature")

    try:
        data = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    # Parse and enqueue messages as background task
    background_tasks.add_task(process_meta_payload, data)
    return JSONResponse({"status": "received"}, status_code=200)


async def process_meta_payload(data: dict):
    """Parse Meta webhook payload and push messages to queue."""
    try:
        for entry in data.get("entry", []):
            for change in entry.get("changes", []):
                value    = change.get("value", {})
                metadata = value.get("metadata", {})

                for msg in value.get("messages", []):
                    msg_id      = msg.get("id", "")
                    from_number = msg.get("from", "")
                    msg_type    = msg.get("type", "text")
                    timestamp   = msg.get("timestamp", "")

                    # Deduplicate: skip if we processed this msg_id recently
                    if mq and await mq.is_duplicate(msg_id):
                        log.debug(f"Duplicate msg_id {msg_id} — skipped")
                        continue

                    # Parse body by message type
                    body = _extract_body(msg, msg_type)
                    if not body:
                        continue

                    # Enqueue for bot engine processing
                    envelope = {
                        "msg_id":      msg_id,
                        "phone":       f"+{from_number}",
                        "wa_id":       from_number,
                        "body":        body,
                        "type":        msg_type,
                        "timestamp":   timestamp,
                        "phone_id":    metadata.get("phone_number_id", ""),
                        "received_at": datetime.utcnow().isoformat(),
                    }
                    if mq:
                        await mq.enqueue(envelope)
                    log.info(f"📩 Queued | {envelope['phone']} | {body[:60]}")

    except Exception as e:
        log.error(f"Payload processing error: {e}", exc_info=True)


def _extract_body(msg: dict, msg_type: str) -> str:
    """Extract text body from different WhatsApp message types."""
    if msg_type == "text":
        return msg.get("text", {}).get("body", "").strip()
    elif msg_type == "interactive":
        itr = msg.get("interactive", {})
        return (itr.get("button_reply", {}).get("title")
                or itr.get("list_reply", {}).get("title", ""))
    elif msg_type in ("image", "document", "audio", "video"):
        return f"[{msg_type.upper()}]"
    elif msg_type == "location":
        loc = msg.get("location", {})
        return f"[LOCATION: {loc.get('latitude')},{loc.get('longitude')}]"
    return ""


# ─────────────────────────────────────────────────────────────
#  HEALTH CHECK
# ─────────────────────────────────────────────────────────────

@app.get("/", tags=["health"])
async def health():
    queue_depth = await mq.depth() if mq else -1
    return {
        "service":     config.APP_NAME,
        "version":     config.APP_VERSION,
        "status":      "online",
        "queue_depth": queue_depth,
        "website":     "gpceinsurance.com",
        "timestamp":   datetime.utcnow().isoformat(),
    }


@app.get("/health", tags=["health"])
async def health_detail():
    redis_ok = await mq.ping() if mq else False
    db_ok    = await crm.ping() if crm else False
    return {
        "redis":    "ok" if redis_ok else "down",
        "database": "ok" if db_ok else "down",
        "worker":   "running" if engine and engine.running else "stopped",
    }
