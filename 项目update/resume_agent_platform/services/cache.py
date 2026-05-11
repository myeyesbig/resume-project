from __future__ import annotations

import json
import os

import fakeredis
import redis


class CacheService:
    def __init__(self) -> None:
        self.ttl_seconds = int(os.getenv("CACHE_TTL_SECONDS", "900"))
        self.backend_name = "fakeredis"
        self.client = self._connect()

    def _connect(self):
        redis_url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
        try:
            client = redis.Redis.from_url(redis_url, decode_responses=True)
            client.ping()
            self.backend_name = "redis"
            return client
        except Exception:
            self.backend_name = "fakeredis"
            return fakeredis.FakeRedis(decode_responses=True)

    def _load_json(self, key: str):
        payload = self.client.get(key)
        return None if payload is None else json.loads(payload)

    def _save_json(self, key: str, value) -> None:
        self.client.setex(key, self.ttl_seconds, json.dumps(value, ensure_ascii=False))

    def get_messages(self, conversation_id: str):
        return self._load_json(f"conversation:{conversation_id}:messages")

    def set_messages(self, conversation_id: str, messages) -> None:
        self._save_json(f"conversation:{conversation_id}:messages", messages)

    def invalidate_conversation(self, conversation_id: str) -> None:
        self.client.delete(f"conversation:{conversation_id}:messages")

    def set_tool_trace(self, conversation_id: str, tool_events) -> None:
        self._save_json(f"conversation:{conversation_id}:tool_trace", tool_events)

    def get_tool_trace(self, conversation_id: str):
        return self._load_json(f"conversation:{conversation_id}:tool_trace")
