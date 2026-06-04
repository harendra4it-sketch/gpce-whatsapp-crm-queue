"""
crm_layer.py — Layer 5: CRM (Customer Relationship Management)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
SQLite-backed CRM (drop-in swap to PostgreSQL via DATABASE_URL).
Stores:
  - contacts (phone, name, city, interest, status, lead score)
  - messages (full conversation log per contact)
  - leads (qualified lead pipeline)
  - activities (timeline of all interactions)
"""

import json
import logging
from datetime import datetime
from typing import Optional
import aiosqlite

from config import config

log = logging.getLogger("gpce.crm")

DB_PATH = config.DATABASE_URL.replace("sqlite:///", "")


# ─────────────────────────────────────────────────────────────
#  SCHEMA
# ─────────────────────────────────────────────────────────────

SCHEMA = """
CREATE TABLE IF NOT EXISTS contacts (
    phone           TEXT PRIMARY KEY,
    name            TEXT,
    city            TEXT,
    state           TEXT,
    interest        TEXT,
    status          TEXT DEFAULT 'new',
    lead_score      INTEGER DEFAULT 0,
    message_count   INTEGER DEFAULT 0,
    last_intent     TEXT,
    last_seen       TEXT,
    needs_human     INTEGER DEFAULT 0,
    has_complaint   INTEGER DEFAULT 0,
    notes           TEXT,
    created_at      TEXT DEFAULT (datetime('now')),
    updated_at      TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    phone           TEXT NOT NULL,
    direction       TEXT NOT NULL,   -- 'inbound' | 'outbound'
    body            TEXT NOT NULL,
    intent          TEXT,
    created_at      TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (phone) REFERENCES contacts(phone)
);

CREATE TABLE IF NOT EXISTS leads (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    phone           TEXT NOT NULL,
    name            TEXT,
    city            TEXT,
    interest        TEXT,
    premium_range   TEXT,
    stage           TEXT DEFAULT 'new',   -- new|contacted|qualified|converted|lost
    assigned_to     TEXT,
    notes           TEXT,
    follow_up_at    TEXT,
    created_at      TEXT DEFAULT (datetime('now')),
    updated_at      TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (phone) REFERENCES contacts(phone)
);

CREATE TABLE IF NOT EXISTS activities (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    phone           TEXT,
    activity_type   TEXT,   -- message|call|note|status_change|escalation
    description     TEXT,
    agent           TEXT DEFAULT 'bot',
    created_at      TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_messages_phone ON messages(phone);
CREATE INDEX IF NOT EXISTS idx_leads_stage ON leads(stage);
CREATE INDEX IF NOT EXISTS idx_contacts_status ON contacts(status);
"""


# ─────────────────────────────────────────────────────────────
#  CRM LAYER
# ─────────────────────────────────────────────────────────────

class CRMLayer:
    """Async SQLite CRM layer."""

    def __init__(self):
        self.db_path = DB_PATH

    async def init_db(self):
        """Create tables if they don't exist."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript(SCHEMA)
            await db.commit()
        log.info(f"✅ CRM database initialized: {self.db_path}")

    async def ping(self) -> bool:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute("SELECT 1")
            return True
        except Exception:
            return False

    # ── Contacts ─────────────────────────────────────────────

    async def get_or_create_contact(self, phone: str) -> dict:
        """Return existing contact or create a new one."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM contacts WHERE phone = ?", (phone,)
            ) as cur:
                row = await cur.fetchone()

            if row:
                return dict(row)

            # New contact
            await db.execute(
                """INSERT INTO contacts (phone, created_at, updated_at)
                   VALUES (?, datetime('now'), datetime('now'))""",
                (phone,)
            )
            await db.commit()
            log.info(f"🆕 New contact: {phone}")
            return {"phone": phone, "status": "new", "message_count": 0}

    async def update_contact(self, phone: str, updates: dict):
        """Update contact fields."""
        if not updates:
            return
        updates["updated_at"] = datetime.utcnow().isoformat()

        # Compute lead score
        score_updates = await self._compute_lead_score(phone, updates)
        updates.update(score_updates)

        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values     = list(updates.values()) + [phone]

        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                f"UPDATE contacts SET {set_clause} WHERE phone = ?", values
            )
            # Upsert if contact doesn't exist yet
            await db.execute(
                """INSERT OR IGNORE INTO contacts (phone, created_at, updated_at)
                   VALUES (?, datetime('now'), datetime('now'))""",
                (phone,)
            )
            await db.commit()

    async def get_contact(self, phone: str) -> Optional[dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM contacts WHERE phone = ?", (phone,)
            ) as cur:
                row = await cur.fetchone()
            return dict(row) if row else None

    async def list_contacts(self, status: str = None, limit: int = 100,
                             offset: int = 0) -> list:
        query  = "SELECT * FROM contacts"
        params = []
        if status:
            query  += " WHERE status = ?"
            params.append(status)
        query += " ORDER BY updated_at DESC LIMIT ? OFFSET ?"
        params += [limit, offset]

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(query, params) as cur:
                rows = await cur.fetchall()
            return [dict(r) for r in rows]

    async def _compute_lead_score(self, phone: str, updates: dict) -> dict:
        """Simple lead scoring: 0-100 based on engagement."""
        contact = await self.get_contact(phone) or {}
        score   = contact.get("lead_score", 0) or 0

        if updates.get("name"):          score += 15
        if updates.get("city"):          score += 10
        if updates.get("interest"):      score += 20
        if updates.get("status") == "interested":   score += 25
        if updates.get("status") == "escalated":    score += 10
        if updates.get("message_count", 0) > 5:     score += 10

        return {"lead_score": min(score, 100)}

    # ── Messages ─────────────────────────────────────────────

    async def log_message(self, phone: str, direction: str, body: str,
                          intent: str = None):
        """Log every message for full conversation history."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """INSERT INTO messages (phone, direction, body, intent, created_at)
                   VALUES (?, ?, ?, ?, datetime('now'))""",
                (phone, direction, body, intent)
            )
            await db.commit()

    async def get_history(self, phone: str, limit: int = 20) -> list:
        """Get recent conversation history for AI context."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """SELECT direction, body, created_at FROM messages
                   WHERE phone = ? ORDER BY created_at DESC LIMIT ?""",
                (phone, limit)
            ) as cur:
                rows = await cur.fetchall()
        return [dict(r) for r in reversed(rows)]

    # ── Leads ─────────────────────────────────────────────────

    async def create_lead(self, phone: str, data: dict) -> int:
        """Create a qualified lead record."""
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """INSERT INTO leads (phone, name, city, interest, stage, created_at, updated_at)
                   VALUES (?, ?, ?, ?, 'new', datetime('now'), datetime('now'))""",
                (phone, data.get("name"), data.get("city"), data.get("interest"))
            )
            await db.commit()
            log.info(f"🎯 Lead created: {phone} | {data.get('interest')}")
            return cur.lastrowid

    async def list_leads(self, stage: str = None, limit: int = 100) -> list:
        query  = "SELECT l.*, c.message_count, c.lead_score FROM leads l LEFT JOIN contacts c ON l.phone = c.phone"
        params = []
        if stage:
            query  += " WHERE l.stage = ?"
            params.append(stage)
        query += " ORDER BY l.created_at DESC LIMIT ?"
        params.append(limit)

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(query, params) as cur:
                rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def update_lead(self, lead_id: int, updates: dict):
        updates["updated_at"] = datetime.utcnow().isoformat()
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values     = list(updates.values()) + [lead_id]
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                f"UPDATE leads SET {set_clause} WHERE id = ?", values
            )
            await db.commit()

    # ── Activities ────────────────────────────────────────────

    async def log_activity(self, phone: str, activity_type: str,
                           description: str, agent: str = "bot"):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """INSERT INTO activities (phone, activity_type, description, agent, created_at)
                   VALUES (?, ?, ?, ?, datetime('now'))""",
                (phone, activity_type, description, agent)
            )
            await db.commit()

    async def get_activities(self, phone: str, limit: int = 20) -> list:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """SELECT * FROM activities WHERE phone = ?
                   ORDER BY created_at DESC LIMIT ?""",
                (phone, limit)
            ) as cur:
                rows = await cur.fetchall()
        return [dict(r) for r in rows]

    # ── Analytics ─────────────────────────────────────────────

    async def get_analytics(self) -> dict:
        """Aggregate CRM analytics for dashboard."""
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT COUNT(*) FROM contacts") as cur:
                total_contacts = (await cur.fetchone())[0]
            async with db.execute("SELECT COUNT(*) FROM contacts WHERE status='interested'") as cur:
                interested = (await cur.fetchone())[0]
            async with db.execute("SELECT COUNT(*) FROM contacts WHERE needs_human=1") as cur:
                needs_human = (await cur.fetchone())[0]
            async with db.execute("SELECT COUNT(*) FROM leads") as cur:
                total_leads = (await cur.fetchone())[0]
            async with db.execute("SELECT COUNT(*) FROM messages WHERE direction='inbound'") as cur:
                total_messages = (await cur.fetchone())[0]
            async with db.execute("SELECT COUNT(*) FROM leads WHERE stage='converted'") as cur:
                converted = (await cur.fetchone())[0]
            async with db.execute(
                "SELECT interest, COUNT(*) as cnt FROM contacts WHERE interest IS NOT NULL GROUP BY interest ORDER BY cnt DESC LIMIT 5"
            ) as cur:
                top_interests = [dict(zip(["interest","count"], r)) for r in await cur.fetchall()]

        return {
            "total_contacts":  total_contacts,
            "interested":      interested,
            "needs_human":     needs_human,
            "total_leads":     total_leads,
            "total_messages":  total_messages,
            "converted":       converted,
            "conversion_rate": f"{(converted/total_leads*100):.1f}%" if total_leads else "0%",
            "top_interests":   top_interests,
        }
