"""
config.py — Centralised configuration for GPCE Agentic WhatsApp System
All settings loaded from environment variables with sensible defaults.
"""

import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # ── Application ─────────────────────────────────────────────
    APP_NAME            = "GPCE Insurance WhatsApp Agent"
    APP_VERSION         = "2.0.0"
    ENV                 = os.getenv("ENV", "production")
    PORT                = int(os.getenv("PORT", 8000))
    SECRET_KEY          = os.getenv("SECRET_KEY", "gpce-secret-change-in-prod")

    # ── Anthropic / AI ──────────────────────────────────────────
    ANTHROPIC_API_KEY   = os.getenv("ANTHROPIC_API_KEY", "")
    AI_MODEL            = "claude-sonnet-4-6"
    AI_MAX_TOKENS       = 1024
    AI_TEMPERATURE      = 0.3

    # ── Meta WhatsApp Cloud API ─────────────────────────────────
    META_ACCESS_TOKEN   = os.getenv("META_ACCESS_TOKEN", "")
    META_PHONE_ID       = os.getenv("META_PHONE_NUMBER_ID", "")
    META_VERIFY_TOKEN   = os.getenv("META_VERIFY_TOKEN", "gpce_verify_2024")
    META_APP_SECRET     = os.getenv("META_APP_SECRET", "")
    META_API_VERSION    = "v19.0"
    META_BASE_URL       = f"https://graph.facebook.com/v19.0"

    # ── Redis (Message Queue + Session Cache) ───────────────────
    REDIS_URL           = os.getenv("REDIS_URL", "redis://localhost:6379")
    REDIS_QUEUE_KEY     = "gpce:message_queue"
    REDIS_SESSION_TTL   = 86400          # 24 hours per session
    REDIS_DEDUP_TTL     = 60             # 60s dedup window for Meta events

    # ── SQLite CRM (upgrade to PostgreSQL in production) ────────
    DATABASE_URL        = os.getenv("DATABASE_URL", "sqlite:///gpce_crm.db")

    # ── Agent Dashboard ─────────────────────────────────────────
    DASHBOARD_USERNAME  = os.getenv("DASHBOARD_USERNAME", "admin")
    DASHBOARD_PASSWORD  = os.getenv("DASHBOARD_PASSWORD", "gpce@admin123")

    # ── Human Handoff ───────────────────────────────────────────
    SLACK_WEBHOOK_URL   = os.getenv("SLACK_WEBHOOK_URL", "")
    HANDOFF_EMAIL       = os.getenv("HANDOFF_EMAIL", "support@gpceinsurance.com")

    # ── Bot Behaviour ───────────────────────────────────────────
    MAX_HISTORY_TURNS   = 10             # messages kept in context
    BOT_TYPING_DELAY    = 1.0            # seconds before sending reply
    MAX_RETRIES         = 3
    WORKER_CONCURRENCY  = 4             # queue worker threads


config = Config()
