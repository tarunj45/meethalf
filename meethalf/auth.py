"""Opaque sessions, email challenges and credential-configured Google OIDC."""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import ssl
from email.message import EmailMessage
from time import time
from urllib.parse import urlencode
from urllib.request import Request as URLRequest, urlopen
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from .storage import connect, execute, has_calendar_schema, has_profile_schema, write_room

router = APIRouter(prefix="/api/v1/auth")
COOKIE = "meethalf_session"
GUEST_SESSION_AGE = 100 * 86400
SECRET = os.getenv("SESSION_SECRET")
PRODUCTION = os.getenv("APP_ENV") == "production"
if PRODUCTION and (not SECRET or len(SECRET) < 32):
    raise RuntimeError("Set SESSION_SECRET to at least 32 random characters in production")
OTP_SECRET = SECRET.encode() if SECRET else secrets.token_bytes(32)
GOOGLE_ID = os.getenv("GOOGLE_CLIENT_ID", "")
GOOGLE_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
PUBLIC_ORIGIN = os.getenv("PUBLIC_ORIGIN", "").rstrip("/")
if not PUBLIC_ORIGIN and os.getenv("VERCEL_ENV") == "production":
    vercel_domain = os.getenv("VERCEL_PROJECT_PRODUCTION_URL", "")
    if vercel_domain:
        PUBLIC_ORIGIN = "https://" + vercel_domain
if PRODUCTION and not PUBLIC_ORIGIN.startswith("https://"):
    raise RuntimeError("Set PUBLIC_ORIGIN to the public HTTPS origin in production")


def now():
    return int(time())


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def is_guest(identity):
    return identity.startswith("guest-")


def session_age(identity):
    return GUEST_SESSION_AGE if is_guest(identity) else 7 * 86400


def issue(conn, identity, scope=None):
    token = secrets.token_urlsafe(32)
    expires = now() + session_age(identity)
    execute(conn, "DELETE FROM sessions WHERE expires<=?", (now(),))
    execute(conn, "INSERT INTO sessions VALUES (?,?,?,?)", (digest(token), identity, scope, expires))
    return token


def set_session(response, token, guest=False):
    response.set_cookie(COOKIE, token, max_age=GUEST_SESSION_AGE if guest else 7*86400, httponly=True,
                        secure=PRODUCTION, samesite="lax", path="/")


def identity(conn, request):
    token = request.cookies.get(COOKIE, "")
    if not token or len(token) != 43:
        return None
    return execute(conn, "SELECT identity,scope FROM sessions WHERE token_hash=? AND expires>?",
                   (digest(token), now())).fetchone()


def upgrade_guest(conn, request, account_id):
    principal = identity(conn, request)
    if not principal or not is_guest(principal[0]):
        return
    guest_id = principal[0]
    if has_calendar_schema(conn):
        # Rotate after signing in. A guest calendar URL must not acquire an account's room history.
        execute(conn, "DELETE FROM calendar_feeds WHERE identity=?", (guest_id,))
    if has_profile_schema(conn):
        guest_settings = execute(conn, "SELECT data FROM preferences WHERE identity=?", (guest_id,)).fetchone()
        if guest_settings:
            execute(conn, "INSERT INTO preferences VALUES (?,?) ON CONFLICT(identity) DO NOTHING",
                    (account_id, guest_settings[0]))
            execute(conn, "DELETE FROM preferences WHERE identity=?", (guest_id,))
        execute(conn, "DELETE FROM room_presence WHERE identity=?", (guest_id,))
    for (data,) in execute(conn, "SELECT data FROM rooms WHERE expires>?", (now(),)).fetchall():
        room = json.loads(data)
        if guest_id not in room["members"]:
            continue
        if account_id in room["members"]:
            room["members"].pop(guest_id)
            room["results"], room["votes"] = None, {}
        else:
            room["members"] = {account_id if key == guest_id else key:
                               value | {"id": account_id} if key == guest_id else value
                               for key, value in room["members"].items()}
            if guest_id in room["votes"]:
                room["votes"][account_id] = room["votes"].pop(guest_id)
        if room["owner"] == guest_id:
            room["owner"] = account_id
        if room["final"] and guest_id in room["final"]["departures"]:
            departures = room["final"]["departures"]
            departures.setdefault(account_id, departures.pop(guest_id))
            trips = room["final"].get("trips", {})
            if guest_id in trips:
                trips.setdefault(account_id, trips.pop(guest_id))
        room["version"] += 1
        write_room(conn, room)
    execute(conn, "DELETE FROM sessions WHERE identity=?", (guest_id,))


def allow(key, limit, seconds):
    present = now()
    with connect(write=True) as conn:
        row = execute(conn, 'SELECT "window",requests FROM rate_limit WHERE key=?', (key,)).fetchone()
        if row and present-row[0] < seconds:
            if row[1] >= limit:
                raise HTTPException(429, "Too many requests. Try again later.")
            execute(conn, "UPDATE rate_limit SET requests=requests+1 WHERE key=?", (key,))
        else:
            execute(conn, 'DELETE FROM rate_limit WHERE "window"<?', (present-86400,))
            execute(conn, 'INSERT INTO rate_limit VALUES (?,?,1) ON CONFLICT(key) DO UPDATE SET "window"=excluded."window",requests=1', (key, present))


def mailbox(email, code):
    host = os.getenv("SMTP_HOST")
    if not host:
        raise HTTPException(503, "Email sign-in is unavailable. You can continue as a guest.")
    mail = EmailMessage()
    mail["Subject"] = "Your MeetHalf sign-in code"
    mail["From"] = os.getenv("SMTP_FROM_EMAIL", "MeetHalf <hello@meethalf.local>")
    mail["To"] = email
    mail.set_content(f"Your MeetHalf sign-in code is {code}. It expires in five minutes.")
    mail.add_alternative(
        f"<div style='background:#171a1b;color:#f8f6ef;padding:32px;font-family:system-ui'>"
        f"<h1>MeetHalf</h1><p>Your sign-in code</p><strong style='font-size:36px;color:#d3f988'>"
        f"{code}</strong><p>It expires in five minutes.</p></div>", subtype="html"
    )
    try:
        with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=8) as smtp:
            user = os.getenv("SMTP_USER")
            if PRODUCTION or user or os.getenv("SMTP_TLS", "1") == "1":
                smtp.starttls(context=ssl.create_default_context())
            if user:
                smtp.login(user, os.environ["SMTP_APP_PASSWORD"])
            smtp.send_message(mail)
    except (OSError, smtplib.SMTPException, KeyError) as exc:
        raise HTTPException(503, "Email delivery is temporarily unavailable.") from exc


class EmailInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class VerifyInput(EmailInput):
    code: str = Field(pattern=r"^\d{6}$")


def normalize_email(value):
    value = value.strip().casefold()
    if not re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", value):
        raise HTTPException(422, "Enter a valid email address.")
    return value


def code_digest(email, code):
    return hmac.new(OTP_SECRET, f"{email}\0{code}".encode(), hashlib.sha256).hexdigest()


def account(conn, email, name, google_sub=None):
    if google_sub:
        existing = execute(conn, "SELECT id FROM accounts WHERE google_sub=?", (google_sub,)).fetchone()
        if existing:
            return existing[0]
    existing = execute(conn, "SELECT id,google_sub FROM accounts WHERE email=?", (email,)).fetchone()
    if existing:
        if google_sub and existing[1] not in (None, google_sub):
            raise HTTPException(409, "Sign in using the linked identity.")
        if google_sub and existing[1] is None:
            execute(conn, "UPDATE accounts SET google_sub=? WHERE id=?", (google_sub, existing[0]))
        return existing[0]
    user_id = "user-" + uuid4().hex
    execute(conn, "INSERT INTO accounts VALUES (?,?,?,?)", (user_id, email, name, google_sub))
    return user_id


@router.get("/me")
def me(request: Request):
    with connect() as conn:
        principal = identity(conn, request)
        if principal and not is_guest(principal[0]):
            name = execute(conn, "SELECT name FROM accounts WHERE id=?", (principal[0],)).fetchone()
            if name:
                return {"signedIn": True, "name": name[0]}
        return {"signedIn": False, "guest": bool(principal)}


@router.post("/otp", status_code=202)
def send_otp(payload: EmailInput, request: Request):
    email = normalize_email(payload.email)
    allow("otp-send:" + (request.client.host if request.client else ""), 8, 900)
    code = f"{secrets.randbelow(1000000):06}"
    signature = code_digest(email, code)
    with connect(write=True) as conn:
        issued = execute(conn, "SELECT issued FROM otp WHERE email=?", (email,)).fetchone()
        if issued and now()-issued[0] < 60:
            raise HTTPException(429, "Wait 60 seconds before requesting another code.")
        execute(conn, "DELETE FROM otp WHERE issued<?", (now()-300,))
        execute(conn, "INSERT INTO otp VALUES (?,?,?,0) ON CONFLICT(email) DO UPDATE SET digest=excluded.digest,issued=excluded.issued,attempts=0",
                (email, signature, now()))
    try:
        mailbox(email, code)
    except HTTPException:
        with connect(write=True) as conn:
            execute(conn, "DELETE FROM otp WHERE email=? AND digest=?", (email, signature))
        raise
    return {"message": "Check your email for the six-digit code."}


@router.post("/verify")
def verify_otp(payload: VerifyInput, request: Request, response: Response):
    email = normalize_email(payload.email)
    allow("otp-verify:" + (request.client.host if request.client else ""), 30, 900)
    token = None
    with connect(write=True) as conn:
        row = execute(conn, "SELECT digest,issued,attempts FROM otp WHERE email=?", (email,)).fetchone()
        if row and now()-row[1] < 300 and row[2] < 5:
            if hmac.compare_digest(row[0], code_digest(email, payload.code)):
                execute(conn, "DELETE FROM otp WHERE email=?", (email,))
                user_id = account(conn, email, email.split("@")[0][:60])
                upgrade_guest(conn, request, user_id)
                token = issue(conn, user_id)
            else:
                execute(conn, "UPDATE otp SET attempts=attempts+1 WHERE email=?", (email,))
    if not token:
        raise HTTPException(400, "The code is invalid or expired.")
    set_session(response, token)
    return {"signedIn": True}


@router.post("/logout")
def logout(request: Request, response: Response):
    with connect(write=True) as conn:
        principal = identity(conn, request)
        execute(conn, "DELETE FROM sessions WHERE token_hash=?", (digest(request.cookies.get(COOKIE, "")),))
        if principal and is_guest(principal[0]) and has_profile_schema(conn):
            execute(conn, "DELETE FROM preferences WHERE identity=? AND NOT EXISTS "
                    "(SELECT 1 FROM sessions WHERE identity=? AND expires>?)", (principal[0],principal[0],now()))
            execute(conn, "DELETE FROM room_presence WHERE identity=?", (principal[0],))
        if principal and is_guest(principal[0]) and has_calendar_schema(conn):
            execute(conn, "DELETE FROM calendar_feeds WHERE identity=? AND NOT EXISTS "
                    "(SELECT 1 FROM sessions WHERE identity=? AND expires>?)", (principal[0],principal[0],now()))
    response.delete_cookie(COOKIE, httponly=True, secure=PRODUCTION, samesite="lax")
    return {"signedIn": False}


@router.post("/delete-account")
def delete_account(request: Request, response: Response):
    with connect(write=True) as conn:
        principal = identity(conn, request)
        if not principal or is_guest(principal[0]):
            raise HTTPException(401, "Sign in to delete your account.")
        user_id = principal[0]
        entry = execute(conn, "SELECT email FROM accounts WHERE id=?", (user_id,)).fetchone()
        if not entry:
            raise HTTPException(401, "Sign in to delete your account.")
        for (data,) in execute(conn, "SELECT data FROM rooms").fetchall():
            room = json.loads(data)
            if room["owner"] == user_id:
                execute(conn, "DELETE FROM rooms WHERE id=?", (room["id"],))
            elif user_id in room["members"]:
                room["members"].pop(user_id)
                room["results"], room["votes"] = None, {}
                if room["final"]:
                    room["final"]["departures"].pop(user_id, None)
                    room["final"].get("trips", {}).pop(user_id, None)
                room["version"] += 1
                write_room(conn, room)
        execute(conn, "DELETE FROM otp WHERE email=?", (entry[0],))
        execute(conn, "DELETE FROM sessions WHERE identity=?", (user_id,))
        if has_profile_schema(conn):
            execute(conn, "DELETE FROM preferences WHERE identity=?", (user_id,))
            execute(conn, "DELETE FROM room_presence WHERE identity=?", (user_id,))
        if has_calendar_schema(conn):
            execute(conn, "DELETE FROM calendar_feeds WHERE identity=?", (user_id,))
        execute(conn, "DELETE FROM accounts WHERE id=?", (user_id,))
    response.delete_cookie(COOKIE, httponly=True, secure=PRODUCTION, samesite="lax")
    return {"deleted": True}


@router.get("/google")
def google_start(request: Request):
    if not GOOGLE_ID or not GOOGLE_SECRET:
        return RedirectResponse("/login?error=google-unconfigured", status_code=303)
    allow("google:" + (request.client.host if request.client else ""), 20, 900)
    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    with connect(write=True) as conn:
        execute(conn, "DELETE FROM oauth_flow WHERE expires<?", (now(),))
        execute(conn, "INSERT INTO oauth_flow VALUES (?,?,?,?)", (digest(state), verifier, nonce, now()+600))
    redirect_uri = (PUBLIC_ORIGIN or str(request.base_url).rstrip("/")) + "/api/v1/auth/google/callback"
    args = {"client_id": GOOGLE_ID, "response_type": "code", "scope": "openid email profile",
            "redirect_uri": redirect_uri, "state": state, "nonce": nonce, "code_challenge": challenge,
            "code_challenge_method": "S256"}
    response = RedirectResponse("https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(args))
    response.set_cookie("meethalf_oauth", state, max_age=600, httponly=True,
                        secure=PRODUCTION, samesite="lax", path="/api/v1/auth/google/callback")
    return response


@router.get("/google/callback")
def google_callback(request: Request, state: str = "", code: str = ""):
    failure = RedirectResponse("/login?error=google-signin", status_code=303)
    failure.delete_cookie("meethalf_oauth", path="/api/v1/auth/google/callback")
    if not code or not state or not hmac.compare_digest(state, request.cookies.get("meethalf_oauth", "")):
        return failure
    with connect(write=True) as conn:
        row = execute(conn, "SELECT verifier,nonce,expires FROM oauth_flow WHERE state_hash=?", (digest(state),)).fetchone()
        execute(conn, "DELETE FROM oauth_flow WHERE state_hash=?", (digest(state),))
    if not row or row[2] <= now():
        return failure
    try:
        from google.auth.transport.requests import Request as GoogleRequest
        from google.oauth2.id_token import verify_oauth2_token
        redirect_uri = (PUBLIC_ORIGIN or str(request.base_url).rstrip("/")) + "/api/v1/auth/google/callback"
        data = urlencode({"code": code, "client_id": GOOGLE_ID, "client_secret": GOOGLE_SECRET, "redirect_uri": redirect_uri,
                          "grant_type": "authorization_code", "code_verifier": row[0]}).encode()
        with urlopen(URLRequest("https://oauth2.googleapis.com/token", data), timeout=8) as result:
            raw = json.load(result)
        claims = verify_oauth2_token(raw["id_token"], GoogleRequest(), GOOGLE_ID)
        if claims.get("nonce") != row[1] or claims.get("email_verified") is not True:
            return failure
        email = normalize_email(claims["email"])
        # Google's authoritative addresses can map to an existing email account.
        with connect(write=True) as conn:
            linked = execute(conn, "SELECT google_sub FROM accounts WHERE email=?", (email,)).fetchone()
            authoritative_email = email.endswith("@gmail.com") or bool(claims.get("hd"))
            if not authoritative_email and (not linked or linked[0] != claims["sub"]):
                return failure
            user_id = account(conn, email, str(claims.get("name") or email.split("@")[0])[:60], claims["sub"])
            upgrade_guest(conn, request, user_id)
            token = issue(conn, user_id)
    except Exception:
        return failure
    response = RedirectResponse("/meetings", status_code=303)
    response.delete_cookie("meethalf_oauth", path="/api/v1/auth/google/callback")
    set_session(response, token)
    return response
