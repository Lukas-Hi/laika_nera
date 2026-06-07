from __future__ import annotations

import asyncio
import json
import logging
import struct
from typing import Optional

import websockets

logger = logging.getLogger(__name__)


CHANNELS = [
    {"id": 1, "topic": "/odom",
     "encoding": "cdr", "schemaName": "nav_msgs/msg/Odometry", "schema": ""},
    {"id": 2, "topic": "/battery",
     "encoding": "cdr", "schemaName": "sensor_msgs/msg/BatteryState", "schema": ""},
]


class FoxgloveSim:
    """Minimal Foxglove WebSocket Protocol v1 server.

    Speaks just enough of the protocol for `backend.go2_client.Go2Client`
    to connect identically to the real Go2 bridge.
    """

    def __init__(self, host: str = "0.0.0.0", port: int = 8765):
        self.host = host
        self.port = port
        self._server: Optional[websockets.WebSocketServer] = None

    async def start(self) -> None:
        self._server = await websockets.serve(
            self._handler,
            self.host,
            self.port,
            subprotocols=["foxglove.websocket.v1", "foxglove.sdk.v1"],
        )
        logger.info("foxglove_sim listening on ws://%s:%d", self.host, self.port)

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def _handler(self, ws) -> None:
        try:
            await ws.send(json.dumps({
                "op": "serverInfo",
                "name": "laika-foxglove-sim",
                "capabilities": ["clientPublish"],
                "supportedEncodings": ["cdr"],
            }))
            await ws.send(json.dumps({"op": "advertise", "channels": CHANNELS}))

            subs: set[int] = set()
            client_channels: dict[int, dict] = {}

            async for raw in ws:
                if isinstance(raw, str):
                    msg = json.loads(raw)
                    op = msg.get("op")
                    if op == "subscribe":
                        for s in msg.get("subscriptions", []):
                            subs.add(int(s["channelId"]))
                    elif op == "clientAdvertise":
                        for ch in msg.get("channels", []):
                            client_channels[int(ch["id"])] = ch
                elif isinstance(raw, (bytes, bytearray)):
                    # Inbound publish — decode in Task 7.
                    pass
        except websockets.ConnectionClosed:
            pass
