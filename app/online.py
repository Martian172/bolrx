"""The online version: signing in, staff, and who may do what."""
import hmac
import re
import sqlite3
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import accounts, config, db, here, india

COOKIE = "__Host-bolrx"  # the browser only accepts this name over https, for this exact address
api = APIRouter(prefix="/api")
OPEN = {("GET", "/api/boot"), ("POST", "/api/signin"), ("POST", "/api/signout"), ("POST", "/api/join"), ("POST", "/api/join/look"), ("POST", "/api/signup")}

# Reception may do exactly this. Anything new is closed to them until it is added here.
_ID = r"[^/]+"
DESK = [(m, re.compile(p + r"\Z")) for m, p in [
    ("PUT", "/api/me/password"), ("POST", "/api/me/second"), ("PUT", "/api/me/second"), ("POST", "/api/me/second/off"), ("GET", "/api/upi"), ("GET", "/api/queue"), ("GET", "/api/calendar"), ("GET", "/api/payments"), ("GET", "/api/patients"), ("POST", "/api/patients"),
    ("GET", f"/api/patients/{_ID}"), ("PUT", f"/api/patients/{_ID}"), ("POST", f"/api/patients/{_ID}/records"), ("POST", "/api/visits"), ("PATCH", f"/api/visits/{_ID}")]]
OWNER = re.compile(r"/api/(staff|log|backup|start|examples|doctors/[^/]+/handover)(/.*)?\Z")
MANAGER = re.compile(r"/api/(settings|doctors|analytics|about)(/.*)?\Z")  # with the two lists above, all that an owner who is not a doctor needs

SAY = {  # what goes in the clinic's activity list
    ("GET", "/api/patients/{pid}"): "Opened a patient", ("GET", "/api/visits/{vid}"): "Opened a visit", ("GET", "/api/records/{rid}/file"): "Opened a report", ("DELETE", "/api/patients/{pid}"): "Deleted a patient",
    ("DELETE", "/api/visits/{vid}"): "Deleted a visit", ("DELETE", "/api/records/{rid}"): "Deleted a report", ("DELETE", "/api/sessions/{sid}"): "Deleted a recording", ("GET", "/api/sessions/{sid}/audio"): "Listened to a recording",
    ("POST", "/api/patients/{pid}/share"): "Shared a patient with a colleague", ("DELETE", "/api/patients/{pid}/share/{did}"): "Stopped sharing a patient",
    ("POST", "/api/patients/{pid}/consent"): "Noted the patient's consent to record", ("GET", "/api/backup"): "Downloaded a backup"}


def may(role, method, path):
    if role == "owner" and not here.manager():
        return True
    if role == "owner" and (OWNER.match(path) or MANAGER.match(path)):
        return True
    if role == "doctor":
        return not OWNER.match(path)
    return any(method == m and p.match(path) for m, p in DESK)


async def track(request: Request):
    """Writes who opened or deleted what to the clinic's activity list. Runs before the work, while the name can still be looked up."""
    what = SAY.get((request.method, request.scope["route"].path))
    if not what or not here.user.get():
        return
    ids, pid = request.path_params, request.path_params.get("pid")
    for key, table in (("vid", "visits"), ("rid", "records"), ("sid", "sessions")):
        if key in ids:
            pid = (db.get(table, ids[key]) or {}).get("patient_id")
    p = db.get("patients", pid) if pid else None
    accounts.note(here.user.get(), what, f"{p['name']} ({p['code']})" if p else "", again_after=600)


def address(request: Request):
    """The last address was added by the proxy in front of BolRx. Earlier ones are whatever the visitor claims."""
    return request.headers.get("x-forwarded-for", "").rsplit(",", 1)[-1].strip() or (request.client.host if request.client else "")


def _let_in(response, uid):
    response.set_cookie(COOKIE, accounts.give(uid), httponly=True, secure=True, samesite="strict", path="/", max_age=accounts.LONGEST)
    return {"ok": True}


# ---------- Signing in ----------

class SignIn(BaseModel):
    login: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=200)
    code: str = Field("", max_length=12)


@api.post("/signin")
async def sign_in(body: SignIn, request: Request, response: Response):
    login, where = body.login.strip().lower(), address(request)
    if left := accounts.wait(login, where):
        raise HTTPException(429, f"Too many wrong tries. Wait {max(1, round(left / 60))} minute{'s' if left >= 90 else ''}.")
    u = accounts.one("SELECT u.*, c.active AS open FROM users u JOIN clinics c ON c.id = u.clinic_id WHERE u.login = ?", login)
    accounts.wrong(login, where)  # counted first, so many tries at the same moment do not slip through
    ok = await accounts.matches(body.password, u and u["password"])
    if not ok or not u["active"]:
        if u:
            accounts.note(u, "Typed a wrong password")
        raise HTTPException(403, "The sign-in name or the password is not right.")
    if not u["open"]:
        raise HTTPException(403, "This clinic's account is paused. Contact BolRx support.")
    if u["totp"]:
        if not body.code:
            return {"need_code": True}
        if not accounts.use_code(u["id"], body.code):
            accounts.note(u, "Typed a wrong sign-in code")
            raise HTTPException(403, "This code is not right. Use the newest code in your authenticator app.")
    accounts.right(login, where)
    accounts.note(u, "Signed in")
    return _let_in(response, u["id"])


@api.post("/signout")
async def sign_out(request: Request, response: Response):
    accounts.sign_out(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return {"ok": True}


class SignUp(BaseModel):
    code: str = Field(max_length=100)
    clinic: str = Field(min_length=2, max_length=120)
    name: str = Field(min_length=2, max_length=120)
    login: str = Field(min_length=3, max_length=120, pattern=r"^\s*[^\s]+\s*$")
    password: str = Field(max_length=200)


@api.post("/signup")
async def sign_up(body: SignUp, request: Request, response: Response):
    """A doctor opens a new clinic, with the code the provider gave them."""
    where, real = address(request), config.signup_code()
    if not real:
        raise HTTPException(404, "New clinics are added by BolRx support.")
    if left := accounts.wait("(sign-up)", where):
        raise HTTPException(429, f"Too many wrong tries. Wait {max(1, round(left / 60))} min.")
    if not hmac.compare_digest(body.code.strip().encode(), real.encode()):
        accounts.wrong("(sign-up)", where)
        raise HTTPException(403, "This code is not right. Ask BolRx support for the current code.")
    login, clinic = body.login.strip().lower(), body.clinic.strip()
    if bad := accounts.weak(body.password, login, body.name):
        raise HTTPException(422, bad)
    saved = await accounts.new_password(body.password)
    if accounts.one("SELECT 1 AS x FROM users WHERE login = ?", login):
        raise HTTPException(409, "Someone already signs in with this email or number. Sign in instead, or ask for a new password link.")
    if accounts.one("SELECT 1 AS x FROM clinics WHERE lower(name) = lower(?)", clinic):
        raise HTTPException(409, "There is already a clinic with this name. Add your town to the name. If it is your clinic, ask its owner to invite you.")
    uid = accounts.add_user(accounts.add_clinic(clinic, per_day=300), login, body.name, "owner")
    accounts.set_password(uid, saved)
    accounts.note(accounts.one("SELECT * FROM users WHERE id = ?", uid), "Opened the clinic")
    return _let_in(response, uid)


class Link(BaseModel):
    token: str = Field(max_length=100)


class Join(Link):
    password: str = Field(max_length=200)


def _invited(token):
    u = accounts.link_owner(token)
    if not u:
        raise HTTPException(404, "This link was already used or is too old. Ask for a new one.")
    return u


@api.post("/join/look")
async def look(body: Link):
    u = _invited(body.token)
    return {"clinic": u["clinic"], "name": u["name"], "login": u["login"], "again": bool(u["password"])}


@api.post("/join")
async def join(body: Join, response: Response):
    u = _invited(body.token)
    if bad := accounts.weak(body.password, u["login"], u["name"]):
        raise HTTPException(422, bad)
    saved = await accounts.use_link(body.token, body.password)
    if not saved:
        _invited(body.token)
        raise HTTPException(409, "This link was just used. Sign in with your password.")
    accounts.set_password(u["id"], saved)
    accounts.right(u["login"], "")
    accounts.note(u, "Chose a password")
    if u["totp"]:  # a password link alone must not get past the codes
        return {"ok": True, "sign_in": True}
    return _let_in(response, u["id"])


async def _prove(password, request):
    """Asks for the password again before anything about signing in is changed."""
    me = here.user.get()
    if accounts.wait(me["login"], address(request)):
        raise HTTPException(429, "Too many wrong tries. Wait a few minutes.")
    accounts.wrong(me["login"], address(request))
    if not await accounts.matches(password, accounts.one("SELECT password FROM users WHERE id = ?", me["id"])["password"]):
        raise HTTPException(403, "The current password is not right.")
    accounts.right(me["login"], address(request))
    return me


class Change(BaseModel):
    current: str = Field(max_length=200)
    password: str = Field(max_length=200)


@api.put("/me/password")
async def change_password(body: Change, request: Request, response: Response):
    me = await _prove(body.current, request)
    if bad := accounts.weak(body.password, me["login"], me["name"]):
        raise HTTPException(422, bad)
    accounts.set_password(me["id"], await accounts.new_password(body.password))  # also signs out every other computer
    accounts.note(me, "Changed their password")
    return _let_in(response, me["id"])


class Second(BaseModel):
    password: str = Field(max_length=200)
    secret: str = Field("", pattern=r"^[A-Z2-7]{32}$|^$")
    code: str = Field("", max_length=12)


@api.post("/me/second")
async def new_second():
    """Shown once, to be scanned with an authenticator app. Nothing changes until a code from the app comes back."""
    me, secret = here.user.get(), accounts.new_secret()
    return {"secret": secret, "qr": india.qr(f"otpauth://totp/BolRx:{india.quote(me['login'])}?secret={secret}&issuer=BolRx")}


@api.put("/me/second")
async def set_second(body: Second, request: Request):
    me = await _prove(body.password, request)
    if me["second"]:
        raise HTTPException(409, "Sign-in codes are already on. Turn them off first.")
    step = accounts.code_step(body.secret, body.code) if body.secret else 0
    if not step:
        raise HTTPException(422, "This code is not right. Use the newest code in the app, and check that the phone's clock is right.")
    accounts.set_second(me["id"], body.secret, step)
    accounts.note(me, "Turned on sign-in codes")
    return {"ok": True}


@api.post("/me/second/off")
async def drop_second(body: Second, request: Request):
    me = await _prove(body.password, request)
    accounts.set_second(me["id"], "")
    accounts.note(me, "Turned off sign-in codes")
    return {"ok": True}


# ---------- Staff (owner only) ----------

class StaffIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    login: str = Field(min_length=3, max_length=120, pattern=r"^\s*[^\s]+\s*$")
    role: Literal["owner", "doctor", "reception"]
    doctor_id: str = Field("", max_length=40)


class StaffPatch(BaseModel):
    active: bool | None = None
    role: Literal["owner", "doctor", "reception"] | None = None


def _staff():
    return accounts.rows("""SELECT id, login, name, role, doctor_id, active, password != '' AS joined, totp != '' AS second, (SELECT MAX(at) FROM log WHERE user_id = users.id AND what = 'Signed in') AS last
        FROM users WHERE clinic_id = ? ORDER BY active DESC, created_at""", here.me("clinic_id"))


def _person(uid):
    u = accounts.one("SELECT * FROM users WHERE id = ? AND clinic_id = ?", uid, here.me("clinic_id"))
    if not u:
        raise HTTPException(404, "This person was not found.")
    return u


@api.get("/staff")
async def staff():
    return _staff()


def _doctor_for(name, doctor_id):
    """Doctors need a line in the doctors' list, which is what prints on their prescriptions."""
    if doctor_id:
        if not any(d["id"] == doctor_id for d in db.doctors()):
            raise HTTPException(404, "This doctor was not found.")
        if accounts.one("SELECT 1 AS x FROM users WHERE clinic_id = ? AND doctor_id = ? AND active = 1", here.me("clinic_id"), doctor_id):
            raise HTTPException(409, "This doctor already has a sign-in. A second one would open their patients to someone else.")
        return doctor_id
    did = db.new_id()
    db.insert("doctors", id=did, name=name.strip(), created_at=db.now())
    return did


@api.post("/staff")
async def add_staff(body: StaffIn):
    if accounts.one("SELECT 1 AS x FROM users WHERE login = ?", body.login.strip().lower()):
        raise HTTPException(409, "Someone already signs in with this name. Use their email or mobile number.")
    if len(_staff()) >= 100:
        raise HTTPException(409, "This clinic already has 100 people. Contact BolRx support.")
    doctor = _doctor_for(body.name, body.doctor_id) if body.role == "doctor" else ""
    try:
        uid = accounts.add_user(here.me("clinic_id"), body.login, body.name, body.role, doctor)
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Someone already signs in with this name. Use their email or mobile number.")
    accounts.note(here.user.get(), "Invited", f"{body.name} as {body.role}")
    return {"token": accounts.new_link(uid), "staff": _staff(), "doctors": db.doctors()}


@api.patch("/staff/{uid}")
async def edit_staff(uid: str, body: StaffPatch):
    u = _person(uid)
    if uid == here.me("id"):
        raise HTTPException(409, "You cannot change your own access. Ask another owner.")
    if body.role and body.role != u["role"]:
        doctor = u["doctor_id"] or (_doctor_for(u["name"], "") if body.role == "doctor" else "")
        accounts.run("UPDATE users SET role = ?, doctor_id = ? WHERE id = ?", body.role, doctor, uid)
        accounts.note(here.user.get(), "Changed access", f"{u['name']}: {body.role}")
    if body.active and not u["active"] and u["doctor_id"]:
        _doctor_for(u["name"], u["doctor_id"])  # refused if someone else works under this doctor's name now
    if body.active is not None:
        accounts.run("UPDATE users SET active = ? WHERE id = ?", int(body.active), uid)
        accounts.note(here.user.get(), "Gave access back" if body.active else "Removed access", u["name"])
    if body.active is False:
        accounts.sign_out_everywhere(uid)
        accounts.run("DELETE FROM links WHERE user_id = ?", uid)
    return {"staff": _staff(), "doctors": db.doctors()}


@api.post("/staff/{uid}/link")
async def staff_link(uid: str):
    u = _person(uid)
    if not u["active"]:
        raise HTTPException(409, "Give this person access again first.")
    accounts.note(here.user.get(), "Made a password link", u["name"])
    return {"token": accounts.new_link(uid)}


@api.get("/log")
async def log(before: int = 0):
    return accounts.recent(here.me("clinic_id"), before)
