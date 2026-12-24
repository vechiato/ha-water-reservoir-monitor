"""Suggest reservoirs for a home location. The lookup is local: the location is never sent anywhere."""

from itertools import pairwise
import json
from pathlib import Path


def _inside(rings: list, lat: float, lon: float) -> bool:
    """Even-odd rule over every ring, so holes and separate areas both work."""
    inside = False
    for ring in rings:
        for (x1, y1), (x2, y2) in pairwise(ring):
            if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
                inside = not inside
    return inside


def suggest(lat: float, lon: float) -> list[str] | None:
    """Reservoirs a water company links to this area. Empty: checked, none on the map. None: not known."""
    zones = json.loads(Path(__file__).with_name("zones.json").read_text(encoding="utf-8"))
    return next((z["reservoirs"] for z in zones.values() if _inside(z["rings"], lat, lon)), None)
