"""Activities are only dropped when that brings the day's travel under the limit (K-007)."""

import pytest

from agent.subgraphs import itinerary
from tools import google_routes


def _day(stops, minutes):
    """``stops`` are (name, type, lat); ``minutes`` are the legs between them."""
    return {
        "day_number": 1,
        "meals": ["a", "b", "c"],
        "activities": [{"name": n, "lat": lat, "lng": -95.0} for n, kind, lat in stops if kind == "activity"],
        "schedule": [
            {"time": f"{9 + i:02d}:00", "type": "meal" if kind == "restaurant" else kind, "label": n}
            for i, (n, kind, _lat) in enumerate(stops)
            if kind != "hotel"
        ],
        "route_stops": [
            {"label": n, "type": kind, "lat": lat, "lng": -95.0, "time": f"{9 + i:02d}:00"}
            for i, (n, kind, lat) in enumerate(stops)
        ],
        "routes": [{"duration_seconds": m * 60} for m in minutes],
        "total_travel_minutes": sum(minutes),
    }


FAR_HOTEL = _day(
    [("Hotel", "hotel", 50.0), ("Pier", "activity", 29.0), ("Museum", "activity", 29.1), ("Park", "activity", 29.2)],
    [1300, 10, 10],
)
DETOUR = _day(
    [
        ("Hotel", "hotel", 29.0),
        ("Pier", "activity", 29.1),
        ("Canyon", "activity", 32.0),
        ("Lunch Spot", "restaurant", 29.2),
        ("Park", "activity", 29.3),
    ],
    [10, 150, 145, 10],
)


def test_a_far_hotel_costs_no_activities():
    assert itinerary.check_feasibility({"days": [FAR_HOTEL]}) == "pass"


@pytest.mark.asyncio
async def test_the_detour_is_dropped_not_the_last_activity():
    state = {"days": [DETOUR]}
    assert itinerary.check_feasibility(state) == "swap"

    day = (await itinerary.apply_feasibility_swap(state))["days"][0]

    assert [a["name"] for a in day["activities"]] == ["Pier", "Park"]
    assert [e["label"] for e in day["schedule"]] == ["Pier", "Lunch Spot", "Park"]


def test_a_place_the_squad_asked_for_is_kept():
    state = {"days": [DETOUR], "refinement_directives": {"add_place": "Canyon"}}
    assert itinerary.check_feasibility(state) == "pass"


def test_the_loop_is_bounded():
    assert itinerary.check_feasibility({"days": [DETOUR], "feasibility_swap_count": 2}) == "pass"


@pytest.mark.asyncio
async def test_a_long_travel_day_is_reported():
    result = await itinerary.validation_gate({"days": [FAR_HOTEL], "trip_duration_days": 1, "members": []})
    assert result["constraint_satisfaction"]["warnings"] == ["Day 1 includes about 22.0 hours of travel."]


@pytest.mark.asyncio
async def test_short_legs_are_walked_and_long_ones_driven(monkeypatch):
    async def fake_route(*_points, mode="WALK"):
        return {"mode": mode, "duration_seconds": 600}

    monkeypatch.setattr(google_routes, "get_route", fake_route)
    stops = [{"lat": 29.0, "lng": -95.0}, {"lat": 29.005, "lng": -95.0}, {"lat": 29.2, "lng": -95.0}]

    assert [r["mode"] for r in (await google_routes.plan_stop_routes(stops))["routes"]] == ["WALK", "DRIVE"]
    assert [r["mode"] for r in (await google_routes.plan_day_routes(stops))["routes"]] == ["WALK", "DRIVE"]
