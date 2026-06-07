import logging
import pytest
from backend.directory import MatchResult
from backend.go2_client import send_navigation_goal


@pytest.fixture
def room():
    return MatchResult(
        id="4f-makerspace", name="Robotics Club & Makerspace", floor=4,
        x=75.0, y=100.0, yaw=3.14,
        description="Go2 charging dock, robotics tools",
        type="room",
    )


@pytest.fixture(autouse=True)
def _reset_default_client():
    import backend.go2_client as g
    g._default_client = None
    yield
    g._default_client = None


async def test_stub_mode_returns_true(room, monkeypatch):
    monkeypatch.setenv("GO2_WS_URL", "stub")
    assert await send_navigation_goal(room) is True


async def test_stub_mode_logs_coordinates(room, monkeypatch, caplog):
    monkeypatch.setenv("GO2_WS_URL", "stub")
    with caplog.at_level(logging.INFO, logger="backend.go2_client"):
        await send_navigation_goal(room)
    assert "75" in caplog.text or "Makerspace" in caplog.text
