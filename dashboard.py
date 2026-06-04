"""
dashboard.py — Layer 6: Agent Dashboard API
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
REST API endpoints for the agent/admin dashboard.
Protected by HTTP Basic Auth.
Provides: contacts, leads, messages, analytics, manual messaging.

Mount this router into webhook_server.py FastAPI app.
"""

import logging
import httpx
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel
from typing import Optional
import secrets

from config import config

log     = logging.getLogger("gpce.dashboard")
router  = APIRouter(prefix="/dashboard", tags=["dashboard"])
security = HTTPBasic()


def require_auth(credentials: HTTPBasicCredentials = Depends(security)):
    ok = (
        secrets.compare_digest(credentials.username, config.DASHBOARD_USERNAME) and
        secrets.compare_digest(credentials.password, config.DASHBOARD_PASSWORD)
    )
    if not ok:
        raise HTTPException(status_code=401, detail="Unauthorized",
                            headers={"WWW-Authenticate": "Basic"})
    return credentials.username


# ─────────────────────────────────────────────────────────────
#  REQUEST MODELS
# ─────────────────────────────────────────────────────────────

class ManualMessageReq(BaseModel):
    phone: str
    message: str

class LeadUpdateReq(BaseModel):
    stage: Optional[str]     = None
    assigned_to: Optional[str] = None
    notes: Optional[str]     = None
    follow_up_at: Optional[str] = None

class ContactUpdateReq(BaseModel):
    name: Optional[str]      = None
    city: Optional[str]      = None
    status: Optional[str]    = None
    notes: Optional[str]     = None


# ─────────────────────────────────────────────────────────────
#  DASHBOARD ROUTES
# ─────────────────────────────────────────────────────────────

@router.get("/")
async def dashboard_home(request: Request, user: str = Depends(require_auth)):
    """Main dashboard — returns HTML UI."""
    from dashboard_ui import DASHBOARD_HTML
    return HTMLResponse(content=DASHBOARD_HTML)


@router.get("/analytics")
async def analytics(user: str = Depends(require_auth)):
    """Aggregate analytics for the dashboard."""
    from webhook_server import crm, mq, engine
    crm_stats = await crm.get_analytics()
    return {
        "crm":   crm_stats,
        "queue": {
            "depth":   await mq.depth(),
            "stats":   mq.stats(),
        },
        "engine": {
            "running": engine.running if engine else False,
        },
        "generated_at": datetime.utcnow().isoformat(),
    }


# ── Contacts ─────────────────────────────────────────────────

@router.get("/contacts")
async def list_contacts(
    status: Optional[str] = Query(None),
    limit:  int           = Query(50, le=200),
    offset: int           = Query(0),
    user:   str           = Depends(require_auth)
):
    from webhook_server import crm
    contacts = await crm.list_contacts(status=status, limit=limit, offset=offset)
    return {"contacts": contacts, "count": len(contacts)}


@router.get("/contacts/{phone}")
async def get_contact(phone: str, user: str = Depends(require_auth)):
    from webhook_server import crm
    contact = await crm.get_contact(phone)
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    history    = await crm.get_history(phone, limit=30)
    activities = await crm.get_activities(phone, limit=20)
    return {"contact": contact, "history": history, "activities": activities}


@router.patch("/contacts/{phone}")
async def update_contact(phone: str, body: ContactUpdateReq,
                         user: str = Depends(require_auth)):
    from webhook_server import crm
    updates = {k: v for k, v in body.dict().items() if v is not None}
    await crm.update_contact(phone, updates)
    await crm.log_activity(phone, "note", f"Manual update by agent: {updates}", agent=user)
    return {"status": "updated", "phone": phone}


# ── Leads ─────────────────────────────────────────────────────

@router.get("/leads")
async def list_leads(
    stage: Optional[str] = Query(None),
    limit: int           = Query(100, le=500),
    user:  str           = Depends(require_auth)
):
    from webhook_server import crm
    leads = await crm.list_leads(stage=stage, limit=limit)
    return {"leads": leads, "count": len(leads)}


@router.patch("/leads/{lead_id}")
async def update_lead(lead_id: int, body: LeadUpdateReq,
                      user: str = Depends(require_auth)):
    from webhook_server import crm
    updates = {k: v for k, v in body.dict().items() if v is not None}
    await crm.update_lead(lead_id, updates)
    return {"status": "updated", "lead_id": lead_id}


@router.post("/leads/{phone}/create")
async def create_lead(phone: str, user: str = Depends(require_auth)):
    from webhook_server import crm
    contact = await crm.get_contact(phone)
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    lead_id = await crm.create_lead(phone, contact)
    await crm.log_activity(phone, "note", f"Lead created manually by {user}", agent=user)
    return {"status": "created", "lead_id": lead_id}


# ── Messages ─────────────────────────────────────────────────

@router.get("/conversations/{phone}")
async def conversation(phone: str, limit: int = Query(50),
                       user: str = Depends(require_auth)):
    from webhook_server import crm
    history = await crm.get_history(phone, limit=limit)
    return {"phone": phone, "history": history, "count": len(history)}


@router.post("/message/send")
async def send_manual_message(body: ManualMessageReq,
                              user: str = Depends(require_auth)):
    """Send a manual message to a customer (agent takes over)."""
    from webhook_server import crm, engine
    await engine.sender.send_text(body.phone, body.message)
    await crm.log_message(body.phone, "outbound", f"[AGENT] {body.message}")
    await crm.log_activity(body.phone, "message",
                            f"Manual message by agent: {body.message[:100]}", agent=user)
    return {"status": "sent", "phone": body.phone}


# ── Admin Tools ───────────────────────────────────────────────

@router.post("/test/ai")
async def test_ai(body: dict, user: str = Depends(require_auth)):
    """Test AI response without sending to WhatsApp."""
    from webhook_server import engine
    phone   = body.get("phone", "test_user")
    message = body.get("message", "Hello")
    contact = {"phone": phone, "message_count": 1}
    reply   = await engine.ai.generate(
        phone=phone, message=message,
        intent="general", history=[], contact=contact
    )
    return {"phone": phone, "message": message, "reply": reply}


@router.get("/queue/stats")
async def queue_stats(user: str = Depends(require_auth)):
    from webhook_server import mq
    return {
        "depth": await mq.depth(),
        "stats": mq.stats(),
        "dlq":   await mq.get_dlq(),
    }


@router.post("/queue/clear-dlq")
async def clear_dlq(user: str = Depends(require_auth)):
    """Clear dead-letter queue after investigation."""
    from webhook_server import mq
    if mq._use_redis:
        await mq._redis.delete("gpce:dlq")
    else:
        mq._dlq.clear()
    return {"status": "cleared"}
