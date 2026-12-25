"""SerpAPI: flights + hotels with monthly budget gating."""

import logging
import os
from datetime import datetime, timedelta, timezone

import httpx
from langsmith import traceable

from agent.state import FlightResult, HotelResult
from config import settings
from db.client import get_collection
from evals.replay.tools import NO_REPLAY, ReplayRecordingError, record_tool, replay_tool
from tools.google_places import find_place_by_text
from utils.destinations import arrival_airports, distance_km, find_destination, has_coords

logger = logging.getLogger(__name__)

_CACHE_TTL_HOURS = 12

# Small towns have a small search radius in the dataset, but their hotels are often one town over.
_MIN_HOTEL_RADIUS_KM = 30.0
_ESTIMATED_NIGHTLY_USD = 120.0
GUESTS_PER_ROOM = 2


class SerpAPILimitReached(Exception):
    pass


def _log_serpapi_http_error(operation: str, response: httpx.Response) -> None:
    """Log SerpAPI errors without leaking the api_key query parameter."""
    try:
        body = response.json()
    except ValueError:
        body = response.text
    logger.error("%s SerpAPI error: status=%s body=%s", operation, response.status_code, body)


async def check_and_increment_serpapi_budget() -> bool:
    """Atomically increment this month's SerpAPI call count.

    Returns True if the call is allowed.
    Raises SerpAPILimitReached if the monthly hard limit has been hit.
    """
    current_month = datetime.now(timezone.utc).strftime("%Y-%m")
    collection = get_collection("api_usage")
    doc = await collection.find_one_and_update(
        {
            "type": "serpapi_usage",
            "month": current_month,
            "calls_used": {"$lt": settings.serpapi_monthly_hard_limit},
        },
        {"$inc": {"calls_used": 1}},
        upsert=True,
        return_document=True,
    )
    if doc is None:
        raise SerpAPILimitReached(
            f"SerpAPI monthly hard limit of {settings.serpapi_monthly_hard_limit} reached for {current_month}."
        )
    return True


def _estimated_flight(origin: str, destination: str, depart_date: str, return_date: str) -> FlightResult:
    return FlightResult(
        member_id="",
        origin=origin,
        destination=destination,
        price_usd=300.0,
        airline="Estimated",
        depart_time=f"{depart_date}T08:00:00",
        return_time=f"{return_date}T18:00:00",
        is_estimated=True,
    )


def _recorded_estimated_flight(
    request: dict,
    origin: str,
    destination: str,
    depart_date: str,
    return_date: str,
) -> FlightResult:
    result = _estimated_flight(origin, destination, depart_date, return_date)
    record_tool("search_flights", request, dict(result))
    return result


async def _enrich_hotel_with_place(
    hotel: HotelResult,
    destination: str,
    coords: dict | None = None,
) -> HotelResult:
    if hotel.get("lat") is not None and hotel.get("lng") is not None:
        return hotel

    query = f"{hotel.get('name', '')} {hotel.get('address', '')}".strip() or f"hotel in {destination}"
    place = await find_place_by_text(
        query=query,
        destination=destination,
        coords=coords,
        included_type="lodging",
    )
    if not place:
        return hotel

    enriched = dict(hotel)
    enriched.update(
        {
            "place_id": place.get("place_id"),
            "address": place.get("address") or hotel.get("address", destination),
            "lat": float(place["lat"]),
            "lng": float(place["lng"]),
        }
    )
    return HotelResult(**enriched)


def _nights(check_in: str, check_out: str) -> int:
    try:
        stay = datetime.strptime(check_out, "%Y-%m-%d") - datetime.strptime(check_in, "%Y-%m-%d")
    except ValueError:
        return 1
    return max(stay.days, 1)


async def _estimated_hotel(
    destination: str, coords: dict | None = None, nights: int = 1, rooms: int = 1
) -> HotelResult:
    hotel = HotelResult(
        name="Estimated Hotel",
        address=destination,
        price_per_night_usd=_ESTIMATED_NIGHTLY_USD,
        total_price_usd=round(_ESTIMATED_NIGHTLY_USD * nights * rooms, 2),
        rating=0.0,
        is_estimated=True,
        rooms=rooms,
    )
    if coords and coords.get("lat") is not None and coords.get("lng") is not None:
        hotel["lat"] = float(coords["lat"])
        hotel["lng"] = float(coords["lng"])
    return await _enrich_hotel_with_place(hotel, destination, coords)


async def _recorded_estimated_hotel(
    request: dict,
    destination: str,
    coords: dict | None = None,
    nights: int = 1,
    rooms: int = 1,
) -> HotelResult:
    result = await _estimated_hotel(destination, coords, nights, rooms)
    record_tool("search_hotels", request, dict(result))
    return result


def _arrival_codes(destination: str, coords: dict | None) -> list[str]:
    """Airport codes for a destination. A caller may also pass a code directly."""
    if len(destination) == 3 and destination.isalpha() and destination.isupper():
        return [destination]
    row = find_destination(destination, coords)
    return arrival_airports(row) if row else []


def _hotels_near(properties: list[dict], coords: dict | None, radius_km: float) -> list[dict]:
    """Keep only hotels that are provably near the destination.

    Naming the state in the query is not enough on its own: Google still widens a search that has
    few results, and a hotel in the wrong place spoils every route in the trip.
    """
    if not has_coords(coords):
        return properties
    near = []
    for prop in properties:
        gps = prop.get("gps_coordinates") or {}
        lat, lng = gps.get("latitude"), gps.get("longitude")
        if lat is None or lng is None:
            continue
        if distance_km(coords["lat"], coords["lng"], lat, lng) <= radius_km:
            near.append(prop)
    return near


def _price_from_rate(rate: dict | None, fallback: float = 9999.0) -> float:
    """Extract a numeric nightly price from SerpAPI's hotel rate object."""
    if not rate:
        return fallback
    extracted = rate.get("extracted_lowest")
    if extracted is not None:
        return float(extracted)
    raw = rate.get("lowest")
    if isinstance(raw, (int, float)):
        return float(raw)
    if isinstance(raw, str):
        digits = "".join(ch for ch in raw if ch.isdigit() or ch == ".")
        if digits:
            return float(digits)
    return fallback


@traceable(name="search_flights", run_type="tool")
async def search_flights(
    origin: str,
    destination: str,
    depart_date: str,
    return_date: str,
    adults: int = 1,
    coords: dict | None = None,
) -> FlightResult:
    """Return the cheapest of Google's best flights; fall back to estimate on errors or quota.

    ``coords`` tells apart destinations that share a name. It is left out of the replay request so
    existing recordings still match.
    """
    replay_request = {
        "origin": origin,
        "destination": destination,
        "depart_date": depart_date,
        "return_date": return_date,
        "adults": adults,
    }
    replayed = replay_tool("search_flights", replay_request)
    if replayed is not NO_REPLAY:
        return FlightResult(**replayed)

    arrivals = _arrival_codes(destination, coords)
    if not arrivals or origin in arrivals:
        # No airport to search for, or the member already lives by it. SerpAPI rejects both, so
        # don't spend quota finding that out.
        logger.warning("No flight search for %s→%s (airports: %s)", origin, destination, arrivals)
        return _recorded_estimated_flight(
            replay_request, origin, destination, depart_date, return_date
        )
    arrival_id = ",".join(arrivals)

    cache_key = f"flights:v2:{origin}:{arrival_id}:{depart_date}:{return_date}:{adults}"
    collection = get_collection("api_cache")

    try:
        # cache read (best-effort)
        try:
            cutoff = datetime.now(timezone.utc) - timedelta(hours=_CACHE_TTL_HOURS)
            cached = await collection.find_one({"key": cache_key, "cached_at": {"$gte": cutoff}})
            if cached:
                cached.pop("_id", None)
                cached.pop("key", None)
                cached.pop("cached_at", None)
                result = FlightResult(**cached)
                record_tool("search_flights", replay_request, dict(result))
                return result
        except Exception as cache_exc:  # noqa: BLE001
            logger.warning("Flight cache read failed (continuing without cache): %s", cache_exc)

        if settings.evals_tool_mode == "record" or os.getenv("EVALS_TOOL_MODE") == "record":
            from evals.record import consume_serpapi_search

            consume_serpapi_search()
        try:
            await check_and_increment_serpapi_budget()
        except SerpAPILimitReached:
            logger.warning("SerpAPI limit reached — returning estimated flight for %s→%s", origin, destination)
            return _recorded_estimated_flight(
                replay_request, origin, destination, depart_date, return_date
            )

        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.get(
                "https://serpapi.com/search",
                params={
                    "engine": "google_flights",
                    "departure_id": origin,
                    "arrival_id": arrival_id,
                    "outbound_date": depart_date,
                    "return_date": return_date,
                    "adults": adults,
                    "api_key": settings.serpapi_key,
                    "currency": "USD",
                },
            )
            if resp.is_error:
                _log_serpapi_http_error("search_flights", resp)
            resp.raise_for_status()
            data = resp.json()

        flights = [
            flight
            for flight in (data.get("best_flights") or data.get("other_flights") or [])
            if flight.get("price")
        ]
        if not flights:
            return _recorded_estimated_flight(
                replay_request, origin, destination, depart_date, return_date
            )

        best = min(flights, key=lambda flight: float(flight["price"]))
        first_leg = (best.get("flights") or [{}])[0]

        result = FlightResult(
            member_id="",
            origin=origin,
            destination=destination,
            price_usd=float(best["price"]),
            airline=first_leg.get("airline", "Unknown"),
            depart_time=first_leg.get("departure_airport", {}).get("time", f"{depart_date}T08:00:00"),
            # Assumed. This response only holds the outbound legs; real return times need a second
            # paid search per member. The outbound arrival must not stand in for it: the itinerary
            # trims the last day by this value.
            return_time=f"{return_date}T18:00:00",
            is_estimated=False,
        )
        record_tool("search_flights", replay_request, dict(result))

        try:
            doc = {**result, "key": cache_key, "cached_at": datetime.now(timezone.utc)}
            await collection.update_one({"key": cache_key}, {"$set": doc}, upsert=True)
        except Exception as write_exc:  # noqa: BLE001
            logger.warning("Flight cache write failed: %s", write_exc)
        return result

    except ReplayRecordingError:
        raise
    except Exception as exc:  # noqa: BLE001
        if isinstance(exc, httpx.HTTPStatusError):
            logger.error(
                "search_flights HTTP error: status=%s",
                exc.response.status_code,
            )
        else:
            logger.error("search_flights error: %s", exc)
        return _recorded_estimated_flight(
            replay_request, origin, destination, depart_date, return_date
        )


@traceable(name="search_hotels", run_type="tool")
async def search_hotels(
    destination: str,
    check_in: str,
    check_out: str,
    budget_ceiling_usd: float,
    coords: dict | None = None,
    rooms: int = 1,
) -> HotelResult:
    """Return the cheapest nearby hotel; fall back to estimate on errors or quota.

    ``budget_ceiling_usd`` covers the whole stay for every room. ``rooms`` is left out of the
    replay request because the recorded fixtures are keyed without it.
    """
    nights = _nights(check_in, check_out)
    replay_request = {
        "destination": destination,
        "check_in": check_in,
        "check_out": check_out,
        "budget_ceiling_usd": budget_ceiling_usd,
        "coords": coords,
    }
    replayed = replay_tool("search_hotels", replay_request)
    if replayed is not NO_REPLAY:
        return HotelResult(**replayed)

    row = find_destination(destination, coords)
    place_name = f"{destination}, {row['state']}" if row else destination
    radius_km = max(float((row or {}).get("search_radius_km") or 0), _MIN_HOTEL_RADIUS_KM)

    cache_key = f"hotels:v3:{place_name}:{check_in}:{check_out}:{int(budget_ceiling_usd)}:{rooms}"
    collection = get_collection("api_cache")

    try:
        # cache read (best-effort)
        try:
            cutoff = datetime.now(timezone.utc) - timedelta(hours=_CACHE_TTL_HOURS)
            cached = await collection.find_one({"key": cache_key, "cached_at": {"$gte": cutoff}})
            if cached:
                cached.pop("_id", None)
                cached.pop("key", None)
                cached.pop("cached_at", None)
                result = await _enrich_hotel_with_place(HotelResult(**cached), destination, coords)
                record_tool("search_hotels", replay_request, dict(result))
                return result
        except Exception as cache_exc:  # noqa: BLE001
            logger.warning("Hotel cache read failed (continuing without cache): %s", cache_exc)

        if settings.evals_tool_mode == "record" or os.getenv("EVALS_TOOL_MODE") == "record":
            from evals.record import consume_serpapi_search

            consume_serpapi_search()
        try:
            await check_and_increment_serpapi_budget()
        except SerpAPILimitReached as limit_exc:
            print(f"search_hotels falling back to estimated hotel: {limit_exc}")
            logger.warning("SerpAPI limit reached — returning estimated hotel for %s", destination)
            return await _recorded_estimated_hotel(replay_request, destination, coords, nights, rooms)

        async with httpx.AsyncClient(timeout=20) as client:
            print(
                "search_hotels reaching SerpAPI request: "
                f"destination={destination}, check_in={check_in}, check_out={check_out}, "
                f"budget_ceiling_usd={budget_ceiling_usd:.0f}"
            )
            resp = await client.get(
                "https://serpapi.com/search",
                params={
                    "engine": "google_hotels",
                    "q": f"hotels in {place_name}",
                    "check_in_date": check_in,
                    "check_out_date": check_out,
                    "adults": GUESTS_PER_ROOM,  # so the nightly rate is for one shared room
                    "api_key": settings.serpapi_key,
                    "currency": "USD",
                },
            )
            if resp.is_error:
                _log_serpapi_http_error("search_hotels", resp)
            resp.raise_for_status()
            data = resp.json()

        found = data.get("properties", [])
        properties = _hotels_near(found, coords, radius_km)
        if not properties:
            logger.warning(
                "No hotel within %.0f km of %s (%d returned) — using an estimate",
                radius_km, place_name, len(found),
            )
            return await _recorded_estimated_hotel(replay_request, destination, coords, nights, rooms)

        pick = min(properties, key=lambda p: _price_from_rate(p.get("rate_per_night")))
        price_per_night = _price_from_rate(
            pick.get("rate_per_night"), fallback=_ESTIMATED_NIGHTLY_USD
        )
        total_price = round(price_per_night * nights * rooms, 2)
        name = pick.get("name", "Unknown Hotel")
        if total_price > budget_ceiling_usd:
            name += " (over budget)"

        result = HotelResult(
            name=name,
            address=pick.get("description", destination),
            price_per_night_usd=price_per_night,
            total_price_usd=total_price,
            rating=float(pick.get("overall_rating", 0.0)),
            is_estimated=False,
            rooms=rooms,
        )
        # Google's own position for the hotel wins over a text search for its name, which can land
        # on another branch of the same chain. Places still supplies the address and place id.
        result = await _enrich_hotel_with_place(result, destination, coords)
        gps = pick.get("gps_coordinates") or {}
        if gps.get("latitude") is not None and gps.get("longitude") is not None:
            result["lat"], result["lng"] = float(gps["latitude"]), float(gps["longitude"])
        record_tool("search_hotels", replay_request, dict(result))

        try:
            doc = {**result, "key": cache_key, "cached_at": datetime.now(timezone.utc)}
            await collection.update_one({"key": cache_key}, {"$set": doc}, upsert=True)
        except Exception as write_exc:  # noqa: BLE001
            logger.warning("Hotel cache write failed: %s", write_exc)
        return result

    except ReplayRecordingError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.error("search_hotels error: %s", exc)
        print(f"search_hotels falling back to estimated hotel after exception: {exc!r}")
        return await _recorded_estimated_hotel(replay_request, destination, coords, nights, rooms)


if __name__ == "__main__":
    import asyncio

    async def _test() -> None:
        depart_date = (datetime.now(timezone.utc) + timedelta(days=45)).date().isoformat()
        return_date = (datetime.now(timezone.utc) + timedelta(days=52)).date().isoformat()

        flight = await search_flights("JFK", "LAX", depart_date, return_date)
        print("Flight:", flight)
        hotel = await search_hotels("Los Angeles", depart_date, return_date, 200.0)
        print("Hotel:", hotel)

    asyncio.run(_test())
