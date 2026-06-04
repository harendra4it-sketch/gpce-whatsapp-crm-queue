"""
main.py — GPCE Agentic WhatsApp System Entry Point
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Wires all 7 layers together and starts the server.

Architecture:
  Customer
     ↓
  Meta WhatsApp Cloud API
     ↓
  [Layer 1] Webhook Server      (webhook_server.py  — FastAPI)
     ↓
  [Layer 2] Message Queue       (message_queue.py   — Redis/asyncio.Queue)
     ↓
  [Layer 3] Bot Engine          (bot_engine.py      — Async worker + intent router)
     ↓
  [Layer 4] AI Layer            (ai_layer.py        — Claude + tool use)
     ↓
  [Layer 5] CRM Layer           (crm_layer.py       — SQLite / PostgreSQL)
     ↓
  [Layer 6] Agent Dashboard     (dashboard.py       — REST API + HTML UI)

Run:
  python main.py                     → Start production server
  python main.py --test              → Interactive terminal test
  python main.py --demo              → Demo conversation
  uvicorn main:app --reload          → Dev mode with hot reload
"""

import os
import asyncio
import logging
import argparse
import json

# ── Configure logging first ──────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)-8s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("gpce_agent.log", encoding="utf-8"),
    ]
)
log = logging.getLogger("gpce.main")

# ── Import application ────────────────────────────────────────
from webhook_server import app
from dashboard import router as dashboard_router

# Mount dashboard routes
app.include_router(dashboard_router)

# ─────────────────────────────────────────────────────────────
#  TERMINAL TEST MODE
# ─────────────────────────────────────────────────────────────

async def terminal_test():
    """Interactive test without WhatsApp — directly calls bot engine."""
    from message_queue import MessageQueue
    from crm_layer import CRMLayer
    from bot_engine import BotEngine
    from ai_layer import AILayer

    print("\n" + "═" * 60)
    print("  🛡️  GPCE Insurance — Agentic WhatsApp AI")
    print("  Full 7-Layer Architecture Test")
    print("  Commands: leads | analytics | quit")
    print("═" * 60 + "\n")

    mq     = MessageQueue()
    crm    = CRMLayer()
    engine = BotEngine(mq=mq, crm=crm)

    await mq.connect()
    await crm.init_db()

    phone = "terminal_+910000000000"

    # Simulate greeting
    contact = await crm.get_or_create_contact(phone)
    reply   = await engine.ai.generate(
        phone=phone, message="Hello",
        intent="greeting", history=[], contact=contact
    )
    print(f"\033[34m\033[1mGPCE:\033[0m  {reply}\n")
    await crm.log_message(phone, "outbound", reply)

    while True:
        try:
            user_input = input("\033[32m\033[1mYou:\033[0m  ").strip()
            if not user_input:
                continue

            if user_input.lower() in ("quit", "exit", "bye"):
                print(f"\n\033[34m\033[1mGPCE:\033[0m  Thank you! Stay insured. 🛡️\n")
                break

            elif user_input.lower() == "leads":
                leads = await crm.list_leads()
                print(f"\n📊 Leads: {len(leads)}")
                for l in leads:
                    print(f"  {l}")
                print()
                continue

            elif user_input.lower() == "analytics":
                a = await crm.get_analytics()
                print(f"\n📊 Analytics:\n{json.dumps(a, indent=2, ensure_ascii=False)}\n")
                continue

            # Process through engine
            await crm.log_message(phone, "inbound", user_input)
            contact = await crm.get_or_create_contact(phone)
            history = await crm.get_history(phone)
            intent  = engine._detect_intent(user_input)

            if intent in engine.__class__.__module__ and False:
                pass  # handled above
            elif intent in ("greeting", "menu", "thanks", "human", "complaint"):
                from bot_engine import QUICK_REPLIES
                reply = QUICK_REPLIES.get(intent, "")
            else:
                reply = await engine.ai.generate(
                    phone=phone, message=user_input,
                    intent=intent, history=history, contact=contact
                )

            # Lead extraction
            lead_data = engine._extract_lead_data(user_input, contact)
            if lead_data:
                await crm.update_contact(phone, lead_data)

            await crm.log_message(phone, "outbound", reply)
            print(f"\033[34m\033[1mGPCE:\033[0m  {reply}\n")

        except KeyboardInterrupt:
            print("\n\n🛡️  Goodbye!\n")
            break
        except Exception as e:
            print(f"\n\033[31mError: {e}\033[0m\n")
            log.error(f"Terminal error: {e}", exc_info=True)


async def demo():
    """Run a scripted demo conversation."""
    from message_queue import MessageQueue
    from crm_layer import CRMLayer
    from bot_engine import BotEngine

    mq     = MessageQueue()
    crm    = CRMLayer()
    engine = BotEngine(mq=mq, crm=crm)
    await mq.connect()
    await crm.init_db()

    demo_messages = [
        "Hello",
        "I need health insurance for my family of 4",
        "My name is Priya Sharma, I'm from Delhi",
        "What would be the premium for 10 lakh coverage?",
        "Can you also tell me about car insurance?",
        "How do I file a health insurance claim?",
        "I want to speak to an agent",
    ]

    phone = "demo_+919876543210"
    print("\n" + "═" * 60)
    print("  🛡️  GPCE Agentic System — Demo Run")
    print("═" * 60 + "\n")

    contact = await crm.get_or_create_contact(phone)
    history = []

    for msg in demo_messages:
        print(f"\033[32m\033[1mCustomer:\033[0m  {msg}")
        await crm.log_message(phone, "inbound", msg)
        intent  = engine._detect_intent(msg)

        from bot_engine import QUICK_REPLIES
        if intent in QUICK_REPLIES and intent not in ("health", "car", "bike"):
            reply = QUICK_REPLIES[intent]
        else:
            reply = await engine.ai.generate(
                phone=phone, message=msg, intent=intent,
                history=history, contact=contact
            )

        lead_data = engine._extract_lead_data(msg, contact)
        if lead_data:
            await crm.update_contact(phone, lead_data)
            contact.update(lead_data)

        await crm.log_message(phone, "outbound", reply)
        history.append({"direction": "inbound", "body": msg})
        history.append({"direction": "outbound", "body": reply})

        preview = reply[:280] + ("..." if len(reply) > 280 else "")
        print(f"\033[34m\033[1mGPCE Agent:\033[0m  {preview}\n")

    print("\n📊 Final contact state:")
    final = await crm.get_contact(phone)
    print(json.dumps(final, indent=2, ensure_ascii=False))

    analytics = await crm.get_analytics()
    print(f"\n📊 System analytics:")
    print(json.dumps(analytics, indent=2, ensure_ascii=False))


# ─────────────────────────────────────────────────────────────
#  ENTRY POINT
# ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="GPCE Agentic WhatsApp System")
    parser.add_argument("--test", action="store_true", help="Interactive terminal test")
    parser.add_argument("--demo", action="store_true", help="Run scripted demo")
    args = parser.parse_args()

    if args.test:
        asyncio.run(terminal_test())
    elif args.demo:
        asyncio.run(demo())
    else:
        import uvicorn
        from config import config
        log.info("🚀 Starting GPCE Agentic WhatsApp System")
        log.info(f"   Port      : {config.PORT}")
        log.info(f"   Webhook   : POST /webhook/meta")
        log.info(f"   Dashboard : GET  /dashboard/")
        log.info(f"   Health    : GET  /health")
        log.info(f"   API Docs  : GET  /docs")
        uvicorn.run(
            "main:app",
            host="0.0.0.0",
            port=config.PORT,
            log_level="info",
            reload=(config.ENV == "development"),
        )
