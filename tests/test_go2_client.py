import asyncio
import pytest

from backend.directory import MatchResult
from backend.go2_client import Go2Client, send_navigation_goal


@pytest.fixture
def room():
    return MatchResult(
        id="4f-makerspace", name="Robotics Club & Makerspace", floor=4,
        x=12.0, y=3.5, yaw=0.5,
        description="Robotics lab", type="room",
    )


@pytest.fixture(autouse=True)
def _reset_default_client():
    import backend.go2_client as g
    g._default_client = None
    yield
    g._default_client = None


async def test_client_in_stub_mode_records_goal(room, monkeypatch):
    monkeypatch.setenv("GO2_WS_URL", "stub")
    c = Go2Client.from_env()
    ok = await c.send_goal(room)
    assert ok is True
    assert c.last_goal is not None
    assert c.last_goal.x == 12.0


async def test_backcompat_function_still_works(room, monkeypatch):
    monkeypatch.setenv("GO2_WS_URL", "stub")
    assert await send_navigation_goal(room) is True


async def test_unset_url_defaults_to_localhost_sim(monkeypatch):
    monkeypatch.delenv("GO2_WS_URL", raising=False)
    c = Go2Client.from_env()
    assert c.ws_url == "ws://localhost:8765"
