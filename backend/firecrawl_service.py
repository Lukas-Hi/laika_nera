"""Firecrawl integration — scrape, search, and monitor for Laika."""
import asyncio
import json
import logging
import os
import re
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)

_MONITOR_ID_FILE = Path(__file__).parent / ".monitor_id"

_WATCHED_PAGES = ",".join([
    "https://wild-thrill-770.notion.site/start-hackathon-guide",
    "https://wild-thrill-770.notion.site/Schedule-6bc048d2febc8300a862819eee4a6fd2",
    "https://wild-thrill-770.notion.site/Activities-Experience-Area-a2a048d2febc830589148134d56a7335",
])


def _api_key() -> str:
    return os.environ.get("FIRECRAWL_API_KEY", "")


def available() -> bool:
    return bool(_api_key())


def _get_app():
    from firecrawl import FirecrawlApp  # lazy import — optional dependency
    return FirecrawlApp(api_key=_api_key())


async def scrape(url: str) -> str:
    """Scrape a URL and return clean markdown. Returns '' if unavailable."""
    if not available():
        return ""
    try:
        app = _get_app()
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None, lambda: app.scrape_url(url, formats=["markdown"])
        )
        # firecrawl-py ≥1.0 returns an object; older returns a dict
        md = getattr(result, "markdown", None)
        if md is None and isinstance(result, dict):
            md = result.get("markdown", "")
        return md or ""
    except Exception as e:
        logger.error("Firecrawl scrape failed %s: %s", url, e)
        return ""


async def search(query: str, limit: int = 5, timeout_s: float = 4.0) -> list[dict]:
    """Web search → list of {url, title, description}. Returns [] if unavailable
    or if the upstream call exceeds ``timeout_s`` (default 4s)."""
    if not available():
        return []
    try:
        app = _get_app()
        loop = asyncio.get_event_loop()
        result = await asyncio.wait_for(
            loop.run_in_executor(None, lambda: app.search(query, limit=limit)),
            timeout=timeout_s,
        )
        # Firecrawl ≥2.x returns SearchResponse{data: SearchData{web, news, images}}
        data = getattr(result, "data", result)
        items: list = []
        for bucket in ("web", "news", "images"):
            v = getattr(data, bucket, None) if not isinstance(data, dict) else data.get(bucket)
            if v:
                items.extend(v)
        # Fallback for older SDK shapes
        if not items:
            if isinstance(result, list):
                items = result
            elif isinstance(result, dict):
                items = result.get("data", []) or []
        return [_normalise(r) for r in items[:limit]]
    except Exception as e:
        logger.error("Firecrawl search failed '%s': %s", query, e)
        return []


def _normalise(r) -> dict:
    if isinstance(r, dict):
        return {
            "url":         r.get("url", ""),
            "title":       r.get("title", ""),
            "description": r.get("description", "") or r.get("snippet", ""),
        }
    return {
        "url":         getattr(r, "url", ""),
        "title":       getattr(r, "title", ""),
        "description": getattr(r, "description", "") or getattr(r, "snippet", ""),
    }


def setup_monitor(webhook_url: str = "") -> str | None:
    """Idempotently create a Firecrawl monitor for hackathon guide pages.

    Persists the monitor ID to .monitor_id so we never double-create.
    Pass webhook_url='' to create without a webhook (manual checks only).
    """
    if not available():
        logger.info("FIRECRAWL_API_KEY not set — skipping monitor setup")
        return None

    if _MONITOR_ID_FILE.exists():
        mid = _MONITOR_ID_FILE.read_text().strip()
        logger.info("Firecrawl monitor already configured: %s", mid)
        return mid

    cmd = [
        "firecrawl", "monitor", "create",
        "--name",     "HOIV Hackathon Guide",
        "--schedule", "every 30 minutes",
        "--goal", (
            "Alert when schedule times, event details, room assignments, "
            "activity availability, or any venue information changes. "
            "Ignore cosmetic whitespace changes."
        ),
        "--scrape-urls", _WATCHED_PAGES,
    ]
    if webhook_url:
        cmd += ["--webhook-url", webhook_url]

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30,
            env={**os.environ, "FIRECRAWL_API_KEY": _api_key()},
        )
        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()
        if stdout:
            logger.info("monitor create stdout: %s", stdout)
        if stderr:
            logger.debug("monitor create stderr: %s", stderr)

        mid: str | None = None
        try:
            data = json.loads(stdout)
            mid = data.get("id") or data.get("monitorId")
        except (json.JSONDecodeError, ValueError):
            m = re.search(r"mon_\w+", stdout + stderr)
            if m:
                mid = m.group(0)

        if mid:
            _MONITOR_ID_FILE.write_text(mid)
            logger.info("Firecrawl monitor created: %s", mid)
            return mid

        logger.warning("Could not parse monitor ID. Raw output: %s", stdout or stderr)
    except FileNotFoundError:
        logger.warning("firecrawl CLI not found — monitor setup skipped (SDK-only mode)")
    except Exception as e:
        logger.error("Monitor setup failed: %s", e)

    return None


def get_monitor_id() -> str | None:
    return _MONITOR_ID_FILE.read_text().strip() if _MONITOR_ID_FILE.exists() else None


def delete_monitor() -> bool:
    """Remove the cloud monitor and local ID file."""
    mid = get_monitor_id()
    if not mid:
        return False
    try:
        subprocess.run(
            ["firecrawl", "monitor", "delete", mid],
            capture_output=True, text=True, timeout=15,
            env={**os.environ, "FIRECRAWL_API_KEY": _api_key()},
        )
        _MONITOR_ID_FILE.unlink(missing_ok=True)
        return True
    except Exception as e:
        logger.error("Monitor delete failed: %s", e)
        return False
