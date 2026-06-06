import asyncio
import json
import logging
import math
import os
import struct

from backend.directory import MatchResult

logger = logging.getLogger(__name__)


async def send_navigation_goal(room: MatchResult) -> bool:
    ws_url = os.environ.get("GO2_WS_URL", "")
    logger.info(
        "Go2 goal: %s  x=%.2f y=%.2f yaw=%.2f (floor %d)",
        room.name, room.x, room.y, room.yaw, room.floor,
    )

    if not ws_url:
        logger.info("GO2_WS_URL not set — stub mode, goal logged only")
        return True

    try:
        await _publish_pose(ws_url, room.x, room.y, room.yaw)
        return True
    except Exception as exc:
        logger.warning("Go2 goal failed: %s", exc)
        return False


async def _publish_pose(ws_url: str, x: float, y: float, yaw: float) -> None:
    import websocket  # websocket-client

    qz = math.sin(yaw / 2)
    qw = math.cos(yaw / 2)
    cdr = _encode_pose_stamped(x, y, 0.0, 0.0, 0.0, qz, qw)

    ws = websocket.WebSocket()
    ws.connect(ws_url, subprotocols=["foxglove.websocket.v1"])

    channel_id = 1
    ws.send(json.dumps({
        "op": "advertise",
        "channels": [{
            "id": channel_id,
            "topic": "/goal_pose",
            "encoding": "cdr",
            "schemaName": "geometry_msgs/msg/PoseStamped",
        }]
    }))
    await asyncio.sleep(0.1)

    # Binary frame: 1-byte op (0x01) + 4-byte channel_id LE + 8-byte timestamp LE + CDR
    header = struct.pack("<BIQ", 0x01, channel_id, 0)
    ws.send_binary(header + cdr)
    await asyncio.sleep(0.05)
    ws.close()


def _encode_pose_stamped(x, y, z, qx, qy, qz, qw) -> bytes:
    # Minimal CDR encoding: encapsulation + header (seq, stamp, frame_id) + pose
    frame_id = b"map\x00"
    header = struct.pack("<III", 0, 0, 0) + struct.pack("<I", len(frame_id)) + frame_id
    pose = struct.pack("<7d", x, y, z, qx, qy, qz, qw)
    return b"\x00\x01\x00\x00" + header + pose
