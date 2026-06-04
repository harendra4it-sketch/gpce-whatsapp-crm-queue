"""
bot_engine.py — Layer 3: Agentic Bot Engine
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
The brain of the system. Runs as an async worker loop that:
  1. Pulls messages from the queue
  2. Runs intent detection
  3. Routes to the correct agent tool
  4. Calls the AI layer for responses
  5. Updates the CRM layer
  6. Sends replies via Meta API
  7. Escalates to human when needed
"""

import re
import asyncio
import logging
import httpx
from datetime import datetime
from typing import Optional

from config import config
from message_queue import MessageQueue
from crm_layer import CRMLayer
from ai_layer import AILayer

log = logging.getLogger("gpce.engine")


# ─────────────────────────────────────────────────────────────
#  INTENT DEFINITIONS
# ─────────────────────────────────────────────────────────────

INTENTS = {
    "greeting":     [r"^(hi|hello|hii|hey|namaste|नमस्ते|नमस्कार|good morning|good evening|start|/start)"],
    "health":       [r"(health|insurance|plan|policy|cover|coverage|medical|hospitalization|treatment|claim)"],
    "car":          [r"(car|vehicle|motor|auto|4 wheel|four wheel|accident|rto|third.?party|comprehensive)"],
    "bike":         [r"(bike|two.?wheel|motorcycle|scooter|two wheeler)"],
    "life":         [r"(life|term|death|nominee|sum assured|maturity|pension|ulip|endowment)"],
    "travel":       [r"(travel|trip|visa|abroad|international|domestic|tourist|flight|foreign)"],
    "claim":        [r"(claim|file|settlement|reimburs|cashless|TPA|hospital bill|accident report)"],
    "renewal":      [r"(renew|renewal|expire|expiry|lapse|due|premium due|policy due)"],
    "quote":        [r"(quote|premium|price|cost|how much|kitna|calculate|compare)"],
    "human":        [r"(human|agent|speak|talk|call|real person|manager|senior|escalate)"],
    "menu":         [r"(menu|help|list|options|what can you|services)"],
    "thanks":       [r"(thanks|thank you|dhanyawad|shukriya|great|perfect|done|ok bye)"],
    "complaint":    [r"(complaint|issue|problem|wrong|error|bad|worst|not happy|frustrated)"],
    "lead_capture": [r"(interested|want to buy|need|require|looking for|suggest|recommend)"],
}

QUICK_REPLIES = {
    "greeting": (
        "👋 *Welcome to GPCE Insurance!*\n\n"
        "Group of Policy and Claim Expert | PolicyBazaar PoSP\n\n"
        "I can help you with:\n"
        "• 🏥 *Health Insurance* — family & individual\n"
        "• 🚗 *Car Insurance* — comprehensive & third-party\n"
        "• 🏍️ *Bike Insurance* — quick renewal\n"
        "• 💼 *Term Life* — coverage & premium\n"
        "• ✈️ *Travel Insurance* — domestic & international\n"
        "• 📋 *Claims* — file or track\n"
        "• 🔄 *Renewals* — don't let policy lapse\n\n"
        "What can I help you with today? 😊"
    ),
    "menu": (
        "📋 *GPCE Insurance Services*\n\n"
        "Type any of these:\n"
        "• *health* — Health Insurance\n"
        "• *car* — Car Insurance\n"
        "• *bike* — Bike Insurance\n"
        "• *life* — Term Life Insurance\n"
        "• *travel* — Travel Insurance\n"
        "• *claim* — File a Claim\n"
        "• *renewal* — Policy Renewal\n"
        "• *quote* — Get a Quote\n"
        "• *human* — Talk to an Agent\n\n"
        "Or just ask your question! 🛡️"
    ),
    "thanks": (
        "🙏 *You're welcome!*\n\n"
        "Stay protected with GPCE Insurance. 🛡️\n"
        "Visit us: *gpceinsurance.com*\n\n"
        "Have a great day! 😊"
    ),
    "human": (
        "👨‍💼 *Connecting you to our team!*\n\n"
        "Our GPCE advisors are available:\n"
        "• 🕘 Mon–Sat: 9 AM – 7 PM IST\n"
        "• 📧 support@gpceinsurance.com\n"
        "• 🌐 gpceinsurance.com\n\n"
        "An agent will contact you shortly. 🙏\n"
        "_(You can still ask me questions!)_"
    ),
    "complaint": (
        "🙏 *We're sorry to hear that!*\n\n"
        "Your feedback matters to us.\n"
        "• 📧 Email: support@gpceinsurance.com\n"
        "• 🌐 gpceinsurance.com/support\n\n"
        "Please describe your issue — I'll try to help or escalate to our team. 💚"
    ),
}


# ─────────────────────────────────────────────────────────────
#  BOT ENGINE
# ─────────────────────────────────────────────────────────────

class BotEngine:
    """
    Agentic orchestrator — consumes queue, routes intents,
    calls AI, updates CRM, sends WhatsApp replies.
    """

    def __init__(self, mq: MessageQueue, crm: CRMLayer):
        self.mq       = mq
        self.crm      = crm
        self.ai       = AILayer()
        self.sender   = WhatsAppSender()
        self.running  = False
        self._client  = httpx.AsyncClient(timeout=15)

    # ── Worker Loop ──────────────────────────────────────────

    async def start_worker(self):
        """Main async worker — runs continuously pulling from queue."""
        self.running = True
        log.info("⚙️  Bot Engine worker started")

        while self.running:
            try:
                envelope = await self.mq.dequeue(timeout=5.0)
                if envelope:
                    await self._process(envelope)
            except asyncio.CancelledError:
                break
            except Exception as e:
                log.error(f"Worker error: {e}", exc_info=True)
                await asyncio.sleep(1)

        self.running = False
        log.info("⚙️  Bot Engine worker stopped")

    # ── Message Processing ───────────────────────────────────

    async def _process(self, envelope: dict):
        """Full pipeline for one incoming message."""
        phone = envelope["phone"]
        body  = envelope["body"]
        start = datetime.utcnow()

        try:
            # 1. Get or create contact in CRM
            contact = await self.crm.get_or_create_contact(phone)

            # 2. Log inbound message
            await self.crm.log_message(phone, "inbound", body)

            # 3. Detect intent
            intent = self._detect_intent(body)
            log.info(f"[{phone}] intent={intent} | {body[:60]}")

            # 4. Handle special non-AI intents
            if intent == "human":
                reply = QUICK_REPLIES["human"]
                await self.crm.update_contact(phone, {"status": "escalated", "needs_human": True})
                await self._escalate_to_human(contact, body)

            elif intent in QUICK_REPLIES and intent not in ("lead_capture", "health", "car", "bike", "life", "travel", "claim", "renewal", "quote", "complaint"):
                reply = QUICK_REPLIES[intent]

            elif intent == "complaint":
                reply = QUICK_REPLIES["complaint"]
                await self.crm.update_contact(phone, {"has_complaint": True})

            else:
                # 5. AI layer handles all other intents with context
                history  = await self.crm.get_history(phone)
                reply    = await self.ai.generate(
                    phone=phone,
                    message=body,
                    intent=intent,
                    history=history,
                    contact=contact
                )

                # 6. Extract and save any lead data from message + reply
                lead_data = self._extract_lead_data(body, contact)
                if lead_data:
                    await self.crm.update_contact(phone, lead_data)

            # 7. Send reply
            await asyncio.sleep(config.BOT_TYPING_DELAY)
            await self.sender.send_text(phone, reply)

            # 8. Log outbound + update CRM
            await self.crm.log_message(phone, "outbound", reply)
            await self.crm.update_contact(phone, {
                "last_seen":    datetime.utcnow().isoformat(),
                "message_count": (contact.get("message_count", 0) or 0) + 1,
                "last_intent":  intent,
            })

            # 9. Mark queue item processed
            self.mq.mark_processed()
            elapsed = (datetime.utcnow() - start).total_seconds()
            log.info(f"✅ [{phone}] processed in {elapsed:.2f}s")

        except Exception as e:
            log.error(f"Processing error [{phone}]: {e}", exc_info=True)
            await self.mq.send_to_dlq(envelope, str(e))
            # Send safe fallback reply
            try:
                await self.sender.send_text(phone,
                    "⚠️ Sorry, I'm having a technical issue. Please try again or visit *gpceinsurance.com* 🙏")
            except Exception:
                pass

    # ── Intent Detection ─────────────────────────────────────

    def _detect_intent(self, text: str) -> str:
        text_lower = text.lower()
        for intent, patterns in INTENTS.items():
            for pattern in patterns:
                if re.search(pattern, text_lower, re.IGNORECASE):
                    return intent
        return "general"

    # ── Lead Data Extraction ─────────────────────────────────

    def _extract_lead_data(self, message: str, contact: dict) -> dict:
        """Extract structured lead data from conversation."""
        updates = {}
        msg_lower = message.lower()

        # Name extraction
        name_match = re.search(
            r"(?:my name is|i am|mera naam|नाम है)[:\s]+([A-Za-z\u0900-\u097F\s]{2,30})",
            message, re.IGNORECASE
        )
        if name_match and not contact.get("name"):
            updates["name"] = name_match.group(1).strip()

        # City extraction
        cities = ["delhi", "mumbai", "bangalore", "hyderabad", "chennai",
                  "kolkata", "pune", "jaipur", "lucknow", "ahmedabad",
                  "surat", "indore", "bhopal", "chandigarh", "noida"]
        for city in cities:
            if city in msg_lower and not contact.get("city"):
                updates["city"] = city.title()
                break

        # Interest
        if re.search(r"(health|car|bike|life|travel)", msg_lower) and not contact.get("interest"):
            m = re.search(r"(health|car|bike|life|travel)", msg_lower)
            if m:
                updates["interest"] = m.group(1)

        # Mark as interested
        if re.search(r"(interested|want|need|require|buy|purchase)", msg_lower):
            updates["status"] = "interested"

        return updates

    # ── Human Escalation ─────────────────────────────────────

    async def _escalate_to_human(self, contact: dict, message: str):
        """Notify human agents via Slack webhook."""
        if not config.SLACK_WEBHOOK_URL:
            log.info(f"Human escalation: {contact.get('phone')} (no Slack configured)")
            return
        try:
            payload = {
                "text": (
                    f"🚨 *GPCE Human Escalation Requested*\n"
                    f"📱 Phone: `{contact.get('phone', 'unknown')}`\n"
                    f"👤 Name: {contact.get('name', 'Unknown')}\n"
                    f"💬 Last message: {message[:200]}\n"
                    f"🕐 Time: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}"
                )
            }
            async with httpx.AsyncClient(timeout=5) as client:
                await client.post(config.SLACK_WEBHOOK_URL, json=payload)
        except Exception as e:
            log.warning(f"Slack escalation failed: {e}")


# ─────────────────────────────────────────────────────────────
#  WHATSAPP SENDER
# ─────────────────────────────────────────────────────────────

class WhatsAppSender:
    """Sends messages back to users via Meta WhatsApp Cloud API."""

    async def send_text(self, to: str, body: str):
        """Send plain text message."""
        to_clean = to.replace("+", "").replace("whatsapp:", "")
        url = f"{config.META_BASE_URL}/{config.META_PHONE_ID}/messages"

        for attempt in range(config.MAX_RETRIES):
            try:
                async with httpx.AsyncClient(timeout=12) as client:
                    resp = await client.post(url,
                        headers={
                            "Authorization": f"Bearer {config.META_ACCESS_TOKEN}",
                            "Content-Type": "application/json"
                        },
                        json={
                            "messaging_product": "whatsapp",
                            "recipient_type": "individual",
                            "to": to_clean,
                            "type": "text",
                            "text": {"preview_url": False, "body": body}
                        }
                    )
                    if resp.status_code == 200:
                        log.info(f"📤 Sent → +{to_clean}")
                        return
                    else:
                        log.warning(f"Send failed ({resp.status_code}): {resp.text[:200]}")
            except Exception as e:
                log.error(f"Send error (attempt {attempt+1}): {e}")
                if attempt < config.MAX_RETRIES - 1:
                    await asyncio.sleep(2 ** attempt)

    async def send_template(self, to: str, template_name: str, language: str = "en"):
        """Send an approved WhatsApp template message."""
        to_clean = to.replace("+", "")
        url = f"{config.META_BASE_URL}/{config.META_PHONE_ID}/messages"
        async with httpx.AsyncClient(timeout=12) as client:
            await client.post(url,
                headers={"Authorization": f"Bearer {config.META_ACCESS_TOKEN}",
                         "Content-Type": "application/json"},
                json={
                    "messaging_product": "whatsapp",
                    "to": to_clean,
                    "type": "template",
                    "template": {"name": template_name, "language": {"code": language}}
                }
            )
