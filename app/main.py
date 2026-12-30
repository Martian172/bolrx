"""BolRx: an AI scribe, prescription pad and clinic desk. Runs on the doctor's own computer, or online for many clinics."""
import asyncio
import logging
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import accounts, ai, assessments, clinic, config, db, here, india, lock, online, pad, pipeline, scribe, upkeep
from .common import apart
from .sample import add_examples
from .templates import LANGUAGES


@asynccontextmanager
async def lifespan(_):
    log = logging.getLogger("bolrx")
    if not log.handlers:
        to_file = RotatingFileHandler(config.LOG, maxBytes=500_000, backupCount=1, encoding="utf-8", delay=True)
        to_file.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M"))
        log.addHandler(to_file)
    for store in upkeep.stores():
        db.recover(store.db)
    daily = asyncio.create_task(upkeep.every_day())
    yield
    daily.cancel()
    if pipeline._jobs:  # let notes that are being written finish before an update restarts the server
        await asyncio.wait(pipeline._jobs, timeout=25)


app = FastAPI(title="BolRx", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
OPEN = {"/api/boot", "/api/lock/open"}
BIGGEST = 16 * 1024 * 1024


def _no(status, detail, kind=""):
    return JSONResponse({"detail": detail, "kind": kind}, status)


async def _online(request, call_next):
    """Every request online: who is it, may they do this, and which clinic's records does it get."""
    path, size = request.url.path, request.headers.get("content-length", "")
    user = accounts.who(request.cookies.get(online.COOKIE))
    if size.isdigit() and int(size) > BIGGEST:
        return _no(413, "This is too large.")
    if path.startswith("/api") and (request.method, path) not in online.OPEN:
        if not user:
            return _no(401, "Please sign in.", "locked")
        if path.startswith("/api/lock"):
            return _no(404, "Not used online.")
        mark = here.user.set(user)
        try:
            allowed = online.may(user["role"], request.method, path)
        finally:
            here.user.reset(mark)
        if not allowed:
            return _no(403, "Your account is not allowed to do this. Ask the clinic owner.")
    marks = (here.user.set(user), here.store.set(db.clinic_store(user["clinic_id"]) if user else None))
    try:
        return await call_next(request)
    finally:
        here.user.reset(marks[0]), here.store.reset(marks[1])


class LimitBody:
    """Stops reading a request that does not say its size and turns out to be huge."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        read = 0

        async def counted():
            nonlocal read
            message = await receive()
            read += len(message.get("body", b""))
            return {"type": "http.disconnect"} if read > BIGGEST else message

        await self.app(scope, counted if scope["type"] == "http" else receive, send)


@app.middleware("http")
async def protect(request: Request, call_next):
    path, host = request.url.path, request.headers.get("host", "").rsplit(":", 1)[0].lower()
    if path == "/healthz":  # for the hosting company's check
        accounts.one("SELECT 1 AS x") if config.ONLINE else None
        return JSONResponse({"ok": True})
    # Locally only this computer may talk to the app. In both, only pages served by the app may change anything.
    if host not in (config.HOSTS if config.ONLINE else {"localhost", "127.0.0.1"}):
        response = _no(400, "Wrong address.")
    elif request.method not in ("GET", "HEAD") and request.headers.get("x-bolrx") != "1":
        response = _no(403, "Blocked: this request did not come from the app.")
    elif config.ONLINE:
        response = await _online(request, call_next)
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
        response.headers["Permissions-Policy"] = "microphone=(self), camera=(), geolocation=(), payment=()"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    elif path.startswith("/api") and path not in OPEN and not lock.allowed(request.cookies.get(lock.COOKIE)):
        response = JSONResponse({"detail": "BolRx is locked.", "kind": "locked"}, 401)
    else:
        response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    response.headers["Cache-Control"] = "no-store" if path.startswith("/api") else "no-cache"
    return response


@app.exception_handler(accounts.Busy)
async def busy(_, e):
    return _no(429, "Too many people are signing in at this moment. Try again in a minute.")


@app.exception_handler(ai.AiError)
async def ai_error(_, e: ai.AiError):
    return JSONResponse({"detail": e.public, "kind": "ai"}, 502)


# ---------- Start-up, settings, passcode ----------

@app.get("/api/boot")
async def boot(request: Request):
    if not config.ONLINE and not lock.allowed(request.cookies.get(lock.COOKIE)):
        return {"locked": True, "clinic": db.settings()["clinic"]["name"]}
    me = here.user.get()
    if config.ONLINE and not me:
        return {"online": True, **({"signup": True} if config.signup_code() else {})}
    if here.desk():
        return {"online": True, "me": me, "settings": {**db.settings(), "words": [], "style": ""}, "doctors": [d if here.manager() else {**d, "signature": ""} for d in db.doctors()], "templates": [],
                "languages": [], "vitals": pad.VITALS, "assessments": [], "today": db.today(), "examples": False}
    return {"online": config.ONLINE, "me": me, "locked": False, "passcode": not config.ONLINE and lock.is_set(), "settings": db.settings(), "doctors": db.doctors(), "templates": db.templates(), "languages": LANGUAGES,
            "vitals": pad.VITALS, "assessments": assessments.ASSESSMENTS, "today": db.today(), "examples": bool(db.one("SELECT 1 AS x FROM patients WHERE sample = 1"))}


@app.get("/api/about")
async def about():
    """Where the records are kept, for the backup page."""
    return {"data": "" if config.ONLINE else str(db.folder())}


DOCTORS_TOO = {"words", "library", "conditions", "vitals"}


@app.patch("/api/settings")
async def patch_settings(patch: dict):
    for k, v in patch.items():
        if k in db.DEFAULTS and type(v) is not type(db.DEFAULTS[k]):
            raise HTTPException(422, f"Setting {k} has the wrong type.")
        if k == "clinic" and v.get("upi") and not india.is_upi(v["upi"]):
            raise HTTPException(422, "This is not a UPI ID. It looks like name@bank.")
        if here.me("role") == "doctor" and k not in db.PERSONAL | DOCTORS_TOO:
            raise HTTPException(403, "Only the clinic owner can change this.")
    saved = db.save_settings(patch)
    if "audio_days" in patch:
        pipeline.clean_audio()
    return saved


class Start(BaseModel):
    doctor: clinic.DoctorIn
    clinic: dict = {}
    languages: list[str] = Field([], max_length=2)
    examples: bool = False


@app.post("/api/start")
async def start(body: Start):
    """First-time setup."""
    if db.doctors():
        raise HTTPException(409, "BolRx is already set up.")
    did = db.new_id()
    db.insert("doctors", id=did, created_at=db.now(), **body.doctor.model_dump(exclude={"signature"}))
    if me := here.user.get():
        accounts.run("UPDATE users SET doctor_id = ? WHERE id = ?", did, me["id"])
        db.save_settings({"lock_minutes": 60})
    db.save_settings({"onboarded": True, "clinic": {k: str(v)[:300] for k, v in body.clinic.items() if k in db.DEFAULTS["clinic"]}, "defaults": {"languages": body.languages}})
    if body.examples:
        add_examples()
        if config.ONLINE:
            db.separate(here.store.get().db)
    return {"ok": True}


@app.delete("/api/examples")
async def drop_examples():
    for p in db.rows("SELECT id FROM patients WHERE sample = 1"):
        await clinic.delete_patient(p["id"])
    return {"ok": True}


class Passcode(BaseModel):
    passcode: str = Field("", max_length=64)
    current: str = Field("", max_length=64)


def _check(passcode):
    if lock.wait_seconds():
        raise HTTPException(429, f"Too many wrong tries. Wait {lock.wait_seconds()} seconds.")
    if not lock.matches(passcode):
        raise HTTPException(403, "That passcode is not right.")


def _remember_browser(response):
    response.set_cookie(lock.COOKIE, lock.give(), httponly=True, samesite="strict", max_age=lock.HOURS * 3600)
    return {"ok": True}


@app.post("/api/lock/open")
async def unlock(body: Passcode, response: Response):
    _check(body.passcode)
    return _remember_browser(response)


@app.post("/api/lock/close")
async def close(request: Request):
    lock.close(request.cookies.get(lock.COOKIE))
    return {"ok": True}


@app.put("/api/lock")
async def set_passcode(body: Passcode, response: Response):
    if lock.is_set():
        _check(body.current)
    if body.passcode and len(body.passcode) < 4:
        raise HTTPException(422, "Use at least 4 characters.")
    lock.change(body.passcode)
    return _remember_browser(response) if body.passcode else {"ok": True}


app.add_middleware(LimitBody)
app.include_router(online.api)
for part in (clinic.api, scribe.api):
    app.include_router(part, dependencies=[Depends(apart), Depends(online.track)])
app.mount("/", StaticFiles(directory=config.WEB, html=True), name="web")
