import asyncio
import pytest

from backend.directory import MatchResult
from backend.foxglove_sim import FoxgloveSim
from backend.go2_client import Go2Client
from backend import dog_state


async def test_go2client_publishes_to_sim_and_updates_dog_state(monkeypatch):
    sim = FoxgloveSim(host="127.0.0.1", port=18767)
    await sim.start()
    dog_state.state.current_goal = None
    try:
        room = MatchResult(
            id="2f-cafe", name="HOIV Cafe", floor=2,
            x=4.5, y=-1.25, yaw=1.0,
            description="Espresso bar", type="room",
        )
        client = Go2Client(ws_url="ws://127.0.0.1:18767")
        try:
            ok = await client.send_goal(room)
            assert ok is True

            for _ in range(50):
                await asyncio.sleep(0.1)
                if dog_state.state.current_goal is not None:
                    break

            assert dog_state.state.current_goal is not None
            assert abs(dog_state.state.current_goal.x - 4.5) < 1e-3
            assert abs(dog_state.state.current_goal.y - -1.25) < 1e-3
        finally:
            await client.close()
    finally:
        await sim.stop()
