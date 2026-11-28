import asyncio
import datetime
import json
import logging
from typing import Dict, List, Set
from fastapi import WebSocket

logger = logging.getLogger("WebSocketManager")

class ConnectionManager:
    """Manages active browser WebSocket connections and broadcasts real-time system events."""

    def __init__(self):
        self.active_connections: Set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        async with self._lock:
            self.active_connections.add(websocket)
        logger.info(f"WebSocket client connected. Active: {len(self.active_connections)}")

    async def disconnect(self, websocket: WebSocket):
        async with self._lock:
            self.active_connections.discard(websocket)
        logger.info(f"WebSocket client disconnected. Active: {len(self.active_connections)}")

    async def broadcast(self, event_type: str, data: Dict[str, any]):
        """Broadcasts a structured JSON event to all connected web clients."""
        payload = {
            "event": event_type,
            "timestamp": datetime.datetime.now().isoformat(),
            "data": data
        }
        json_str = json.dumps(payload)

        async with self._lock:
            dead_connections = set()
            for ws in self.active_connections:
                try:
                    await ws.send_text(json_str)
                except Exception as e:
                    logger.debug(f"Failed to send to client ({e}), queuing removal.")
                    dead_connections.add(ws)

            for ws in dead_connections:
                self.active_connections.discard(ws)

    def broadcast_sync(self, event_type: str, data: Dict[str, any]):
        """Synchronous wrapper to safely schedule broadcast from background threads."""
        try:
            loop = asyncio.get_running_loop()
            asyncio.run_coroutine_threadsafe(self.broadcast(event_type, data), loop)
        except RuntimeError:
            pass  # No running event loop in thread

# Singleton manager instance
ws_manager = ConnectionManager()
