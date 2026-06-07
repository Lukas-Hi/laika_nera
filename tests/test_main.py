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


def test_show_image_known_key(client):
    resp = client.post("/webhook/show-image", json={"image_key": "schedule_day2"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["found"] is True
    assert "schedule_day2" in data["url"]


def test_show_image_unknown_key(client):
    resp = client.post("/webhook/show-image", json={"image_key": "doesnotexist"})
    assert resp.status_code == 200
    assert resp.json()["found"] is False


def test_dog_cam_frame_ip_cam_success(client):
    import time
    from backend import main
    # Save original state
    orig_frame = main._latest_ip_cam_frame
    orig_time = main._latest_ip_cam_time
    
    try:
        main._latest_ip_cam_frame = b"fake-ip-cam-frame"
        main._latest_ip_cam_time = time.monotonic()
        
        resp = client.get("/dog/cam-frame.jpg")
        assert resp.status_code == 200
        assert resp.content == b"fake-ip-cam-frame"
    finally:
        main._latest_ip_cam_frame = orig_frame
        main._latest_ip_cam_time = orig_time


def test_dog_cam_frame_fallback_to_webcam(client):
    from backend import main
    from unittest.mock import MagicMock
    # Save original state
    orig_frame = main._latest_ip_cam_frame
    orig_camera = main._dog_camera
    
    try:
        main._latest_ip_cam_frame = None
        
        mock_cam = MagicMock()
        mock_cam.latest_jpeg.return_value = b"fake-webcam-frame"
        main._dog_camera = mock_cam
        
        resp = client.get("/dog/cam-frame.jpg")
        assert resp.status_code == 200
        assert resp.content == b"fake-webcam-frame"
        mock_cam.latest_jpeg.assert_called_once()
    finally:
        main._latest_ip_cam_frame = orig_frame
        main._dog_camera = orig_camera


def test_dog_cam_frame_all_offline(client):
    from backend import main
    # Save original state
    orig_frame = main._latest_ip_cam_frame
    orig_camera = main._dog_camera
    
    try:
        main._latest_ip_cam_frame = None
        main._dog_camera = None
        
        resp = client.get("/dog/cam-frame.jpg")
        assert resp.status_code == 503
    finally:
        main._latest_ip_cam_frame = orig_frame
        main._dog_camera = orig_camera


@pytest.mark.asyncio
@respx.mock
async def test_ip_camera_grab_loop_success():
    import asyncio
    import time
    from backend import main
    
    mjpeg_data = (
        b"--boundary\r\n"
        b"Content-Type: image/jpeg\r\n\r\n"
        b"\xff\xd8\x00\x11\x22\x33\xff\xd9\r\n"
        b"--boundary\r\n"
    )
    
    url = main._ip_cam_url
    if not url.endswith("/video"):
        url = f"{url}/video"
        
    respx.get(url).mock(
        return_value=httpx.Response(200, content=mjpeg_data)
    )
    
    orig_frame = main._latest_ip_cam_frame
    orig_time = main._latest_ip_cam_time
    
    try:
        task = asyncio.create_task(main.ip_camera_grab_loop())
        await asyncio.sleep(0.1)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
            
        assert main._latest_ip_cam_frame == b"\xff\xd8\x00\x11\x22\x33\xff\xd9"
        assert main._latest_ip_cam_time > 0
    finally:
        main._latest_ip_cam_frame = orig_frame
        main._latest_ip_cam_time = orig_time


@pytest.mark.asyncio
@respx.mock
async def test_ip_camera_grab_loop_override():
    import asyncio
    import time
    from backend import main
    
    url = main._ip_cam_url
    if not url.endswith("/video"):
        url = f"{url}/video"
    
    base_url = main._ip_cam_url
    if base_url.endswith("/video"):
        base_url = base_url[:-6]
    base_url = base_url.rstrip("/")
    override_url = f"{base_url}/override"

    route_video = respx.get(url)
    route_override = respx.get(override_url).mock(return_value=httpx.Response(200, text="Take over successful"))
    
    mjpeg_data = (
        b"--boundary\r\n"
        b"Content-Type: image/jpeg\r\n\r\n"
        b"\xff\xd8\xaa\xbb\xcc\xff\xd9\r\n"
        b"--boundary\r\n"
    )
    
    call_count = 0
    def video_side_effect(request):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return httpx.Response(200, headers={"Content-Type": "text/html"}, text="DroidCam busy")
        else:
            return httpx.Response(200, headers={"Content-Type": "multipart/x-mixed-replace"}, content=mjpeg_data)
            
    route_video.mock(side_effect=video_side_effect)
    
    orig_frame = main._latest_ip_cam_frame
    orig_time = main._latest_ip_cam_time
    
    try:
        task = asyncio.create_task(main.ip_camera_grab_loop())
        await asyncio.sleep(1.2)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
            
        assert route_override.called
        assert main._latest_ip_cam_frame == b"\xff\xd8\xaa\xbb\xcc\xff\xd9"
        assert main._latest_ip_cam_time > 0
    finally:
        main._latest_ip_cam_frame = orig_frame
        main._latest_ip_cam_time = orig_time


def test_dog_cam_stream(client):
    import time
    from backend import main
    orig_frame = main._latest_ip_cam_frame
    orig_time = main._latest_ip_cam_time
    
    try:
        main._latest_ip_cam_frame = b"fake-ip-cam-frame"
        main._latest_ip_cam_time = time.monotonic()
        
        resp = client.get("/dog/cam-stream?max_frames=1")
        assert resp.status_code == 200
        assert "multipart/x-mixed-replace" in resp.headers["content-type"]
        assert b"fake-ip-cam-frame" in resp.content
    finally:
        main._latest_ip_cam_frame = orig_frame
        main._latest_ip_cam_time = orig_time




