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

from . import auth, demo, providers, storage
from .algorithms import intersect_availability, rank

V1 = "/api/v1"
WEB = Path(__file__).resolve().parent.parent / "web"
COOKIE = auth.COOKIE
MAX_PEOPLE = 16
Mode = Literal["drive", "walk", "cycle"]
Preset = Literal["balanced", "fair", "total", "max"]
Point = tuple[Annotated[float, Field(ge=-90, le=90)], Annotated[float, Field(ge=-180, le=180)]]
Name = Annotated[str, Field(strip_whitespace=True, min_length=1, max_length=80)]


class Titled(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=60)


class Join(BaseModel):
    token: str = Field(min_length=43, max_length=43)
    name: str = Field(min_length=1, max_length=60)


class Participant(BaseModel):
    point: Point | None = None
    mode: Mode = "drive"
    limit: int | None = Field(None, ge=1, le=360)
    ready: bool = True
    consent: bool = False

    @field_validator("point")
    @classmethod
    def finite_coordinates(cls, value):
        if value and not (-90 <= value[0] <= 90 and -180 <= value[1] <= 180):
            raise ValueError("Enter valid latitude and longitude.")
        return value


class Availability(BaseModel):
    start: datetime | None = None
    end: datetime | None = None


class AddressSearch(BaseModel):
    query: str = Field(default="", max_length=180)


class Options(BaseModel):
    preset: Preset = "balanced"
    weights: list[Annotated[float, Field(ge=0, le=100)]] | None = Field(None, min_length=3, max_length=3)
    category: str | None = Field(None, max_length=40)
    wheelchair: bool = False


class DemoRun(Options):
    scenario: Literal["jaipur", "bengaluru", "delhi"] = "jaipur"
    modes: list[Mode] | None = Field(None, min_length=3, max_length=5)
    nodes: list[Annotated[int, Field(ge=0, le=80)]] | None = Field(None, min_length=3, max_length=5)
    limit: int | None = Field(None, ge=1, le=360)


class Venue(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    point: Point


class Vote(BaseModel):
    candidate: str = Field(min_length=1, max_length=120)


class InviteQr(BaseModel):
    token: str | None = Field(None, min_length=43, max_length=43)


class Finalize(BaseModel):
    candidate: str | None = Field(None, max_length=120)
    when: datetime


def maintain():
    with storage.connect(write=True) as conn:
        storage.execute(conn, "DELETE FROM rooms WHERE expires<?", (auth.now()-86400,))
        storage.execute(conn, "DELETE FROM sessions WHERE expires<=?", (auth.now(),))
        storage.execute(conn, "DELETE FROM otp WHERE issued<?", (auth.now()-300,))
        storage.execute(conn, "DELETE FROM oauth_flow WHERE expires<=?", (auth.now(),))
        storage.execute(conn, "DELETE FROM socket_tickets WHERE expires<=?", (auth.now(),))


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
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Permissions-Policy"] = "geolocation=(self), microphone=(), camera=()"
    if not request.url.path.startswith("/api/docs"):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob: https://tiles.openfreemap.org; "
            "connect-src 'self' https://tiles.openfreemap.org; worker-src 'self' blob:; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'; object-src 'none'"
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
            "google": bool(auth.GOOGLE_ID and auth.GOOGLE_SECRET)}


@app.post(V1 + "/geocoding/search")
def geocoding(payload: AddressSearch, query: str = ""):
    address = (payload.query or query).strip()
    if not 3 <= len(address) <= 180:
        raise HTTPException(422, "Enter an address between 3 and 180 characters.")
    auth.allow("geocoder-global", 1, 1)
    return providers.geocode(address)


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


def public_room(room, identity):
    participants = []
    for i, person in enumerate(room["members"].values()):
        participants.append({k: person[k] for k in ("id", "name", "mode", "ready")} |
                            {"color": demo.COLORS[i % len(demo.COLORS)], "hasOrigin": bool(person["point"]),
                             "point": person["point"] if person["id"] == identity else None,
                             "limit": person["limit"] if person["id"] == identity else None})
    final = room["final"]
    if final:
        final = {key: value for key, value in final.items() if key != "departures"} | {
            "departure": final["departures"].get(identity)}
    windows = []
    current = auth.now()
    for person in room["members"].values():
        if window := person.get("availability"):
            start, end = (int(datetime.fromisoformat(value).timestamp()) for value in window)
            if end > current + 300:
                windows.append([(max(start, current + 300), end)])
    matches = intersect_availability(windows) if len(windows) >= 2 else []
    availability = {"self": room["members"][identity].get("availability"),
                    "responses": len(windows),
                    "common": [[datetime.fromtimestamp(value, timezone.utc).isoformat() for value in match]
                               for match in matches]}
    return {key: room[key] for key in ("id", "title", "expires", "version", "results", "votes", "manual", "closed")} | {
        "self": identity, "isHost": room["owner"] == identity, "participants": participants,
        "final": final, "availability": availability}


def update(conn, room, invalidate=False):
    room["version"] += 1
    if invalidate:
        room["results"], room["votes"] = None, {}
    storage.write_room(conn, room)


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
                result.append({key: room[key] for key in ("id", "title", "expires", "final")})
        return result


@app.post(V1 + "/rooms", status_code=201)
def create_room(payload: Titled, request: Request, response: Response):
    auth.allow("create:" + (request.client.host if request.client else ""), 15, 3600)
    room_id, invite = str(uuid4()), secrets.token_urlsafe(32)
    with storage.connect(write=True) as conn:
        session = auth.identity(conn, request)
        identity = session[0] if session else "guest-" + uuid4().hex
        room = {"id": room_id, "title": name(payload.title), "owner": identity, "expires": auth.now()+86400,
                "version": 1, "members": {identity: member(identity, name(payload.name))},
                "manual": [], "results": None, "votes": {}, "final": None, "closed": False}
        storage.execute(conn, "INSERT INTO rooms VALUES (?,?,?,?)",
                        (room_id, auth.digest(invite), room["expires"], json.dumps(room)))
        if not session or session[1] is not None:
            auth.set_session(response, auth.issue(conn, identity), guest=True)
    return public_room(room, identity) | {"invite": invite}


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
    with storage.connect(write=True) as conn:
        room, identity = authorized(conn, room_id, request)
        if not payload.point and (room["final"] or room["closed"]):
            room["members"][identity].update(point=None, limit=None, ready=False)
            update(conn, room)
        else:
            require_open(room)
            room["members"][identity].update(point=payload.point, mode=payload.mode,
                                            limit=payload.limit, ready=bool(payload.point and payload.ready))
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
                               "category": "Custom point", "accessible": None})
        update(conn, room, invalidate=True)
    return public_room(room, identity)


@app.patch(V1 + "/rooms/{room_id}/availability/me")
def set_availability(room_id: str, payload: Availability, request: Request):
    start, end = payload.start, payload.end
    if start is None and end is None:
        available = None
    else:
        now = datetime.now(timezone.utc)
        if (start is None or end is None or start.utcoffset() is None or end.utcoffset() is None
                or not start < end or not now < end <= now + timedelta(days=90)):
            raise HTTPException(422, "Enter an availability window that ends in the next 90 days.")
        available = [value.astimezone(timezone.utc).isoformat() for value in (start, end)]
    with storage.connect(write=True) as conn:
        room, identity = authorized(conn, room_id, request)
        require_open(room)
        room["members"][identity]["availability"] = available
        update(conn, room)
    return public_room(room, identity)


@app.post(V1 + "/rooms/{room_id}/recommendations")
def recommendations(room_id: str, options: Options, request: Request):
    with storage.connect() as conn:
        room, identity = authorized(conn, room_id, request)
        require_host(room, identity)
        require_open(room)
        participants = list(room["members"].values())
        if len(participants) < 2 or not all(p["ready"] for p in participants):
            raise HTTPException(409, "At least two participants must submit a starting point and be ready.")
        version = room["version"]
    auth.allow("rank:" + room_id, 12, 60)
    venues, matrix, source = providers.recommend_inputs(participants, room["manual"])
    # A fallback midpoint can be derived from private origins. Round it before sharing.
    for candidate in venues:
        if candidate["id"] == "center":
            candidate["point"] = [round(v, 3) for v in candidate["point"]]
    try:
        choices, rejected = rank(participants, venues, matrix, options.preset, options.weights,
                                 options.category, options.wheelchair)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    with storage.connect(write=True) as conn:
        room, identity = authorized(conn, room_id, request)
        if room["version"] != version:
            raise HTTPException(409, "The meeting changed while ranking. Run the comparison again.")
        room["results"] = {"candidates": choices, "rejected": rejected, "source": source, "preset": options.preset}
        room["votes"] = {}
        update(conn, room)
    return public_room(room, identity)


def candidates(room):
    return {c["id"]: c for c in (room["results"] or {}).get("candidates", [])}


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
    if payload.when.utcoffset() is None or not (datetime.now(timezone.utc) < payload.when < datetime.now(timezone.utc)+timedelta(days=90)):
        raise HTTPException(422, "Choose a future date and time within 90 days, with a time zone.")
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
        room["final"] = {k: chosen[k] for k in ("id", "name", "point", "category")} | {
            "when": payload.when.astimezone(timezone.utc).isoformat(), "source": room["results"]["source"],
            "departures": {person_id: (payload.when-timedelta(minutes=trip+5)).astimezone(timezone.utc).isoformat()
                           for person_id, trip in zip(room["members"], chosen["trips"], strict=True)}}
        for person in room["members"].values():
            person.update(point=None, limit=None, availability=None)
        room["expires"] = max(room["expires"], int(payload.when.timestamp()) + 86400)
        storage.execute(conn, "UPDATE rooms SET expires=? WHERE id=?", (room["expires"], room_id))
        update(conn, room)
    return public_room(room, identity)


@app.post(V1 + "/rooms/{room_id}/close")
def close(room_id: str, request: Request):
    with storage.connect(write=True) as conn:
        room, identity = authorized(conn, room_id, request)
        require_host(room, identity)
        room["closed"] = True
        for person in room["members"].values():
            person.update(point=None, limit=None, ready=False, availability=None)
        update(conn, room)
    return public_room(room, identity)


@app.get(V1 + "/rooms/{room_id}/itinerary")
def itinerary(room_id: str, request: Request):
    with storage.connect() as conn:
        room, identity = authorized(conn, room_id, request)
        if not room["final"]:
            raise HTTPException(409, "Finalize the meeting first.")
        return {k: v for k, v in room["final"].items() if k != "departures"} | {
            "title": room["title"], "departure": room["final"]["departures"].get(identity)}


def ics_escape(value):
    return value.replace("\\", "\\\\").replace("\r", "").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")


def calendar_body(room_id, title, venue, when):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    start = datetime.fromisoformat(when).astimezone(timezone.utc)
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//MeetHalf//Meeting Passport//EN",
             "BEGIN:VEVENT", f"UID:{room_id}@meethalf.local", "DTSTAMP:"+stamp,
             "DTSTART:"+start.strftime("%Y%m%dT%H%M%SZ"),
             "DTEND:"+(start+timedelta(hours=1)).strftime("%Y%m%dT%H%M%SZ"),
             "SUMMARY:"+ics_escape(title), "LOCATION:"+ics_escape(venue), "END:VEVENT", "END:VCALENDAR"]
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
    return Response(calendar_body(room_id, trip["title"], trip["name"], trip["when"]),
                    media_type="text/calendar", headers={"Content-Disposition": 'attachment; filename="meethalf.ics"'})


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
