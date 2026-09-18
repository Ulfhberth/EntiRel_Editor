"""
Layout-Store (C-02) — Darstellungsinformationen, getrennt vom Registerpaar
(D3). Verzichtbar: sein Verlust wird durch automatisches Layout kompensiert
(R-02.1, R-02.3). Liegt nicht im Datenkern und wird nicht mit den Registern
versioniert (R-02.5) — plain JSON, kein Kommentar-Erhalt nötig.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set


@dataclass
class Point:
    x: float = 0.0
    y: float = 0.0


@dataclass
class LayoutEntry:
    """`routing` is a documented, additive extension beyond the spec's
    {position, waypoints, group, color} — it is still squarely C-02's
    responsibility ("Kantenführung ... der Verlinkungen"), just a routing
    *mode* (straight/angled) rather than concrete waypoints."""
    position:  Point
    waypoints: List[Point]     = field(default_factory=list)
    group:     Optional[str]   = None
    color:     Optional[str]   = None
    routing:   str             = "straight"   # "straight" | "angled"


@dataclass
class LayoutStore:
    entries: Dict[str, LayoutEntry] = field(default_factory=dict)

    def get_position(self, element_id: str) -> Optional[Point]:
        entry = self.entries.get(element_id)
        return entry.position if entry else None

    def set_position(self, element_id: str, x: float, y: float) -> None:
        entry = self.entries.get(element_id)
        if entry:
            entry.position = Point(x, y)
        else:
            self.entries[element_id] = LayoutEntry(position=Point(x, y))

    def ensure_position(self, element_id: str) -> Point:
        """R-02.3: auto-layout fallback when the store has no entry yet."""
        entry = self.entries.get(element_id)
        if entry:
            return entry.position
        pos = auto_position(len(self.entries))
        self.entries[element_id] = LayoutEntry(position=pos)
        return pos

    def discard_unknown(self, valid_ids: Set[str]) -> None:
        """R-02.4: entries for elements no longer in the register are
        dropped silently on load, never treated as an error."""
        for eid in list(self.entries.keys()):
            if eid not in valid_ids:
                del self.entries[eid]

    def remove(self, element_id: str) -> None:
        self.entries.pop(element_id, None)

    def get_routing(self, element_id: str) -> str:
        entry = self.entries.get(element_id)
        return entry.routing if entry else "straight"

    def set_routing(self, element_id: str, routing: str) -> None:
        entry = self.entries.get(element_id)
        if entry:
            entry.routing = routing
        else:
            self.entries[element_id] = LayoutEntry(position=Point(0.0, 0.0), routing=routing)


def auto_position(index: int, spacing: int = 220) -> Point:
    """Simple deterministic cascade grid so freshly-auto-laid-out elements
    don't all stack on top of each other."""
    col = index % 6
    row = index // 6
    return Point(x=80.0 + col * spacing, y=80.0 + row * 160)


# ── (de)serialization ────────────────────────────────────────────────

def _point_to_dict(p: Point) -> dict:
    return {"x": p.x, "y": p.y}


def _point_from_dict(d: dict) -> Point:
    return Point(x=d.get("x", 0.0), y=d.get("y", 0.0))


def _entry_to_dict(e: LayoutEntry) -> dict:
    d = {"position": _point_to_dict(e.position), "routing": e.routing}
    if e.waypoints:
        d["waypoints"] = [_point_to_dict(p) for p in e.waypoints]
    if e.group is not None:
        d["group"] = e.group
    if e.color is not None:
        d["color"] = e.color
    return d


def _entry_from_dict(d: dict) -> LayoutEntry:
    return LayoutEntry(
        position=_point_from_dict(d["position"]),
        waypoints=[_point_from_dict(p) for p in d.get("waypoints", [])],
        group=d.get("group"), color=d.get("color"),
        routing=d.get("routing", "straight"),
    )


def load(path: str) -> LayoutStore:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return LayoutStore()
    return LayoutStore(entries={
        eid: _entry_from_dict(ed) for eid, ed in data.get("entries", {}).items()
    })


def save(store: LayoutStore, path: str) -> None:
    data = {"entries": {eid: _entry_to_dict(e) for eid, e in store.entries.items()}}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
