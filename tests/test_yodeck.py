import pytest
import respx
import httpx

from backend.directory import MatchResult
from backend.yodeck import send_to_screen


@pytest.fixture
def room():
    return MatchResult(
        id="4f-pitch-stage", name="Pitch Stage", floor=4,
        x=120.0, y=150.0, yaw=0.0,
        description="Main event stage, presentations",
        type="room",
    )


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("YODECK_API_KEY", "testuser:testtoken")
    monkeypatch.setenv("YODECK_SCREEN_ID", "screen-123")


@respx.mock
async def test_send_success(room):
    respx.patch("https://app.yodeck.com/api/v1/screen/screen-123/").mock(
        return_value=httpx.Response(200, json={"id": "screen-123"})
    )
    assert await send_to_screen(room) is True


@respx.mock
async def test_send_failure_returns_false(room):
    respx.patch("https://app.yodeck.com/api/v1/screen/screen-123/").mock(
        return_value=httpx.Response(403, json={"error": "forbidden"})
    )
    assert await send_to_screen(room) is False


@respx.mock
async def test_auth_header_contains_api_key(room):
    route = respx.patch("https://app.yodeck.com/api/v1/screen/screen-123/").mock(
        return_value=httpx.Response(200, json={})
    )
    await send_to_screen(room)
    assert "testuser:testtoken" in route.calls[0].request.headers["authorization"]
