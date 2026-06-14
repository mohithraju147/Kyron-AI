import json
import logging
from typing import Any

import redis.asyncio as aioredis

from src.config.settings import settings

logger = logging.getLogger(__name__)


class WebSocketHub:
    """Manage WebSocket connections with Redis pub/sub for multi-instance fan-out."""

    def __init__(self):
        self._connections: dict[str, list] = {}
        self._redis: aioredis.Redis | None = None

    async def get_redis(self) -> aioredis.Redis:
        if self._redis is None:
            self._redis = aioredis.from_url(settings.redis_url, decode_responses=True)
        return self._redis

    def connect(self, channel: str, websocket) -> None:
        if channel not in self._connections:
            self._connections[channel] = []
        self._connections[channel].append(websocket)
        logger.info("WebSocket connected to channel: %s", channel)

    def disconnect(self, channel: str, websocket) -> None:
        if channel in self._connections:
            self._connections[channel] = [
                ws for ws in self._connections[channel] if ws != websocket
            ]

    async def broadcast(self, channel: str, event: str, data: dict[str, Any]) -> None:
        message = json.dumps({"event": event, "data": data})
        redis = await self.get_redis()
        await redis.publish(f"ws:{channel}", message)

        for ws in self._connections.get(channel, []):
            try:
                await ws.send_text(message)
            except Exception:
                self.disconnect(channel, ws)

    async def subscribe_redis(self, channel: str) -> None:
        redis = await self.get_redis()
        pubsub = redis.pubsub()
        await pubsub.subscribe(f"ws:{channel}")
        # Background listener would be started per connection in production


ws_hub = WebSocketHub()
