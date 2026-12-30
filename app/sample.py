"""Made-up patients, added only if asked for. They are labelled "Example" everywhere and never counted in totals."""
from datetime import date, timedelta

from . import db, pad


def _med(name, dose, frequency, timing, duration, notes=""):
    return {"name": name, "dose": dose, "frequency": frequency, "timing": timing, "duration": duration, "notes": notes}


def _patient(name, age, sex, history):
    pid = db.new_id()
    db.insert("patients", id=pid, code=db.next_code(), name=name, age=age, sex=sex, history=pad.clean_history(history), sample=1, created_at=db.now())
    return pid


def _visit(pid, days_ago, status, token=0, **more):
    vid, at = db.new_id(), db.now() - days_ago * 86_400_000
    filled = pad.clean(more.pop("pad", {}))
    done = {"started_at": at + 600_000, "ended_at": at + 1_200_000} if status == "done" else {}
    db.insert("visits", id=vid, patient_id=pid, doctor_id=db.doctors()[0]["id"], day=(date.today() - timedelta(days_ago)).isoformat(), status=status, token=token,
              created_at=at, arrived_at=at if token else None, pad=filled, **done, **more)
    return vid


def add_examples():
    if db.one("SELECT 1 AS x FROM patients WHERE sample = 1"):
        return
    a = _patient("Meera Joshi", "42", "Female", {
        "conditions": [{"name": "Diabetes mellitus", "status": "Y", "since": "3 years"}, {"name": "Hypertension", "status": "N"}],
        "medications": [{"name": "Tab. Metformin 500 mg", "details": "Twice a day"}], "allergies": [{"name": "Penicillin", "details": "Rash"}]})
    _visit(a, 28, "done", 3, service="Consultation", amount=500, paid=1, pad={
        "symptoms": [{"name": "Upper abdominal pain", "since": "2 weeks", "severity": "Moderate", "details": "Burning, worse after meals"}, {"name": "Vomiting", "absent": True}],
        "vitals": {"bp": "118/76", "pulse": "78", "weight": "68"}, "exam": [{"name": "Abdomen", "details": "Soft, mild upper tenderness"}],
        "diagnosis": [{"name": "Gastritis", "code": "K29.7", "status": "Confirmed"}],
        "meds": [_med("Tab. Pantoprazole 40 mg", "1 tablet", "1-0-0", "Before food", "14 days")],
        "tests": [{"name": "HbA1c"}], "advice": [{"name": "Cut down on tea"}, {"name": "Do not lie down for 2 hours after meals"}],
        "followup": {"date": date.today().isoformat(), "note": "Bring the HbA1c report"}})
    _visit(a, 0, "waiting", 1, kind="followup", service="Follow-up", amount=300, pad={"vitals": {"temp": "98.4", "bp": "122/78", "pulse": "76", "weight": "67"}})
    b = _patient("Arjun Nair", "9", "Male", {"conditions": [{"name": "Asthma", "status": "Y", "since": "age 5"}]})
    _visit(b, 0, "waiting", 2, service="Consultation", amount=500, desk_note="Cough since Sunday, mother is with him")

