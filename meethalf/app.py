"""MeetHalf's same-origin HTTP API and web application."""
import asyncio
import base64
import io
import json
import os
import secrets
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import auth, demo, providers, storage, transit
from .algorithms import intersect_availability, rank
from .venue_hours import opening_status

V1 = "/api/v1"
WEB = Path(__file__).resolve().parent.parent / "web"
COOKIE = auth.COOKIE
MAX_PEOPLE = 16
Mode = Literal["drive", "walk", "cycle"]
RoomMode = Literal["drive", "walk", "cycle", "metro"]
PLAN_HISTORY = 30*86400
Preset = Literal["balanced", "fair", "total", "max"]
Point = tuple[Annotated[float, Field(ge=-90, le=90)], Annotated[float, Field(ge=-180, le=180)]]
Name = Annotated[str, Field(strip_whitespace=True, min_length=1, max_length=80)]


class Titled(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=60)
    currency: Literal["INR", "USD", "EUR", "GBP"] = "INR"


class Join(BaseModel):
    token: str = Field(min_length=43, max_length=43)
    name: str = Field(min_length=1, max_length=60)


class Participant(BaseModel):
    point: Point | None = None
    mode: RoomMode = "drive"
    limit: int | None = Field(None, ge=1, le=360)
    ready: bool = True
    consent: bool = False
    cost_per_km: float | None = Field(None, ge=0, le=100000)
    budget: float | None = Field(None, ge=0, le=1000000)

    @field_validator("point")
    @classmethod
    def finite_coordinates(cls, value):
        if value and not (-90 <= value[0] <= 90 and -180 <= value[1] <= 180):
            raise ValueError("Enter valid latitude and longitude.")
        return value


class Availability(BaseModel):
    start: datetime | None = None
    end: datetime | None = None
    windows: list[tuple[datetime, datetime]] | None = Field(None, max_length=8)


class AddressSearch(BaseModel):
    query: str = Field(default="", max_length=180)


class Options(BaseModel):
    preset: Preset = "balanced"
    weights: list[Annotated[float, Field(ge=0, le=100)]] | None = Field(None, min_length=3, max_length=3)
    category: str | None = Field(None, max_length=40)
    wheelchair: bool = False


class RoomOptions(Options):
    preset: Literal["balanced","fair","total","max","budget"] = "balanced"
    scheduled_at: datetime | None = None
    arrival_buffer: int = Field(5, ge=0, le=60)
    venue_utc_offset: int = Field(0, ge=-720, le=840)
    open_only: bool = False
    indoor_only: bool = False
    free_entry: bool = False


class DemoRun(Options):
    scenario: Literal["jaipur", "bengaluru", "delhi"] = "jaipur"
    modes: list[Mode] | None = Field(None, min_length=3, max_length=5)
    nodes: list[Annotated[int, Field(ge=0, le=80)]] | None = Field(None, min_length=3, max_length=5)
    limit: int | None = Field(None, ge=1, le=360)


class Venue(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    point: Point
    accessible: bool | None = None
    indoor_seating: bool | None = None
    free_entry: bool | None = None
    hours: str | None = Field(None, max_length=240)
    category: Literal["Café", "Restaurant", "Park", "Library", "Market", "Arts centre", "Shopping mall",
                      "Coworking space", "Entertainment", "Landmark", "Custom point"] = "Custom point"


class Vote(BaseModel):
    candidate: str = Field(min_length=1, max_length=120)


class InviteQr(BaseModel):
    token: str | None = Field(None, min_length=43, max_length=43)


class Finalize(BaseModel):
    candidate: str | None = Field(None, max_length=120)
    when: datetime
    duration: int = Field(60, ge=15, le=480)
    occurrences: int = Field(1, ge=1, le=12)
    arrival_buffer: int = Field(5, ge=0, le=60)


class RenameRoom(BaseModel):
    title: str = Field(min_length=1, max_length=100)


class JourneyOrigin(BaseModel):
    point: Point
    mode: Mode = "drive"


class JourneyRequest(JourneyOrigin):
    kind: Literal["standard","transit","traffic"] = "standard"


class ProfileSettings(BaseModel):
    name: str = Field("", max_length=60)
    mode: Mode = "drive"
    locale: Literal["en", "hi"] = "en"


class SavedPlace(JourneyOrigin):
    label: Name
    mode: RoomMode = "drive"
    limit: int | None = Field(None, ge=1, le=360)


def maintain():
    with storage.connect(write=True) as conn:
        storage.execute(conn, "DELETE FROM rooms WHERE expires<?", (auth.now()-86400,))
        storage.execute(conn, "DELETE FROM sessions WHERE expires<=?", (auth.now(),))
        storage.execute(conn, "DELETE FROM otp WHERE issued<?", (auth.now()-300,))
        storage.execute(conn, "DELETE FROM oauth_flow WHERE expires<=?", (auth.now(),))
        storage.execute(conn, "DELETE FROM socket_tickets WHERE expires<=?", (auth.now(),))
        if storage.has_profile_schema(conn):
            storage.execute(conn, "DELETE FROM room_presence WHERE seen<?", (auth.now()-120,))
            storage.execute(conn, "DELETE FROM preferences WHERE identity LIKE 'guest-%' AND NOT EXISTS "
                            "(SELECT 1 FROM sessions WHERE sessions.identity=preferences.identity)")
        if storage.has_calendar_schema(conn):
            storage.execute(conn, "DELETE FROM calendar_feeds WHERE identity LIKE 'guest-%' AND NOT EXISTS "
                            "(SELECT 1 FROM sessions WHERE sessions.identity=calendar_feeds.identity)")


async def maintenance_loop():
    while True:
        try:
            await asyncio.to_thread(maintain)
        except Exception:
            await asyncio.sleep(60)
        else:
            await asyncio.sleep(300)


@asynccontextmanager
async def lifespan(_):
    if storage.VERCEL:
        yield
        return
    storage.migrate()
    task = asyncio.create_task(maintenance_loop())
    yield
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


app = FastAPI(title="MeetHalf", version="0.1.0", lifespan=lifespan, docs_url="/api/docs",
              redoc_url=None, openapi_url="/api/openapi.json")
app.include_router(auth.router)


@app.get(V1 + "/internal/cleanup", include_in_schema=False)
def scheduled_cleanup(request: Request):
    secret = os.getenv("CRON_SECRET", "")
    supplied = request.headers.get("authorization", "").encode()
    if not secret or not secrets.compare_digest(supplied, ("Bearer " + secret).encode()):
        raise HTTPException(404, "Endpoint not found.")
    maintain()
    return {"status": "ok"}


def same_origin(origin, host, scheme):
    if not origin:
        return False
    if auth.PUBLIC_ORIGIN:
        return origin == auth.PUBLIC_ORIGIN
    parsed = urlsplit(origin)
    return parsed.netloc == host and parsed.scheme == scheme


@app.middleware("http")
async def policy(request, call_next):
    origin = request.headers.get("origin")
    is_api = request.url.path.startswith("/api/") or request.url.path.startswith("/join/")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if origin and not same_origin(origin, request.headers.get("host"), request.url.scheme):
            return JSONResponse({"detail": "Request origin is not allowed."}, status_code=403)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Request origin is not allowed."}, status_code=403)
        if not request.headers.get("content-type", "").startswith("application/json"):
            return JSONResponse({"detail": "Send an application/json request."}, status_code=415)
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 32768:
                return JSONResponse({"detail": "Request is too large."}, status_code=413)
        # Starlette uses this cache to replay the checked body to the endpoint.
        request._body = bytes(body)
    response = await call_next(request)
    google_map = bool(providers.GOOGLE_MAPS_KEY and request.url.path.startswith("/meetings"))
    response.headers["Referrer-Policy"] = "strict-origin" if google_map else "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Permissions-Policy"] = "geolocation=(self), microphone=(), camera=()"
    if not request.url.path.startswith("/api/docs"):
        google_assets = (" https://maps.googleapis.com https://maps.gstatic.com https://*.googleapis.com"
                         " https://*.gstatic.com https://*.google.com") if google_map else ""
        google_fonts = " https://fonts.gstatic.com" if google_map else ""
        google_css = " https://fonts.googleapis.com" if google_map else ""
        response.headers["Content-Security-Policy"] = (
            f"default-src 'self'; script-src 'self'{google_assets}; style-src 'self' 'unsafe-inline'{google_css}; "
            f"font-src 'self'{google_fonts}; img-src 'self' data: blob: https://tiles.openfreemap.org{google_assets}; "
            f"connect-src 'self' https://tiles.openfreemap.org{google_assets}; worker-src 'self' blob:; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'"
        )
    if is_api or request.url.path.startswith("/meetings"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_request(_, exc):
    errors = [{"field": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in exc.errors()]
    return JSONResponse({"detail": "Check the highlighted inputs.", "errors": errors}, status_code=422)


@app.exception_handler(providers.ProviderError)
async def provider_error(_, exc):
    return JSONResponse({"detail": str(exc)}, status_code=503)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    with storage.connect() as conn:
        storage.execute(conn, "SELECT 1").fetchone()
    return {"status": "ready", "database": "postgresql" if storage.POSTGRES else "sqlite"}


@app.get(V1 + "/demo")
def scenarios():
    return [{"id": s["id"], "city": s["city"], "participants": len(s["names"])} for s in demo.SCENARIOS]


@app.post(V1 + "/demo")
def demo_run(payload: DemoRun):
    scenario = demo.scenario_for(payload.scenario)
    for group in (payload.modes, payload.nodes):
        if group and len(group) != len(scenario["names"]):
            raise HTTPException(422, "Set one value per participant.")
    try:
        return demo.recommend(scenario, payload.modes, payload.preset, payload.weights,
                              payload.limit, payload.nodes, payload.category, payload.wheelchair)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get(V1 + "/providers/status")
def provider_status():
    return {"routing": providers.routing_status(),
            "venues": "Overpass configured" if providers.OVERPASS else "Manual venue points",
            "geocoding": bool(providers.GEOCODER or providers.ORS_KEY), "email": bool(os.getenv("SMTP_HOST")),
            "google": bool(auth.GOOGLE_ID and auth.GOOGLE_SECRET),
            "roadGeometry": bool(providers.ORS_KEY), "weather": bool(providers.WEATHER_URL),
            "googleMapsKey": providers.GOOGLE_MAPS_KEY or None,
            "liveTraffic": bool(providers.TOMTOM_KEY), "transitCities": [feed[0] for feed in transit.FEEDS]}


@app.post(V1 + "/geocoding/search")
def geocoding(payload: AddressSearch, query: str = ""):
    address = (payload.query or query).strip()
    if not 3 <= len(address) <= 180:
        raise HTTPException(422, "Enter an address between 3 and 180 characters.")
    auth.allow("geocoder-global", 1, 1)
    return providers.geocode(address)


@app.post(V1 + "/geocoding/reverse")
def reverse_geocoding(payload: Point, request: Request):
    with storage.connect() as conn:
        principal = auth.identity(conn, request)
    if not principal:
        raise HTTPException(401, "Open a meeting before looking up an address.")
    auth.allow("geocoder-global", 1, 1)
    return {"name": providers.reverse_geocode(payload)}


def name(value):
    clean = value.strip()
    if not clean or any(ord(c) < 32 for c in clean):
        raise HTTPException(422, "Enter a name without control characters.")
    return clean


def member(identity, name_):
    return {"id": identity, "name": name_, "point": None, "mode": "drive", "limit": None, "ready": False}


def authorized(conn, room_id, request):
    return authorized_principal(conn, room_id, auth.identity(conn, request))


def authorized_principal(conn, room_id, principal):
    if not principal or principal[1] not in (None, room_id):
        raise HTTPException(404, "Meeting unavailable. Open a valid invitation to join.")
    room = storage.get_room(conn, room_id)
    if not room or principal[0] not in room["members"]:
        raise HTTPException(404, "Meeting unavailable. Open a valid invitation to join.")
    if room["expires"] <= auth.now():
        raise HTTPException(410, "This meeting has expired.")
    return room, principal[0]


def require_host(room, identity):
    if room["owner"] != identity:
        raise HTTPException(403, "Only the host can do that.")


def require_open(room):
    if room["final"] or room.get("closed"):
        raise HTTPException(409, "The meeting is closed for changes.")


def member_windows(person):
    saved = person.get("availability") or []
    return [saved] if saved and isinstance(saved[0], str) else saved


def private_itinerary(final, identity):
    if not final:
        return None
    departure = final["departures"].get(identity)
    next_when = next_departure = None
    first = datetime.fromisoformat(final["when"])
    if not final.get("cancelled"):
        now = datetime.now(timezone.utc)
        for i in range(final.get("occurrences",1)):
            shift = timedelta(weeks=i)
            if first+shift >= now:
                next_when = (first+shift).isoformat()
                if departure and (i == 0 or identity not in final.get("metroMembers", [])):
                    next_departure = (datetime.fromisoformat(departure)+shift).isoformat()
                break
    return {key: value for key, value in final.items() if key not in ("departures", "trips", "metroMembers")} | {
        "departure": departure, "nextWhen": next_when, "nextDeparture": next_departure,
        "travelMinutes": final.get("trips", {}).get(identity),
    }


def public_room(room, identity):
    participants = []
    for i, person in enumerate(room["members"].values()):
        participants.append({k: person[k] for k in ("id", "name", "mode", "ready")} |
                            {"color": demo.COLORS[i % len(demo.COLORS)], "hasOrigin": bool(person["point"]),
                             "point": person["point"] if person["id"] == identity else None,
                             "limit": person["limit"] if person["id"] == identity else None,
                             "costPerKm": person.get("costPerKm") if person["id"] == identity else None,
                             "budget": person.get("budget") if person["id"] == identity else None})
    windows = []
    current = auth.now()
    for person in room["members"].values():
        upcoming = []
        for window in member_windows(person):
            start, end = (datetime.fromisoformat(value).timestamp() for value in window)
            if end > current + 300:
                upcoming.append((max(start, current + 300), end))
        if upcoming:
            windows.append(upcoming)
    matches = intersect_availability(windows) if len(windows) >= 2 else []
    own_windows = member_windows(room["members"][identity])
    availability = {"self": own_windows[0] if own_windows else None, "windows": own_windows,
                    "responses": len(windows),
                    "common": [[datetime.fromtimestamp(value, timezone.utc).isoformat() for value in match]
                               for match in matches]}
    result = room["results"]
    legacy = result and any(candidate["id"] == "center" for candidate in result["candidates"])
    return {key: room[key] for key in ("id", "title", "expires", "version", "manual", "closed")} | {
        "results": None if legacy else result, "votes": {} if legacy else room["votes"],
        "template": room.get("template"),
        "currency": room.get("currency","INR"),
        "self": identity, "isHost": room["owner"] == identity, "participants": participants,
        "final": private_itinerary(room["final"], identity), "availability": availability}


def update(conn, room, invalidate=False):
    room["version"] += 1
    if invalidate:
        room["results"], room["votes"] = None, {}
    storage.write_room(conn, room)


def profile_identity(conn, request):
    principal = auth.identity(conn, request)
    if not principal or principal[1] is not None:
        raise HTTPException(401, "Open or join a meeting to save your preferences.")
    return principal[0]


def read_preferences(conn, identity):
    defaults = {"name": "", "mode": "drive", "locale": "en", "places": []}
    if not storage.has_profile_schema(conn):
        return defaults
    row = storage.execute(conn, "SELECT data FROM preferences WHERE identity=?", (identity,)).fetchone()
    return defaults | json.loads(row[0]) if row else defaults


def save_preferences(conn, identity, data):
    storage.initialize_profile_schema(conn)
    storage.execute(conn, "INSERT INTO preferences VALUES (?,?) ON CONFLICT(identity) "
                    "DO UPDATE SET data=excluded.data", (identity,json.dumps(data)))


@app.get(V1 + "/preferences")
def preferences(request: Request):
    with storage.connect() as conn:
        identity = profile_identity(conn, request)
        return read_preferences(conn, identity)


@app.patch(V1 + "/preferences")
def set_preferences(payload: ProfileSettings, request: Request):
    changes = payload.model_dump()
    changes["name"] = name(payload.name) if payload.name.strip() else ""
    with storage.connect(write=True) as conn:
        identity = profile_identity(conn, request)
        settings = read_preferences(conn, identity) | changes
        save_preferences(conn, identity, settings)
    return settings


@app.post(V1 + "/preferences/places")
def save_place(payload: SavedPlace, request: Request):
    with storage.connect(write=True) as conn:
        identity = profile_identity(conn, request)
        settings = read_preferences(conn, identity)
        places = [place for place in settings["places"] if place["label"].casefold() != payload.label.casefold()]
        if len(places) >= 12:
            raise HTTPException(409, "Remove a saved place before adding another.")
        settings["places"] = [*places, payload.model_dump() | {"id": uuid4().hex}]
        save_preferences(conn, identity, settings)
    return settings


@app.delete(V1 + "/preferences/places/{place_id}")
def delete_place(place_id: str, request: Request):
    with storage.connect(write=True) as conn:
        identity = profile_identity(conn, request)
        settings = read_preferences(conn, identity)
        settings["places"] = [place for place in settings["places"] if place["id"] != place_id]
        save_preferences(conn, identity, settings)
    return settings


@app.get(V1 + "/rooms")
def rooms(request: Request):
    with storage.connect() as conn:
        principal = auth.identity(conn, request)
        if not principal:
            return []
        rows = storage.execute(conn, "SELECT data FROM rooms WHERE expires>? ORDER BY expires DESC", (auth.now(),))
        result = []
        for (raw,) in rows:
            room = json.loads(raw)
            if principal[1] in (None, room["id"]) and principal[0] in room["members"]:
                result.append({key: room[key] for key in ("id", "title", "expires", "closed")} |
                              {"final": private_itinerary(room["final"], principal[0])})
        return result


@app.post(V1 + "/rooms", status_code=201)
def create_room(payload: Titled, request: Request, response: Response):
    auth.allow("create:" + (request.client.host if request.client else ""), 15, 3600)
    room_id, invite = str(uuid4()), secrets.token_urlsafe(32)
    with storage.connect(write=True) as conn:
        session = auth.identity(conn, request)
        identity = session[0] if session else "guest-" + uuid4().hex
        room = {"id": room_id, "title": name(payload.title), "owner": identity, "expires": auth.now()+86400,
                "currency": payload.currency,
                "version": 1, "members": {identity: member(identity, name(payload.name))},
                "manual": [], "results": None, "votes": {}, "final": None, "closed": False}
        storage.execute(conn, "INSERT INTO rooms VALUES (?,?,?,?)",
                        (room_id, auth.digest(invite), room["expires"], json.dumps(room)))
        if not session or session[1] is not None:
            auth.set_session(response, auth.issue(conn, identity), guest=True)
    return public_room(room, identity) | {"invite": invite}


@app.post(V1 + "/rooms/{room_id}/repeat", status_code=201)
def repeat_meeting(room_id: str, request: Request):
    with storage.connect() as conn:
        original, identity = authorized(conn,room_id,request)
        require_host(original,identity)
    auth.allow("create:" + (request.client.host if request.client else ""),15,3600)
    token, new_id = secrets.token_urlsafe(32), str(uuid4())
    with storage.connect(write=True) as conn:
        original, identity = authorized(conn,room_id,request)
        require_host(original,identity)
        members = {ident: member(ident,p["name"]) | {"mode":p["mode"]}
                   for ident,p in original["members"].items()}
        settings = original.get("results") or original.get("template") or {}
        final = original.get("final") or {}
        template = {key:settings[key] for key in ("preset","category","wheelchair","openOnly","indoorOnly","freeEntry") if key in settings}
        template.update({key:final[key] for key in ("duration","occurrences","arrivalBuffer") if key in final})
        room = {"id":new_id,"title":original["title"],"owner":identity,"members":members,
                "currency":original.get("currency","INR"),"expires":auth.now()+86400,
                "version":1,"manual":original["manual"],"results":None,"votes":{},"final":None,
                "closed":False,"template":template}
        storage.execute(conn, "INSERT INTO rooms VALUES (?,?,?,?)",
                        (new_id,auth.digest(token),room["expires"],json.dumps(room)))
    return public_room(room,identity) | {"invite":token}


@app.post(V1 + "/rooms/join")
def join_room(payload: Join, request: Request, response: Response):
    auth.allow("join:" + (request.client.host if request.client else ""), 30, 900)
    with storage.connect(write=True) as conn:
        row = storage.execute(conn, "SELECT id,expires FROM rooms WHERE invite_hash=?",
                              (auth.digest(payload.token),)).fetchone()
        if not row or row[1] <= auth.now():
            raise HTTPException(410, "This invitation is invalid or expired.")
        room = storage.get_room(conn, row[0])
        previous = auth.identity(conn, request)
        if previous and previous[1] in (None, room["id"]) and previous[0] in room["members"]:
            return public_room(room, previous[0])
        require_open(room)
        if previous and previous[0] in room.get("removed", ()):
            raise HTTPException(403, "The host removed you from this meeting.")
        if len(room["members"]) >= MAX_PEOPLE:
            raise HTTPException(409, "This meeting has reached its 16-participant limit.")
        identity = previous[0] if previous else "guest-" + uuid4().hex
        room["members"][identity] = member(identity, name(payload.name))
        if not previous or previous[1] is not None:
            auth.set_session(response, auth.issue(conn, identity), guest=True)
        update(conn, room, invalidate=True)
    return public_room(room, identity)


@app.get(V1 + "/rooms/{room_id}")
def read_room(room_id: str, request: Request):
    with storage.connect() as conn:
        room, identity = authorized(conn, room_id, request)
        return public_room(room, identity)


@app.post(V1 + "/rooms/{room_id}/presence")
def presence(room_id: str, request: Request):
    with storage.connect(write=True) as conn:
        room, identity = authorized(conn, room_id, request)
        storage.initialize_profile_schema(conn)
        current = auth.now()
        storage.execute(conn, "INSERT INTO room_presence VALUES (?,?,?) ON CONFLICT(room_id,identity) "
                        "DO UPDATE SET seen=excluded.seen WHERE room_presence.seen<=?",
                        (room_id, identity,current,current-15))
        online = storage.execute(conn, "SELECT identity FROM room_presence WHERE room_id=? AND seen>?",
                                 (room_id,current-65))
        return {"online": [row[0] for row in online if row[0] in room["members"]]}


@app.post(V1 + "/rooms/{room_id}/invite")
def new_invite(room_id: str, request: Request):
    token = secrets.token_urlsafe(32)
    with storage.connect(write=True) as conn:
        room, identity = authorized(conn, room_id, request)
        require_host(room, identity)
        require_open(room)
        storage.execute(conn, "UPDATE rooms SET invite_hash=? WHERE id=?", (auth.digest(token), room_id))
    return {"invite": token}


@app.post(V1 + "/rooms/{room_id}/qr")
def qr_code(room_id: str, payload: InviteQr, request: Request):
    import qrcode
    from qrcode.image.svg import SvgPathImage

    with storage.connect() as conn:
        room, identity = authorized(conn, room_id, request)
        if payload.token:
            require_host(room, identity)
            current = storage.execute(conn, "SELECT invite_hash FROM rooms WHERE id=?", (room_id,)).fetchone()[0]
            if not secrets.compare_digest(current, auth.digest(payload.token)):
                raise HTTPException(410, "This invitation has been replaced.")
            path = "/join/" + payload.token
        elif room["final"]:
            path = "/meetings/" + room_id + "/itinerary"
        else:
            raise HTTPException(409, "Finalize the meeting first.")
    origin = auth.PUBLIC_ORIGIN or str(request.base_url).rstrip("/")
    buffer = io.BytesIO()
    qrcode.make(origin + path, image_factory=SvgPathImage, box_size=5).save(buffer)
    return {"image": "data:image/svg+xml;base64," + base64.b64encode(buffer.getvalue()).decode()}


@app.patch(V1 + "/rooms/{room_id}/participants/me")
def set_origin(room_id: str, payload: Participant, request: Request):
    if payload.point and not payload.consent:
        raise HTTPException(422, "Confirm consent before submitting your origin.")
    if payload.budget is not None and payload.cost_per_km is None:
        raise HTTPException(422, "Enter your cost per kilometre before setting a budget.")
    if payload.mode == "metro" and (payload.budget is not None or payload.cost_per_km is not None):
        raise HTTPException(422, "Metro fare data is unavailable. Clear the cost fields to use metro ranking.")
    with storage.connect(write=True) as conn:
        room, identity = authorized(conn, room_id, request)
        if not payload.point and (room["final"] or room["closed"]):
            room["members"][identity].update(point=None, limit=None, ready=False, costPerKm=None, budget=None)
            update(conn, room)
        else:
            require_open(room)
            room["members"][identity].update(point=payload.point, mode=payload.mode,
                                            limit=payload.limit, ready=bool(payload.point and payload.ready),
                                            costPerKm=payload.cost_per_km if payload.point else None,
                                            budget=payload.budget if payload.point else None)
            update(conn, room, invalidate=True)
    return public_room(room, identity)


@app.post(V1 + "/rooms/{room_id}/venues")
def add_venue(room_id: str, payload: Venue, request: Request):
    with storage.connect(write=True) as conn:
        room, identity = authorized(conn, room_id, request)
        require_host(room, identity)
        require_open(room)
        if len(room["manual"]) >= 10:
            raise HTTPException(409, "Up to ten manual venues can be added.")
        room["manual"].append({"id": uuid4().hex, "name": name(payload.name), "point": payload.point,
                               "category": payload.category, "accessible": payload.accessible,
                               "hours": payload.hours,
                               "indoorSeating": "yes" if payload.indoor_seating else None,
                               "entryFee": "no" if payload.free_entry else None})
        update(conn, room, invalidate=True)
    return public_room(room, identity)


@app.patch(V1 + "/rooms/{room_id}/availability/me")
def set_availability(room_id: str, payload: Availability, request: Request):
    start, end = payload.start, payload.end
    if payload.windows is not None and (start is not None or end is not None):
        raise HTTPException(422, "Send one set of availability windows.")
    submitted = payload.windows if payload.windows is not None else (
        [] if start is None and end is None else [(start, end)])
    now = datetime.now(timezone.utc)
    available = []
    for start, end in submitted:
        if (start is None or end is None or start.utcoffset() is None or end.utcoffset() is None
                or not start < end or not now < end <= now + timedelta(days=90)):
            raise HTTPException(422, "Enter an availability window that ends in the next 90 days.")
        available.append((start.astimezone(timezone.utc), end.astimezone(timezone.utc)))
    normalized = [[value.isoformat() for value in window]
                  for window in intersect_availability([available])]
    with storage.connect(write=True) as conn:
        room, identity = authorized(conn, room_id, request)
        require_open(room)
        room["members"][identity]["availability"] = normalized
        update(conn, room)
    return public_room(room, identity)


@app.post(V1 + "/rooms/{room_id}/recommendations")
def recommendations(room_id: str, options: RoomOptions, request: Request):
    with storage.connect() as conn:
        room, identity = authorized(conn, room_id, request)
        require_host(room, identity)
        require_open(room)
        participants = list(room["members"].values())
        if len(participants) < 2 or not all(p["ready"] for p in participants):
            raise HTTPException(409, "At least two participants must submit a starting point and be ready.")
        if options.preset == "budget" and any(p.get("costPerKm") is None for p in participants):
            raise HTTPException(422, "Each participant needs to enter a transport cost per kilometre for budget ranking.")
        version = room["version"]
    uses_metro = any(p["mode"]=="metro" for p in participants)
    if (uses_metro or options.open_only) and not options.scheduled_at:
        raise HTTPException(422, "Set the planned meeting time to compare metro journeys or opening hours.")
    local_meeting = None
    if options.scheduled_at:
        validate_schedule(options.scheduled_at,1)
        local_meeting = options.scheduled_at.astimezone(timezone(timedelta(minutes=options.venue_utc_offset)))
    auth.allow("rank:" + room_id, 12, 60)
    auth.allow("rank:global", 12, 60)
    discover_venues = bool(providers.OVERPASS)
    if discover_venues:
        try:
            auth.allow("venue-discovery:global", 100, 86400)
        except HTTPException as exc:
            if exc.status_code != 429:
                raise
            discover_venues = False
    venues, matrix, source = providers.recommend_inputs(
        participants, room["manual"], options.category, options.wheelchair, discover_venues,
        lambda areas: storage.indexed_venues(areas, auth.now(), options.category, options.wheelchair))
    if uses_metro:
        deadline = options.scheduled_at-timedelta(minutes=options.arrival_buffer)
        try:
            for index, row in transit.matrix(participants,venues,deadline,providers.cached_public).items():
                matrix[index] = row
        except transit.TransitUnavailable as exc:
            raise HTTPException(503,str(exc)) from exc
        source += " · scheduled metro with walking estimates"
    for venue in venues:
        if local_meeting:
            venue["openAtMeeting"] = opening_status(venue.get("hours"),local_meeting)
        if options.open_only and venue["openAtMeeting"] is not True:
            venue["venueRejection"] = "Published hours do not confirm opening at the planned time"
        elif options.indoor_only and venue.get("indoorSeating")!="yes":
            venue["venueRejection"] = "Indoor seating unconfirmed"
        elif options.free_entry and venue.get("entryFee")!="no":
            venue["venueRejection"] = "Free entry unconfirmed"
    try:
        choices, rejected = rank(participants, venues, matrix, options.preset, options.weights,
                                 options.category, options.wheelchair)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    with storage.connect(write=True) as conn:
        room, identity = authorized(conn, room_id, request)
        if room["version"] != version:
            raise HTTPException(409, "The meeting changed while ranking. Run the comparison again.")
        storage.index_venues(conn, venues, auth.now())
        room["results"] = {"candidates": choices, "rejected": rejected, "source": source, "preset": options.preset,
                           "category": options.category, "wheelchair": options.wheelchair,
                           "scheduledAt": options.scheduled_at.isoformat() if options.scheduled_at else None,
                           "arrivalBuffer": options.arrival_buffer, "usesMetro": uses_metro,
                           "openOnly": options.open_only, "indoorOnly":options.indoor_only,"freeEntry":options.free_entry,
                           "candidateCount": len(venues)}
        room["template"] = {key:room["results"][key] for key in (
            "preset","category","wheelchair","openOnly","indoorOnly","freeEntry","arrivalBuffer")}
        room["votes"] = {}
        update(conn, room)
    return public_room(room, identity)


def candidates(room):
    return {c["id"]: c for c in (room["results"] or {}).get("candidates", []) if c["id"] != "center"}


@app.get(V1 + "/rooms/{room_id}/journey/{candidate_id}")
def preview_journey(room_id: str, candidate_id: str, request: Request, rings: bool = False,
                    kind: Literal["standard","transit","traffic"] = "standard"):
    with storage.connect() as conn:
        room, identity = authorized(conn, room_id, request)
        require_open(room)
        person = room["members"][identity]
        venue = candidates(room).get(candidate_id)
    if not venue or not person["point"]:
        raise HTTPException(409, "Save your starting point and select a recommended venue.")
    auth.allow("journey:" + identity, 12, 60)
    auth.allow("journey:global", 30, 60)
    if rings:
        if person["mode"]=="metro":
            raise HTTPException(422,"Travel-time rings are available for driving, walking and cycling.")
        return providers.time_rings(venue["point"], person["mode"])
    if person["mode"]=="metro" and kind=="standard":
        kind="transit"
    return personal_journey(person["point"],venue["point"],person["mode"],kind)


def personal_journey(origin, destination, mode, kind, arrival_by=None):
    if kind == "transit":
        try:
            return transit.journey(origin,destination,arrival_by,providers.cached_public)
        except transit.TransitUnavailable as exc:
            raise HTTPException(422,str(exc)) from exc
    if kind == "traffic":
        if not providers.TOMTOM_KEY:
            raise HTTPException(503,"Live traffic needs a free TomTom routing key.")
        auth.allow("traffic:global:day",250,86400)
        return providers.traffic_route(origin,destination)
    return providers.route(origin,destination,mode)


@app.post(V1 + "/rooms/{room_id}/journey")
def finalized_journey(room_id: str, payload: JourneyRequest, request: Request):
    with storage.connect() as conn:
        room, identity = authorized(conn, room_id, request)
        final = room["final"]
    if not final or final.get("cancelled"):
        raise HTTPException(409, "The meeting needs an active finalized venue.")
    auth.allow("journey:" + identity, 12, 60)
    auth.allow("journey:global", 30, 60)
    arrival_by = None
    if payload.kind == "transit":
        next_when = private_itinerary(final,identity)["nextWhen"]
        if not next_when:
            raise HTTPException(409,"There is no upcoming meeting to plan a metro trip for.")
        arrival_by = datetime.fromisoformat(next_when)-timedelta(minutes=final.get("arrivalBuffer",5))
    return personal_journey(payload.point,final["point"],payload.mode,payload.kind,arrival_by)


@app.get(V1 + "/rooms/{room_id}/forecast")
def forecast(room_id: str, request: Request):
    with storage.connect() as conn:
        room, identity = authorized(conn, room_id, request)
        final = room["final"]
    if not final or final.get("cancelled"):
        raise HTTPException(409, "The meeting needs an active finalized venue.")
    if not providers.WEATHER_URL:
        raise HTTPException(503, "Weather forecasts are not configured.")
    first = datetime.fromisoformat(final["when"])
    now = datetime.now(timezone.utc)
    when = next((first + timedelta(weeks=index) for index in range(final.get("occurrences", 1))
                 if first + timedelta(weeks=index) >= now), None)
    if when is None or when - now >= timedelta(days=15):
        return {"forecast": None}
    auth.allow("weather:" + identity, 6, 60)
    auth.allow("weather:global", 30, 60)
    return {"forecast": providers.venue_forecast(final["point"], when), "when": when.isoformat()}


@app.post(V1 + "/rooms/{room_id}/votes")
def vote(room_id: str, vote_: Vote, request: Request):
    with storage.connect(write=True) as conn:
        room, identity = authorized(conn, room_id, request)
        require_open(room)
        if vote_.candidate not in candidates(room):
            raise HTTPException(422, "Pick a candidate from this recommendation run.")
        room["votes"][identity] = vote_.candidate
        update(conn, room)
    return public_room(room, identity)


@app.post(V1 + "/rooms/{room_id}/finalize")
def finalize(room_id: str, payload: Finalize, request: Request):
    now, last_start = validate_schedule(payload.when,payload.occurrences)
    with storage.connect(write=True) as conn:
        room, identity = authorized(conn, room_id, request)
        require_open(room)
        require_host(room, identity)
        options = candidates(room)
        if not options:
            raise HTTPException(409, "Run a successful recommendation before finalizing.")
        totals = list(room["votes"].values())
        winner = payload.candidate or min(options, key=lambda key: (-totals.count(key), list(options).index(key)))
        if winner not in options:
            raise HTTPException(422, "Pick a venue from this recommendation run.")
        chosen = options[winner]
        timing = room["results"]
        if (timing.get("usesMetro") or timing.get("openOnly")) and (
                payload.when!=datetime.fromisoformat(timing["scheduledAt"]) or
                timing.get("usesMetro") and payload.arrival_buffer!=timing["arrivalBuffer"]):
            raise HTTPException(409,"Compare venues again with the new meeting time and arrival buffer.")
        room["final"] = {k: chosen[k] for k in ("id", "name", "point", "category")} | {
            "when": payload.when.astimezone(timezone.utc).isoformat(), "source": room["results"]["source"],
            "updated": now.isoformat(),
            "duration": payload.duration, "occurrences": payload.occurrences,
            "arrivalBuffer": payload.arrival_buffer,
            "metroMembers": [ident for ident,p in room["members"].items() if p["mode"]=="metro"],
            "trips": dict(zip(room["members"], chosen["trips"], strict=True)),
            "departures": {person_id: (payload.when-timedelta(minutes=trip+payload.arrival_buffer)).astimezone(timezone.utc).isoformat()
                           for person_id, trip in zip(room["members"], chosen["trips"], strict=True)}}
        for person in room["members"].values():
            person.update(point=None, limit=None, availability=None, costPerKm=None, budget=None)
        room["expires"] = max(room["expires"], int(last_start.timestamp()) + PLAN_HISTORY)
        storage.execute(conn, "UPDATE rooms SET expires=? WHERE id=?", (room["expires"], room_id))
        update(conn, room)
    return public_room(room, identity)


def validate_schedule(when, occurrences):
    now = datetime.now(timezone.utc)
    if when.utcoffset() is None or not now < when < now+timedelta(days=90):
        raise HTTPException(422, "Choose a future date and time within 90 days, with a time zone.")
    last = when+timedelta(weeks=occurrences-1)
    if last>=now+timedelta(days=90):
        raise HTTPException(422,"The last meeting must start within 90 days.")
    return now,last


@app.patch(V1 + "/rooms/{room_id}/schedule")
def reschedule(room_id: str, payload: Finalize, request: Request):
    now,last_start = validate_schedule(payload.when,payload.occurrences)
    with storage.connect(write=True) as conn:
        room,identity = authorized(conn,room_id,request)
        require_host(room,identity)
        final = room["final"]
        if not final or room["closed"] or datetime.fromisoformat(final["when"])<=now:
            raise HTTPException(409,"Only a finalized meeting that has yet to start can be rescheduled.")
        if (not payload.candidate or payload.candidate==final["id"]) and (
                payload.when==datetime.fromisoformat(final["when"]) and payload.duration==final.get("duration",60)
                and payload.occurrences==final.get("occurrences",1) and payload.arrival_buffer==final.get("arrivalBuffer",5)):
            return public_room(room,identity)
        if payload.candidate and payload.candidate!=final["id"]:
            chosen = candidates(room).get(payload.candidate)
            if not chosen:
                raise HTTPException(422,"Choose a venue from the prior comparison.")
            final.update({key:chosen[key] for key in ("id","name","point","category")})
            final["trips"] = {}
        metro = set(final.get("metroMembers", []))
        final["trips"] = {ident:minutes for ident,minutes in final.get("trips",{}).items() if ident not in metro}
        final["departures"] = {ident:(payload.when-timedelta(minutes=minutes+payload.arrival_buffer)).astimezone(
            timezone.utc).isoformat() for ident,minutes in final["trips"].items()}
        final.update(when=payload.when.astimezone(timezone.utc).isoformat(),duration=payload.duration,
                     occurrences=payload.occurrences,arrivalBuffer=payload.arrival_buffer,
                     sequence=final.get("sequence",0)+1,updated=now.isoformat())
        room["expires"] = int(last_start.timestamp())+PLAN_HISTORY
        storage.execute(conn,"UPDATE rooms SET expires=? WHERE id=?",(room["expires"],room_id))
        update(conn,room)
    return public_room(room,identity)


@app.post(V1 + "/rooms/{room_id}/close")
def close(room_id: str, request: Request):
    with storage.connect(write=True) as conn:
        room, identity = authorized(conn, room_id, request)
        require_host(room, identity)
        room["closed"] = True
        if room["final"]:
            if not room["final"].get("cancelled"):
                room["final"]["updated"] = datetime.now(timezone.utc).isoformat()
                room["final"]["sequence"] = room["final"].get("sequence",0)+1
            room["final"]["cancelled"] = True
            room["final"]["departures"] = {}
            room["final"].pop("trips", None)
            room["expires"] = min(room["expires"], auth.now() + 86400)
            storage.execute(conn, "UPDATE rooms SET expires=? WHERE id=?", (room["expires"], room_id))
        for person in room["members"].values():
            person.update(point=None, limit=None, ready=False, availability=None, costPerKm=None, budget=None)
        update(conn, room, invalidate=True)
    return public_room(room, identity)


@app.post(V1 + "/rooms/{room_id}/reopen")
def reopen(room_id: str, request: Request):
    with storage.connect(write=True) as conn:
        room, identity = authorized(conn, room_id, request)
        require_host(room, identity)
        if not room["closed"] or room["final"]:
            raise HTTPException(409, "Only a closed, unfinalized meeting can be reopened.")
        room.update(closed=False, expires=auth.now()+86400)
        token = secrets.token_urlsafe(32)
        storage.execute(conn, "UPDATE rooms SET expires=?,invite_hash=? WHERE id=?",
                        (room["expires"], auth.digest(token), room_id))
        update(conn, room, invalidate=True)
    return public_room(room, identity) | {"invite": token}


@app.patch(V1 + "/rooms/{room_id}")
def rename_room(room_id: str, payload: RenameRoom, request: Request):
    with storage.connect(write=True) as conn:
        room, identity = authorized(conn, room_id, request)
        require_host(room, identity)
        require_open(room)
        room["title"] = name(payload.title)
        update(conn, room)
    return public_room(room, identity)


@app.delete(V1 + "/rooms/{room_id}/participants/{participant_id}")
def remove_participant(room_id: str, participant_id: str, request: Request):
    with storage.connect(write=True) as conn:
        room, identity = authorized(conn, room_id, request)
        target = identity if participant_id == "me" else participant_id
        if target != identity:
            require_host(room, identity)
            require_open(room)
        if target == room["owner"]:
            raise HTTPException(409, "The host can close or cancel the meeting.")
        if target not in room["members"]:
            raise HTTPException(404, "Participant unavailable.")
        del room["members"][target]
        if target != identity:
            room["removed"] = [*room.get("removed", [])[-63:], target]
        if room["final"]:
            room["final"]["departures"].pop(target, None)
            room["final"].get("trips", {}).pop(target, None)
        update(conn, room, invalidate=True)
    return {"removed": True}


@app.get(V1 + "/rooms/{room_id}/itinerary")
def itinerary(room_id: str, request: Request):
    with storage.connect() as conn:
        room, identity = authorized(conn, room_id, request)
        if not room["final"]:
            raise HTTPException(409, "Finalize the meeting first.")
        return private_itinerary(room["final"], identity) | {"title": room["title"]}


def ics_escape(value):
    return value.replace("\\", "\\\\").replace("\r", "").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")


def calendar_event(room_id, title, venue, when, duration=60, occurrences=1, cancelled=False, updated=None, sequence=0):
    start = datetime.fromisoformat(when).astimezone(timezone.utc)
    stamp = datetime.fromisoformat(updated).astimezone(timezone.utc) if updated else start
    lines = ["BEGIN:VEVENT", f"UID:{room_id}@meethalf.local", "DTSTAMP:"+stamp.strftime("%Y%m%dT%H%M%SZ"),
             "DTSTART:"+start.strftime("%Y%m%dT%H%M%SZ"),
             "DTEND:"+(start+timedelta(minutes=duration)).strftime("%Y%m%dT%H%M%SZ"),
             "SUMMARY:"+ics_escape(title), "LOCATION:"+ics_escape(venue)]
    if occurrences > 1:
        lines.append(f"RRULE:FREQ=WEEKLY;COUNT={occurrences}")
    if sequence or cancelled:
        lines.append(f"SEQUENCE:{sequence or 1}")
    if cancelled:
        lines.append("STATUS:CANCELLED")
    return [*lines, "END:VEVENT"]


def calendar_document(events):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//MeetHalf//Meeting Passport//EN",
             "CALSCALE:GREGORIAN", "X-WR-CALNAME:MeetHalf", *events, "END:VCALENDAR"]
    folded = []
    for line in lines:
        while len(line.encode()) > 75:
            split = next(i for i in range(75, 0, -1) if len(line[:i].encode()) <= 75)
            folded.append(line[:split])
            line = " " + line[split:]
        folded.append(line)
    return "\r\n".join(folded)+"\r\n"


@app.get(V1 + "/rooms/{room_id}/calendar")
def calendar(room_id: str, request: Request):
    trip = itinerary(room_id, request)
    return Response(calendar_document(calendar_event(
        room_id, trip["title"], trip["name"], trip["when"], trip.get("duration", 60),
        trip.get("occurrences", 1), trip.get("cancelled", False), trip.get("updated"), trip.get("sequence",0))),
                    media_type="text/calendar", headers={"Content-Disposition": 'attachment; filename="meethalf.ics"'})


@app.get(V1 + "/calendar/subscription")
def calendar_status(request: Request):
    with storage.connect() as conn:
        identity = profile_identity(conn, request)
        subscribed = storage.has_calendar_schema(conn) and storage.execute(
            conn, "SELECT 1 FROM calendar_feeds WHERE identity=?", (identity,)).fetchone() is not None
    return {"active": subscribed}


@app.post(V1 + "/calendar/subscription")
def new_calendar_subscription(request: Request):
    with storage.connect(write=True) as conn:
        identity = profile_identity(conn, request)
        storage.initialize_calendar_schema(conn)
        token = secrets.token_urlsafe(32)
        storage.execute(conn, "INSERT INTO calendar_feeds VALUES (?,?) ON CONFLICT(identity) "
                        "DO UPDATE SET token_hash=excluded.token_hash", (identity,auth.digest(token)))
    origin = auth.PUBLIC_ORIGIN or str(request.base_url).rstrip("/")
    return {"url": origin + V1 + "/calendar/feed/" + token + ".ics"}


@app.delete(V1 + "/calendar/subscription")
def stop_calendar_subscription(request: Request):
    with storage.connect(write=True) as conn:
        identity = profile_identity(conn, request)
        if storage.has_calendar_schema(conn):
            storage.execute(conn, "DELETE FROM calendar_feeds WHERE identity=?", (identity,))
    return {"active": False}


@app.get(V1 + "/calendar/feed/{token}.ics", include_in_schema=False)
def calendar_feed(token: str):
    if len(token) != 43 or not token.isascii() or not all(c.isalnum() or c in "_-" for c in token):
        raise HTTPException(404, "Calendar subscription unavailable.")
    with storage.connect() as conn:
        row = storage.execute(conn, "SELECT identity FROM calendar_feeds WHERE token_hash=?",
                              (auth.digest(token),)).fetchone() if storage.has_calendar_schema(conn) else None
        if not row:
            raise HTTPException(404, "Calendar subscription unavailable.")
        identity = row[0]
        if auth.is_guest(identity) and not storage.execute(
                conn, "SELECT 1 FROM sessions WHERE identity=? AND expires>?", (identity,auth.now())).fetchone():
            raise HTTPException(404, "Calendar subscription unavailable.")
        rooms = storage.execute(conn, "SELECT data FROM rooms WHERE expires>? ORDER BY expires DESC",
                                (auth.now()-86400,)).fetchall()
    events = []
    for (raw,) in rooms:
        room = json.loads(raw)
        trip = room["final"]
        if identity in room["members"] and trip:
            events.extend(calendar_event(room["id"], room["title"], trip["name"], trip["when"],
                                         trip.get("duration",60), trip.get("occurrences",1),
                                         trip.get("cancelled",False), trip.get("updated"), trip.get("sequence",0)))
    return Response(calendar_document(events), media_type="text/calendar", headers={
        "Content-Disposition": 'inline; filename="meethalf.ics"', "X-Robots-Tag": "noindex, nofollow"})


def get_version(room_id, request):
    with storage.connect() as conn:
        return authorized(conn, room_id, request)[0]["version"]


@app.post(V1 + "/rooms/{room_id}/socket-ticket")
def socket_ticket(room_id: str, request: Request):
    with storage.connect(write=True) as conn:
        room, _ = authorized(conn, room_id, request)
        session_hash = auth.digest(request.cookies[COOKIE])
        token = secrets.token_urlsafe(32)
        storage.execute(conn, "DELETE FROM socket_tickets WHERE expires<=?", (auth.now(),))
        storage.execute(conn, "INSERT INTO socket_tickets VALUES (?,?,?,?)",
                        (auth.digest(token), session_hash, room["id"], auth.now()+30))
    return {"ticket": token}


def redeem_socket_ticket(room_id, token):
    with storage.connect(write=True) as conn:
        key = auth.digest(token)
        row = storage.execute(conn, "SELECT session_hash FROM socket_tickets WHERE token_hash=? AND room_id=? AND expires>?",
                              (key, room_id, auth.now())).fetchone()
        if not row:
            raise HTTPException(404, "Meeting unavailable.")
        storage.execute(conn, "DELETE FROM socket_tickets WHERE token_hash=?", (key,))
        return row[0]


def socket_version(room_id, websocket, session_hash):
    if not session_hash:
        return get_version(room_id, websocket)
    with storage.connect() as conn:
        principal = storage.execute(conn, "SELECT identity,scope FROM sessions WHERE token_hash=? AND expires>?",
                                    (session_hash, auth.now())).fetchone()
        return authorized_principal(conn, room_id, principal)[0]["version"]


@app.get(V1 + "/rooms/{room_id}/events")
async def event_stream(room_id: str, request: Request):
    await asyncio.to_thread(get_version, room_id, request)
    async def updates():
        last = None
        for heartbeat in range(120):
            if await request.is_disconnected():
                return
            try:
                revision = await asyncio.to_thread(get_version, room_id, request)
            except HTTPException:
                yield "event: unavailable\ndata: {}\n\n"
                return
            if revision != last:
                yield 'data: ' + json.dumps({"version": revision}) + "\n\n"
                last = revision
            elif heartbeat % 15 == 0:
                yield ": heartbeat\n\n"
            await asyncio.sleep(1)
    return StreamingResponse(updates(), media_type="text/event-stream",
                             headers={"X-Accel-Buffering": "no"})


@app.websocket("/ws/v1/rooms/{room_id}")
async def socket(websocket: WebSocket, room_id: str):
    scheme = "https" if websocket.url.scheme == "wss" else "http"
    if not same_origin(websocket.headers.get("origin"), websocket.headers.get("host"), scheme):
        await websocket.close(code=1008)
        return
    try:
        offered = websocket.scope.get("subprotocols", [])
        split = len(offered) == 2 and offered[0] == "meethalf-room" and len(offered[1]) == 43
        session_hash = await asyncio.to_thread(redeem_socket_ticket, room_id, offered[1]) if split else None
        last = await asyncio.to_thread(socket_version, room_id, websocket, session_hash)
        await websocket.accept(subprotocol="meethalf-room" if split else None)
        await websocket.send_json({"version": last})
        while True:
            try:
                message = await asyncio.wait_for(websocket.receive_text(), 1)
                if message == "ping":
                    await websocket.send_json({"type": "pong"})
                # Client messages never mutate room state.
                await asyncio.sleep(.2)
            except TimeoutError:
                pass
            current = await asyncio.to_thread(socket_version, room_id, websocket, session_hash)
            if current != last:
                await websocket.send_json({"version": current})
                last = current
    except HTTPException:
        await websocket.close(code=1008)
    except WebSocketDisconnect:
        pass


app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")


@app.get("/service-worker.js", include_in_schema=False)
def service_worker():
    return FileResponse(WEB / "service-worker.js", headers={"Cache-Control": "no-cache"},
                        media_type="text/javascript")


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(WEB / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/offline", include_in_schema=False)
def offline():
    return FileResponse(WEB / "offline.html")


@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str):
    public = {"", "demo", "lab", "methodology", "features", "how-it-works", "benchmarks",
              "about", "privacy", "terms", "docs", "login", "verify", "meetings", "meetings/new",
              "dashboard", "settings/privacy"}
    parts = path.split("/")
    dynamic = len(parts) == 2 and parts[0] in ("join", "meetings") or (
        len(parts) == 3 and parts[0] == "meetings" and parts[2] in ("compare", "itinerary"))
    if path not in public and not dynamic:
        if parts[0] in ("api", "ws"):
            raise HTTPException(404, "Endpoint not found.")
        return FileResponse(WEB / "index.html", status_code=404)
    return FileResponse(WEB / "index.html")
