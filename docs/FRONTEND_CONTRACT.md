# Frontend ↔ Backend Contract

> **Phase 0 security contract.** Every private request uses the httpOnly session cookie.
> `apiFetch` must send `credentials: "include"`, and both SSE clients must use
> `new EventSource(url, { withCredentials: true })`. The backend derives identity from that cookie;
> clients never submit their own identity.

**For Vignesh.** The backend implements a full async "squad" flow. `frontend/` currently
implements only part of it. This document is the complete contract so the UI can be built
without reading the Python.

All routes are mounted under `/api` (see `backend/main.py`). Base URL comes from
`VITE_API_BASE_URL`, defaulting to `http://localhost:8000/api`.

The JS client for every endpoint below already exists in
[`frontend/src/services/ApiList.js`](../frontend/src/services/ApiList.js) — import from there,
don't re-declare fetches.

For *why* the backend looks the way it does — what the last two phases changed, which parts of the
generated itinerary are currently broken, and how the work is organised — see
[`BACKEND_BRIEFING.md`](BACKEND_BRIEFING.md). This document stays authoritative on the API surface
itself.

## Authorization matrix

| Route | Access |
|---|---|
| `POST /auth/register`, `POST /auth/login`, `POST /auth/google`, `POST /auth/logout` | Public |
| `GET /auth/me` | Authenticated |
| `POST /trips`, `GET /trips` | Authenticated |
| `GET /trips/by-invite/{code}` | Public |
| `POST /trips/{id}/join` | Authenticated with matching invite code |
| `POST /trips/{id}/preferences` | Member |
| `GET /trips/{id}`, `/result`, `/stream`, `/telemetry` | Member |
| `POST /trips/{id}/generate`, `/confirm-city`, `/refine` | Leader |
| `GET /trips/{id}/refinements/{rid}/stream` | Member |
| `GET /admin/serpapi-usage` | Admin |
| `GET /calibration/session`, `POST /calibration/labels` | Admin, internal debug tooling only |

`POST /auth/logout` always returns 200 and clears the cookie, even with a missing, expired or
revoked cookie, so the frontend can treat logout as always succeeding. When the cookie is valid it
also increments the user's session version and revokes every outstanding token for that account.
Tokens otherwise expire after 24 hours.

### Session cookies
* `access_token`: `httpOnly=True`, `SameSite=Lax`, `Secure` — the cryptographic JWT bearer token used by the backend.
* `logged_in`: `httpOnly=False`, `SameSite=Lax`, `Secure`, value `"true"` — lightweight companion cookie set on login/register and deleted on logout. Enables client SPAs to check login state synchronously on initial boot before making network calls, avoiding spurious 401s on `/auth/me`.

## The flow

```
Leader                                    Guest
──────                                    ─────
POST /trips                    ──────►    (email invite w/ invite_code)
  ↓                                          ↓
POST /trips/{id}/preferences              GET  /trips/by-invite/{code}   (public)
  ↓                                          ↓  login if needed
  │                                       POST /trips/{id}/join
  │                                          ↓
  │                                       POST /trips/{id}/preferences
  ↓  (poll GET /trips/{id} until can_generate)
POST /trips/{id}/generate
  ↓
GET  /trips/{id}/stream          (SSE — node progress)
  ↓  event: HITL_REQUIRED
POST /trips/{id}/confirm-city
  ↓  event: TRIP_COMPLETE
GET  /trips/{id}/result
  ↓  optional
POST /trips/{id}/refine  →  GET /trips/{id}/refinements/{rid}/stream  (SSE)
```

## Endpoints

### `POST /trips` — authenticated
```json
{ "trip_name": "Chicago Weekend", "invited_emails": ["guest@example.com"] }
```
Each entry in `invited_emails` must be an email address; anything else answers `422` with a
readable string `detail`. Blanks, repeats and the caller's own address are dropped.
Do not send `created_by`; ownership always comes from the session. The returned `stream_url` is
relative to the `/api` base.

### `GET /trips?skip=0&limit=50` — authenticated
Returns only trips where the caller is a member. The `email` query parameter no longer exists.
`skip` must be non-negative; `limit` is 1–100.

### `GET /trips/by-invite/{invite_code}` — public, no auth
What a guest sees before logging in. This intentionally excludes member email addresses.
```json
{ "trip_id": "...", "trip_name": "...", "invite_code": "...",
  "member_count": 4, "leader_name": "Alice" }
```

### `POST /trips/{trip_id}/join` — auth required
```json
{ "invite_code": "the-code-from-the-invite-link" }
```
Flips the caller from `pending` → `joined`. A trip ID without the matching code is rejected.

### `POST /trips/{trip_id}/preferences` — auth required
Each member submits their own. Marks them `ready`. Rejected with **409** once the trip has
started planning.
```json
{ "origin_city": "ORD", "budget_usd": 1500, "food_restrictions": ["vegan"],
  "preference_vector": { "nightlife": 50, "food": 80, "outdoor": 60,
                         "urban": 40, "shopping": 20 },
  "preference_notes": "No clubs, relaxed mornings.",
  "date_windows": [{ "start_date": "2026-07-10", "end_date": "2026-07-20" }] }
```
**Slider keys.** The backend canonicalizes to exactly five dimensions:
`outdoor, food, nightlife, urban, shopping`. It accepts 0–100 or 0–1 and divides by 100 when
`> 1`. `nature` and `adventure` are both aliased onto `outdoor` and **averaged** — so shipping
separate Nature and Adventure sliders silently halves their weight against a single Outdoor
slider. Ship five sliders matching the canonical names.
Source: `backend/api/squad.py::canonicalize_vector`.

**Date windows** are per-member availability *ranges*, not the trip dates. The backend
intersects every member's windows and picks the earliest contiguous run, capped at 5 days.
Zero overlap → **422**. This needs a range picker, not a single date pair.

### `GET /trips/{trip_id}` — the lobby poll
```json
{ "trip_id": "...", "trip_name": "...", "invite_code": "...",
  "status": "pending | collecting | generating | city_selection | complete",
  "created_at": "...", "expires_at": "...",
  "invited_members": [{ "email": "...", "status": "...", "name": "...",
                        "avatar_url": "...", "is_leader": true,
                        "has_preferences": true }],
  "ready_count": 2, "total_count": 4, "all_ready": false, "can_generate": true }
```
Member `status` values: `pending` → `joined` → `ready`. **The old UI checked for
`"accepted"`, which the backend never emits** — that's why the lobby readiness bar was stuck.
Drive the "Generate" button off `can_generate`, and the progress bar off
`ready_count / total_count`. When `status` becomes `generating` or `city_selection`, route
everyone to the planning screen; on `complete`, to the itinerary.

### `POST /trips/{trip_id}/generate` — **leader only** (403 otherwise)
Body optional: `{ "start_date": "...", "end_date": "...", "group_notes": "..." }` to override
the computed window. Returns `{ status: "generating", member_count, start_date, end_date,
stream_url }`. Errors: **422** if nobody is ready, >8 members, the leader hasn't submitted
preferences, or no overlapping availability. Surface `detail` verbatim — the messages are
written for users.

### `GET /trips/{trip_id}/stream` — member-only SSE
Emits node-progress events, then one of:
- `HITL_REQUIRED` — payload carries `candidate_destinations` (5 cards). Render them and wait.
- `TRIP_COMPLETE` — planning finished; fetch `/result`.
- error events.

`EventSource` cannot send an `Authorization` header. Construct both trip and refinement streams
with `{ withCredentials: true }`, or the stream returns 401.

### `POST /trips/{trip_id}/confirm-city` — leader only
`{ "selected_destination": "...", "selected_destination_coords": { "lat": 0, "lng": 0 } }`
Resumes the paused graph. The same SSE stream continues.

### `GET /trips/{trip_id}/result`
The completed itinerary, server-side — so a page refresh or a new device still works.
**409** if the trip hasn't completed.
```json
{ "trip_id": "...", "trip_pitch": "...", "itinerary": { "days": [...] },
  "preference_constraints": {}, "constraint_satisfaction": {},
  "decision_log": [], "refinement_history": [] }
```
`itinerary.hotel.total_price_usd` covers every room for every night. `itinerary.hotel.rooms` is the
room count (two people each); trips planned before 2026-12-24 don't have it. A route leg's `mode`
is `WALK` or `DRIVE`.

### `GET /trips/{trip_id}/telemetry`
Returns accumulated model usage and wall-clock measurements after generation:
```json
{
  "trip_id": "...",
  "telemetry": {
    "nodes": {
      "build_itinerary": {
        "input_tokens": 1200,
        "output_tokens": 800,
        "cache_read_tokens": 0,
        "cost_usd": 0.0052,
        "duration_ms": 12340
      }
    },
    "totals": {}
  }
}
```
Member-only. Returns **409** until telemetry is available. Phase 1 renders this
only in `backend/debug_ui/`; no frontend implementation is required.

### `POST /trips/{trip_id}/refine` (leader) → refinement stream (member)
Natural-language edits ("Make Day 2 cheaper"). Second call is SSE and streams the updated
itinerary, which replaces the current one in place.

### Internal calibration routes — no frontend implementation
`GET /calibration/session` and `POST /calibration/labels` serve only
`backend/debug_ui/label.html`. They are admin-only Phase 1 evaluation tooling,
write human labels to `backend/evals/calibration/labels.json`, and are not part
of the product UI contract. In particular, do not add them to `frontend/`.

## Routes the UI needs

Not yet in `frontend/src/routes/index.jsx`:

| Route | Purpose |
|---|---|
| `/join/:code` | Guest invite landing. Unauthed → stash `code` in `sessionStorage.pendingInvite`, send to `/auth`, resume after login. |
| `/trips/:tripId/planning` | Live SSE progress + the HITL destination-choice cards. |
| `/trips/:tripId/itinerary` | Completed itinerary + map + refinement box. |

`frontend/src/pages/Auth.jsx` needs the post-auth redirect that consumes `pendingInvite`.

## Reference implementation

A working (rough) version of all three pages, an `ItineraryMap` (Leaflet), and the
`format`/`map`/`tripStorage` helpers exists on the **`wip/solo-frontend-attempt`** branch.
It was deliberately left off `main` so the UI is yours to design, but it is a correct
reference for the SSE handling and payload shapes:

```bash
git show wip/solo-frontend-attempt:frontend/src/pages/Planning.jsx
```

## Known gaps

- Anyone with the valid invite code may join. There is no allow-list check against
  `invited_emails`.
- The planner hard-caps at **8 members** and **5 days**.
- `can_generate` requires **every** invited member to be ready, plus a trip status of `pending` or
  `collecting`. `all_ready` is reported separately. The leader can unblock a stalled squad with
  `DELETE /trips/{trip_id}/members/{email}`, which is leader-only and refuses to remove the leader.
