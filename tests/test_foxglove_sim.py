import asyncio
import json
import pytest
import websockets

from backend.foxglove_sim import FoxgloveSim


def test_encode_and_decode_pose_stamped_roundtrip():
    from backend.go2_client import _encode_pose_stamped
    from backend.foxglove_sim import decode_pose_stamped
    import math

    qz = math.sin(0.7 / 2)
    qw = math.cos(0.7 / 2)
    cdr = _encode_pose_stamped(1.5, -2.25, 0.0, 0.0, 0.0, qz, qw)
    out = decode_pose_stamped(cdr)
    assert abs(out["x"] - 1.5) < 1e-9
    assert abs(out["y"] - -2.25) < 1e-9
    assert abs(out["yaw"] - 0.7) < 1e-3


async def test_sim_receives_goal_pose():
    import struct, math
    from backend.go2_client import _encode_pose_stamped
    from backend import dog_state

    sim = FoxgloveSim(host="127.0.0.1", port=18766)
    await sim.start()
    dog_state.state.current_goal = None
    try:
        async with websockets.connect(
            "ws://127.0.0.1:18766",
            subprotocols=["foxglove.websocket.v1"],
        ) as ws:
            for _ in range(3):
                try:
                    await asyncio.wait_for(ws.recv(), timeout=0.3)
                except asyncio.TimeoutError:
                    break

            await ws.send(json.dumps({
                "op": "clientAdvertise",
                "channels": [{
                    "id": 99, "topic": "/goal_pose",
                    "encoding": "cdr",
                    "schemaName": "geometry_msgs/msg/PoseStamped",
                }],
            }))
            await asyncio.sleep(0.05)

            qz, qw = math.sin(0.3), math.cos(0.3)
            cdr = _encode_pose_stamped(2.0, 3.0, 0.0, 0.0, 0.0, qz, qw)
            header = struct.pack("<BIQ", 0x01, 99, 0)
            await ws.send(header + cdr)
            await asyncio.sleep(0.15)

            assert dog_state.state.current_goal is not None
            assert abs(dog_state.state.current_goal.x - 2.0) < 1e-6
            assert abs(dog_state.state.current_goal.y - 3.0) < 1e-6
    finally:
        await sim.stop()


async def test_sim_sends_advertise_on_connect():
    sim = FoxgloveSim(host="127.0.0.1", port=18765)
    await sim.start()
    try:
        async with websockets.connect(
            "ws://127.0.0.1:18765",
            subprotocols=["foxglove.websocket.v1"],
        ) as ws:
            advertise = None
            for _ in range(5):
                msg = await asyncio.wait_for(ws.recv(), timeout=1.0)
                if isinstance(msg, str):
                    m = json.loads(msg)
                    if m.get("op") == "advertise":
                        advertise = m
                        break
            assert advertise is not None
            topics = {c["topic"] for c in advertise["channels"]}
            assert "/odom" in topics
            assert "/battery" in topics
    finally:
        await sim.stop()
