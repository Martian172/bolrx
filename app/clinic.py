"""The clinic side: doctors, patients, queue, prescription pad, records, payments, analytics and ward."""
import asyncio
import json
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from . import accounts, ai, assessments, brands, config, db, here, hindi, india, medical, pad, pipeline, upkeep
from .common import RECORD_LIMIT, apply_to_visit, body_of, my_patient, need, own, patient_or_404
from .templates import BOTH

api = APIRouter(prefix="/api")
DAY = r"^\d{4}-\d\d-\d\d$"


# ---------- Doctors ----------

class DoctorIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    qualification: str = Field("", max_length=200)
    speciality: str = Field("", max_length=120)
    reg_no: str = Field("", max_length=60)
    signature: str | None = Field(None, max_length=1_500_000, pattern=r"^data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=]*$|^$")  # left as it is when not sent


def _own_or_owner(did=""):
    if here.me("role") == "doctor" and did != here.me("doctor_id"):
        raise HTTPException(403, "Only the clinic owner can change this.")


@api.post("/doctors")
async def add_doctor(body: DoctorIn):
    _own_or_owner()
    db.insert("doctors", id=db.new_id(), created_at=db.now(), **body.model_dump(exclude_none=True))
    return db.doctors()


@api.put("/doctors/{did}")
async def edit_doctor(did: str, body: DoctorIn):
    _own_or_owner(did)
    need(db.get("doctors", did), "This doctor")
    db.update("doctors", did, **body.model_dump(exclude_none=True))
    return db.doctors()


@api.delete("/doctors/{did}")
async def remove_doctor(did: str):
    _own_or_owner()
    if len(db.doctors()) < 2:
        raise HTTPException(409, "The clinic needs at least one doctor.")
    db.update("doctors", did, active=0)  # old prescriptions still need the name
    return db.doctors()


# ---------- A doctor's own prescription pad ----------

PAGE = {"A4": (210, 297), "A5": (148, 210)}  # mm
PAPER_LIMIT = 3 * 1024 * 1024


class PaperIn(BaseModel):
    """The empty part of the pad, in mm from each edge, and what is printed on it."""
    on: bool = True
    size: Literal["A4", "A5"] = "A4"
    top: int = Field(50, ge=0, le=200)
    bottom: int = Field(25, ge=0, le=200)
    left: int = Field(12, ge=0, le=100)
    right: int = Field(12, ge=0, le=100)
    text: int = Field(11, ge=8, le=16)
    design: bool = True  # False when the paper in the printer already has the design on it
    fill: bool = True  # False when the picture has another shape than the page, such as only the top of the pad
    sign: bool = True


@api.put("/doctors/{did}/paper")
async def edit_paper(did: str, body: PaperIn):
    _own_or_owner(did)
    old = need(db.get("doctors", did), "This doctor")["paper"]
    if body.on and not old.get("at"):
        raise HTTPException(409, "Add a picture of your pad first.")
    width, height = PAGE[body.size]
    if width - body.left - body.right < 80 or height - body.top - body.bottom < 60:
        raise HTTPException(422, "The space for writing is too small. Make the edges smaller.")
    db.update("doctors", did, paper={"at": old.get("at", 0), **body.model_dump()})
    return db.doctors()


@api.post("/doctors/{did}/paper/picture")
async def add_paper(did: str, request: Request):
    _own_or_owner(did)
    d = need(db.get("doctors", did), "This doctor")
    data = await body_of(request, PAPER_LIMIT, "This picture")
    mime = _kind(data)
    if not (mime or "").startswith("image/"):
        raise HTTPException(415, "Use a picture of your pad (JPG, PNG or WebP).")
    db.run("INSERT OR REPLACE INTO papers VALUES (?, ?, ?)", did, mime, data)
    db.update("doctors", did, paper={**PaperIn(on=False).model_dump(), **d["paper"], "at": db.now()})
    return db.doctors()


@api.get("/doctors/{did}/paper/picture")
async def paper_picture(did: str):
    p = need(db.one("SELECT mime, data FROM papers WHERE doctor_id = ?", did), "This picture")
    return Response(p["data"], media_type=p["mime"], headers={"Content-Disposition": "inline"})


@api.delete("/doctors/{did}/paper")
async def remove_paper(did: str):
    _own_or_owner(did)
    need(db.get("doctors", did), "This doctor")
    db.run("DELETE FROM papers WHERE doctor_id = ?", did)
    db.update("doctors", did, paper={})
    return db.doctors()


# ---------- Colleagues. Doctors of one clinic do not see each other's patients unless one of these is used. ----------

class ToDoctor(BaseModel):
    doctor_id: str = Field(max_length=40)


def _give(pid, giver, taker):
    """The colleague can read what the giver wrote about this patient, and starts with a copy of the medical history."""
    db.open_file(pid, taker)
    db.run("INSERT OR IGNORE INTO shares VALUES (?, ?, ?, ?)", pid, giver, taker, db.now())
    history = lambda who: (db.one("SELECT history FROM doctor_files WHERE patient_id = ? AND doctor_id = ?", pid, who) or {"history": {}})["history"]
    common = {"allergies": db.get("patients", pid)["history"].get("allergies") or []}
    db.save_history(pid, pad.merge_history({**history(taker), **common}, history(giver))[0], doctor=taker)


def _colleague(did, giver):
    if did == giver or not any(d["id"] == did for d in db.doctors()):
        raise HTTPException(404, "Choose another doctor of this clinic.")
    return did


@api.post("/patients/{pid}/share")
async def share_patient(pid: str, body: ToDoctor):
    if not here.scope():
        raise HTTPException(409, "On this computer everyone already sees every patient.")
    _give(pid, here.scope(), _colleague(body.doctor_id, here.scope()))
    return {"ok": True}


@api.delete("/patients/{pid}/share/{did}")
async def stop_sharing(pid: str, did: str):
    db.run("DELETE FROM shares WHERE patient_id = ? AND from_doctor = ? AND to_doctor = ?", pid, here.scope() or "", did)
    return {"ok": True}


@api.post("/doctors/{did}/handover")
async def hand_over(did: str, body: ToDoctor):
    """When a doctor has left, the owner gives their patients to a colleague. Refused while the doctor can still sign in."""
    if here.me("role") != "owner":
        raise HTTPException(403, "Only the clinic owner can do this.")
    d = need(db.get("doctors", did), "This doctor")
    if accounts.one("SELECT 1 AS x FROM users WHERE clinic_id = ? AND doctor_id = ? AND active = 1", here.me("clinic_id"), did):
        raise HTTPException(409, f"{d['name']} can still sign in. They can share patients themselves, or you can remove their access first.")
    taker = _colleague(body.doctor_id, did)
    patients = db.rows("SELECT patient_id FROM doctor_files WHERE doctor_id = ?", did)
    for p in patients:
        _give(p["patient_id"], did, taker)
    accounts.note(here.user.get(), "Gave a doctor's patients to a colleague", f"{d['name']} to {db.get('doctors', taker)['name']}, {len(patients)} patients")
    return {"patients": len(patients)}


# ---------- Patients ----------

class PatientIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    age: str = Field("", max_length=20)
    dob: str = Field("", max_length=10)
    sex: str = Field("", max_length=20)
    phone: str = Field("", max_length=20)
    address: str = Field("", max_length=300)
    blood: str = Field("", max_length=5)
    abha: str = Field("", max_length=20)

    def ready(self):
        out = {k: v.strip() for k, v in self.model_dump().items()}
        if out["dob"]:
            try:
                born, now = date.fromisoformat(out["dob"]), date.today()
            except ValueError:
                raise HTTPException(422, "The date of birth is not a valid date.")
            months = (now.year - born.year) * 12 + now.month - born.month - (now.day < born.day)
            if months < 0:
                raise HTTPException(422, "The date of birth is in the future.")
            out["age"] = str(months // 12) if months >= 24 else f"{months} months"
        digits = re.sub(r"[\s-]", "", out["abha"])
        if digits and not re.fullmatch(r"\d{14}", digits):
            raise HTTPException(422, "An ABHA number has 14 digits.")
        out["abha"] = "-".join([digits[:2], digits[2:6], digits[6:10], digits[10:]]) if digits else ""
        return out


def _for_desk(x):
    """What reception, and an owner looking at a colleague's patient, see: allergies and vitals, but not what the doctor wrote."""
    x = dict(x)
    if "history" in x:
        x["history"] = {"allergies": x["history"].get("allergies") or []}
    if "pad" in x:
        x["pad"] = {"vitals": x["pad"].get("vitals") or {}}
    for k in ("summary", "tr", "canvas", "diet"):
        x.pop(k, None)
    return x


def _front(pid):
    """Reception, or an owner with a patient who is not theirs: names, allergies and fees only."""
    return here.desk() or not db.knows(pid)


def _view(p):
    return {**_for_desk(p), "limited": True} if _front(p["id"]) else p


def _new_patient(body: PatientIn, **more):
    new = body.ready()
    if here.scope() and len(digits := re.sub(r"\D", "", new["phone"])[-10:]) == 10:
        # A colleague's patient: this doctor cannot find them by searching, so without this the clinic would get the same person twice.
        for p in db.rows("SELECT id, phone FROM patients WHERE name = ? COLLATE NOCASE AND phone != ''", new["name"]):
            if re.sub(r"\D", "", p["phone"])[-10:] == digits and not db.knows(p["id"]):
                db.open_file(p["id"], here.scope())
                return db.patient(p["id"])
    pid = db.new_id()
    db.insert("patients", id=pid, code=db.next_code(), created_at=db.now(), **new, **more)
    db.open_file(pid, here.scope())
    return db.patient(pid)


@api.get("/patients")
async def list_patients(search: str = ""):
    everyone = here.scope() is None or here.me("role") == "owner"
    found = db.rows(f"""SELECT p.*, COUNT(v.id) AS visits, MAX(v.day) AS last_visit FROM patients p LEFT JOIN visits v ON v.patient_id = p.id AND v.status = 'done' AND {"1" if everyone else db.mine("v")}
        WHERE {"1" if everyone else "EXISTS (SELECT 1 FROM doctor_files f WHERE f.patient_id = p.id AND f.doctor_id = '" + here.scope() + "')"}
        AND (p.name LIKE ?1 OR p.phone LIKE ?1 OR p.code LIKE ?1) GROUP BY p.id ORDER BY COALESCE(MAX(v.day), '') DESC, p.created_at DESC LIMIT 200""", f"%{search.strip()}%")
    known = {r["patient_id"] for r in db.rows("SELECT patient_id FROM doctor_files WHERE doctor_id = ?", here.scope())} if here.scope() else set()
    return [p if here.scope() is None and not here.desk() or p["id"] in known else {**_for_desk(p), "limited": True} for p in found]


@api.post("/patients")
async def add_patient(body: PatientIn):
    return _view(_new_patient(body))


def _visit_list(pid, everyone=False):
    return db.rows(f"""SELECT v.*, d.name AS doctor FROM visits v LEFT JOIN doctors d ON d.id = v.doctor_id WHERE v.patient_id = ? AND v.status != 'cancelled' AND {"1" if everyone else db.mine("v")}
        ORDER BY v.day DESC, v.created_at DESC""", pid)


@api.get("/patients/{pid}")
async def one_patient(pid: str):
    p = patient_or_404(pid)
    if _front(pid):
        return {**_view(p), "visits": [_for_desk(v) for v in _visit_list(pid, everyone=True)], "sessions": [], "records": [], "assessments": [], "stays": [], "shared": []}
    return {**p, "visits": _visit_list(pid), "sessions": db.session_list(patient=pid), "records": _records(pid), "assessments": _scores(pid),
            "stays": db.rows(f"SELECT * FROM stays s WHERE patient_id = ? AND {db.mine('s')} ORDER BY admitted_at DESC", pid),
            "shared": db.rows("SELECT d.id, d.name FROM shares x JOIN doctors d ON d.id = x.to_doctor WHERE x.patient_id = ? AND x.from_doctor = ?", pid, here.scope() or "")}


def _records(pid):
    return db.rows(f"SELECT * FROM records r WHERE patient_id = ? AND {db.mine('r')} ORDER BY created_at DESC", pid)


def _scores(pid):
    return db.rows(f"SELECT * FROM assessments a WHERE patient_id = ? AND {db.mine('a')} ORDER BY created_at DESC", pid)


class Consent(BaseModel):
    given: bool


@api.post("/patients/{pid}/consent")
async def consent(pid: str, body: Consent):
    """The patient agreed to be recorded. Who asked is in the activity list."""
    db.update("patients", pid, consent=db.now() if body.given else 0)
    return {"consent": db.get("patients", pid)["consent"]}


@api.put("/patients/{pid}")
async def edit_patient(pid: str, body: PatientIn):
    patient_or_404(pid)
    db.update("patients", pid, **body.ready())
    return _view(db.patient(pid))


@api.put("/patients/{pid}/history")
async def edit_history(pid: str, body: dict):
    patient_or_404(pid)
    db.save_history(pid, pad.clean_history(body))
    return db.patient(pid)


@api.delete("/patients/{pid}")
async def delete_patient(pid: str):
    patient_or_404(pid)
    me = here.scope()
    colleagues = me is not None and db.one("SELECT 1 AS x FROM doctor_files WHERE patient_id = ? AND doctor_id != ?", pid, me)
    # When a colleague also treats this patient, only this doctor's own part goes.
    part = lambda t: f"patient_id = ? AND {db.mine(t, shared=False) if colleagues else '1'}"
    for s in db.rows(f"SELECT id FROM sessions WHERE {part('sessions')}", pid):
        pipeline.drop_audio(s["id"])
        db.run("DELETE FROM chat WHERE owner = ?", s["id"])
    for v in db.rows(f"SELECT id FROM visits WHERE {part('visits')}", pid):
        db.run("DELETE FROM chat WHERE owner = ?", v["id"])
    for r in db.rows(f"SELECT id FROM records WHERE {part('records')}", pid):
        (db.files() / r["id"]).unlink(missing_ok=True)
    if not colleagues:
        db.run("DELETE FROM patients WHERE id = ?", pid)
        return {"ok": True}
    for t in ("sessions", "visits", "records", "assessments", "stays"):
        db.run(f"DELETE FROM {t} WHERE {part(t)}", pid)
    db.run("DELETE FROM doctor_files WHERE patient_id = ? AND doctor_id = ?", pid, me)
    db.run("DELETE FROM shares WHERE patient_id = ? AND ? IN (from_doctor, to_doctor)", pid, me)
    return {"ok": True}


@api.post("/patients/{pid}/summary")
async def summary(pid: str):
    p = patient_or_404(pid)
    records = pipeline.patient_context(pid, visits=8)
    if not records:
        raise HTTPException(409, "There is nothing on file to summarise yet.")
    made = {**await ai.summarise(config.keys(), pipeline.patient_line(p), records), "at": db.now()}
    db.save_summary(pid, made)
    return made


# ---------- Records (reports, scans, letters) ----------

def _kind(data):
    for start, mime in [(b"%PDF-", "application/pdf"), (b"\x89PNG", "image/png"), (b"\xff\xd8\xff", "image/jpeg")]:
        if data.startswith(start):
            return mime
    return "image/webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else ""


@api.post("/patients/{pid}/records")
async def add_record(pid: str, request: Request, name: str = "Record", visit: str = ""):
    patient_or_404(pid)
    if visit:
        v = need(db.get("visits", visit), "This visit")
        need(v["patient_id"] == pid and (here.desk() or here.me("role") == "owner" or db.readable("visits", visit, shared=False)), "This visit")
    elif _front(pid):
        raise HTTPException(403, "Add the report to a visit, so that it reaches the right doctor.")
    owner = db.get("visits", visit)["doctor_id"] if visit else db.author(pid)
    data = await body_of(request, RECORD_LIMIT, "This file")
    mime = _kind(data)
    if not mime:
        raise HTTPException(415, "Use a photo (JPG, PNG, WebP) or a PDF.")
    rid = db.new_id()
    (db.files() / rid).write_bytes(data)
    db.insert("records", id=rid, patient_id=pid, visit_id=visit or None, doctor_id=owner or "", name=name[:200], mime=mime, size=len(data), created_at=db.now())
    return {"id": rid} if here.desk() or not db.readable("records", rid) else db.get("records", rid)


@api.get("/records/{rid}/file")
async def record_file(rid: str):
    r = need(db.get("records", rid), "This record")
    path = db.files() / rid
    need(path.exists(), "This file")
    return Response(path.read_bytes(), media_type=r["mime"], headers={"Content-Disposition": "inline"})


@api.post("/records/{rid}/read")
async def read_record(rid: str):
    r = need(db.get("records", rid), "This record")
    got = await ai.read_record(config.keys(), r["mime"], (db.files() / rid).read_bytes())
    db.update("records", rid, summary=got)
    return db.get("records", rid)


@api.delete("/records/{rid}")
async def delete_record(rid: str):
    (db.files() / need(db.get("records", rid), "This record")["id"]).unlink(missing_ok=True)
    db.run("DELETE FROM records WHERE id = ?", rid)
    return {"ok": True}


# ---------- Scores ----------

class AnswersIn(BaseModel):
    id: str
    picks: list[int]
    visit_id: str = ""


@api.post("/patients/{pid}/assessments")
async def add_assessment(pid: str, body: AnswersIn):
    patient_or_404(pid)
    done = assessments.score(body.id, body.picks)
    if not done:
        raise HTTPException(422, "Answer every question first.")
    aid = db.new_id()
    db.insert("assessments", id=aid, patient_id=pid, doctor_id=db.author(pid), visit_id=body.visit_id, name=done[0], result=done[1], alert=done[2], answers=done[3], created_at=db.now())
    return db.get("assessments", aid)


@api.delete("/assessments/{aid}")
async def delete_assessment(aid: str):
    db.run("DELETE FROM assessments WHERE id = ?", aid)
    return {"ok": True}


# ---------- Queue and visits ----------

class VisitIn(BaseModel):
    patient_id: str = ""
    patient: PatientIn | None = None
    doctor_id: str = ""
    day: str = Field("", pattern=DAY + "|^$")
    slot: str = Field("", pattern=r"^([01]\d|2[0-3]):[0-5]\d$|^$")
    kind: Literal["walkin", "booked", "followup"] = "walkin"
    service: str = Field("", max_length=120)
    amount: int = Field(0, ge=0, le=10_000_000)
    tags: list[str] = Field([], max_length=20)
    desk_note: str = Field("", max_length=1000)
    status: Literal["booked", "waiting", "ongoing"] = "waiting"


class VisitPatch(BaseModel):
    pad: dict | None = None
    canvas: list | None = Field(None, max_length=3000)
    diet: dict | None = None
    lang: str | None = Field(None, max_length=40)
    status: Literal["booked", "waiting", "ongoing", "done", "cancelled"] | None = None
    no_rx: bool | None = None
    doctor_id: str | None = None
    day: str | None = Field(None, pattern=DAY)
    slot: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$|^$")
    service: str | None = Field(None, max_length=120)
    amount: int | None = Field(None, ge=0, le=10_000_000)
    paid: bool | None = None
    pay_mode: Literal["Cash", "UPI", "Card", "Insurance", "Other"] | None = None
    tags: list[str] | None = Field(None, max_length=20)
    desk_note: str | None = Field(None, max_length=1000)


def _token(day, doctor):
    return db.one("SELECT COALESCE(MAX(token), 0) + 1 AS n FROM visits WHERE day = ? AND doctor_id IS ?", day, doctor)["n"]


def _my_doctor():
    """A doctor's own visits are theirs. For anyone else, the clinic's first doctor."""
    active = [d["id"] for d in db.doctors()]
    return here.me("doctor_id") if here.me("doctor_id") in active else active[0]


def _print_language():
    """A clinic that writes in English prints Hindi below each line, unless the doctor chooses otherwise."""
    written = db.settings()["defaults"]["note_language"]
    return BOTH if written == "English" else written


def new_visit(patient, doctor_id="", day="", status="waiting", **more):
    day, doctor = day or db.today(), doctor_id or _my_doctor()
    vid, now = db.new_id(), db.now()
    here = status != "booked"
    db.insert("visits", id=vid, patient_id=patient["id"], doctor_id=doctor, day=day, status=status, created_at=now, token=_token(day, doctor) if here else 0,
              arrived_at=now if here else None, started_at=now if status == "ongoing" else None, lang=_print_language(), **more)
    db.open_file(patient["id"], doctor)
    return vid


def _others(v):
    """A colleague's visit, seen by the owner: they may run the desk for it, but not read it."""
    return here.scope() is not None and v["doctor_id"] != here.scope()


def queue_rows(where, *args):
    """Doctors get their own visits. The desk and the owner get everyone's, without what other doctors wrote."""
    if here.scope() is not None and here.me("role") != "owner":
        where = f"{db.mine('v', shared=False)} AND {where}"
    found = db.rows(f"""SELECT v.*, p.name, p.code, p.age, p.sex, p.phone, p.abha, p.sample, p.history, d.name AS doctor,
        (SELECT COUNT(*) FROM visits o WHERE o.patient_id = p.id AND o.status = 'done' AND (o.day, o.created_at) < (v.day, v.created_at) AND {"1" if here.me("role") == "owner" else db.mine("o")}) AS earlier,
        (SELECT COUNT(*) FROM records r WHERE r.visit_id = v.id) AS file_count
        FROM visits v JOIN patients p ON p.id = v.patient_id LEFT JOIN doctors d ON d.id = v.doctor_id WHERE {where}""", *args)
    return [_for_desk(v) for v in found] if here.desk() else [{**_for_desk(v), "other": True} if _others(v) else v for v in found]


@api.get("/queue")
async def queue(day: str = ""):
    day = day or db.today()
    visits = queue_rows("v.day = ? AND v.status != 'cancelled' ORDER BY v.token = 0, v.token, v.slot, v.created_at", day)
    here = {v["patient_id"] for v in visits}
    due = [v for v in queue_rows("v.status = 'done' AND json_extract(v.pad, '$.followup.date') = ? ORDER BY p.name", day) if v["patient_id"] not in here]
    return {"day": day, "visits": visits, "due": due}


@api.get("/calendar")
async def calendar(start: str, end: str):
    return queue_rows("v.day BETWEEN ? AND ? AND v.status != 'cancelled' ORDER BY v.day, v.slot = '', v.slot, v.token", start, end)


@api.post("/visits")
async def add_visit(body: VisitIn):
    if body.doctor_id:
        need(db.get("doctors", body.doctor_id), "This doctor")
    if here.desk() and body.status == "ongoing":
        raise HTTPException(403, "Only a doctor can start the visit.")
    if not body.patient_id and not body.patient:
        raise HTTPException(422, "Choose a patient, or enter a name.")
    patient = (patient_or_404 if here.me("role") == "owner" else my_patient)(body.patient_id) if body.patient_id else _new_patient(body.patient)
    doctor = body.doctor_id or _my_doctor()
    if body.status == "ongoing" and here.scope() is not None and doctor != here.scope():
        raise HTTPException(403, "Only that doctor can start the visit.")
    day = body.day or db.today()
    status = "booked" if day > db.today() else body.status
    if db.one("SELECT 1 AS x FROM visits WHERE patient_id = ? AND day = ? AND doctor_id IS ? AND status IN ('booked', 'waiting', 'ongoing')", patient["id"], day, doctor):
        raise HTTPException(409, f"{patient['name']} is already in the list for this day.")
    if body.slot and db.one("SELECT 1 AS x FROM visits WHERE doctor_id IS ? AND day = ? AND slot = ? AND status IN ('booked', 'waiting', 'ongoing')",
                            doctor, day, body.slot):
        raise HTTPException(409, f"{body.slot} is already taken. Choose another time.")
    vid = new_visit(patient, doctor, day, status, slot=body.slot, kind=body.kind, service=body.service, amount=body.amount, tags=body.tags, desk_note=body.desk_note)
    return {**_for_desk(db.get("visits", vid)), "patient": _for_desk(patient)} if here.desk() or _others({"doctor_id": doctor}) else one(vid)


def one(vid):
    v = need(db.get("visits", vid), "This visit")
    p = db.patient(v["patient_id"])
    v["pad"] = pad.clean(v["pad"])
    p["history"] = pad.clean_history(p["history"])
    return {**v, "patient": p, "doctor": db.get("doctors", v["doctor_id"]) if v["doctor_id"] else None, "past": [x for x in _visit_list(p["id"]) if x["id"] != vid and x["status"] == "done"],
            "sessions": db.session_list(visit=vid), "records": _records(p["id"]), "assessments": _scores(p["id"]),
            "chat": db.chat(vid), "shared": _others(v), **_checks(v["pad"], p)}


def _checks(filled, p):
    return {"warnings": medical.safety(filled["meds"], p["history"], p["age"]) + india.must_report(filled["diagnosis"]), "generics": india.generics(filled["meds"])}


@api.get("/visits/{vid}")
async def one_visit(vid: str):
    return one(vid)


def _remember(v):
    """Rows the doctor really prescribed come first in later suggestions."""
    for part in pad.ROWS:
        for row in pad.clean(v["pad"])[part]:
            row = {k: x for k, x in row.items() if k in pad.ROWS[part]}
            if part in ("symptoms", "exam", "diagnosis"):
                row = {"name": row["name"], "code": row.get("code", "")}
            db.run("INSERT INTO used (kind, name, row, at) VALUES (?, ?, ?, ?) ON CONFLICT(kind, name) DO UPDATE SET times = times + 1, row = excluded.row, at = excluded.at",
                   part, row["name"], json.dumps(row, ensure_ascii=False), db.now())


MONEY = {"amount", "paid", "pay_mode"}
DESK_MAY = MONEY | {"pad", "status", "no_rx", "doctor_id", "day", "slot", "service", "tags", "desk_note"}


def _check_desk(v, new):
    """Reception adds vitals and runs the list. They never write a prescription, and a finished visit is closed to them except for payment."""
    allowed = MONEY if v["status"] == "done" and not v["no_rx"] else DESK_MAY
    if set(new) - allowed or set(new.get("pad") or {}) - {"vitals"} or new.get("status") == "ongoing" or (new.get("status") == "done" and not new.get("no_rx")):
        raise HTTPException(403, "Only a doctor can do this.")


@api.get("/visits/{vid}/pad")
async def visit_pad(vid: str):
    """What is on the pad now, so that two computers with the same visit open stay together."""
    v = need(db.get("visits", vid), "This visit")
    return {"pad": pad.clean(v["pad"]), "status": v["status"]}


@api.patch("/visits/{vid}")
async def patch_visit(vid: str, body: VisitPatch):
    v = need(db.get("visits", vid), "This visit")
    new = body.model_dump(exclude_unset=True)
    front = here.desk() or _others(v)
    if front:
        _check_desk(v, new)
    if "doctor_id" in new and new["doctor_id"] != v["doctor_id"]:
        if not any(d["id"] == new["doctor_id"] for d in db.doctors()):
            raise HTTPException(404, "This doctor was not found.")
        if db.one("SELECT 1 AS x FROM sessions WHERE visit_id = ?", vid) or v["status"] == "done":
            raise HTTPException(409, "This visit has already been written. Book a new visit with the other doctor.")
        db.open_file(v["patient_id"], new["doctor_id"])
        db.run("UPDATE records SET doctor_id = ? WHERE visit_id = ?", new["doctor_id"], vid)
        if "token" not in new and v["token"]:
            new["token"] = _token(new.get("day") or v["day"], new["doctor_id"])
    if "pad" in new:  # only the parts that were sent change, so reception and the doctor can work on one visit together
        sent = new["pad"] or {}
        new["pad"] = pad.clean({**v["pad"], **sent, "vitals": {**(v["pad"].get("vitals") or {}), **(sent.get("vitals") or {})}})
    for k in ("paid", "no_rx"):
        if k in new:
            new[k] = int(new[k])
    status, now = new.get("status"), db.now()
    if status in ("waiting", "ongoing") and not v["token"]:
        new["token"] = _token(new.get("day", v["day"]), new.get("doctor_id", v["doctor_id"]))
        new["arrived_at"] = now
    if status == "ongoing" and not v["started_at"]:
        new["started_at"] = now
    if status == "ongoing":
        new["ended_at"], new["no_rx"] = None, 0
    if status == "done" and v["status"] != "done":
        new["ended_at"], new["started_at"] = now, v["started_at"] or now
        if not new.get("no_rx"):
            _remember({**v, **new})
    db.update("visits", vid, **new)
    if front:
        return {"ok": True}
    p, filled = db.patient(v["patient_id"]), pad.clean(db.get("visits", vid)["pad"])
    p["history"] = pad.clean_history(p["history"])
    return {"ok": True, "pad": filled, **_checks(filled, p)}


@api.delete("/visits/{vid}")
async def delete_visit(vid: str):
    need(db.get("visits", vid), "This visit")
    db.run("DELETE FROM chat WHERE owner = ?", vid)
    db.run("DELETE FROM visits WHERE id = ?", vid)
    return {"ok": True}


class AddIn(BaseModel):
    pad: dict | None = None
    history: dict | None = None
    note_id: str = ""


@api.post("/visits/{vid}/add")
async def add_to_pad(vid: str, body: AddIn):
    v = need(db.get("visits", vid), "This visit")
    new = need(db.get("notes", body.note_id), "This note") if body.note_id else body.model_dump()
    if body.note_id:
        own("sessions", new["session_id"], "This note")
        new = new["pad"]
    done, now = apply_to_visit(v, new["pad"], new["history"]), one(vid)
    return {**done, "warnings": now["warnings"], "generics": now["generics"]}


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@api.post("/visits/{vid}/fill")
async def fill(vid: str, body: TextIn):
    v = need(db.get("visits", vid), "This visit")
    raw = await ai.fill(config.keys(), body.text, v["lang"] if v["lang"] in ("", "English") else "English")
    got, history = pad.from_ai(raw, body.text)
    got["followup"].pop("unsure", None)
    return {"pad": got, "history": history}


@api.post("/visits/{vid}/ask")
async def ask(vid: str, body: TextIn):
    v = one(vid)
    r = await ai.ask_pad(config.keys(), v["pad"], pipeline.patient_line(v["patient"]), pipeline.patient_context(v["patient_id"], vid), v["chat"][-8:], body.text)
    add, history = pad.from_ai(r["add"], "")
    add["followup"].pop("unsure", None)
    for part in pad.ROWS:
        for row in add[part]:
            row.pop("unsure", None)  # the doctor asked for these, so there is no recording to compare with
    on_pad = {(part, x["name"].lower()) for part in pad.ROWS for x in v["pad"][part]}
    remove = [x for x in r.get("remove") or [] if (x["part"], x["name"].lower()) in on_pad]
    db.insert("chat", owner=vid, role="Doctor", text=body.text)
    db.insert("chat", owner=vid, role="Assistant", text=r["reply"])
    changes = not pad.empty(add) or bool(remove) or any(history[k] for k in pad.HISTORY)
    return {"reply": r["reply"], "add": add if changes else None, "history": history, "remove": remove}


class LanguageIn(BaseModel):
    language: str = Field(min_length=2, max_length=40)
    texts: list[str] = Field(max_length=200)


@api.post("/visits/{vid}/translate")
async def translate(vid: str, body: LanguageIn):
    v = need(db.get("visits", vid), "This visit")
    known = v["tr"].get(body.language, {})
    todo = [t for t in dict.fromkeys(x.strip() for x in body.texts) if t and t not in known]
    if todo:
        fixed = {t: h for t in todo if (h := hindi.line(t))} if body.language == "Hindi" else {}
        rest, made = [t for t in todo if t not in fixed], {}
        if rest:
            try:  # with fixed lines in hand, a slow or busy AI must not hold up the print
                made = await asyncio.wait_for(ai.translate(config.keys(), rest, body.language), 20 if fixed else None)
            except (ai.AiError, TimeoutError):
                if not fixed:
                    raise
        known = {**known, **fixed, **made}
        db.update("visits", vid, tr={**v["tr"], body.language: known})
    if not (v["lang"] == BOTH and body.language == "Hindi"):
        db.update("visits", vid, lang=body.language)
    return known


class WishIn(BaseModel):
    text: str = Field("", max_length=1000)


@api.post("/visits/{vid}/diet")
async def diet(vid: str, body: WishIn):
    v = one(vid)
    records = "\n".join([pad.text(v["pad"]), pipeline.patient_context(v["patient_id"], vid, 2)])
    made = await ai.diet(config.keys(), pipeline.patient_line(v["patient"]), records.strip(), body.text, "English" if v["lang"] == BOTH else v["lang"])
    db.update("visits", vid, diet=made)
    return made


# ---------- Suggestions and saved sets ----------

@api.get("/suggest")
async def suggest(kind: str, q: str = "", limit: int = 12):
    q, out, seen = q.strip().lower(), [], set()
    table = medical.LISTS.get(kind, [])

    def add(row, mine):
        if row["name"].lower() not in seen and len(out) < limit:
            seen.add(row["name"].lower())
            out.append({**row, "mine": mine})

    own = "meds" if kind == "medications" else kind
    for r in db.rows("SELECT name, row FROM used WHERE kind = ? AND (name LIKE ? OR name LIKE ?) ORDER BY times DESC, at DESC LIMIT ?", own, f"{q}%", f"% {q}%", limit):
        add({**r["row"], "name": r["name"]}, True)
    words = lambda name: re.split(r"[\s(+/-]+", name.lower())
    hits = [n for n in table if not q or n.lower().startswith(q) or any(w.startswith(q) for w in words(n))] or [n for n in table if q in n.lower()]
    for n in sorted(hits, key=lambda n: not (n.lower().startswith(q) or medical.generic(n).startswith(q))) if q else hits:
        add({"name": n, "code": table[n]} if isinstance(table, dict) else {"name": n}, False)
    if q and own == "meds":  # brands, with what is inside
        for n in brands.NAMES:
            if brands.key(n).startswith(brands.key(q)):
                add({"name": n, "what": " + ".join(brands.CONTAINS[brands.key(n)])}, False)
    return out


class SetIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    pad: dict


def _sets():
    return db.rows("SELECT * FROM sets ORDER BY name")


@api.get("/sets")
async def sets():
    return _sets()


@api.post("/sets")
async def add_set(body: SetIn):
    keep = pad.clean(body.pad)
    keep["vitals"], keep["followup"], keep["private"] = {}, {"note": keep["followup"]["note"]}, ""
    if pad.empty(keep):
        raise HTTPException(422, "The pad is empty, so there is nothing to save.")
    db.run("DELETE FROM sets WHERE name = ?", body.name.strip())
    db.insert("sets", id=db.new_id(), name=body.name.strip(), pad=pad.clean(keep), created_at=db.now())
    return _sets()


@api.delete("/sets/{sid}")
async def delete_set(sid: str):
    db.run("DELETE FROM sets WHERE id = ?", sid)
    return _sets()


# ---------- Payments and analytics. Example patients are never counted. ----------

@api.get("/upi")
async def upi(amount: int = Query(gt=0, le=1_000_000), about: str = Query("", max_length=60)):
    """A UPI QR code for this exact amount. The money goes straight to the clinic; BolRx never touches it."""
    c = db.settings()["clinic"]
    if not india.is_upi(c["upi"]):
        raise HTTPException(409, "Add the clinic's UPI ID in Settings first.")
    return {"qr": india.upi_qr(c["upi"], c["upi_name"] or c["name"], amount, about), "to": c["upi"]}


@api.get("/payments")
async def payments(start: str, end: str):
    return queue_rows("v.day BETWEEN ? AND ? AND v.status IN ('waiting', 'ongoing', 'done') AND v.amount > 0 ORDER BY v.day DESC, v.created_at DESC", start, end)


@api.get("/analytics")
async def analytics(start: str, end: str, doctor: str = ""):
    everyone = here.scope() is None or here.me("role") == "owner"
    readable = "0" if here.desk() else db.mine("v", shared=False)  # whose diagnoses and medicines may be counted
    visits = db.rows(f"""SELECT v.day, v.amount, v.paid, v.patient_id, v.arrived_at, v.started_at, v.ended_at, CASE WHEN {readable} THEN v.pad ELSE '{{}}' END AS pad,
        EXISTS (SELECT 1 FROM visits o WHERE o.patient_id = v.patient_id AND o.status = 'done' AND (o.day, o.created_at) < (v.day, v.created_at) AND {"1" if everyone else db.mine("o")}) AS earlier
        FROM visits v JOIN patients p ON p.id = v.patient_id AND NOT p.sample
        WHERE v.day BETWEEN ? AND ? AND v.status = 'done' AND (? = '' OR v.doctor_id = ?) AND {"1" if everyone else db.mine("v", shared=False)}""", start, end, doctor, doctor)
    days, first, last = defaultdict(lambda: {"visits": 0, "income": 0}), date.fromisoformat(start), date.fromisoformat(end)
    count = {k: Counter() for k in ("diagnosis", "meds", "symptoms", "tests")}
    for v in visits:
        days[v["day"]]["visits"] += 1
        days[v["day"]]["income"] += v["amount"] if v["paid"] else 0
        for k, c in count.items():  # pads are cleaned when saved, and doing it again made a whole year slow
            c.update({x["name"] for x in v["pad"].get(k) or [] if x.get("name") and not x.get("absent")})
    waits = [(v["started_at"] - v["arrived_at"]) / 60_000 for v in visits if v["started_at"] and v["arrived_at"] and v["day"] >= "2000"]
    lengths = [(v["ended_at"] - v["started_at"]) / 60_000 for v in visits if v["ended_at"] and v["started_at"]]
    middle = lambda xs: round(sorted(xs)[len(xs) // 2]) if xs else None
    return {
        "days": [{"day": (d := (first + timedelta(i)).isoformat()), **days[d]} for i in range(min((last - first).days, 400) + 1)],
        "visits": len(visits), "patients": len({v["patient_id"] for v in visits}), "new": sum(1 for v in visits if not v["earlier"]),
        "income": sum(v["amount"] for v in visits if v["paid"]), "due": sum(v["amount"] for v in visits if not v["paid"]),
        "wait": middle(waits), "length": middle(lengths), "top": {k: c.most_common(8) for k, c in count.items()},
    }


# ---------- Ward (in-patients) ----------

class StayIn(BaseModel):
    patient_id: str = ""
    patient: PatientIn | None = None
    doctor_id: str = ""
    ward: str = Field("", max_length=80)
    bed: str = Field("", max_length=40)
    reason: str = Field("", max_length=2000)


class StayPatch(BaseModel):
    ward: str | None = Field(None, max_length=80)
    bed: str | None = Field(None, max_length=40)
    reason: str | None = Field(None, max_length=2000)
    rounds: list[dict] | None = Field(None, max_length=1000)
    sections: list[dict] | None = Field(None, max_length=30)
    discharged: bool | None = None


def _stays(where="1", *args):
    where = f"{db.mine('s')} AND {where}"
    return db.rows(f"""SELECT s.*, p.name, p.code, p.age, p.sex, p.phone, p.history, d.name AS doctor FROM stays s JOIN patients p ON p.id = s.patient_id
        LEFT JOIN doctors d ON d.id = s.doctor_id WHERE {where} ORDER BY s.discharged_at IS NOT NULL, s.admitted_at DESC""", *args)


@api.get("/stays")
async def stays():
    return _stays()


@api.get("/stays/{sid}")
async def one_stay(sid: str):
    s = need(next(iter(_stays("s.id = ?", sid)), None), "This admission")
    return {**s, "history": db.patient(s["patient_id"])["history"]}


def _bed_free(ward, bed, but=""):
    if bed and db.one("SELECT 1 AS x FROM stays WHERE ward = ? AND bed = ? AND id != ? AND discharged_at IS NULL", ward, bed, but):
        raise HTTPException(409, f"Bed {bed} is already in use.")


def _not_in_ward(p, but=""):
    if db.one("SELECT 1 AS x FROM stays WHERE patient_id = ? AND id != ? AND discharged_at IS NULL", p["id"], but):
        raise HTTPException(409, f"{p['name']} is already admitted.")


@api.post("/stays")
async def admit(body: StayIn):
    if not body.patient_id and not body.patient:
        raise HTTPException(422, "Choose a patient, or enter a name.")
    if body.doctor_id:
        need(db.get("doctors", body.doctor_id), "This doctor")
    _bed_free(body.ward, body.bed)
    p = my_patient(body.patient_id) if body.patient_id else _new_patient(body.patient)
    _not_in_ward(p)
    sid = db.new_id()
    db.insert("stays", id=sid, patient_id=p["id"], doctor_id=here.scope() or body.doctor_id or db.doctors()[0]["id"], ward=body.ward, bed=body.bed, reason=body.reason, admitted_at=db.now())
    return await one_stay(sid)


@api.patch("/stays/{sid}")
async def patch_stay(sid: str, body: StayPatch):
    s = await one_stay(sid)
    new = body.model_dump(exclude_none=True)
    if not new.get("discharged", bool(s["discharged_at"])) and {"ward", "bed", "discharged"} & set(new):
        _bed_free(new.get("ward", s["ward"]), new.get("bed", s["bed"]), sid)
        _not_in_ward({"id": s["patient_id"], "name": s["name"]}, sid)
    if "discharged" in new:
        new["discharged_at"] = db.now() if new.pop("discharged") else None
    db.update("stays", sid, **new)
    return await one_stay(sid)


@api.delete("/stays/{sid}")
async def delete_stay(sid: str):
    db.run("DELETE FROM stays WHERE id = ?", sid)
    return {"ok": True}


@api.post("/stays/{sid}/summary")
async def discharge_summary(sid: str):
    s = await one_stay(sid)
    if not s["rounds"] and not s["reason"]:
        raise HTTPException(409, "Add the reason for admission or a ward note first.")
    notes = [f"Admitted: {pipeline._day(s['admitted_at'])}. Reason: {s['reason']}", pad.history_text(s["history"])]
    notes += [f"{pipeline._day(r.get('at', s['admitted_at']))}: {r.get('text', '')} {r.get('vitals', '')}" for r in reversed(s["rounds"])]
    sections, checks = await ai.discharge(config.keys(), pipeline.patient_line(s), "\n".join(n for n in notes if n))
    db.update("stays", sid, sections=sections)
    return {**await one_stay(sid), "checks": checks}


# ---------- Backup ----------

@api.get("/backup")
async def backup():
    """Everything except the recordings, as one zip."""
    path = await asyncio.to_thread(upkeep.pack, db.folder())
    return FileResponse(path, media_type="application/zip", filename=f"bolrx-backup-{db.today()}.zip", background=BackgroundTask(path.unlink, missing_ok=True))
