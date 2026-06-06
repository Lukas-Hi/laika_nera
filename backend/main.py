import logging
import os
from datetime import datetime, timezone
from typing import Optional

import httpx
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.directory import Directory, MatchResult
from backend.go2_client import send_navigation_goal
from backend.yodeck import send_to_screen

load_dotenv()

logger = logging.getLogger(__name__)

app = FastAPI(title="Laika Voice Concierge")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_directory = Directory("hoiv_directory.json")
_current_destination: Optional[dict] = None
_last_update: Optional[str] = None


class NavigateRequest(BaseModel):
    destination_query: str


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


@app.post("/webhook/navigate")
async def webhook_navigate(req: NavigateRequest, background_tasks: BackgroundTasks):
    global _current_destination, _last_update

    match = _directory.fuzzy_match(req.destination_query)
    if match is None:
        return {"matched": False}

    _current_destination = {
        "id": match.id,
        "name": match.name,
        "floor": match.floor,
        "description": match.description,
        "type": match.type,
    }
    _last_update = datetime.now(timezone.utc).isoformat()

    background_tasks.add_task(send_to_screen, match)
    background_tasks.add_task(send_navigation_goal, match)

    return {
        "matched": True,
        "id": match.id,
        "name": match.name,
        "floor": match.floor,
        "description": match.description,
        "x": match.x,
        "y": match.y,
        "yaw": match.yaw,
        "type": match.type,
    }


@app.get("/api/v1/status")
async def get_status():
    return {"destination": _current_destination, "last_update": _last_update}
