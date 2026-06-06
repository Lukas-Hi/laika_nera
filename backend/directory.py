import json
from dataclasses import dataclass
from pathlib import Path

from rapidfuzz import fuzz, process


@dataclass
class MatchResult:
    id: str
    name: str
    floor: int
    x: float
    y: float
    yaw: float
    description: str
    type: str  # "room" | "person" | "event"


class Directory:
    def __init__(self, path: str = "hoiv_directory.json"):
        data = json.loads(Path(path).read_text())
        self._aliases: dict[str, str] = data["aliases"]
        self._rooms: dict[str, dict] = {r["id"]: r for r in data["rooms"]}
        self._people: dict[str, dict] = {p["id"]: p for p in data["people"]}
        self._events: dict[str, dict] = {e["id"]: e for e in data["events"]}
        self._thresholds: dict[str, int] = data["fuzzy_match_thresholds"]
        self._room_names = [(r["name"], r["id"]) for r in data["rooms"]]
        self._person_names = [(p["name"], p["id"]) for p in data["people"]]
        self._event_names = [(e["name"], e["id"]) for e in data["events"]]

    def fuzzy_match(self, query: str) -> "MatchResult | None":
        q = query.lower().strip()

        if q in self._aliases:
            return self._resolve(self._aliases[q])

        names = [n for n, _ in self._room_names]
        hit = process.extractOne(query, names, scorer=fuzz.WRatio)
        if hit and hit[1] >= self._thresholds["room_name"]:
            return self._resolve(self._room_names[names.index(hit[0])][1])

        names = [n for n, _ in self._person_names]
        hit = process.extractOne(query, names, scorer=fuzz.WRatio)
        if hit and hit[1] >= self._thresholds["person_name"]:
            return self._resolve(self._person_names[names.index(hit[0])][1])

        names = [n for n, _ in self._event_names]
        hit = process.extractOne(query, names, scorer=fuzz.WRatio)
        if hit and hit[1] >= self._thresholds["event_name"]:
            return self._resolve(self._event_names[names.index(hit[0])][1])

        return None

    def _resolve(self, entity_id: str) -> "MatchResult":
        if entity_id in self._rooms:
            r = self._rooms[entity_id]
            return MatchResult(
                id=r["id"], name=r["name"], floor=r["floor"],
                x=r["x"], y=r["y"], yaw=r["yaw"],
                description=r["description"], type="room",
            )
        if entity_id in self._people:
            p = self._people[entity_id]
            room = self._rooms.get(p["location"], {})
            return MatchResult(
                id=p["id"], name=p["name"], floor=p["floor"],
                x=float(room.get("x", 0)), y=float(room.get("y", 0)),
                yaw=float(room.get("yaw", 0)),
                description=p.get("bio", ""), type="person",
            )
        e = self._events[entity_id]
        room = self._rooms.get(e["location"], {})
        return MatchResult(
            id=e["id"], name=e["name"], floor=e["floor"],
            x=float(room.get("x", 0)), y=float(room.get("y", 0)),
            yaw=float(room.get("yaw", 0)),
            description=e.get("description", ""), type="event",
        )
