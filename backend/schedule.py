"""START Hack Vienna 2026 schedule — hardcoded for event-day reliability.

Parsed from the official Notion schedule.  Timezone: Europe/Vienna (CET/CEST).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Vienna")


@dataclass(frozen=True)
class ScheduleItem:
    day: int            # 1 or 2
    start: str          # "HH:MM"
    end: str            # "HH:MM"
    title: str
    location: str = ""  # optional, e.g. "Floor 4, Pitch Stage"

    # ── helpers ────────────────────────────────────────────────────────
    def _to_dt(self, time_str: str, year: int, month: int) -> datetime:
        """Convert 'HH:MM' + day offset to a tz-aware datetime."""
        day_offset = self.day - 1  # Day 1 = Jun 7 base_day, Day 2 = Jun 8
        base_day = 6 + day_offset  # Jun 6 (Day 1) or Jun 7 (Day 2)
        h, m = map(int, time_str.split(":"))
        return datetime(year, month, base_day, h, m, tzinfo=TZ)

    def start_dt(self, year: int = 2026, month: int = 6) -> datetime:
        return self._to_dt(self.start, year, month)

    def end_dt(self, year: int = 2026, month: int = 6) -> datetime:
        return self._to_dt(self.end, year, month)

    def to_dict(self) -> dict:
        return {
            "day": self.day,
            "start": self.start,
            "end": self.end,
            "title": self.title,
            "location": self.location,
        }


# ── Full schedule ─────────────────────────────────────────────────────────────

SCHEDULE: list[ScheduleItem] = [
    # Day 1 — Saturday Jun 6
    ScheduleItem(1, "09:00", "11:00", "Check-In", "Entrance"),
    ScheduleItem(1, "10:30", "11:00", "Optional Matchmaking", "Floor 4, Networking Lounge"),
    ScheduleItem(1, "11:00", "11:30", "Opening Ceremony", "Floor 4, Pitch Stage"),
    ScheduleItem(1, "11:30", "12:30", "Break-Out Rooms", "Floor 4, Workshop A & B"),
    ScheduleItem(1, "12:30", "12:45", "Finalize Teams + Track Preferences"),
    ScheduleItem(1, "12:45", "13:00", "Final Team Allocation"),
    ScheduleItem(1, "13:00", "23:59", "Hacking", "All floors"),
    ScheduleItem(1, "14:30", "16:00", "Lunch", "Floor 2, HOIV Cafe"),
    ScheduleItem(1, "17:00", "21:00", "VR/AR + Flight Simulator", "Floor 4"),
    ScheduleItem(1, "17:30", "22:00", "Dinner", "Floor 2, HOIV Cafe"),

    # Day 2 — Sunday Jun 7
    ScheduleItem(2, "00:00", "09:00", "Hacking (overnight)", "All floors"),
    ScheduleItem(2, "09:00", "11:00", "Breakfast", "Floor 2, HOIV Cafe"),
    ScheduleItem(2, "12:00", "12:00", "Optional Draft Submission Deadline"),
    ScheduleItem(2, "14:00", "14:00", "Code Freeze — Final Submission", "tally.so/r/Ek6PpA"),
    ScheduleItem(2, "14:00", "16:00", "Community Award"),
    ScheduleItem(2, "14:30", "16:00", "Lunch", "Floor 2, HOIV Cafe"),
    ScheduleItem(2, "16:00", "17:00", "Track Winners Pitch (Overall Winner)", "Floor 4, Pitch Stage"),
    ScheduleItem(2, "17:00", "18:00", "After-Event Networking", "Floor 2, Founders Lounge"),
    ScheduleItem(2, "19:00", "19:00", "Venue Closes"),
]


def get_current_and_next(
    now: Optional[datetime] = None,
) -> dict:
    """Return the current and next schedule items relative to *now*.

    Returns a dict with keys:
        server_time  – ISO-8601 string (Vienna TZ)
        current      – list of items happening right now (may overlap)
        next         – the single next upcoming item (or None)
        status       – "before_event" | "during_event" | "after_event"
    """
    if now is None:
        now = datetime.now(TZ)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=TZ)

    current: list[dict] = []
    upcoming: list[tuple[datetime, ScheduleItem]] = []

    for item in SCHEDULE:
        try:
            s = item.start_dt()
            e = item.end_dt()
        except ValueError:
            continue

        # Items with start == end are deadlines / milestones
        if s == e:
            # Show as "current" if within 15 min before the deadline
            if timedelta(0) <= (s - now) <= timedelta(minutes=15):
                current.append(item.to_dict())
            elif s > now:
                upcoming.append((s, item))
        else:
            if s <= now < e:
                current.append(item.to_dict())
            if s > now:
                upcoming.append((s, item))

    # Sort upcoming by start time, pick the first
    upcoming.sort(key=lambda t: t[0])
    next_item = upcoming[0][1].to_dict() if upcoming else None

    # Determine event status
    event_start = SCHEDULE[0].start_dt()   # Day 1, 09:00
    event_end = SCHEDULE[-1].end_dt()      # Day 2, 19:00
    if now < event_start:
        status = "before_event"
    elif now >= event_end:
        status = "after_event"
    else:
        status = "during_event"

    return {
        "server_time": now.isoformat(),
        "current": current,
        "next": next_item,
        "status": status,
    }
