"""
message_queue.py — Layer 2: Async Message Queue
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Redis-backed FIFO queue with:
  - Message deduplication (prevents double-processing Meta retries)
  - In-memory fallback if Redis is unavailable
  - Dead letter queue (DLQ) for failed messages
  - Queue depth monitoring
  - Message TTL and expiry
"""

import json
import asyncio
import logging
from datetime import datetime
from collections import deque
from typing import Optional

log = logging.getLogger("gpce.queue")


class MessageQueue:
    """
    Async message queue backed by Redis.
    Falls back to in-memory asyncio.Queue if Redis is unavailable.
    """

    def __init__(self):
        from config import config
        self.config         = config
        self._redis         = None
        self._fallback      = asyncio.Queue()        # in-memory fallback
        self._dlq:list      = []                     # dead letter queue
        self._use_redis     = False
        self._processed     = 0
        self._failed        = 0

    # ── Connection ───────────────────────────────────────────

    async def connect(self):
        """Try to connect to Redis; fall back to in-memory queue."""
        try:
            import redis.asyncio as aioredis
            self._redis = aioredis.from_url(
                self.config.REDIS_URL,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=3,
            )
            await self._redis.ping()
            self._use_redis = True
            log.info(f"✅ Redis connected: {self.config.REDIS_URL}")
        except Exception as e:
            log.warning(f"⚠️  Redis unavailable ({e}) — using in-memory queue")
            self._use_redis = False

    async def disconnect(self):
        if self._redis:
            await self._redis.aclose()

    async def ping(self) -> bool:
        if not self._use_redis:
            return False
        try:
            return await self._redis.ping()
        except Exception:
            return False

    # ── Deduplication ────────────────────────────────────────

    async def is_duplicate(self, msg_id: str) -> bool:
        """Return True if this message was already processed (within dedup window)."""
        key = f"gpce:dedup:{msg_id}"
        if self._use_redis:
            try:
                exists = await self._redis.exists(key)
                if not exists:
                    await self._redis.setex(key, self.config.REDIS_DEDUP_TTL, "1")
                return bool(exists)
            except Exception:
                pass
        return False

    # ── Enqueue ──────────────────────────────────────────────

    async def enqueue(self, message: dict):
        """Push a message envelope onto the queue."""
        message["queued_at"] = datetime.utcnow().isoformat()
        payload = json.dumps(message, ensure_ascii=False)

        if self._use_redis:
            try:
                await self._redis.rpush(self.config.REDIS_QUEUE_KEY, payload)
                log.debug(f"→ Redis queue: {message.get('phone')} | depth={await self.depth()}")
                return
            except Exception as e:
                log.warning(f"Redis enqueue failed ({e}), falling back to memory")

        await self._fallback.put(message)
        log.debug(f"→ Memory queue: {message.get('phone')}")

    # ── Dequeue ──────────────────────────────────────────────

    async def dequeue(self, timeout: float = 5.0) -> Optional[dict]:
        """
        Pop and return next message from queue.
        Blocks up to `timeout` seconds.
        Returns None if nothing available.
        """
        if self._use_redis:
            try:
                result = await self._redis.blpop(
                    self.config.REDIS_QUEUE_KEY, timeout=int(timeout)
                )
                if result:
                    _, payload = result
                    return json.loads(payload)
                return None
            except Exception as e:
                log.warning(f"Redis dequeue error: {e}")

        # Fallback: asyncio Queue with timeout
        try:
            return await asyncio.wait_for(self._fallback.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return None

    # ── Dead Letter Queue ────────────────────────────────────

    async def send_to_dlq(self, message: dict, reason: str):
        """Move a failed message to the dead-letter queue."""
        message["dlq_reason"]  = reason
        message["dlq_time"]    = datetime.utcnow().isoformat()
        self._failed          += 1

        if self._use_redis:
            try:
                await self._redis.rpush(
                    "gpce:dlq",
                    json.dumps(message, ensure_ascii=False)
                )
                return
            except Exception:
                pass
        self._dlq.append(message)
        log.error(f"💀 DLQ | {message.get('phone')} | {reason}")

    async def get_dlq(self) -> list:
        """Retrieve all dead-letter messages."""
        if self._use_redis:
            try:
                items = await self._redis.lrange("gpce:dlq", 0, -1)
                return [json.loads(i) for i in items]
            except Exception:
                pass
        return self._dlq.copy()

    # ── Monitoring ───────────────────────────────────────────

    async def depth(self) -> int:
        """Current queue depth."""
        if self._use_redis:
            try:
                return await self._redis.llen(self.config.REDIS_QUEUE_KEY)
            except Exception:
                pass
        return self._fallback.qsize()

    def stats(self) -> dict:
        return {
            "backend":   "redis" if self._use_redis else "memory",
            "processed": self._processed,
            "failed":    self._failed,
            "dlq_count": len(self._dlq),
        }

    def mark_processed(self):
        self._processed += 1
