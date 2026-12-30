import io
import sqlite3
import zipfile
from datetime import date, timedelta

import pytest

from app import db, medical, pad, restore
from tests.conftest import set_keys
from tests.fake_ai import calls
from tests.test_scribe import finish, tone, visit

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


def patient(client, name="Ravi Kumar", **more):
    r = client.post("/api/patients", json={"name": name, **more})
    assert r.status_code == 200, r.text
    return r.json()


def check_in(client, name="Ravi Kumar", **more):
    p = more.pop("patient_id", None) or patient(client, name)["id"]
    r = client.post("/api/visits", json={"patient_id": p, **more})
    assert r.status_code == 200, r.text
    return r.json()


def test_queue_from_check_in_to_finish(client):
    a, b = check_in(client, "Queue One", amount=500), check_in(client, "Queue Two")
    assert b["token"] == a["token"] + 1 and a["status"] == "waiting"
    assert client.post("/api/visits", json={"patient_id": a["patient_id"]}).status_code == 409
    client.patch(f"/api/visits/{a['id']}", json={"status": "ongoing"})
    client.patch(f"/api/visits/{a['id']}", json={"status": "done", "paid": True, "pay_mode": "UPI"})
    v = client.get(f"/api/visits/{a['id']}").json()
    assert v["started_at"] and v["ended_at"] and v["paid"] == 1 and v["pay_mode"] == "UPI"
    names = [x["name"] for x in client.get("/api/queue").json()["visits"]]
    assert "Queue One" in names and "Queue Two" in names
    client.patch(f"/api/visits/{b['id']}", json={"status": "cancelled"})
    assert "Queue Two" not in [x["name"] for x in client.get("/api/queue").json()["visits"]]
    client.patch(f"/api/visits/{a['id']}", json={"status": "ongoing"})
    assert client.get(f"/api/visits/{a['id']}").json()["ended_at"] is None


def test_booking_a_later_day(client):
    day = (date.today() + timedelta(3)).isoformat()
    v = check_in(client, "Booked One", day=day, slot="10:30", kind="booked")
    assert v["status"] == "booked" and v["token"] == 0
    r = client.post("/api/visits", json={"patient": {"name": "Booked Two"}, "day": day, "slot": "10:30"})
    assert r.status_code == 409 and "taken" in r.json()["detail"]
    assert [x["name"] for x in client.get(f"/api/calendar?start={day}&end={day}").json()] == ["Booked One"]
    client.patch(f"/api/visits/{v['id']}", json={"status": "waiting", "day": db.today()})
    assert client.get(f"/api/visits/{v['id']}").json()["token"] > 0
    assert client.post("/api/visits", json={"patient": {"name": "X"}, "slot": "25:00"}).status_code == 422


def test_follow_ups_due_today_are_listed(client):
    v = check_in(client, "Due Today")
    client.patch(f"/api/visits/{v['id']}", json={"pad": {"followup": {"date": (date.today() + timedelta(5)).isoformat()}}, "status": "done"})
    day = (date.today() + timedelta(5)).isoformat()
    assert [x["name"] for x in client.get(f"/api/queue?day={day}").json()["due"]] == ["Due Today"]


def test_patient_details_and_deleting_everything(client):
    p = patient(client, "Asha", dob=(date.today() - timedelta(400)).isoformat(), abha="12345678901234", phone="98765 43210")
    assert p["age"] == "13 months" and p["abha"] == "12-3456-7890-1234" and p["code"].startswith("BR")
    assert client.post("/api/patients", json={"name": "X", "abha": "123"}).status_code == 422
    assert client.post("/api/patients", json={"name": "X", "dob": "2999-01-01"}).status_code == 422
    v = check_in(client, patient_id=p["id"])
    s = client.post("/api/sessions", json={"visit_id": v["id"]}).json()
    client.post(f"/api/sessions/{s['id']}/audio?seq=0", content=tone())
    rec = client.post(f"/api/patients/{p['id']}/records?name=x.png", content=PNG).json()
    assert (db.files() / rec["id"]).exists() and (db.audio() / s["id"]).exists()
    client.delete(f"/api/patients/{p['id']}")
    assert client.get(f"/api/visits/{v['id']}").status_code == 404 and client.get(f"/api/sessions/{s['id']}").status_code == 404
    assert not (db.files() / rec["id"]).exists() and not (db.audio() / s["id"]).exists()


def test_recording_fills_the_pad_and_marks_what_was_not_said(client):
    v = check_in(client, "Voice Pad")
    sid = client.post("/api/sessions", json={"visit_id": v["id"]}).json()["id"]
    client.post(f"/api/sessions/{sid}/audio?seq=0", content=tone())
    s = finish(client, sid)
    assert s["status"] == "ready" and s["sound"] == "Good", s["error"]
    got = s["notes"][0]["pad"]["pad"]
    unsure = {m["name"]: "unsure" in m for m in got["meds"]}
    assert unsure == {"Cap. Amoxicillin 500 mg": False, "Tab. Paracetamol 650 mg": False, "Tab. Cetirizine 10 mg": True}
    assert got["diagnosis"][0]["code"] == "H66.9" and got["vitals"]["temp"] == "99.8"
    assert got["followup"]["date"] == (date.today() + timedelta(7)).isoformat()
    client.patch(f"/api/visits/{v['id']}", json={"pad": {"vitals": {"temp": "101"}, "meds": [{"name": "Tab. Paracetamol 650 mg", "frequency": "SOS"}]}})
    r = client.post(f"/api/visits/{v['id']}/add", json={"note_id": s["notes"][0]["id"]}).json()
    para = next(m for m in r["pad"]["meds"] if "Paracetamol" in m["name"])
    assert r["pad"]["vitals"]["temp"] == "101" and para["frequency"] == "SOS" and para["dose"] == "1 tablet"  # typed values are never overwritten
    assert len(r["pad"]["meds"]) == 3 and r["before"]["pad"]["symptoms"] == []


def test_recording_without_a_patient_can_become_a_visit(client):
    s = finish(client, visit(client))
    assert s["suggested"]["name"] == "Asha Verma"
    assert client.post(f"/api/sessions/{s['id']}/pad", json={}).status_code == 422
    r = client.post(f"/api/sessions/{s['id']}/pad", json={"patient": {"name": "Asha Verma", "age": "34"}}).json()
    v = client.get(f"/api/visits/{r['visit_id']}").json()
    assert v["status"] == "ongoing" and v["patient"]["name"] == "Asha Verma" and v["pad"]["meds"] and v["sessions"][0]["id"] == s["id"]


def test_what_is_on_file_reaches_the_note_writer(client):
    p = patient(client, "With History")
    client.put(f"/api/patients/{p['id']}/history", json={"allergies": [{"name": "Sulfa drugs"}], "medications": [{"name": "Tab. Metformin 500 mg"}]})
    v = check_in(client, patient_id=p["id"])
    sid = client.post("/api/sessions", json={"visit_id": v["id"]}).json()["id"]
    client.patch(f"/api/sessions/{sid}", json={"jotted": "Son is a pharmacist"})
    client.post(f"/api/sessions/{sid}/audio?seq=0", content=tone())
    finish(client, sid)
    prompt = next(b for _, m, b in calls if m == "gemini-helium")["input"]
    assert "ALLERGIES: Sulfa drugs" in prompt and "Metformin" in prompt and "Son is a pharmacist" in prompt


def test_type_anything_fills_pad_and_history(client):
    v = check_in(client, "Typed")
    r = client.post(f"/api/visits/{v['id']}/fill", json={"text": "fever 3d, dolo 650 bd x 3d, k/c/o htn 5y"}).json()
    done = client.post(f"/api/visits/{v['id']}/add", json=r).json()
    assert done["pad"]["symptoms"][0]["name"] == "Fever" and "unsure" not in done["pad"]["meds"][0]
    assert done["history"]["conditions"][0] == {"name": "Hypertension", "status": "Y", "since": "5 years", "details": ""}


def test_assistant_suggests_but_does_not_change(client):
    v = check_in(client, "Asker")
    r = client.post(f"/api/visits/{v['id']}/ask", json={"text": "Any allergies?"}).json()
    assert "penicillin" in r["reply"] and r["add"] is None
    r = client.post(f"/api/visits/{v['id']}/ask", json={"text": "Add a blood count"}).json()
    assert r["add"]["tests"][0]["name"] == "Complete blood count" and r["remove"] == []
    now = client.get(f"/api/visits/{v['id']}").json()
    assert now["pad"]["tests"] == [] and len(now["chat"]) == 4


def test_translation_is_cached_and_never_changes_numbers(client):
    v = check_in(client, "Hindi")
    client.patch(f"/api/visits/{v['id']}", json={"lang": "Hindi"})
    texts = ["Take 1 tablet for 7 days", "BREAK 7 days", ""]
    r = client.post(f"/api/visits/{v['id']}/translate", json={"language": "Hindi", "texts": texts}).json()
    assert r["Take 1 tablet for 7 days"].startswith("[Hindi]") and "BREAK 7 days" not in r
    calls.clear()
    client.post(f"/api/visits/{v['id']}/translate", json={"language": "Hindi", "texts": texts[:1]})
    assert not calls and client.get(f"/api/visits/{v['id']}").json()["lang"] == "Hindi"


def test_records_are_checked_and_read(client):
    p = patient(client, "Reports")
    url = f"/api/patients/{p['id']}/records?name=cbc.png"
    assert client.post(url, content=b"<html>").status_code == 415
    rec = client.post(url, content=PNG).json()
    f = client.get(f"/api/records/{rec['id']}/file")
    assert f.content == PNG and f.headers["content-type"] == "image/png"
    got = client.post(f"/api/records/{rec['id']}/read").json()["summary"]
    assert got["values"][0]["flag"] == "Low"
    assert client.post(f"/api/patients/{p['id']}/summary").json()["alerts"] == ["Allergic to penicillin"]
    assert "Haemoglobin 10.2" in next(b["input"] for _, m, b in reversed(calls) if m == "gemini-helium")
    set_keys("")
    r = client.post(f"/api/records/{rec['id']}/read")
    assert r.status_code == 502 and "contact BolRx support" in r.json()["detail"]


def test_diet_and_scores(client):
    v = check_in(client, "Diet")
    assert client.post(f"/api/visits/{v['id']}/diet", json={"text": "vegetarian"}).json()["meals"]
    url = f"/api/patients/{v['patient_id']}/assessments"
    assert "Moderate" in client.post(url, json={"id": "gad7", "picks": [2, 2, 2, 2, 2, 0, 0]}).json()["result"]
    low = client.post(url, json={"id": "phq9", "picks": [1] * 9}).json()
    assert "self-harm" in low["alert"] and "self-harm" not in low["result"]  # the result can be printed, the alert must not be
    assert client.post(url, json={"id": "phq9", "picks": [1] * 8 + [0]}).json()["alert"] == ""
    assert client.post(url, json={"id": "gad7", "picks": [2]}).status_code == 422
    assert client.post(url, json={"id": "gad7", "picks": [9] * 7}).status_code == 422


def test_suggestions_learn_from_finished_visits(client):
    assert client.get("/api/suggest?kind=diagnosis&q=type 2").json()[0]["code"] == "E11.9"
    assert "Tab. Paracetamol 650 mg" in [x["name"] for x in client.get("/api/suggest?kind=meds&q=parac").json()]
    v = check_in(client, "Learner")
    row = {"name": "Tab. Zerodol P", "dose": "1 tablet", "frequency": "1-0-1", "timing": "After food", "duration": "3 days", "notes": ""}
    client.patch(f"/api/visits/{v['id']}", json={"pad": {"meds": [row]}, "status": "done"})
    first = client.get("/api/suggest?kind=meds&q=zero").json()[0]
    assert first["mine"] and first["duration"] == "3 days"


def test_saved_sets(client):
    assert client.post("/api/sets", json={"name": "Empty", "pad": {"vitals": {"bp": "120/80"}}}).status_code == 422
    s = client.post("/api/sets", json={"name": "Viral fever", "pad": {"vitals": {"bp": "120/80"}, "meds": [{"name": "Tab. Paracetamol 650 mg"}]}}).json()
    mine = next(x for x in s if x["name"] == "Viral fever")
    assert mine["pad"]["vitals"]["bp"] == "" and mine["pad"]["meds"]
    assert all(x["id"] != mine["id"] for x in client.delete(f"/api/sets/{mine['id']}").json())


def test_money_and_analytics_leave_out_examples(client):
    client.delete("/api/examples")
    today = db.today()
    before = client.get(f"/api/analytics?start={today}&end={today}").json()
    v = check_in(client, "Payer", amount=700)
    client.patch(f"/api/visits/{v['id']}", json={"status": "done", "paid": True, "pad": {"diagnosis": [{"name": "Migraine"}]}})
    from app.sample import add_examples
    add_examples()
    after = client.get(f"/api/analytics?start={today}&end={today}").json()
    assert after["income"] == before["income"] + 700 and after["visits"] == before["visits"] + 1 and len(after["days"]) == 1
    assert "Payer" in [x["name"] for x in client.get(f"/api/payments?start={today}&end={today}").json()]
    assert client.get("/api/boot").json()["examples"] is True
    client.delete("/api/examples")
    assert client.get("/api/boot").json()["examples"] is False


def test_ward_stay(client):
    s = client.post("/api/stays", json={"patient": {"name": "Ward One"}, "ward": "A", "bed": "4", "reason": "Pneumonia"}).json()
    assert client.post("/api/stays", json={"patient": {"name": "Ward Two"}, "ward": "A", "bed": "4"}).status_code == 409
    client.patch(f"/api/stays/{s['id']}", json={"rounds": [{"at": db.now(), "text": "Fever settling"}]})
    r = client.post(f"/api/stays/{s['id']}/summary").json()
    assert len(r["sections"]) == 7 and r["checks"]
    assert client.patch(f"/api/stays/{s['id']}", json={"discharged": True}).json()["discharged_at"]


def test_two_patients_never_share_a_bed(client):
    admit = lambda name, bed: client.post("/api/stays", json={"patient": {"name": name}, "ward": "B", "bed": bed}).json()
    a, b = admit("Bed A", "1"), admit("Bed B", "2")
    move = lambda s, **new: client.patch(f"/api/stays/{s['id']}", json=new).status_code
    assert move(b, bed="1") == 409 and move(b, bed="2", reason="Same bed") == 200 and move(a, discharged=True) == 200 and move(b, bed="1") == 200
    assert move(a, discharged=False) == 409 and move(a, sections=[{"title": "T", "content": "x"}]) == 200
    assert move(b, discharged=True) == 200 and move(a, discharged=False) == 200


def test_first_visits_are_counted_when_the_patient_comes_back(client):
    v = client.post("/api/visits", json={"patient": {"name": "Comes Back"}, "day": "2001-01-02", "amount": 100}).json()
    client.patch(f"/api/visits/{v['id']}", json={"status": "done"})
    w = client.post("/api/visits", json={"patient_id": v["patient_id"], "day": "2001-01-05", "amount": 200}).json()
    client.patch(f"/api/visits/{w['id']}", json={"status": "done", "paid": True})
    a = client.get("/api/analytics?start=2001-01-01&end=2001-01-31").json()
    assert (a["visits"], a["patients"], a["new"], a["income"], a["due"], len(a["days"])) == (2, 1, 1, 200, 100, 31)
    assert client.patch(f"/api/visits/{w['id']}", json={"doctor_id": "nope"}).status_code == 404


def test_for_india(client):
    assert client.get("/api/upi?amount=500").status_code == 409
    assert client.patch("/api/settings", json={"clinic": {"upi": "not a upi id"}}).status_code == 422
    client.patch("/api/settings", json={"clinic": {"name": "Asha & Sons", "upi": "asha.clinic@okhdfcbank"}})
    r = client.get("/api/upi?amount=500&about=BR1001").json()
    assert r["qr"].startswith("data:image/svg+xml") and client.get("/api/upi?amount=0").status_code == 422
    assert client.get("/api/upi?amount=501&about=BR1001").json()["qr"] != r["qr"]
    v = client.post("/api/visits", json={"patient": {"name": "Generic"}}).json()
    got = client.patch(f"/api/visits/{v['id']}", json={"pad": {"meds": [{"name": "Dolo 650"}, {"name": "Tab. Paracetamol 500 mg"}, {"name": "Tab. Augmentin 625"}, {"name": "Unknownium"}], "diagnosis": [{"name": "Pulmonary TB"}]}}).json()
    assert got["generics"] == {"Dolo 650": "paracetamol", "Tab. Augmentin 625": "amoxicillin + clavulanate"} and any("Ni-kshay" in w["text"] for w in got["warnings"])
    for name, status in (("Tuberculosis", "Ruled out"), ("Asthma", "")):
        got = client.patch(f"/api/visits/{v['id']}", json={"pad": {"diagnosis": [{"name": name, "status": status}]}}).json()
        assert not any("Ni-kshay" in w["text"] for w in got["warnings"]), name
    assert client.post(f"/api/patients/{v['patient_id']}/consent", json={"given": True}).json()["consent"] > 0


def test_backup_opens(client):
    p = patient(client, "In Backup")
    with zipfile.ZipFile(io.BytesIO(client.get("/api/backup").content)) as z:
        copy = db.folder() / "check.db"
        copy.write_bytes(z.read("bolrx.db"))
    opened = sqlite3.connect(copy)
    assert opened.execute("SELECT name FROM patients WHERE id = ?", (p["id"],)).fetchone() == ("In Backup",)
    opened.close()


def test_backup_can_be_put_back(client, tmp_path):
    p = patient(client, "Comes Back")
    saved = client.get("/api/backup").content
    (tmp_path / "records").mkdir()
    (tmp_path / "bolrx.db").write_bytes(b"old data")
    (tmp_path / "bolrx.db-wal").write_bytes(b"old changes")  # left behind when the window is closed abruptly
    zipped = tmp_path / "bolrx-backup-2026-12-30.zip"
    zipped.write_bytes(saved)
    assert "Restored" in restore.run(tmp_path)
    opened = sqlite3.connect(tmp_path / "bolrx.db")
    assert opened.execute("SELECT name FROM patients WHERE id = ?", (p["id"],)).fetchone() == ("Comes Back",)
    opened.close()
    aside = next(tmp_path.glob("before-restore-*"))
    assert (aside / "bolrx.db").read_bytes() == b"old data" and (aside / "bolrx.db-wal").exists()
    assert restore.run(tmp_path) == ""  # not again on the next start


def test_bad_backups_change_nothing(tmp_path):
    (tmp_path / "bolrx.db").write_bytes(b"old data")
    (tmp_path / "bolrx-backup-1.zip").write_bytes(b"not a zip")
    assert "could not be read" in restore.run(tmp_path)
    with zipfile.ZipFile(tmp_path / "bolrx-backup-2.zip", "w") as z:
        z.writestr("bolrx.db", "junk")
        z.writestr("records/../../escaped.txt", "x")
    assert "could not be read" in restore.run(tmp_path)
    for n in "34":
        (tmp_path / f"bolrx-backup-{n}.zip").write_bytes(b"x")
    assert "2 backups" in restore.run(tmp_path)
    assert (tmp_path / "bolrx.db").read_bytes() == b"old data" and not (tmp_path.parent / "escaped.txt").exists()


def test_passcode_locks_everything(client):
    assert client.put("/api/lock", json={"passcode": "12"}).status_code == 422
    assert client.put("/api/lock", json={"passcode": "4821"}).status_code == 200
    assert client.get("/api/patients").status_code == 200
    client.cookies.clear()
    assert client.get("/api/patients").status_code == 401 and client.get("/api/backup").status_code == 401
    assert "doctors" not in client.get("/api/boot").json()
    assert client.post("/api/lock/open", json={"passcode": "0000"}).status_code == 403
    assert client.post("/api/lock/open", json={"passcode": "4821"}).status_code == 200
    assert client.get("/api/patients").status_code == 200
    client.post("/api/lock/close")
    assert client.get("/api/patients").status_code == 401
    for _ in range(5):
        last = client.post("/api/lock/open", json={"passcode": "nope"})
    assert client.post("/api/lock/open", json={"passcode": "4821"}).status_code == 429 and last.status_code == 403
    from app import lock
    lock._wrong.update(times=0, until=0)
    client.post("/api/lock/open", json={"passcode": "4821"})
    assert client.put("/api/lock", json={"current": "wrong", "passcode": ""}).status_code == 403
    assert client.put("/api/lock", json={"current": "4821", "passcode": ""}).status_code == 200


def test_keys_come_from_env_and_are_never_shown(client):
    set_keys("secret-gemini-1", "bad-secret-groq")
    seen = client.get("/api/boot").text + client.get("/api/about").text
    assert "secret" not in seen
    assert client.get("/api/ai").status_code == 404 and client.post("/api/ai/test").status_code in (404, 405)
    assert client.get("/.env").status_code == 404 and client.get("/../.env").status_code == 404
    assert client.post("/api/keys", json={}).status_code in (404, 405)


@pytest.mark.parametrize("meds, history, age, words", [
    (["Cap. Amoxicillin 500 mg"], {"allergies": [{"name": "Penicillin"}]}, "30", "allergic to Penicillin"),
    (["Tab. Ibuprofen 400 mg"], {"medications": [{"name": "Tab. Warfarin 5 mg"}]}, "60", "bleeding"),
    (["Tab. Sildenafil 50 mg", "Tab. Nitroglycerin 2.6 mg"], {}, "60", "blood pressure"),
    (["Tab. Aspirin 75 mg"], {}, "8", "Reye"),
    (["Tab. Telmisartan 40 mg"], {"conditions": [{"name": "Pregnancy", "status": "Y"}]}, "28", "pregnancy"),
    (["Tab. Diclofenac 50 mg", "Tab. Aceclofenac 100 mg"], {}, "40", "same type"),
    (["Tab. Paracetamol 650 mg", "Tab. Paracetamol 500 mg"], {}, "40", "more than one medicine"),
])
def test_safety_warnings(meds, history, age, words):
    assert any(words in w["text"] for w in medical.safety([{"name": m} for m in meds], history, age))


def test_safe_prescription_has_no_warnings():
    history = {"conditions": [{"name": "Asthma", "status": "N"}], "allergies": [{"name": "Dust"}]}
    assert medical.safety([{"name": "Tab. Paracetamol 650 mg"}, {"name": "Cap. Amoxicillin 500 mg"}, {"name": "Tab. Ibuprofen 400 mg"}], history, "30") == []


def test_quotes_are_matched_in_any_script():
    spoken = pad._words("मुझे तीन दिन से बुखार है. Paracetamol 650 lijiye")
    assert pad.heard("तीन दिन से बुखार", spoken) and pad.heard("paracetamol 650", spoken) and not pad.heard("azithromycin 500 daily", spoken)


@pytest.mark.parametrize("name,inside", [
    ("Tab. Augmentin 625 mg", ["amoxicillin", "clavulanate"]), ("Dolo-650", ["paracetamol"]), ("Tab Telma-H 40", ["telmisartan", "hydrochlorothiazide"]), ("telma 40", ["telmisartan"]),
    ("Tab. Diclofenac sodium 50 mg", ["diclofenac"]), ("Amoxycillin 500", ["amoxicillin"]), ("Pan D", ["pantoprazole", "domperidone"]), ("Tab. Zzzunknown 5 mg", []),
])
def test_what_a_medicine_contains(name, inside):
    assert medical.ingredients(name) == inside


@pytest.mark.parametrize("meds,history,age,level,words", [
    (["Tab. Augmentin 625 mg"], {"allergies": [{"name": "Penicillin"}]}, "40", "stop", "contains amoxicillin"),
    (["Cap. Amoxicillin 500 mg"], {"allergies": [{"name": "Augmentin"}]}, "40", "stop", "allergic to Augmentin"),
    (["Tab. Paracetamol 650 mg", "Dolo 650"], {}, "40", "care", "Paracetamol is in more than one medicine"),
    (["Combiflam"], {"medications": [{"name": "Warf 5"}]}, "60", "stop", "bleeding"),
    (["Nise 100"], {}, "9", "stop", "under 12 years"),
    (["Tab. Zzzunknown 5 mg"], {}, "40", "info", "does not know what is in"),
])
def test_safety_understands_brands(meds, history, age, level, words):
    found = medical.safety([{"name": m} for m in meds], history, age)
    assert any(w["level"] == level and words in w["text"] for w in found), found


def test_every_brand_ingredient_has_a_group():
    assert all(p in medical.CLASS_OF for inside in medical.brands.CONTAINS.values() for p in inside)


def test_brands_are_suggested_with_what_is_inside(client):
    rows = client.get("/api/suggest", params={"kind": "meds", "q": "augm"}).json()
    assert rows[0]["name"] == "Augmentin" and "amoxicillin" in rows[0]["what"]


def test_new_visits_print_in_english_and_hindi(client):
    v = check_in(client, "Both")
    url = f"/api/visits/{v['id']}"
    assert client.get(url).json()["lang"] == "English + Hindi"
    calls.clear()
    r = client.post(f"{url}/translate", json={"language": "Hindi", "texts": ["After food", "3 days", "Fever (since 3 days)", "Symptoms"]}).json()
    assert r == {"After food": "खाने के बाद", "3 days": "3 दिन", "Fever (since 3 days)": "बुखार (3 दिन से)", "Symptoms": "लक्षण"}
    assert not calls  # common lines never go to AI
    assert client.get(url).json()["lang"] == "English + Hindi"  # the doctor's choice stays


def test_fixed_hindi_prints_even_when_ai_fails(client, monkeypatch):
    from app import ai

    async def down(*_):
        raise ai.AiError("Gemini is busy.", "busy")
    monkeypatch.setattr(ai, "translate", down)
    url = f"/api/visits/{check_in(client, 'Busy')['id']}/translate"
    assert client.post(url, json={"language": "Hindi", "texts": ["After food", "Sleep on your left side"]}).json() == {"After food": "खाने के बाद"}
    assert client.post(url, json={"language": "Hindi", "texts": ["Sleep on your left side"]}).status_code >= 400


def test_fixed_hindi_is_exact():
    import re

    from app import hindi, medical
    for en, hi in hindi.KNOWN.items():
        assert re.search("[ऀ-ॿ]", hi) and sorted(re.findall(r"\d+", en)) == sorted(re.findall(r"\d+", hi)), en
        assert hindi.same_amounts(en, hi), en
    assert all(hindi.line(a["name"] if isinstance(a, dict) else a) for a in medical.ADVICE)
    assert [hindi.line(x) for x in ("1 tablet", "2 tablets", "½ tablet", "5 ml", "Every 6 hours", "1 month", "No vomiting", "Cough (since 1 month, mild)")] == [
        "1 गोली", "2 गोलियाँ", "½ गोली", "5 ml", "हर 6 घंटे में", "1 महीना", "उल्टी: नहीं", "खाँसी (1 महीने से, हल्का)"]
    # anything not fully known is left for AI, never half translated
    assert not any(hindi.line(x) for x in ("1-0-1", "Fever (since Diwali)", "Take 1 tablet for 7 days", "1/2 tablet", "0.5 ml", "No idea", "Tab. Dolo 650", ""))
    assert hindi.same_amounts("Twice a day", "दिन में दो बार") and not hindi.same_amounts("Twice a day", "दिन में तीन बार")
    assert not hindi.same_amounts("Take half a tablet", "एक गोली लें")


def test_a_doctor_can_print_on_their_own_pad(client):
    d = client.get("/api/boot").json()["doctors"][0]
    url = f"/api/doctors/{d['id']}/paper"
    assert d["paper"] == {}  # BolRx's design, until the doctor chooses otherwise
    assert client.put(url, json={"on": True}).status_code == 409  # no picture yet
    assert client.post(f"{url}/picture", content=b"%PDF-1.7").status_code == 415
    assert client.post(f"{url}/picture", content=b"<svg onload=alert(1)>").status_code == 415
    assert client.post(f"{url}/picture", content=PNG + b"0" * 3 * 1024 * 1024).status_code == 413
    p = client.post(f"{url}/picture", content=PNG).json()[0]["paper"]
    assert p["at"] and not p["on"]  # adding a picture alone changes nothing
    p = client.put(url, json={"on": True, "top": 62, "bottom": 30, "left": 45, "right": 10, "design": False}).json()[0]["paper"]
    assert (p["on"], p["top"], p["left"], p["design"], p["size"]) == (True, 62, 45, False, "A4") and p["at"]
    f = client.get(f"{url}/picture")
    assert f.content == PNG and f.headers["content-type"] == "image/png"
    assert client.get(f"/api/visits/{check_in(client, 'Pad')['id']}").json()["doctor"]["paper"]["on"]
    assert client.put(url, json={"top": 200, "bottom": 90}).status_code == 422 and client.put(url, json={"size": "A5", "left": 60, "right": 40}).status_code == 422
    client.put(f"/api/doctors/{d['id']}", json={"name": d["name"]})
    assert client.get("/api/boot").json()["doctors"][0]["paper"]["on"]  # editing the name keeps the pad
    assert client.delete(url).json()[0]["paper"] == {} and client.get(f"{url}/picture").status_code == 404
    assert client.put("/api/doctors/nobody/paper", json={}).status_code == 404
