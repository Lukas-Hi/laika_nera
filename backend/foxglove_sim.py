from __future__ import annotations

import asyncio
import json
import logging
import math
import struct
from typing import Optional

import websockets


def decode_pose_stamped(cdr: bytes) -> dict:
    """Reverse of go2_client._encode_pose_stamped.

    Layout: 4-byte CDR encapsulation header + std_msgs/Header (seq u32, sec u32,
    nsec u32, frame_id u32-length+bytes) + Pose (7 × float64).
    The encoder produces frame_id b"map\\x00" (4 bytes), making the total prefix
    before the Pose floats = 4 + 12 + 4 + 4 = 24 bytes, which is 8-aligned.
    """
    p = 4  # skip encapsulation
    _seq, _sec, _nsec = struct.unpack_from("<III", cdr, p); p += 12
    fl = struct.unpack_from("<I", cdr, p)[0]; p += 4
    p += fl  # skip frame_id bytes
    if p % 8 != 0:
        p += 8 - (p % 8)
    x, y, z, qx, qy, qz, qw = struct.unpack_from("<7d", cdr, p)
    siny_cosp = 2.0 * (qw * qz + qx * qy)
    cosy_cosp = 1.0 - 2.0 * (qy * qy + qz * qz)
    yaw = math.atan2(siny_cosp, cosy_cosp)
    return {"x": x, "y": y, "yaw": yaw}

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
                    if len(raw) < 13 or raw[0] != 0x01:
                        continue
                    channel_id = struct.unpack_from("<I", bytes(raw), 1)[0]
                    ch = client_channels.get(channel_id)
                    if not ch:
                        continue
                    if ch.get("topic") == "/goal_pose":
                        from backend import dog_state as _ds
                        try:
                            pose = decode_pose_stamped(bytes(raw[13:]))
                        except Exception as e:
                            logger.warning("foxglove_sim decode_pose_stamped failed: %s", e)
                            continue
                        _ds.state.current_goal = _ds.Goal(
                            name="external",
                            floor=0,
                            x=pose["x"], y=pose["y"], yaw=pose["yaw"],
                        )
        except websockets.ConnectionClosed:
            pass
