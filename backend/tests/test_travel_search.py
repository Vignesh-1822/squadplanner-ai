"""Hotel and flight searches must ask for the right place (K-002, K-006)."""

import pytest

import tools.serpapi as serpapi
from utils.destinations import arrival_airports, find_destination

SURFSIDE_TX = {"lat": 28.949, "lng": -95.293}
NEWPORT_RI = {"lat": 41.4901, "lng": -71.3128}


class _Cache:
    async def find_one(self, *_args, **_kwargs):
        return None

    async def update_one(self, *_args, **_kwargs):
        return None


@pytest.fixture
def serp(monkeypatch):
    """Capture the SerpAPI request and answer with whatever the test puts in ``response``."""
    captured = {"calls": [], "response": {}}

    class _Response:
        is_error = False

        def raise_for_status(self):
            return None

        def json(self):
            return captured["response"]

    class _Client:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get(self, _url, params):
            captured["calls"].append(params)
            return _Response()

    async def allow():
        return True

    async def no_place(**_kwargs):
        return None

    monkeypatch.setattr(serpapi.httpx, "AsyncClient", _Client)
    monkeypatch.setattr(serpapi, "get_collection", lambda _name: _Cache())
    monkeypatch.setattr(serpapi, "check_and_increment_serpapi_budget", allow)
    monkeypatch.setattr(serpapi, "find_place_by_text", no_place)
    return captured


def _hotel(name, lat, lng, price):
    return {
        "name": name,
        "gps_coordinates": {"latitude": lat, "longitude": lng},
        "rate_per_night": {"extracted_lowest": price},
    }


def _flight(price, arrives="2026-09-08 11:30"):
    return {
        "price": price,
        "flights": [
            {
                "airline": "United",
                "departure_airport": {"time": "2026-09-08 09:00"},
                "arrival_airport": {"time": arrives},
            }
        ],
    }


def test_coordinates_choose_between_places_that_share_a_name():
    assert find_destination("Newport", NEWPORT_RI)["state"] == "RI"
    assert find_destination("Newport", {"lat": 44.6, "lng": -124.0})["state"] == "OR"
    assert find_destination("Newport") is None
    assert find_destination("Nowhere", NEWPORT_RI) is None


def test_arrival_airports_are_closest_first_and_skip_distant_ones():
    row = {
        "nearest_airports": [
            {"code": "FAR", "drive_min": 180},
            {"code": "MID", "drive_min": 75},
            {"code": "TOP", "drive_min": 25},
        ]
    }
    assert arrival_airports(row) == ["TOP", "MID"]


@pytest.mark.asyncio
async def test_hotel_in_the_wrong_state_is_never_booked(serp):
    serp["response"] = {
        "properties": [
            _hotel("Myrtle Beach Inn", 33.67, -78.92, 40),  # cheaper, and 2,233 km away
            _hotel("Texas Gulf Motel", 28.95, -95.29, 90),
        ]
    }

    hotel = await serpapi.search_hotels("Surfside Beach", "2026-09-08", "2026-09-11", 500, SURFSIDE_TX)

    assert serp["calls"][0]["q"] == "hotels in Surfside Beach, TX"
    assert hotel["name"] == "Texas Gulf Motel"
    assert (hotel["lat"], hotel["lng"]) == (28.95, -95.29)


@pytest.mark.asyncio
async def test_no_nearby_hotel_falls_back_to_an_estimate_at_the_destination(serp):
    serp["response"] = {"properties": [_hotel("Myrtle Beach Inn", 33.67, -78.92, 40)]}

    hotel = await serpapi.search_hotels("Surfside Beach", "2026-09-08", "2026-09-11", 500, SURFSIDE_TX)

    assert hotel["is_estimated"] is True
    assert (hotel["lat"], hotel["lng"]) == (SURFSIDE_TX["lat"], SURFSIDE_TX["lng"])


@pytest.mark.asyncio
async def test_flight_search_sends_airport_codes(serp):
    serp["response"] = {"best_flights": [_flight(420), _flight(260)]}

    flight = await serpapi.search_flights(
        "ORD", "Newport", "2026-09-08", "2026-09-11", coords=NEWPORT_RI
    )

    assert serp["calls"][0]["arrival_id"] == "PVD,BOS"
    assert flight["is_estimated"] is False
    assert flight["price_usd"] == 260
    # The outbound arrival is not the return: it would trim the trip's last day.
    assert flight["return_time"] == "2026-09-11T18:00:00"


@pytest.mark.parametrize(("origin", "destination"), [("ORD", "Nowhere"), ("BOS", "Newport")])
@pytest.mark.asyncio
async def test_pointless_flight_searches_spend_no_quota(serp, origin, destination):
    flight = await serpapi.search_flights(
        origin, destination, "2026-09-08", "2026-09-11", coords=NEWPORT_RI
    )

    assert serp["calls"] == []
    assert flight["is_estimated"] is True
