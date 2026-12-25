"""Work out which stops to drop so a day's travel fits, and when dropping stops cannot help."""

from utils.destinations import distance_km

MAX_DAY_TRAVEL_MINUTES = 180


def _seconds_saved(stops: list[dict], legs: list[float], index: int) -> float:
    """Travel removed by skipping one stop, estimating the new direct leg from the old ones."""
    if index == 0:
        return legs[0]
    if index == len(stops) - 1:
        return legs[-1]

    before, stop, after = stops[index - 1 : index + 2]
    detour_seconds = legs[index - 1] + legs[index]
    detour_km = distance_km(before["lat"], before["lng"], stop["lat"], stop["lng"]) + distance_km(
        stop["lat"], stop["lng"], after["lat"], after["lng"]
    )
    if detour_km == 0:
        return 0.0
    direct_km = distance_km(before["lat"], before["lng"], after["lat"], after["lng"])
    return detour_seconds * (1 - direct_km / detour_km)


def stops_to_drop(day: dict, max_drops: int, keep: frozenset[str] = frozenset()) -> list[dict]:
    """The fewest activity stops whose removal brings the day under the limit.

    Returns nothing when the day already fits, or when ``max_drops`` removals would not be enough:
    a far-off hotel, for example, costs the same drive whichever activities are left. ``keep``
    holds lower-cased names that must stay. At least one activity always survives.
    """
    if int(day.get("total_travel_minutes") or 0) <= MAX_DAY_TRAVEL_MINUTES:
        return []

    stops = list(day.get("route_stops") or [])
    if len(stops) < 2:  # routed straight between activities
        stops = [{**a, "type": "activity", "label": a.get("name")} for a in day.get("activities", [])]
    legs = [float(route.get("duration_seconds") or 0) for route in day.get("routes", [])]
    if len(stops) < 2 or len(legs) != len(stops) - 1:
        return []

    dropped: list[dict] = []
    while sum(legs) > MAX_DAY_TRAVEL_MINUTES * 60:
        activities = [i for i, stop in enumerate(stops) if stop.get("type") == "activity"]
        options = [i for i in activities if str(stops[i].get("label")).lower() not in keep]
        if len(dropped) >= max_drops or len(activities) <= 1 or not options:
            return []

        index = max(options, key=lambda i: _seconds_saved(stops, legs, i))
        saved = _seconds_saved(stops, legs, index)
        if index == 0:
            legs = legs[1:]
        elif index == len(stops) - 1:
            legs = legs[:-1]
        else:
            legs[index - 1 : index + 1] = [legs[index - 1] + legs[index] - saved]
        dropped.append(stops.pop(index))
    return dropped
