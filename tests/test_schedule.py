"""Tests for backend.schedule — time-aware schedule lookup."""

from datetime import datetime

import pytest
from zoneinfo import ZoneInfo

from backend.schedule import SCHEDULE, TZ, get_current_and_next

VIENNA = ZoneInfo("Europe/Vienna")


# ── Fixture helpers ───────────────────────────────────────────────────────────

def _dt(month: int, day: int, hour: int, minute: int = 0) -> datetime:
    """Quick Vienna-tz datetime for June 2026."""
    return datetime(2026, month, day, hour, minute, tzinfo=VIENNA)


# ── Basic sanity ──────────────────────────────────────────────────────────────

def test_schedule_not_empty():
    assert len(SCHEDULE) > 0


def test_schedule_items_have_required_fields():
    for item in SCHEDULE:
        assert item.day in (1, 2)
        assert ":" in item.start
        assert ":" in item.end
        assert item.title


# ── Before event ──────────────────────────────────────────────────────────────

def test_before_event():
    result = get_current_and_next(_dt(6, 5, 12, 0))  # Jun 5 — day before
    assert result["status"] == "before_event"
    assert result["current"] == []
    assert result["next"] is not None
    assert result["next"]["title"] == "Check-In"


# ── During event — Day 1 ─────────────────────────────────────────────────────

def test_during_check_in():
    result = get_current_and_next(_dt(6, 6, 9, 30))  # 09:30 Day 1
    assert result["status"] == "during_event"
    titles = [c["title"] for c in result["current"]]
    assert "Check-In" in titles


def test_during_opening_ceremony():
    result = get_current_and_next(_dt(6, 6, 11, 15))  # 11:15 Day 1
    titles = [c["title"] for c in result["current"]]
    assert "Opening Ceremony" in titles


def test_during_hacking_and_lunch_overlap():
    result = get_current_and_next(_dt(6, 6, 15, 0))  # 15:00 Day 1
    titles = [c["title"] for c in result["current"]]
    assert "Hacking" in titles
    assert "Lunch" in titles  # 14:30–16:00 overlaps


def test_next_item_after_lunch_window():
    result = get_current_and_next(_dt(6, 6, 16, 30))  # 16:30 Day 1
    titles = [c["title"] for c in result["current"]]
    assert "Hacking" in titles
    # Next should be VR/AR or Dinner
    assert result["next"] is not None
    assert result["next"]["start"] == "17:00" or result["next"]["start"] == "17:30"


# ── During event — Day 2 ─────────────────────────────────────────────────────

def test_day2_breakfast():
    result = get_current_and_next(_dt(6, 7, 10, 0))  # 10:00 Day 2
    titles = [c["title"] for c in result["current"]]
    assert "Breakfast" in titles


def test_day2_code_freeze_upcoming():
    """At 13:50 the code-freeze deadline (14:00) should appear in current (15-min window)."""
    result = get_current_and_next(_dt(6, 7, 13, 50))
    # Code Freeze is a milestone (start==end at 14:00) — 10 min before → in window
    titles = [c["title"] for c in result["current"]]
    assert "Code Freeze — Final Submission" in titles


def test_day2_final_pitches():
    result = get_current_and_next(_dt(6, 7, 16, 30))  # 16:30 Day 2
    titles = [c["title"] for c in result["current"]]
    assert "Track Winners Pitch (Overall Winner)" in titles


def test_day2_networking():
    result = get_current_and_next(_dt(6, 7, 17, 30))  # 17:30 Day 2
    titles = [c["title"] for c in result["current"]]
    assert "After-Event Networking" in titles


# ── After event ───────────────────────────────────────────────────────────────

def test_after_event():
    result = get_current_and_next(_dt(6, 7, 20, 0))  # 20:00 Day 2 — done
    assert result["status"] == "after_event"
    assert result["current"] == []
    assert result["next"] is None


# ── Webhook endpoint ─────────────────────────────────────────────────────────

def test_webhook_current_schedule_returns_200(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key")
    monkeypatch.setenv("ELEVENLABS_AGENT_ID", "test-agent")
    monkeypatch.setenv("YODECK_API_KEY", "user:token")
    monkeypatch.setenv("YODECK_SCREEN_ID", "screen-1")
    from backend.main import app
    from fastapi.testclient import TestClient

    client = TestClient(app)
    resp = client.post("/webhook/current-schedule")
    assert resp.status_code == 200
    data = resp.json()
    assert "server_time" in data
    assert "current" in data
    assert "next" in data
    assert "status" in data
    assert data["status"] in ("before_event", "during_event", "after_event")


# ── Edge case: naive datetime treated as Vienna ──────────────────────────────

def test_naive_datetime_treated_as_vienna():
    naive = datetime(2026, 6, 6, 11, 15)  # no tzinfo
    result = get_current_and_next(naive)
    titles = [c["title"] for c in result["current"]]
    assert "Opening Ceremony" in titles
