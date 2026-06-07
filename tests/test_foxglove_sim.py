import asyncio
import json
import pytest
import websockets

from backend.foxglove_sim import FoxgloveSim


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
