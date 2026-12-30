from fastapi import HTTPException, Request

from . import db, here, pad

RECORD_LIMIT = 14 * 1024 * 1024  # Gemini accepts 20 MB per request once encoded


def need(value, what="That"):
    if not value:
        raise HTTPException(404, f"{what} was not found. It may have been deleted.")
    return value


def patient_or_404(pid):
    return need(db.patient(pid), "This patient")


def my_patient(pid):
    """For patient ids inside a request. Someone else's patient looks exactly like one that does not exist."""
    return need(db.knows(pid) and db.patient(pid), "This patient")


def own(table, id, what):
    return need(db.readable(table, id, shared=False) and db.get(table, id), what)


# Which record an address is about. sid is a recording or an admission, depending on the page.
KINDS = [("vid", "/api/visits/", "visits"), ("sid", "/api/sessions/", "sessions"), ("sid", "/api/stays/", "stays"), ("rid", "/api/records/", "records"), ("aid", "/api/assessments/", "assessments")]
# What an owner does for the whole clinic at the desk. The answers are cut down in clinic.py.
FRONT = {("GET", "/api/patients/{pid}"), ("PUT", "/api/patients/{pid}"), ("POST", "/api/patients/{pid}/records"), ("PATCH", "/api/visits/{vid}")}


async def apart(request: Request):
    """Keeps the doctors of one clinic apart. Runs before every request about a patient, visit, recording, report, score or admission."""
    if here.scope() is None:
        return
    path, ids = request.scope["route"].path, request.path_params
    if here.me("role") == "owner" and (request.method, path) in FRONT:
        return
    if "pid" in ids:
        need(db.knows(ids["pid"]), "This patient")
    checks = [(table, ids[key]) for key, start, table in KINDS if key in ids and path.startswith(start)]
    if "nid" in ids:
        checks.append(("sessions", (db.get("notes", ids["nid"]) or {}).get("session_id")))
    for table, id in checks:
        need(db.readable(table, id), "This")
        if request.method != "GET" and not db.readable(table, id, shared=False):
            raise HTTPException(403, "A colleague shared this with you to read. Start your own visit to write.")


async def body_of(request: Request, limit, what):
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > limit:
            raise HTTPException(413, f"{what} is too large. The limit is {limit // 1024 // 1024} MB.")
    return bytes(data)


def apply_to_visit(v, new_pad, new_history):
    """Merges rows into a visit's pad and the patient's history. Returns what was there before, so it can be undone."""
    history = db.patient(v["patient_id"])["history"]
    before = {"pad": pad.clean(v["pad"]), "history": pad.clean_history(history)}
    merged, added = pad.merge(v["pad"], new_pad or {})
    merged_history, more = pad.merge_history(history, new_history or {})
    db.update("visits", v["id"], pad=merged)
    if more:
        added["history"] = more
        db.save_history(v["patient_id"], merged_history)
    return {"pad": merged, "history": merged_history, "added": added, "before": before}
