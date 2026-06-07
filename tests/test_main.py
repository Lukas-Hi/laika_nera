import pytest
import respx
import httpx
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key")
    monkeypatch.setenv("ELEVENLABS_AGENT_ID", "test-agent")
    monkeypatch.setenv("YODECK_API_KEY", "user:token")
    monkeypatch.setenv("YODECK_SCREEN_ID", "screen-1")
    from backend.main import app
    return TestClient(app)


def test_status_empty_on_startup(client):
    resp = client.get("/api/v1/status")
    assert resp.status_code == 200
    assert resp.json()["destination"] is None


@respx.mock
def test_start_session_returns_signed_url(client):
    respx.get("https://api.elevenlabs.io/v1/convai/conversation/get_signed_url").mock(
        return_value=httpx.Response(200, json={"signed_url": "wss://api.elevenlabs.io/session/abc"})
    )
    resp = client.post("/api/v1/start-session")
    assert resp.status_code == 200
    assert resp.json()["signed_url"] == "wss://api.elevenlabs.io/session/abc"


@patch("backend.main.send_to_screen", new_callable=AsyncMock)
@patch("backend.main.send_navigation_goal", new_callable=AsyncMock)
def test_webhook_known_destination(mock_go2, mock_yodeck, client):
    resp = client.post("/webhook/navigate", json={"destination_query": "coffee"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["matched"] is True
    assert data["floor"] == 2
    assert "Cafe" in data["name"]


@patch("backend.main.send_to_screen", new_callable=AsyncMock)
@patch("backend.main.send_navigation_goal", new_callable=AsyncMock)
def test_webhook_unknown_destination(mock_go2, mock_yodeck, client):
    resp = client.post("/webhook/navigate", json={"destination_query": "xyzzy frobble"})
    assert resp.status_code == 200
    assert resp.json()["matched"] is False


@patch("backend.main.send_to_screen", new_callable=AsyncMock)
@patch("backend.main.send_navigation_goal", new_callable=AsyncMock)
def test_webhook_updates_status(mock_go2, mock_yodeck, client):
    client.post("/webhook/navigate", json={"destination_query": "pitch stage"})
    resp = client.get("/api/v1/status")
    data = resp.json()
    assert data["destination"] is not None
    assert "Pitch" in data["destination"]["name"]


@patch("backend.main.send_to_screen", new_callable=AsyncMock)
@patch("backend.main.send_navigation_goal", new_callable=AsyncMock)
def test_show_image_known_key(mock_go2, mock_yodeck, client):
    resp = client.post("/webhook/show-image", json={"image_key": "schedule_day2"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["found"] is True
    assert "schedule_day2" in data["url"]


@patch("backend.main.send_to_screen", new_callable=AsyncMock)
@patch("backend.main.send_navigation_goal", new_callable=AsyncMock)
def test_show_image_unknown_key(mock_go2, mock_yodeck, client):
    resp = client.post("/webhook/show-image", json={"image_key": "doesnotexist"})
    assert resp.status_code == 200
    assert resp.json()["found"] is False
