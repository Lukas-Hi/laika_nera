from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import struct
from dataclasses import dataclass
from typing import Optional

from backend.directory import MatchResult

logger = logging.getLogger(__name__)


@dataclass
class _Goal:
    x: float
    y: float
    yaw: float


class Go2Client:
    """Persistent Foxglove WebSocket client.

    - `ws_url == "stub"`: log only, never connect.
    - Anything else: lazy connect, reconnect on failure, queue goals (drop-oldest).
    """

    def __init__(self, ws_url: str):
        self.ws_url = ws_url
        self.last_goal: Optional[_Goal] = None
        self._queue: asyncio.Queue[_Goal] = asyncio.Queue(maxsize=4)
        self._worker: Optional[asyncio.Task] = None

    @classmethod
    def from_env(cls) -> "Go2Client":
        url = os.environ.get("GO2_WS_URL", "ws://localhost:8765")
        return cls(url)

    async def send_goal(self, room: MatchResult) -> bool:
        g = _Goal(x=room.x, y=room.y, yaw=room.yaw)
        self.last_goal = g
        logger.info(
            "Go2 goal: %s  x=%.2f y=%.2f yaw=%.2f (floor %d)",
            room.name, room.x, room.y, room.yaw, room.floor,
        )

        if self.ws_url == "stub":
            return True

        try:
            self._queue.put_nowait(g)
        except asyncio.QueueFull:
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            self._queue.put_nowait(g)

        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._run())
        return True

    async def close(self) -> None:
        if self._worker is not None and not self._worker.done():
            self._worker.cancel()
            try:
                await self._worker
            except (asyncio.CancelledError, Exception):
                pass
            self._worker = None

    async def _run(self) -> None:
        while True:
            g = await self._queue.get()
            try:
                await self._publish(g)
            except Exception as e:
                logger.warning("Go2 publish failed: %s (will retry on next goal)", e)
                while not self._queue.empty():
                    g = self._queue.get_nowait()
                await asyncio.sleep(1.0)

    async def _publish(self, g: _Goal) -> None:
        # websocket-client is sync; run in a thread so we don't block the event
        # loop (the FoxgloveSim runs on the same loop in tests).
        await asyncio.to_thread(self._publish_sync, g)

    def _publish_sync(self, g: _Goal) -> None:
        import time
        import websocket  # websocket-client

        qz = math.sin(g.yaw / 2)
        qw = math.cos(g.yaw / 2)
        cdr = _encode_pose_stamped(g.x, g.y, 0.0, 0.0, 0.0, qz, qw)

        ws = websocket.WebSocket()
        ws.connect(
            self.ws_url,
            subprotocols=["foxglove.websocket.v1", "foxglove.sdk.v1"],
        )
        channel_id = 1
        ws.send(json.dumps({
            "op": "clientAdvertise",
            "channels": [{
                "id": channel_id,
                "topic": "/goal_pose",
                "encoding": "cdr",
                "schemaName": "geometry_msgs/msg/PoseStamped",
            }],
        }))
        time.sleep(0.05)
        header = struct.pack("<BIQ", 0x01, channel_id, 0)
        ws.send_binary(header + cdr)
        time.sleep(0.05)
        ws.close()


def _encode_pose_stamped(x, y, z, qx, qy, qz, qw) -> bytes:
    frame_id = b"map\x00"
    header = struct.pack("<III", 0, 0, 0) + struct.pack("<I", len(frame_id)) + frame_id
    pose = struct.pack("<7d", x, y, z, qx, qy, qz, qw)
    return b"\x00\x01\x00\x00" + header + pose


# ── Backward compat ───────────────────────────────────────────────────────────
# Existing test_go2.py and main.py call send_navigation_goal as a function.

_default_client: Optional[Go2Client] = None


async def send_navigation_goal(room: MatchResult) -> bool:
    global _default_client
    if _default_client is None:
        _default_client = Go2Client.from_env()
    return await _default_client.send_goal(room)
