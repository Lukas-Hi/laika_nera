import logging
import os

import httpx

from backend.directory import MatchResult

logger = logging.getLogger(__name__)

YODECK_BASE = "https://app.yodeck.com/api/v1"


async def send_to_screen(room: MatchResult) -> bool:
    """Push destination info to the YoDeck screen.

    Verify the exact endpoint + payload shape from
    https://app.yodeck.com/api-docs/#tag/Screens once credentials are available.
    PATCH /screen/{id}/ follows the REST convention; adjust if the live docs differ.
    """
    api_key = os.environ["YODECK_API_KEY"]
    screen_id = os.environ["YODECK_SCREEN_ID"]

    headers = {
        "Authorization": f"ApiKey {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "name": f"{room.name} — Floor {room.floor}",
        "description": room.description,
    }

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.patch(
                f"{YODECK_BASE}/screen/{screen_id}/",
                json=payload,
                headers=headers,
            )
            resp.raise_for_status()
            logger.info("YoDeck updated: %s Floor %d", room.name, room.floor)
            return True
    except Exception as exc:
        logger.error("YoDeck update failed: %s", exc)
        return False
