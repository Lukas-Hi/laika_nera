import asyncio
import json
import logging
import os
import random
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend import firecrawl_service
from backend.directory import Directory, MatchResult
from backend.go2_client import send_navigation_goal
from backend.yodeck import send_to_screen
from backend.schedule import get_current_and_next

load_dotenv()

logger = logging.getLogger(__name__)

_BOARD_MEMBER_IDS = ["matheus", "judith", "jack", "santino", "lena", "sinah", "constantin"]


# (Moved simulate_people_movement down below globals for clean scope resolution)


_ip_cam_url: str = os.environ.get("IP_CAM_URL", "http://10.10.42.241:4747")
_ip_cam_status: str = "offline"
_latest_ip_cam_frame: Optional[bytes] = None
_latest_ip_cam_time: float = 0.0


async def ip_camera_grab_loop():
    global _latest_ip_cam_frame, _latest_ip_cam_time, _ip_cam_status
    last_url = None
    while True:
        url = _ip_cam_url
        if not url.endswith("/video"):
            url = f"{url}/video"
        last_url = url
        logger.info(f"Connecting to IP camera MJPEG stream at {url}...")
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                async with client.stream("GET", url) as response:
                    content_type = response.headers.get("content-type", "")
                    if "text/html" in content_type:
                        logger.warning("DroidCam is busy/connected to another client.")
                        _ip_cam_status = "busy"
                        await asyncio.sleep(1.0)
                        continue

                    if response.status_code != 200:
                        logger.warning(f"IP camera returned status code {response.status_code}")
                        _ip_cam_status = "offline"
                        await asyncio.sleep(2.0)
                        continue
                    
                    _ip_cam_status = "streaming"
                    buffer = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=8192):
                        current_expected_url = _ip_cam_url
                        if not current_expected_url.endswith("/video"):
                            current_expected_url = f"{current_expected_url}/video"
                        if current_expected_url != last_url:
                            logger.info("IP camera URL changed, reconnecting...")
                            break
                            
                        buffer.extend(chunk)
                        
                        while True:
                            start_idx = buffer.find(b"\xff\xd8")
                            if start_idx == -1:
                                buffer.clear()
                                break
                            
                            end_idx = buffer.find(b"\xff\xd9", start_idx)
                            if end_idx == -1:
                                if start_idx > 0:
                                    del buffer[:start_idx]
                                break
                            
                            jpeg_bytes = bytes(buffer[start_idx:end_idx + 2])
                            _latest_ip_cam_frame = jpeg_bytes
                            _latest_ip_cam_time = time.monotonic()
                            _ip_cam_status = "streaming"
                            
                            del buffer[:end_idx + 2]
                            await asyncio.sleep(0.01)
                            
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.warning(f"IP camera stream connection error: {e}")
            _ip_cam_status = "offline"
            await asyncio.sleep(2.0)


@asynccontextmanager
async def lifespan(app_: FastAPI):
    base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    webhook_url = f"{base}/webhook/firecrawl-monitor" if base else ""
    if not base:
        logger.info(
            "PUBLIC_BASE_URL not set — monitor created without webhook. "
            "Set PUBLIC_BASE_URL (e.g. ngrok URL) to receive change events."
        )
    asyncio.get_event_loop().run_in_executor(
        None, firecrawl_service.setup_monitor, webhook_url
    )
    global _foxglove_sim
    if os.environ.get("FOXGLOVE_SIM", "0") == "1":
        try:
            from backend.foxglove_sim import FoxgloveSim
            _foxglove_sim = FoxgloveSim(
                host=os.environ.get("FOXGLOVE_SIM_HOST", "0.0.0.0"),
                port=int(os.environ.get("FOXGLOVE_SIM_PORT", "8765")),
            )
            await _foxglove_sim.start()
        except Exception as e:
            logger.warning("foxglove_sim failed to start: %s", e)
            _foxglove_sim = None

    movement_task = asyncio.create_task(simulate_people_movement())
    ip_cam_task = asyncio.create_task(ip_camera_grab_loop())
    yield
    movement_task.cancel()
    ip_cam_task.cancel()
    try:
        await asyncio.gather(movement_task, ip_cam_task, return_exceptions=True)
    except Exception:
        pass

    if _foxglove_sim is not None:
        await _foxglove_sim.stop()


app = FastAPI(title="Laika Voice Concierge", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_FRONTEND = Path(__file__).parent.parent / "frontend"
app.mount("/static", StaticFiles(directory=str(_FRONTEND)), name="static")

_directory = Directory("hoiv_directory.json")
_current_destination: Optional[dict] = None
_last_update: Optional[str] = None
_last_latency_ms: Optional[float] = None
_guest_registry: dict[str, dict] = {}   # name_lower → {visitor_type, last_seen}
_ws_clients: list[WebSocket] = []
_dog_goal_clients: list[WebSocket] = []

_VISITOR_DESTINATIONS: dict[str, str] = {
    "hackathon": "Pitch Stage",
    "investor":  "Board Room",
    "speaker":   "Pitch Stage",
    "member":    "Coworking Zone A",
    "partner":   "Founders Lounge",
}


async def broadcast_people_update():
    rooms = list(_directory._rooms.keys())
    board_member_ids = _BOARD_MEMBER_IDS
    people_list = []
    
    # Board members
    for p_id, p in _directory._people.items():
        if p_id in board_member_ids:
            room = _directory._rooms.get(p["location"], {})
            people_list.append({
                "id": p_id,
                "name": p["name"],
                "role": p["title"],
                "type": "team",
                "status": f"🟢 {room.get('name', 'Present')}",
                "location": room.get("name", ""),
                "roomId": p["location"],
                "floor": p["floor"],
                "avatar": p.get("avatar", "")
            })
            
    # Guests
    for g_name, g in _guest_registry.items():
        g_id = "guest_" + g_name.replace(" ", "_")
        room_id = g.get("location_id", "2f-entrance")
        room = _directory._rooms.get(room_id, {})
        people_list.append({
            "id": g_id,
            "name": g_name.title(),
            "role": g["visitor_type"].title(),
            "type": "guest",
            "status": f"🟢 {room.get('name', 'Checked In')}",
            "location": room.get("name", ""),
            "roomId": room_id,
            "floor": room.get("floor", 2),
            "avatar": f"https://api.dicebear.com/7.x/adventurer/svg?seed={g_name}"
        })
        
    payload = {
        "event": "people_update",
        "people": people_list
    }
    await _broadcast(payload)


async def simulate_people_movement():
    rooms = list(_directory._rooms.keys())
    board_member_ids = _BOARD_MEMBER_IDS
    
    while True:
        try:
            await asyncio.sleep(15)
            # Move one random board member
            member_id = random.choice(board_member_ids)
            if member_id in _directory._people:
                new_room_id = random.choice(rooms)
                room = _directory._rooms[new_room_id]
                _directory._people[member_id]["location"] = new_room_id
                _directory._people[member_id]["floor"] = room["floor"]

            # Move one random registered guest if any
            if _guest_registry:
                g_name = random.choice(list(_guest_registry.keys()))
                new_room_id = random.choice(rooms)
                _guest_registry[g_name]["location_id"] = new_room_id

            await broadcast_people_update()
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Error in simulated movement: {e}")


# ── Pydantic models ──────────────────────────────────────────────────────────

class NavigateRequest(BaseModel):
    destination_query: str

class RegisterGuestRequest(BaseModel):
    guest_name: str
    visitor_type: str   # hackathon | investor | speaker | member | partner | guest

class CheckPersonRequest(BaseModel):
    person_name: str

class ShowEventRequest(BaseModel):
    event_query: str

class WebSearchRequest(BaseModel):
    query: str

class ShowImageRequest(BaseModel):
    image_key: str

_IMAGE_MAP: dict[str, str] = {
    "schedule_day1": "data/images/schedule_day1.webp",
    "schedule_day2": "data/images/schedule_day2.webp",
    "wifi":          "data/images/wifi.webp",
    "map_full":      "data/images/map_full.webp",
}


# ── Display WebSocket ─────────────────────────────────────────────────────────

@app.websocket("/ws/display")
async def display_ws(ws: WebSocket):
    await ws.accept()
    _ws_clients.append(ws)
    # Send current state immediately so screen is never blank on (re)connect
    if _current_destination:
        try:
            await ws.send_text(json.dumps(_current_destination))
        except Exception:
            pass
    try:
        while True:
            await ws.receive_text()   # keep-alive pings from client
    except WebSocketDisconnect:
        pass
    finally:
        if ws in _ws_clients:
            _ws_clients.remove(ws)


async def _broadcast(payload: dict) -> None:
    dead: list[WebSocket] = []
    for ws in list(_ws_clients):
        try:
            await ws.send_text(json.dumps(payload))
        except Exception:
            dead.append(ws)
    for ws in dead:
        if ws in _ws_clients:
            _ws_clients.remove(ws)


# ── Dog stand-in (phone IMU + camera) ─────────────────────────────────────────

from fastapi.responses import Response, StreamingResponse
from backend.dog_state import state as _dog_state


_foxglove_sim: Optional[Any] = None
_ip_cam_url: str = os.environ.get("IP_CAM_URL", "http://10.10.42.241:4747")
_ip_cam_status: str = "offline"

_latest_ip_cam_frame: Optional[bytes] = None
_latest_ip_cam_time: float = 0.0


async def ip_camera_grab_loop():
    global _latest_ip_cam_frame, _latest_ip_cam_time, _ip_cam_status
    last_url = None
    while True:
        url = _ip_cam_url
        if not url.endswith("/video"):
            url = f"{url}/video"
        last_url = url
        logger.info(f"Connecting to IP camera MJPEG stream at {url}...")
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                async with client.stream("GET", url) as response:
                    content_type = response.headers.get("content-type", "")
                    if "text/html" in content_type:
                        logger.warning("DroidCam is busy/connected to another client.")
                        _ip_cam_status = "busy"
                        await asyncio.sleep(1.0)
                        continue

                    if response.status_code != 200:
                        logger.warning(f"IP camera returned status code {response.status_code}")
                        _ip_cam_status = "offline"
                        await asyncio.sleep(2.0)
                        continue
                    
                    _ip_cam_status = "streaming"
                    buffer = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=8192):
                        current_expected_url = _ip_cam_url
                        if not current_expected_url.endswith("/video"):
                            current_expected_url = f"{current_expected_url}/video"
                        if current_expected_url != last_url:
                            logger.info("IP camera URL changed, reconnecting...")
                            break
                            
                        buffer.extend(chunk)
                        
                        while True:
                            start_idx = buffer.find(b"\xff\xd8")
                            if start_idx == -1:
                                buffer.clear()
                                break
                            
                            end_idx = buffer.find(b"\xff\xd9", start_idx)
                            if end_idx == -1:
                                if start_idx > 0:
                                    del buffer[:start_idx]
                                break
                            
                            jpeg_bytes = bytes(buffer[start_idx:end_idx + 2])
                            _latest_ip_cam_frame = jpeg_bytes
                            _latest_ip_cam_time = time.monotonic()
                            _ip_cam_status = "streaming"
                            
                            del buffer[:end_idx + 2]
                            await asyncio.sleep(0.01)
                            
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.warning(f"IP camera stream connection error: {e}")
            _ip_cam_status = "offline"
            await asyncio.sleep(2.0)


class CamUrlRequest(BaseModel):
    url: str


@app.post("/dog/cam-url")
async def set_cam_url(req: CamUrlRequest):
    global _ip_cam_url
    _ip_cam_url = req.url.rstrip("/")
    return {"ok": True, "url": _ip_cam_url}


@app.get("/dog/cam-url")
async def get_cam_url():
    return {"url": _ip_cam_url}


@app.get("/dog/cam-frame.jpg")
async def dog_cam_frame():
    """Get the latest frame from the IP camera."""
    if _latest_ip_cam_frame is not None and (time.monotonic() - _latest_ip_cam_time) < 3.0:
        return Response(content=_latest_ip_cam_frame, media_type="image/jpeg",
                        headers={"Cache-Control": "no-store"})
    return Response(status_code=503)


@app.get("/dog/cam-stream")
async def dog_cam_stream(request: Request, max_frames: Optional[int] = None):
    """Stream live video from the IP camera using multipart/x-mixed-replace."""
    async def mjpeg_generator():
        boundary = b"frame"
        frames_sent = 0
        while True:
            if await request.is_disconnected():
                logger.info("Client disconnected from /dog/cam-stream")
                break
            if max_frames is not None and frames_sent >= max_frames:
                break
                
            frame = None
            if _latest_ip_cam_frame is not None and (time.monotonic() - _latest_ip_cam_time) < 3.0:
                frame = _latest_ip_cam_frame
                
            if frame is not None:
                yield (
                    b"--" + boundary + b"\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n"
                    + frame + b"\r\n"
                )
                frames_sent += 1
                await asyncio.sleep(0.05)
            else:
                await asyncio.sleep(0.2)
                
    return StreamingResponse(
        mjpeg_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame"
    )


@app.get("/dog/cam-status")
async def get_cam_status():
    return {"status": _ip_cam_status}


@app.post("/dog/cam-override")
async def post_cam_override():
    base_url = _ip_cam_url
    if base_url.endswith("/video"):
        base_url = base_url[:-6]
    base_url = base_url.rstrip("/")
    override_url = f"{base_url}/override"
    logger.info(f"Manual override requested, sending GET to: {override_url}")
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(override_url)
            return {"ok": True, "status_code": resp.status_code, "body_snippet": resp.text[:100]}
    except Exception as e:
        logger.warning(f"Manual override failed: {e}")
        return {"ok": False, "error": str(e)}


async def _broadcast_dog_goal(payload: dict) -> None:
    dead: list[WebSocket] = []
    for ws in list(_dog_goal_clients):
        try:
            await ws.send_text(json.dumps(payload))
        except Exception:
            dead.append(ws)
    for ws in dead:
        if ws in _dog_goal_clients:
            _dog_goal_clients.remove(ws)


@app.websocket("/ws/dog/goal")
async def dog_goal_ws(ws: WebSocket):
    """Phone-side dog.html subscribes here to receive 'Heading to X' banners."""
    await ws.accept()
    _dog_goal_clients.append(ws)
    try:
        while True:
            await ws.receive_text()  # keepalive
    except WebSocketDisconnect:
        pass
    finally:
        if ws in _dog_goal_clients:
            _dog_goal_clients.remove(ws)


@app.websocket("/ws/dog/imu")
async def dog_imu_ws(ws: WebSocket):
    """Phone-side dog.html streams DeviceMotion + DeviceOrientation samples here."""
    await ws.accept()
    try:
        while True:
            msg = await ws.receive_json()
            kind = msg.get("type")
            if kind == "origin":
                _dog_state.set_origin(float(msg["alpha"]))
            elif kind == "imu":
                alpha = msg.get("alpha")
                if alpha is None:
                    continue
                _dog_state.ingest_imu(
                    alpha=float(alpha),
                    ax=float(msg.get("ax", 0.0)),
                    ay=float(msg.get("ay", 0.0)),
                    az=float(msg.get("az", 9.81)),
                )
                await _broadcast({
                    "type": "dog_state",
                    "x": _dog_state.x,
                    "y": _dog_state.y,
                    "yaw": _dog_state.yaw,
                    "battery": _dog_state.battery,
                    "stale": _dog_state.stale,
                })
    except WebSocketDisconnect:
        pass


# ── ElevenLabs session ────────────────────────────────────────────────────────

@app.post("/api/v1/start-session")
async def start_session():
    api_key = os.environ["ELEVENLABS_API_KEY"]
    agent_id = os.environ["ELEVENLABS_AGENT_ID"]
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            "https://api.elevenlabs.io/v1/convai/conversation/get_signed_url",
            params={"agent_id": agent_id},
            headers={"xi-api-key": api_key},
        )
        resp.raise_for_status()
    return {"signed_url": resp.json()["signed_url"]}


@app.get("/api/v1/people")
async def get_people():
    board_member_ids = _BOARD_MEMBER_IDS
    people_list = []
    for p_id, p in _directory._people.items():
        if p_id in board_member_ids:
            room = _directory._rooms.get(p["location"], {})
            people_list.append({
                "id": p_id,
                "name": p["name"],
                "role": p["title"],
                "type": "team",
                "status": f"🟢 {room.get('name', 'Present')}",
                "location": room.get("name", ""),
                "roomId": p["location"],
                "floor": p["floor"],
                "avatar": p.get("avatar", "")
            })
    for g_name, g in _guest_registry.items():
        g_id = "guest_" + g_name.replace(" ", "_")
        room_id = g.get("location_id", "2f-entrance")
        room = _directory._rooms.get(room_id, {})
        people_list.append({
            "id": g_id,
            "name": g_name.title(),
            "role": g["visitor_type"].title(),
            "type": "guest",
            "status": f"🟢 {room.get('name', 'Checked In')}",
            "location": room.get("name", ""),
            "roomId": room_id,
            "floor": room.get("floor", 2),
            "avatar": f"https://api.dicebear.com/7.x/adventurer/svg?seed={g_name}"
        })
    return {"people": people_list}


# ── Tool webhooks ─────────────────────────────────────────────────────────────

@app.post("/webhook/navigate")
async def webhook_navigate(req: NavigateRequest, background_tasks: BackgroundTasks):
    global _current_destination, _last_update, _last_latency_ms
    t0 = time.monotonic()

    match = _directory.fuzzy_match(req.destination_query)
    if match is None:
        return {"matched": False}

    payload = {
        "id":          match.id,
        "name":        match.name,
        "floor":       match.floor,
        "description": match.description,
        "type":        match.type,
    }
    _current_destination = payload
    _last_update = datetime.now(timezone.utc).isoformat()

    t1 = time.monotonic()
    lookup_ms = round((t1 - t0) * 1000, 1)

    await _broadcast({**payload,
        "event": "destination",
        "latency_ms": lookup_ms,
        "latency_breakdown": {"lookup_ms": lookup_ms, "external_ms": None, "total_ms": lookup_ms},
    })
    await _broadcast_dog_goal({
        "type": "goal",
        "name": match.name,
        "floor": match.floor,
        "x":     match.x,
        "y":     match.y,
        "yaw":   match.yaw,
    })
    total_ms = round((time.monotonic() - t0) * 1000, 1)
    _last_latency_ms = total_ms

    background_tasks.add_task(send_to_screen, match)
    background_tasks.add_task(send_navigation_goal, match)

    return {
        "matched":     True,
        "latency_ms":  total_ms,
        **payload,
        "x":   match.x,
        "y":   match.y,
        "yaw": match.yaw,
    }


@app.post("/webhook/register-guest")
async def webhook_register_guest(req: RegisterGuestRequest):
    name = req.guest_name.strip().title()
    vtype = req.visitor_type.lower()
    _guest_registry[name.lower()] = {
        "visitor_type": vtype,
        "last_seen": datetime.now(timezone.utc).isoformat(),
    }
    suggested = _VISITOR_DESTINATIONS.get(vtype, "Founders Lounge")
    await broadcast_people_update()
    return {
        "registered":          True,
        "guest_name":          name,
        "visitor_type":        vtype,
        "suggested_destination": suggested,
    }


@app.post("/webhook/check-person")
async def webhook_check_person(req: CheckPersonRequest):
    t0 = time.monotonic()
    match = _directory.fuzzy_match(req.person_name)
    if match is None:
        return {"found": False}

    room_name = match.details.get("room_name") if match.type == "person" else match.description
    lookup_ms = round((time.monotonic() - t0) * 1000, 1)

    await _broadcast({
        "event": "person",
        "name": match.name,
        "floor": match.floor,
        "room": room_name,
        "x": match.x,
        "y": match.y,
        "title": match.details.get("title") if match.type == "person" else "",
        "checked_in": True,
        "avatar": match.details.get("avatar") if match.type == "person" else "",
        "latency_ms": lookup_ms,
        "latency_breakdown": {"lookup_ms": lookup_ms, "external_ms": None, "total_ms": lookup_ms},
    })

    return {
        "found":      True,
        "name":       match.name,
        "floor":      match.floor,
        "room":       room_name,
        "checked_in": True,
        "latency_ms": round((time.monotonic() - t0) * 1000, 1),
    }


@app.post("/webhook/show-event")
async def webhook_show_event(req: ShowEventRequest):
    t0 = time.monotonic()
    match = _directory.fuzzy_match(req.event_query)
    if match is None:
        return {"found": False}

    lookup_ms = round((time.monotonic() - t0) * 1000, 1)

    await _broadcast({
        "event": "event_details",
        "name": match.name,
        "floor": match.floor,
        "room": match.details.get("room_name") if match.type == "event" else match.name,
        "start_time": match.details.get("start_time") if match.type == "event" else "",
        "end_time": match.details.get("end_time") if match.type == "event" else "",
        "organizer": match.details.get("organizer") if match.type == "event" else "",
        "description": match.description,
        "x": match.x,
        "y": match.y,
        "latency_ms": lookup_ms,
        "latency_breakdown": {"lookup_ms": lookup_ms, "external_ms": None, "total_ms": lookup_ms},
    })

    return {
        "found":       True,
        "name":        match.name,
        "floor":       match.floor,
        "description": match.description,
        "latency_ms":  round((time.monotonic() - t0) * 1000, 1),
    }


# ── Firecrawl tool webhook ────────────────────────────────────────────────────

@app.post("/webhook/web-search")
async def webhook_web_search(req: WebSearchRequest):
    """ElevenLabs tool: Laika searches the web for anything not in the directory."""
    t0 = time.monotonic()
    results = await firecrawl_service.search(req.query, limit=3)
    external_ms = round((time.monotonic() - t0) * 1000, 1)

    if not results:
        return {"found": False, "answer": "I couldn't find anything. Try asking at the front desk."}
    # Combine top snippets into a single voice-friendly answer
    parts = [r["description"] or r["title"] for r in results if r.get("description") or r.get("title")]
    answer = " — ".join(parts[:2]).strip()
    if not answer:
        answer = results[0].get("url", "")

    total_ms = round((time.monotonic() - t0) * 1000, 1)
    await _broadcast({
        "event": "web_search_result",
        "answer": answer[:120],
        "latency_ms": total_ms,
        "latency_breakdown": {"lookup_ms": None, "external_ms": external_ms, "total_ms": total_ms},
    })
    return {"found": True, "answer": answer[:300], "results": results, "latency_ms": total_ms}


@app.post("/webhook/show-image")
async def webhook_show_image(req: ShowImageRequest):
    """ElevenLabs tool: show a full-screen image on the signage display."""
    t0 = time.monotonic()
    path = _IMAGE_MAP.get(req.image_key)
    if not path:
        return {"found": False, "image_key": req.image_key}
    url = f"/static/{path}"
    lookup_ms = round((time.monotonic() - t0) * 1000, 1)
    await _broadcast({
        "event": "show_image",
        "url": url,
        "image_key": req.image_key,
        "latency_ms": lookup_ms,
        "latency_breakdown": {"lookup_ms": lookup_ms, "external_ms": None, "total_ms": lookup_ms},
    })
    return {"found": True, "image_key": req.image_key, "url": url, "latency_ms": lookup_ms}


@app.post("/webhook/current-schedule")
async def webhook_current_schedule():
    """ElevenLabs tool: return what's happening now + what's next on the schedule."""
    return get_current_and_next()


@app.post("/webhook/current-schedule")
async def webhook_current_schedule():
    """ElevenLabs tool: return what's happening now + what's next on the schedule."""
    return get_current_and_next()


# ── Firecrawl monitor webhook ─────────────────────────────────────────────────

@app.post("/webhook/firecrawl-monitor")
async def webhook_firecrawl_monitor(request: Request):
    """Receives Firecrawl monitor change events and reloads the directory."""
    global _directory
    try:
        body: Any = await request.json()
    except Exception:
        body = {}
    logger.info("Firecrawl monitor event: %s", json.dumps(body)[:500])

    # Reload directory from disk so any manual edits are picked up too
    try:
        _directory = Directory("hoiv_directory.json")
        logger.info("Directory reloaded after monitor event")
    except Exception as e:
        logger.error("Directory reload failed: %s", e)

    return {"received": True}


# ── Status / data endpoints ───────────────────────────────────────────────────

@app.get("/api/v1/status")
async def get_status():
    return {
        "destination": _current_destination,
        "last_update": _last_update,
        "latency_ms":  _last_latency_ms,
    }


@app.get("/api/v1/events")
async def get_events():
    events = []
    try:
        headers = {"User-Agent": "Mozilla/5.0"}
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get("https://homeofinnovationx.com/events/", headers=headers)
            if resp.status_code == 200:
                html = resp.text
                pattern = r'href="(https://www\.eventbrite\.com/e/[^"]+)"[^>]*>\s*([^<]+?)\s*</a>'
                seen: set[str] = set()
                for link, title in re.findall(pattern, html):
                    title = re.sub(r'\s+', ' ', title).strip()
                    if not title or title.lower() in {"register", "view details", "eventbrite"}:
                        continue
                    if link in seen:
                        continue
                    seen.add(link)
                    idx = html.find(link)
                    snip = html[max(0, idx - 1500):idx + 1500]
                    date_m = re.search(r'(\d{2}\s*-\s*[A-Za-z]{3})', snip)
                    time_m = re.search(r'(\d{1,2}:\d{2}\s*-\s*\d{1,2}:\d{2})', snip)
                    desc_m = re.search(r'</h4>\s*<p[^>]*>([^<]+)</p>', snip) or re.search(r'<div[^>]*class="[^"]*desc[^"]*"[^>]*>([^<]+)</div>', snip)
                    img_m  = re.search(r'<img[^>]*src="(https?://[^"]+)"', snip)
                    desc = (desc_m.group(1).strip()[:150] if desc_m else "")
                    events.append({
                        "title":    title,
                        "date":     date_m.group(1) if date_m else "Upcoming",
                        "time":     time_m.group(1) if time_m else "TBA",
                        "link":     link,
                        "status":   "Upcoming",
                        "description": desc,
                        "imageUrl": img_m.group(1) if img_m else "",
                    })
    except Exception as e:
        logger.error("Live events fetch failed: %s", e)

    if not events:
        cache = Path(__file__).parent / "cached_events.json"
        if cache.exists():
            try:
                events = json.loads(cache.read_text())
            except Exception:
                pass

    return {"events": events}


@app.post("/api/v1/refresh-directory")
async def refresh_directory():
    """Manually re-scrape hackathon pages and reload the in-memory directory."""
    global _directory
    results: list[dict] = []
    pages = [
        "https://wild-thrill-770.notion.site/start-hackathon-guide",
        "https://wild-thrill-770.notion.site/Schedule-6bc048d2febc8300a862819eee4a6fd2",
        "https://wild-thrill-770.notion.site/Activities-Experience-Area-a2a048d2febc830589148134d56a7335",
    ]
    for url in pages:
        md = await firecrawl_service.scrape(url)
        results.append({"url": url, "chars": len(md), "ok": bool(md)})
        logger.info("Scraped %s → %d chars", url, len(md))

    # Reload directory JSON (operator may have updated it based on new info)
    try:
        _directory = Directory("hoiv_directory.json")
    except Exception as e:
        logger.error("Directory reload failed: %s", e)

    return {
        "refreshed": True,
        "firecrawl_available": firecrawl_service.available(),
        "pages": results,
    }


@app.get("/api/v1/monitor")
async def get_monitor_status():
    """Return Firecrawl monitor status."""
    mid = firecrawl_service.get_monitor_id()
    return {
        "monitor_id":          mid,
        "firecrawl_available": firecrawl_service.available(),
        "webhook_configured":  bool(os.environ.get("PUBLIC_BASE_URL")),
        "watched_pages": [
            "https://wild-thrill-770.notion.site/start-hackathon-guide",
            "https://wild-thrill-770.notion.site/Schedule-6bc048d2febc8300a862819eee4a6fd2",
            "https://wild-thrill-770.notion.site/Activities-Experience-Area-a2a048d2febc830589148134d56a7335",
        ],
    }


class CamUrlRequest(BaseModel):
    url: str


@app.post("/dog/cam-url")
async def set_cam_url(req: CamUrlRequest):
    global _ip_cam_url
    _ip_cam_url = req.url.rstrip("/")
    return {"ok": True, "url": _ip_cam_url}


@app.get("/dog/cam-url")
async def get_cam_url():
    return {"url": _ip_cam_url}


@app.get("/dog/cam-frame.jpg")
async def dog_cam_frame():
    """Get the latest frame from the IP camera."""
    if _latest_ip_cam_frame is not None and (time.monotonic() - _latest_ip_cam_time) < 3.0:
        return Response(content=_latest_ip_cam_frame, media_type="image/jpeg",
                        headers={"Cache-Control": "no-store"})
    return Response(status_code=503)


@app.get("/dog/cam-stream")
async def dog_cam_stream(request: Request, max_frames: Optional[int] = None):
    """Stream live video from the IP camera using multipart/x-mixed-replace."""
    async def mjpeg_generator():
        boundary = b"frame"
        frames_sent = 0
        while True:
            if await request.is_disconnected():
                logger.info("Client disconnected from /dog/cam-stream")
                break
            if max_frames is not None and frames_sent >= max_frames:
                break
                
            frame = None
            if _latest_ip_cam_frame is not None and (time.monotonic() - _latest_ip_cam_time) < 3.0:
                frame = _latest_ip_cam_frame
                
            if frame is not None:
                yield (
                    b"--" + boundary + b"\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n"
                    + frame + b"\r\n"
                )
                frames_sent += 1
                await asyncio.sleep(0.05)
            else:
                await asyncio.sleep(0.2)
                
    return StreamingResponse(
        mjpeg_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame"
    )


@app.get("/dog/cam-status")
async def get_cam_status():
    return {"status": _ip_cam_status}


@app.post("/dog/cam-override")
async def post_cam_override():
    base_url = _ip_cam_url
    if base_url.endswith("/video"):
        base_url = base_url[:-6]
    base_url = base_url.rstrip("/")
    override_url = f"{base_url}/override"
    logger.info(f"Manual override requested, sending GET to: {override_url}")
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(override_url)
            return {"ok": True, "status_code": resp.status_code, "body_snippet": resp.text[:100]}
    except Exception as e:
        logger.warning(f"Manual override failed: {e}")
        return {"ok": False, "error": str(e)}
