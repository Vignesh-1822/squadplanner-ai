"""Trip creation and SSE streaming routes."""

import asyncio
import logging
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from api.middleware.auth import get_current_user
from api.middleware.authz import (
    get_trips_collection,
    get_users_collection,
    require_member,
)
from api.middleware.rate_limit import get_user_key, limiter
from services.email_service import send_trip_invite
from tools.activity_images import (
    attach_activity_images,
    attach_item_images,
    attach_meal_images,
)
from utils.candidates import destination_hero, enrich_candidates
from utils.itinerary_items import attach_day_items
from utils.streaming import stream_graph_events

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/trips", tags=["trips"])
_background_tasks: set[asyncio.Task[Any]] = set()
_EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def _clean_invites(emails: list[str], created_by: str) -> list[str]:
    """Trim, drop blanks, repeats and the creator, and reject anything that isn't an email.

    An invitee who can never sign in stays "pending" forever, which blocks planning for everyone
    until the leader removes them. Raises here rather than in a Pydantic validator so ``detail``
    is one sentence the UI can show, not a list of validation errors.
    """
    seen = {created_by.lower()}
    cleaned: list[str] = []
    for raw in emails:
        email = raw.strip()
        if not email or email.lower() in seen:
            continue
        if not _EMAIL_PATTERN.fullmatch(email):
            raise HTTPException(
                status_code=422,
                detail=f'"{email}" isn\'t a valid email address. Remove it or correct it, then try again.',
            )
        seen.add(email.lower())
        cleaned.append(email)
    return cleaned


class MemberRequest(BaseModel):
    member_id: str
    name: str
    origin_city: str
    budget_usd: float
    food_restrictions: list[str] = Field(default_factory=list)
    preference_vector: dict[str, float]
    preference_notes: str = ""
    is_leader: bool


class CreateTripRequest(BaseModel):
    trip_name: str
    invited_emails: list[str] = Field(default_factory=list, max_length=20)


class InvitedMember(BaseModel):
    email: str
    status: Literal["pending", "joined", "ready", "accepted", "declined"] = "pending"
    name: str | None = None
    avatar_url: str | None = None
    is_leader: bool = False
    has_preferences: bool = False


class TripDetailsResponse(BaseModel):
    trip_id: str
    trip_name: str
    invite_code: str
    status: str
    created_at: str
    expires_at: str
    invited_members: list[InvitedMember]
    ready_count: int
    total_count: int
    all_ready: bool
    can_generate: bool
    # Populated only while the graph is paused for the city choice, so the UI can render the
    # shortlist immediately instead of showing a progress screen while SSE replays it.
    candidate_destinations: list[dict] = Field(default_factory=list)


def _initial_trip_state(trip_id: str, trip_name: str) -> dict:
    return {
        "trip_id": trip_id,
        "trip_name": trip_name,
        "members": [],
        "group_notes": "",
        "start_date": None,
        "end_date": None,
        "trip_duration_days": 0,
        "preference_conflicts": [],
        "preference_constraints": {},
        "constraint_satisfaction": {},
        "group_preference_vector": {},
        "destination_preference_vector": {},
        "active_tool_categories": [],
        "candidate_destinations": [],
        "selected_destination": None,
        "selected_destination_coords": None,
        "flights": [],
        "activities": [],
        "weather": None,
        "budget_status": None,
        "budget_ceiling_hotel_usd": None,
        "hotel": None,
        "days": [],
        "fairness_scores": {},
        "compatibility_scores": {},
        "fairness_passed": False,
        "trip_pitch": None,
        "current_refinement": {},
        "refinement_directives": {},
        "refinement_history": [],
        "decision_log": [],
        "destination_retry_count": 0,
        "hotel_retry_count": 0,
        "error": None,
    }


def _parse_datetime(value: datetime | str) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _isoformat(value: datetime | str) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _raw_members(trip: dict) -> tuple[list[dict], bool]:
    """Resolve the stored member list, healing two legacy shapes.

    Older trips stored only ``invited_emails``. Trips created before the creator became a
    first-class squad member have no leader entry at all, which leaves the owner invisible in
    the lobby, undercounts the squad, and blocks generation — the planner requires exactly one
    leader. Returns the members and whether anything had to be repaired.
    """
    stored = trip.get("invited_members")
    healed = not isinstance(stored, list)
    if healed:
        members = [
            {"email": email, "status": "pending", "is_leader": False}
            for email in trip.get("invited_emails", [])
        ]
    else:
        members = [m for m in stored if isinstance(m, dict) and m.get("email")]

    created_by = trip.get("created_by")
    if created_by and not any(m.get("email") == created_by for m in members):
        members.insert(0, {"email": created_by, "status": "joined", "is_leader": True})
        healed = True

    return members, healed


def _summarize_members(members: list[dict]) -> list[dict]:
    return [
        {
            "email": member.get("email", ""),
            "status": member.get("status", "pending"),
            "is_leader": bool(member.get("is_leader", False)),
            "has_preferences": bool(member.get("preferences")),
        }
        for member in members
    ]


@router.post("")
@limiter.limit("10/hour", key_func=get_user_key)
async def create_trip(
    request: Request,
    body: CreateTripRequest,
    current_user: dict = Depends(get_current_user),
    trips: Any = Depends(get_trips_collection),
):
    created_by = current_user["email"]
    invited_emails = _clean_invites(body.invited_emails, created_by)
    trip_id = str(uuid.uuid4())
    invite_code = secrets.token_urlsafe(8)
    initial_state = _initial_trip_state(trip_id, body.trip_name)
    now = datetime.now(timezone.utc).isoformat()

    # The creator is a first-class squad member and the trip leader. Guests invited by email
    # start as "pending" until they join and submit preferences.
    invited_members = [
        {"email": created_by, "status": "joined", "is_leader": True}
    ]
    for email in invited_emails:
        invited_members.append({"email": email, "status": "pending", "is_leader": False})

    await trips.insert_one(
        {
            "_id": trip_id,
            "trip_id": trip_id,
            "trip_name": body.trip_name,
            "created_by": created_by,
            "invited_emails": invited_emails,
            "invited_members": invited_members,
            "invite_code": invite_code,
            "status": "pending",
            "created_at": now,
            "updated_at": now,
            "initial_state": initial_state,
        }
    )

    if invited_emails:
        async def _send_invites():
            for email in invited_emails:
                try:
                    await send_trip_invite(email, body.trip_name, invite_code)
                except Exception as exc:
                    logger.error("Failed to send invite to %s: %s", email, exc)

        task = asyncio.create_task(_send_invites())
        _background_tasks.add(task)
        task.add_done_callback(_background_tasks.discard)

    return {
        "trip_id": trip_id,
        "invite_code": invite_code,
        "status": "accepted",
        "stream_url": f"/trips/{trip_id}/stream",
    }


@router.get("")
async def list_trips(
    current_user: dict = Depends(get_current_user),
    trips_col: Any = Depends(get_trips_collection),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
):
    email = current_user["email"]
    query = {
        "$or": [
            {"invited_members.email": email},
            {"created_by": email},
            {"invited_emails": email},
        ]
    }

    cursor = trips_col.find(query).sort("created_at", -1).skip(skip).limit(limit)
    results = []
    async for doc in cursor:
        initial_state = doc.get("initial_state", {})
        
        invited_members = doc.get("invited_members", [])
        if not invited_members:
            invited_members = [{"email": e, "status": "pending"} for e in doc.get("invited_emails", [])]
            
        start_date = initial_state.get("start_date")
        end_date = initial_state.get("end_date")
        
        results.append({
            "trip_id": doc["trip_id"],
            "trip_name": doc["trip_name"],
            "invite_code": doc["invite_code"],
            "status": doc.get("status", "pending"),
            "created_at": doc["created_at"],
            "invited_members": invited_members,
            "start_date": start_date,
            "end_date": end_date,
            "selected_destination": initial_state.get("selected_destination"),
        })
    return results


@router.get("/{trip_id}", response_model=TripDetailsResponse)
async def get_trip(
    trip_id: str,
    trip: dict = Depends(require_member),
    trips: Any = Depends(get_trips_collection),
    users: Any = Depends(get_users_collection),
):
    raw_members, healed = _raw_members(trip)
    if healed:
        await trips.update_one(
            {"trip_id": trip_id},
            {"$set": {"invited_members": raw_members}},
        )
    invited_members = _summarize_members(raw_members)

    # One query for the whole squad rather than one per member — the lobby polls this route.
    emails = [m.get("email", "") for m in invited_members if m.get("email")]
    users_by_email = {
        doc["email"]: doc
        async for doc in users.find({"email": {"$in": emails}})
    }

    enriched_members = []
    for member in invited_members:
        email = member.get("email", "")
        status = member.get("status", "pending")
        user_doc = users_by_email.get(email)
        if user_doc:
            name = user_doc.get("name", email.split("@")[0].capitalize())
            avatar_url = user_doc.get("avatar_url", "")
        else:
            name = email.split("@")[0].capitalize()
            avatar_url = ""
        enriched_members.append({
            "email": email,
            "status": status,
            "name": name,
            "avatar_url": avatar_url,
            "is_leader": bool(member.get("is_leader", False)),
            "has_preferences": bool(member.get("has_preferences", False)),
        })

    ready_count = sum(1 for m in enriched_members if m["status"] == "ready")
    total_count = len(enriched_members)
    all_ready = total_count > 0 and ready_count == total_count
    # Strict gate: every invited member must submit before planning can start. all_ready
    # already implies the leader is ready, so no separate leader check is needed.
    can_generate = all_ready and trip.get("status") in (None, "pending", "collecting")

    candidates: list[dict] = []
    if trip.get("status") == "city_selection":
        candidates = await enrich_candidates(trip.get("candidate_destinations") or [])

    created_at = trip["created_at"]
    expires_at = _parse_datetime(created_at) + timedelta(hours=24)
    return {
        "trip_id": trip["trip_id"],
        "trip_name": trip["trip_name"],
        "invite_code": trip["invite_code"],
        "status": trip.get("status", "pending"),
        "created_at": _isoformat(created_at),
        "expires_at": expires_at.isoformat(),
        "invited_members": enriched_members,
        "ready_count": ready_count,
        "total_count": total_count,
        "all_ready": all_ready,
        "can_generate": can_generate,
        "candidate_destinations": candidates,
    }


@router.get("/{trip_id}/result")
async def get_trip_result(
    trip_id: str,
    trip: dict = Depends(require_member),
):
    """Return the completed itinerary payload persisted by the streaming pipeline.

    Lets the itinerary page load (and refinements re-load) a finished trip on a fresh page
    visit, independent of client-side storage.
    """
    if not trip.get("itinerary") and not (trip.get("final_state") or {}).get("trip_pitch"):
        raise HTTPException(status_code=409, detail="Trip has not completed yet")

    final_state = trip.get("final_state") or {}
    itinerary = trip.get("itinerary", {})

    days = itinerary.get("days") or []
    destination = itinerary.get("selected_destination", "")

    # Collapse each day's three parallel lists into one ordered list with place data inlined,
    # so nothing downstream has to re-join them by matching names.
    attach_day_items(days)

    # Venue photography, resolved once per place_id and cached — so a busy destination costs
    # nothing after the first trip that visits it. Best-effort: cards fall back to their
    # category wash rather than failing the page.
    try:
        if any(day.get("items") for day in days):
            await attach_item_images(days, destination)
        else:
            # Trips generated before route_stops existed have no items to hang photos on.
            await attach_activity_images(days, destination)
            await attach_meal_images(days, destination)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Activity image lookup failed for %s: %s", trip_id, exc)

    return {
        "trip_id": trip_id,
        "trip_name": trip.get("trip_name", ""),
        # The hub banner needs a photo of where the squad is going; trips store only the name.
        "destination_image": await destination_hero(itinerary.get("selected_destination")),
        "trip_pitch": trip.get("trip_pitch") or final_state.get("trip_pitch", ""),
        "itinerary": itinerary,
        "preference_constraints": trip.get("preference_constraints", {}),
        "constraint_satisfaction": trip.get("constraint_satisfaction", {}),
        "decision_log": trip.get("decision_log", []),
        "refinement_history": trip.get("refinement_history", []),
    }


@router.get("/{trip_id}/telemetry")
async def get_trip_telemetry(
    trip_id: str,
    trip: dict = Depends(require_member),
):
    """Return accumulated per-node token, cost and latency measurements."""
    telemetry = trip.get("telemetry")
    if not telemetry:
        raise HTTPException(status_code=409, detail="Telemetry is not available for this trip yet")
    return {"trip_id": trip_id, "telemetry": telemetry}


@router.get("/{trip_id}/stream")
async def stream_trip(
    trip_id: str,
    trip: dict = Depends(require_member),
):
    return StreamingResponse(
        stream_graph_events(trip_id, trip["initial_state"]),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
