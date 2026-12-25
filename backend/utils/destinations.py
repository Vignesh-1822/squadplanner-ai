"""Find a chosen destination's dataset row, and what the travel searches need from it.

A trip stores only the destination's name and coordinates. A name alone is ambiguous ("Newport" is
in both Oregon and Rhode Island, "Surfside Beach" in Texas and South Carolina), so nothing should
hand a bare name to an external API.
"""

import functools
import json
import logging
import math
import pathlib

logger = logging.getLogger(__name__)

DESTINATIONS_PATH = pathlib.Path(__file__).parent.parent / "data" / "destinations.json"

# An airport this much further than the closest one is no longer a reasonable alternative.
_AIRPORT_EXTRA_DRIVE_MIN = 60


@functools.lru_cache(maxsize=1)
def destinations_by_id() -> dict[str, dict]:
    try:
        raw = json.loads(DESTINATIONS_PATH.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not load destinations dataset: %s", exc)
        return {}
    return {str(d.get("id", "")): d for d in raw}


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    half_dphi = (phi2 - phi1) / 2
    half_dlng = math.radians(lng2 - lng1) / 2
    a = math.sin(half_dphi) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(half_dlng) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def has_coords(coords: dict | None) -> bool:
    """False for missing coordinates and for the graph's 0,0 "unknown" placeholder."""
    if not coords or coords.get("lat") is None or coords.get("lng") is None:
        return False
    return bool(coords["lat"] or coords["lng"])


def find_destination(name: str, coords: dict | None = None) -> dict | None:
    """The row for a name, using coordinates to choose between places that share it.

    Without coordinates a shared name returns None: no answer beats the wrong state.
    """
    wanted = (name or "").strip().lower()
    matches = [d for d in destinations_by_id().values() if str(d.get("name", "")).lower() == wanted]
    if not matches:
        return None
    if has_coords(coords):
        return min(matches, key=lambda d: distance_km(coords["lat"], coords["lng"], d["lat"], d["lng"]))
    return matches[0] if len({d.get("state") for d in matches}) == 1 else None


def arrival_airports(row: dict) -> list[str]:
    """Codes worth flying into, closest first."""
    airports = sorted(row.get("nearest_airports") or [], key=lambda a: a["drive_min"])
    if not airports:
        return []
    limit = airports[0]["drive_min"] + _AIRPORT_EXTRA_DRIVE_MIN
    return [a["code"] for a in airports if a["drive_min"] <= limit]
