"""The scribe side: recordings, transcripts, notes and note formats."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from . import ai, clinic, config, db, pipeline
from .clinic import PatientIn
from .common import apply_to_visit, body_of, my_patient, need, own

api = APIRouter(prefix="/api")
MAX_CHUNK = 4 * 1024 * 1024


def need_session(sid):
    return need(db.session(sid), "This recording")


class Med(BaseModel):
    name: str = ""
    dose: str = ""
    frequency: str = ""
    timing: str = ""
    duration: str = ""
    notes: str = ""


class Section(BaseModel):
    title: str = Field(max_length=200)
    rx: str = ""
    type: Literal["text", "meds"] = "text"
    content: str = Field("", max_length=50_000)
    meds: list[Med] = []


class Turn(BaseModel):
    speaker: str = Field("", max_length=60)
    text: str = Field(max_length=200_000)


class Options(BaseModel):
    languages: list[str] = Field([], max_length=2)
    note_language: str = "English"
    templates: list[str] = Field(["pad"], min_length=1, max_length=4)
    quality: Literal["best", "fast"] = "best"
    mode: Literal["consultation", "dictation"] = "consultation"


class SessionIn(BaseModel):
    patient_id: str | None = None
    visit_id: str | None = None
    options: Options = Options()


class SessionPatch(BaseModel):
    patient_id: str | None = None
    options: Options | None = None
    context: str | None = Field(None, max_length=20_000)
    linked: list[str] | None = None
    transcript: list[Turn] | None = None
    suggested: None = None
    jotted: str | None = Field(None, max_length=20_000)
    files: list[str] | None = Field(None, max_length=10)
    rating: int | None = Field(None, ge=-1, le=1)


class NotePatch(BaseModel):
    sections: list[Section] | None = None
    checks: list[str] | None = None


class TemplateSection(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    instruction: str = Field("", max_length=1000)
    rx: str = ""
    type: Literal["text", "meds"] = "text"


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    about: str = Field("", max_length=200)
    kind: Literal["sections", "raw"] = "sections"
    instructions: str = Field("", max_length=8000)
    sections: list[TemplateSection] = Field([], max_length=30)
    plain: bool = False


class AskIn(BaseModel):
    note_id: str
    message: str = Field(min_length=1, max_length=4000)


# ---------- Sessions ----------

@api.get("/sessions")
async def list_sessions(search: str = "", patient: str = "", visit: str = ""):
    return db.session_list(search, patient, visit)


@api.post("/sessions")
async def new_session(body: SessionIn):
    pid = body.patient_id or None
    if body.visit_id:
        pid = own("visits", body.visit_id, "This visit")["patient_id"]
    elif pid:
        my_patient(pid)
    sid = db.new_id()
    db.insert("sessions", id=sid, created_at=db.now(), patient_id=pid, visit_id=body.visit_id or None, doctor_id=db.author(pid, body.visit_id), options=body.options.model_dump())
    return db.session(sid)


@api.get("/sessions/{sid}")
async def one_session(sid: str):
    return need_session(sid)


@api.patch("/sessions/{sid}")
async def patch_session(sid: str, body: SessionPatch):
    need_session(sid)
    new = body.model_dump(exclude_unset=True)
    if "patient_id" in new:
        new["patient_id"] = my_patient(new["patient_id"])["id"] if new["patient_id"] else None
        new["visit_id"] = None if new["patient_id"] != db.get("sessions", sid)["patient_id"] else db.get("sessions", sid)["visit_id"]
    for key, table in (("linked", "sessions"), ("files", "records")):  # these are read while the note is written
        if key in new:
            new[key] = [i for i in new[key] or [] if db.readable(table, i)]
    db.update("sessions", sid, **new)
    return db.session(sid)


@api.delete("/sessions/{sid}")
async def delete_session(sid: str):
    db.run("DELETE FROM chat WHERE owner = ?", sid)
    db.run("DELETE FROM sessions WHERE id = ?", sid)
    pipeline.drop_audio(sid)
    return {"ok": True}


@api.post("/sessions/{sid}/audio")
async def add_audio(sid: str, request: Request, seq: int = Query(ge=0, lt=10_000), speech: bool = True, live: bool = True):
    need_session(sid)
    try:
        pipeline.add_chunk(sid, seq, await body_of(request, MAX_CHUNK, "This piece of audio"), speech, live and db.settings()["live_text"])
    except pipeline.BadAudio as e:
        raise HTTPException(422, str(e))
    db.run("UPDATE sessions SET status = 'recording' WHERE id = ? AND status IN ('draft', 'recording')", sid)
    return {"ok": True}


@api.get("/sessions/{sid}/audio")
async def get_audio(sid: str):
    need(need_session(sid)["has_audio"], "The recording")
    return Response(pipeline.full_audio(sid), media_type="audio/wav")


@api.post("/sessions/{sid}/finish")
async def finish(sid: str, again: bool = False):
    s = need_session(sid)
    if s["status"] == "processing":
        return s
    if not s["transcript"] and not s["chunks"]:
        raise HTTPException(409, "There is no recording to write a note from.")
    if again and not s["has_audio"]:
        raise HTTPException(409, "The recording has already been deleted, so it cannot be transcribed again.")
    pipeline.finish(sid, again)
    return db.session(sid)


# ---------- Notes ----------

@api.post("/sessions/{sid}/notes")
async def add_note(sid: str, body: dict):
    s = need_session(sid)
    t = need(db.template(body.get("template_id")), "This note format")
    if not s["transcript"]:
        raise HTTPException(409, "There is no transcript to write a note from yet.")
    nid = db.new_id()
    db.insert("notes", id=nid, session_id=sid, template_id=t["id"], name=t["name"], status="writing", created_at=db.now())
    pipeline.spawn(pipeline.write_note(nid))
    return db.session(sid)


def need_note(nid):
    return need(db.one("SELECT * FROM notes WHERE id = ?", nid), "This note")


@api.post("/notes/{nid}/redo")
async def redo_note(nid: str):
    n = need_note(nid)
    db.update("notes", nid, status="writing", error="")
    pipeline.spawn(pipeline.write_note(nid))
    return db.session(n["session_id"])


@api.patch("/notes/{nid}")
async def patch_note(nid: str, body: NotePatch):
    need_note(nid)
    db.update("notes", nid, **body.model_dump(exclude_none=True))
    return need_note(nid)


@api.delete("/notes/{nid}")
async def delete_note(nid: str):
    db.run("DELETE FROM notes WHERE id = ?", nid)
    return {"ok": True}


@api.post("/sessions/{sid}/ask")
async def ask(sid: str, body: AskIn):
    s = need_session(sid)
    n = need(next((x for x in s["notes"] if x["id"] == body.note_id and not x["pad"]), None), "This note")
    r = await ai.ask(config.keys(), n["sections"], s["transcript"], pipeline.context_for(s), s["chat"][-8:], body.message,
                     s["options"].get("note_language", "English"), s["options"].get("quality", "best"))
    db.insert("chat", owner=sid, role="Doctor", text=body.message)
    db.insert("chat", owner=sid, role="Assistant", text=r["reply"])
    return r


@api.post("/dictate")
async def dictate(request: Request):
    """Turns a short spoken instruction into text for the Ask box."""
    data = await body_of(request, MAX_CHUNK, "This piece of audio")
    try:
        pipeline.read_wav(data)
    except pipeline.BadAudio as e:
        raise HTTPException(422, str(e))
    turns = await ai.transcribe(config.keys(), data, [], db.settings()["words"])
    return {"text": " ".join(x["text"] for x in turns)}


class ToPad(BaseModel):
    patient_id: str = ""
    patient: PatientIn | None = None


@api.post("/sessions/{sid}/pad")
async def to_pad(sid: str, body: ToPad):
    """Puts a finished pad note on the prescription pad, starting a visit today if there is none."""
    s = need_session(sid)
    n = need(next((x for x in s["notes"] if x["pad"]), None), "A finished Rx pad note")
    vid = s["visit_id"]
    if not vid:
        p = my_patient(body.patient_id or s["patient_id"]) if body.patient_id or s["patient_id"] else clinic._new_patient(body.patient) if body.patient else None
        if not p:
            raise HTTPException(422, "Choose the patient first.")
        open_visit = db.one("SELECT id FROM visits v WHERE patient_id = ? AND day = ? AND status IN ('booked', 'waiting', 'ongoing') AND " + db.mine("v", False), p["id"], db.today())
        vid = open_visit["id"] if open_visit else clinic.new_visit(p, status="ongoing")
        db.update("sessions", sid, patient_id=p["id"], visit_id=vid, suggested=None)
    done = apply_to_visit(own("visits", vid, "This visit"), n["pad"]["pad"], n["pad"]["history"])
    return {"visit_id": vid, "added": done["added"]}


# ---------- Note formats ----------

@api.post("/templates")
async def add_template(body: TemplateIn):
    _check_template(body)
    tid = db.new_id()
    db.run("INSERT INTO templates (id, body, created_at) VALUES (?, ?, ?)", tid, body.model_dump_json(), db.now())
    return db.template(tid)


def _check_template(body):
    if body.kind == "raw" and not body.instructions.strip():
        raise HTTPException(422, "Describe the note you want first.")
    if body.kind == "sections" and not body.sections:
        raise HTTPException(422, "Add at least one section.")


@api.put("/templates/{tid}")
async def edit_template(tid: str, body: TemplateIn):
    need(db.template(tid) and db.template(tid).get("mine"), "Your note format")
    _check_template(body)
    db.run("UPDATE templates SET body = ? WHERE id = ?", body.model_dump_json(), tid)
    return db.template(tid)


@api.delete("/templates/{tid}")
async def delete_template(tid: str):
    db.run("DELETE FROM templates WHERE id = ?", tid)
    return {"ok": True}


@api.post("/templates/draft")
async def draft(body: dict):
    text = str(body.get("description", "")).strip()[:4000]
    if not text:
        raise HTTPException(422, "Describe the note you want first.")
    return await ai.draft_template(config.keys(), text)
