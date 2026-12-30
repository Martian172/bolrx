import array
import asyncio
import json
import math
import time

import pytest

from app import ai, db, medical, pad, pipeline
from tests.conftest import set_keys
from tests.fake_ai import calls


def tone(seconds=1.0, level=8000):
    return pipeline.make_wav(array.array("h", (int(level * math.sin(i / 8)) for i in range(int(16000 * seconds)))).tobytes())


def wait(client, sid, done=lambda s: s["status"] in ("ready", "failed")):
    for _ in range(500):
        s = client.get(f"/api/sessions/{sid}").json()
        if done(s):
            return s
        time.sleep(0.01)
    raise AssertionError(f"still {s['status']} {s['stage']}")


def visit(client, audio=None, speech=True, live=True, **options):
    sid = client.post("/api/sessions", json={"options": options}).json()["id"]
    for i, piece in enumerate(audio or [tone(), tone()]):
        r = client.post(f"/api/sessions/{sid}/audio?seq={i}&speech={str(speech).lower()}&live={str(live).lower()}", content=piece)
        assert r.status_code == 200, r.text
    return sid


def finish(client, sid, **params):
    assert client.post(f"/api/sessions/{sid}/finish", params=params).status_code == 200
    return wait(client, sid)


def used():
    return [(s, m) for s, m, _ in calls]


def test_recording_becomes_a_structured_note(client):
    s = finish(client, visit(client, languages=["hi", "en"], templates=["opd", "patient"]))
    assert s["status"] == "ready", s["error"]
    assert [t["speaker"] for t in s["transcript"]] == ["Doctor", "Patient", "Doctor", "Patient", "Doctor"]
    opd, plain = s["notes"]
    by = {x["title"]: x for x in opd["sections"]}
    assert "left" in by["Diagnosis"]["content"] and by["Tests"]["content"] == ""
    assert by["Medicines"]["meds"][0]["frequency"] == "1-1-1" and by["Medicines"]["rx"] == "meds"
    assert opd["checks"] and plain["name"] == "Patient instructions"
    assert s["suggested"]["name"] == "Asha Verma"
    config = next(b for _, m, b in calls if m == "gemini-transcribe-1")["generation_config"]["transcription_config"]
    assert config["language_codes"] == ["hi-IN", "en-IN"]


def test_live_text_appears_while_recording(client):
    s = wait(client, visit(client), lambda s: all(c["text"] for c in s["chunks"]))
    assert s["status"] == "recording" and len(s["chunks"]) == 2


def test_fast_uses_groq_for_notes_and_reuses_live_text(client):
    sid = visit(client, quality="fast")
    wait(client, sid, lambda s: all(c["text"] for c in s["chunks"]))
    calls.clear()
    assert finish(client, sid)["status"] == "ready"
    assert used() == [("groq", "openai/gpt-oss-120b")]


@pytest.mark.parametrize("gemini", ["limit-key-1234", "down-key-12345", "bad-key-123456", ""])
def test_groq_takes_over_when_gemini_fails(client, gemini):
    set_keys(gemini)
    s = finish(client, visit(client, live=False))
    assert s["status"] == "ready", s["error"]
    assert ("groq", "whisper-large-v3") in used() and ("groq", "openai/gpt-oss-120b") in used()


def test_missing_keys_keep_the_recording_and_can_be_retried(client):
    set_keys("", "")
    s = finish(client, visit(client))
    assert s["status"] == "failed" and "contact BolRx support" in s["error"] and s["has_audio"]
    set_keys()
    assert finish(client, s["id"])["status"] == "ready"


def test_note_failure_keeps_transcript_and_retry_skips_speech(client):
    sid = visit(client)
    db.update("sessions", sid, transcript=[{"speaker": "", "text": "Left ear pain."}])
    set_keys("limit-key-1234", "limit-key-1234")
    s = finish(client, sid)
    assert s["status"] == "failed" and "very busy" in s["error"] and s["transcript"]
    set_keys()
    calls.clear()
    s = finish(client, sid)
    assert s["status"] == "ready" and len(s["notes"]) == 1 and used() == [("gemini", "gemini-helium")]


def test_silence_is_reported_without_inventing_words(client):
    s = finish(client, visit(client, speech=False))
    assert s["status"] == "failed" and "No speech" in s["error"] and not calls
    set_keys("")
    s = finish(client, visit(client, audio=[tone(level=0)], live=False))
    assert s["status"] == "failed" and "No speech" in s["error"]


def test_long_visit_is_split_and_kept_under_request_limit(client):
    s = finish(client, visit(client, audio=[tone(110)] * 9, live=False))
    speech = [b for _, m, b in calls if m == "gemini-transcribe-1"]
    assert s["status"] == "ready" and len(speech) == 3
    assert {t["speaker"] for t in s["transcript"]} == {"Doctor", "Patient"}


def test_long_text_skips_groq(client):
    set_keys("")
    sid = visit(client)
    db.update("sessions", sid, transcript=[{"speaker": "", "text": "word " * 9000}])
    s = finish(client, sid)
    assert s["status"] == "failed" and "too long" in s["error"]


def test_ask_answers_and_suggests_without_changing_the_note(client):
    s = finish(client, visit(client, templates=["opd"]))
    n = s["notes"][0]
    r = client.post(f"/api/sessions/{s['id']}/ask", json={"note_id": n["id"], "message": "What did the ear look like?"}).json()
    assert "red" in r["reply"] and r["edits"] == []
    r = client.post(f"/api/sessions/{s['id']}/ask", json={"note_id": n["id"], "message": "Add a warning sign"}).json()
    assert len(r["edits"]) == 1 and n["sections"][r["edits"][0]["index"]]["title"] == "Advice"
    after = client.get(f"/api/sessions/{s['id']}").json()
    assert after["notes"][0]["sections"] == n["sections"] and len(after["chat"]) == 4


def test_templates(client):
    d = client.post("/api/templates/draft", json={"description": "ENT visit"}).json()
    mine = client.post("/api/templates", json=d).json()
    assert mine["mine"] and mine["sections"][2]["rx"] == "meds"
    raw = client.post("/api/templates", json={"name": "Mine", "kind": "raw", "instructions": "## Complaints\n## Prescription"}).json()
    s = finish(client, visit(client, templates=[raw["id"]]))
    assert [x["type"] for x in s["notes"][0]["sections"]] == ["text", "meds"]
    assert client.put("/api/templates/opd", json=d).status_code == 404
    assert client.post("/api/templates", json={"name": "Empty"}).status_code == 422


def test_audio_is_deleted_when_the_doctor_wants(client):
    client.patch("/api/settings", json={"audio_days": 0})
    s = finish(client, visit(client))
    assert s["status"] == "ready" and not client.get(f"/api/sessions/{s['id']}").json()["has_audio"]
    assert client.post(f"/api/sessions/{s['id']}/finish?again=true").status_code == 409


def test_other_websites_cannot_use_the_app(client):
    assert client.post("/api/sessions", json={}, headers={"x-bolrx": ""}).status_code == 403
    assert client.get("/api/boot", headers={"host": "evil.example"}).status_code == 400


def test_bad_audio_is_refused(client):
    sid = client.post("/api/sessions", json={}).json()["id"]
    assert client.post(f"/api/sessions/{sid}/audio?seq=0", content=b"nope").status_code == 422
    assert client.post(f"/api/sessions/{sid}/finish").status_code == 409


def test_settings_and_dictation(client):
    s = client.patch("/api/settings", json={"clinic": {"name": "City Clinic"}, "words": ["Dolo"], "nonsense": 1}).json()
    assert s["clinic"]["name"] == "City Clinic" and s["clinic"]["phone"] == "" and "nonsense" not in s
    assert client.patch("/api/settings", json={"words": "x"}).status_code == 422
    assert client.post("/api/dictate", content=tone()).json()["text"]
    assert calls[-1][2]["generation_config"]["transcription_config"]["custom_vocabulary"][0] == "Dolo"


def test_guess_rx():
    assert [ai.guess_rx(x) for x in ("Provisional diagnosis", "Lab work", "Review date", "Nothing")] == ["diagnosis", "tests", "followup", ""]


def test_groq_alone_survives_an_answer_with_a_field_missing(client):
    set_keys("", "drops-patient-key")  # a side detail: the answer is used as it is
    s = finish(client, visit(client, templates=["pad"]))
    assert s["status"] == "ready", s["error"]
    assert len([c for c in calls if c[0] == "groq" and "messages" in c[2]]) == 1 and s["notes"][0]["pad"]["pad"]["meds"]
    calls.clear()
    set_keys("", "drops-meds-key")  # the medicines: it must ask again, never leave them out
    s = finish(client, visit(client, templates=["pad"]))
    assert len([c for c in calls if c[0] == "groq" and "messages" in c[2]]) == 2 and s["notes"][0]["pad"]["pad"]["meds"]


def test_waits_out_a_short_limit_only_when_there_is_no_other_ai(monkeypatch):
    waits = []

    async def sleep(seconds):
        waits.append(seconds)
    monkeypatch.setattr(ai.asyncio, "sleep", sleep)

    def limited(wait, times):
        left = [times]

        async def run():
            if left[0]:
                left[0] -= 1
                raise ai.AiError("limit", "limit", 429, wait)
            return wait
        return run
    assert asyncio.run(ai._first_that_works([limited(30, 1)])) == 30 and waits == [30.5]
    waits.clear()
    assert asyncio.run(ai._first_that_works([limited(30, 1), limited(5, 0)])) == 5 and waits == []
    assert asyncio.run(ai._first_that_works([limited(5, 1), limited(600, 1)])) == 5 and waits == [5.5]  # both in trouble: wait for the short one
    waits.clear()
    with pytest.raises(ai.AiError):
        asyncio.run(ai._first_that_works([limited(600, 1)]))
    assert waits == []


def test_medicine_names_are_written_the_usual_way():
    raw = {"meds": [{"name": n, "said": n} for n in ("tablet dolo 650", "Tab. Dolo 650", "syrup ambroxol", "ORS sachet", "dolo 650")], "diagnosis": [{"name": "acute pharyngitis", "said": "x"}]}
    got = pad.from_ai(raw, "tablet dolo 650")[0]
    assert [m["name"] for m in got["meds"]] == ["Tab. Dolo 650", "Tab. Dolo 650", "Syp. Ambroxol", "ORS sachet", "Dolo 650"] and got["diagnosis"][0]["name"] == "Acute pharyngitis"


def test_a_stalled_gemini_does_not_keep_the_doctor_waiting(monkeypatch):
    async def stall(*a, **k):
        await asyncio.sleep(5)
    monkeypatch.setattr(ai, "_request", stall)
    with pytest.raises(ai.AiError, match="too long"):
        asyncio.run(ai._interaction("key", {}, 0.05))


def test_how_often_is_written_so_patients_can_read_it():
    raw = {"meds": [{"name": "Dolo 650", "frequency": f, "said": "Dolo 650"} for f in ("BD", "t.d.s.", "Twice a day", "1-0-0", "every 6 hours")]}
    assert [m["frequency"] for m in pad.from_ai(raw, "Dolo 650")[0]["meds"]] == ["1-0-1", "1-1-1", "1-0-1", "1-0-0", "every 6 hours"]


def test_a_rescued_answer_shows_gaps_and_never_hides_a_lost_part():
    schema = ai._obj(meds=ai._list(ai.MED), checks=ai.CHECKS, patient=ai.PATIENT)
    row = {"name": "Dolo 650", "frequency": "1-0-1"}
    got = ai._rescue(json.dumps({"meds": [row], "checks": []}), schema)
    assert got["meds"][0]["duration"] == "" and got["patient"]["name"] == ""
    assert ai._rescue(json.dumps({"checks": [], "patient": {"name": "", "age": "", "sex": ""}}), schema) is None  # no medicines part at all
    assert ai._rescue(json.dumps({"meds": [{"dose": "1 tablet"}], "checks": []}), schema) is None  # a medicine without a name
    assert ai._rescue("not json", schema) is None and ai._rescue("[]", schema) is None
    talk = ai._obj(reply=ai._str(), add=ai._obj(**ai._pad_schema(False)), edits=ai._list(ai._obj(action=ai._one_of("replace", "add"), content=ai._str())))
    assert ai._rescue('{"reply": "Avoid it."}', talk) is None
    assert ai._rescue('{"reply": "Avoid it."}', talk, loose=True)["add"]["meds"] == []
    assert ai._rescue('{"reply": "Changed.", "edits": [{"action": "replace"}]}', talk, loose=True) is None  # would empty a section
    assert ai._rescue('{"reply": "Added.", "add": {"symptoms": [{"name": "Vomiting"}]}}', talk, loose=True) is None  # has it, or denies it?


def test_doctors_never_see_which_ai_is_used():
    """No service name, key or free plan anywhere a doctor can read it."""
    from pathlib import Path
    root = Path(ai.__file__).parent.parent
    pages = [p for d in ("web", "extension") for p in (root / d).rglob("*") if p.suffix in (".js", ".html", ".json", ".css")]
    for p in pages:
        for word in ("groq", "gemini", "api key", ".env", "free limit", "free plan"):
            assert word not in p.read_text("utf-8").lower(), (p.name, word)
    for kind in ("limit", "server", "slow", "incomplete", "network", "refused", "toolong", "key", "nokey"):
        said = ai.AiError("Groq said no to the key in .env", kind, retry_after=600).public.lower()
        assert not any(w in said for w in ("groq", "gemini", "key", ".env")), said


def test_second_listener_catches_a_misheard_number_or_date():
    same = [("एक महीने तक", "for 1 month"), ("दो हफ़्ते बाद", "come after two weeks"), ("5 ml twice a day", "give 5ml two times daily"), ("teen din tak", "3 days"),
            ("BP 150/90", "bp is 150 by 90"), ("Telma 40 रोज सुबह", "telma 40 every morning"), ("1,200 mg", "1200 mg"), ("See me in a week", "see me in one week")]
    for a, b in same:
        assert pad.doubts(a, b) == [], (a, b)
    assert [x for _, x in pad.doubts("पांच दिन", "15 days")] == ["5 day"]
    first = "Pain since one month. Shelcal once a day for one month. Come after one month."
    found = pad.doubts(first, "Pain since 1 month. Shelcal once a day for 1 month. Come after 1 week.")  # "one month" was right twice before
    assert pad.doubted("Come after one month", first, found) == "1 month" and pad.doubted("Shelcal once a day for one month", first, found) == ""
    assert pad.doubted("one month", first, found) == "1 month"
    twice = first + " Hello, pain since one month."
    assert pad.doubted("Come after one month.", twice, pad.doubts(twice, twice.replace("after one month", "after one minute"))) == "1 month"
    raw = {"meds": [{"name": "Tab. Eltroxin 50 mcg", "said": "Eltroxin 50"}], "vitals": {"bp": "150/90"}, "followup_days": 30, "followup_said": "come after one month"}
    said = "Eltroxin 50 every morning, BP 150/90, come after one month"
    fine = pad.from_ai(json.loads(json.dumps(raw)), said, second=said)[0]
    assert "unsure" not in fine["meds"][0] and "unsure" not in fine["followup"]
    odd = pad.from_ai(raw, said, second="Eltroxin 15 every morning, BP 130/90, come after one week")[0]
    assert "50" in odd["meds"][0]["unsure"] and "1 month" in odd["followup"]["unsure"] and any("150/90" in c for c in raw["checks"])
    assert "unsure" in pad.merge({}, odd)[0]["followup"]


def test_both_listeners_are_used_and_one_failing_is_fine(client):
    s = finish(client, visit(client, live=False))
    assert s["status"] == "ready" and s["second"] and ("groq", "whisper-large-v3-turbo") in used()
    set_keys("good-gemini-key", "down-key-12345")
    s = finish(client, visit(client, live=False))
    assert s["status"] == "ready" and not s["second"]


def test_a_skipped_stretch_is_heard_again_or_clearly_reported(client):
    set_keys("", "skips-once-key")
    s = finish(client, visit(client, live=False))
    assert "amoxicillin" in s["transcript"][0]["text"] and ("groq", "whisper-large-v3-turbo") in used()
    set_keys("", "skips-all-key")
    s = finish(client, visit(client, live=False))
    assert ai.NOT_HEARD in s["transcript"][0]["text"] and "could not be heard" in s["notes"][0]["checks"][0]


def test_words_only_the_second_listener_heard_are_put_back():
    first = [{"speaker": "Doctor", "text": "Tell me about the road. I am listening."}, {"speaker": "Patient", "text": "No, nothing like that. Sugar for five years."}]
    whole = "Tell me about the road. I am listening. Doctor I feel very tired since two weeks and pass urine at night. Any chest pain? No, nothing like that. Sugar for 5 years."
    got = pipeline.fill_gaps(first, whole)
    assert [t["speaker"] for t in got] == ["Doctor", "", "Patient"] and got[1]["text"].startswith("Doctor I feel very tired") and got[1]["text"].endswith("chest pain?")
    middle = [{"speaker": "Doctor", "text": "Tell me about the road. I am listening. No, nothing like that. Sugar for five years."}]
    assert [t["speaker"] for t in pipeline.fill_gaps(middle, whole)] == ["Doctor", "", "Doctor"]
    assert pipeline.fill_gaps(first, " ".join(t["text"] for t in first)) == first
    other_script = [{"speaker": "", "text": "Weight 15 kg, temperature 101.4 है, gala थोड़ा लाल है, chest clear है"}]
    assert pipeline.fill_gaps(other_script, "वेट 15 किलो, टेंपरेचर 101.4 है, गला थोड़ा लाल है, चेस्ट क्लियर है") == other_script
    assert pipeline.fill_gaps(first, "") == first


def test_a_misheard_brand_name_is_questioned_not_changed():
    assert medical.nearest("Tab. Shalkal 500") == "Shelcal" and medical.nearest("Augmantin 625") == "Augmentin" and medical.nearest("Kalpol syrup") == "Calpol"
    for fine in ("Tab. Dolo 650", "Shelcal 500", "Metformin 500 mg", "ORS", "Qwerty 10"):
        assert medical.nearest(fine) == "", fine
    got = pad.from_ai({"meds": [{"name": "Shalkal 500", "said": "Shalkal 500 once a day"}]}, "Shalkal 500 once a day")[0]["meds"][0]
    assert got["name"] == "Shalkal 500" and "Did you mean Shelcal?" in got["unsure"]


def _written(said, dose="1 tablet", frequency="1-0-1", duration="", quote="", rest=" aur paani zyada piyo"):
    from app import pad
    whole = "bukhar 5 din se hai. " + said + rest
    row = {"name": "Tab. Dolo 650", "dose": dose, "frequency": frequency, "duration": duration, "said": quote or said}
    return pad.from_ai({"meds": [row]}, whole, second=whole)[0]["meds"][0].get("unsure", "")


@pytest.mark.parametrize("said, dose, frequency, duration", [
    ("Dolo 650 twice a day for 3 days", "1 tablet", "1-0-1", "5 days"),
    ("Dolo 650 twice a day for 3 days", "1 tablet", "1-1-1", "3 days"),
    ("डोलो 650 दिन में दो बार तीन दिन तक", "1 tablet", "1-0-1", "5 days"),
    ("Dolo 650 subah shaam ek hafta", "1 tablet", "1-0-1", "1 month"),
    ("Dolo 650 once a week for 1 month", "1 tablet", "Once a day", "1 month"),
    ("Dolo 650 ek goli raat ko", "2 tablets", "0-0-1", ""),
    ("Dolo 650 ek goli raat ko", "1 tablet", "1-0-0", ""),
    ("Dolo 650 5 ml twice a day", "10 ml", "1-0-1", ""),
])
def test_a_number_the_ai_changed_is_marked(said, dose, frequency, duration):
    """Both listeners heard it right, and the note still says something else."""
    assert "something else was heard" in _written(said, dose, frequency, duration)


@pytest.mark.parametrize("said, dose, frequency, duration", [
    ("Dolo 650 din mein do baar teen din", "1 tablet", "BD", "3 days"),
    ("Dolo 650 one tablet thrice daily for one week", "1 tablet", "1-1-1", "7 days"),
    ("Dolo 650 bd x5d", "1 tablet", "1-0-1", "5 days"),
    ("Dolo 650 every 8 hours for 2 days", "1 tablet", "1-1-1", "2 days"),
    ("Dolo 650 रोज़ रात को एक गोली एक महीने तक", "1 tablet", "0-0-1", "1 month"),
    ("Dolo 650 hafte mein ek baar 4 hafte", "1 tablet", "Once a week", "4 weeks"),
    ("Dolo 650 only when fever comes", "1 tablet", "Only when needed", ""),
    ("Dolo 650 mg at bedtime for five days", "1 tablet", "0-0-1", "5 days"),
    ("Dolo 650 மூன்று நாட்கள்", "1 tablet", "", "3 days"),
])
def test_the_same_dose_in_other_words_is_not_marked(said, dose, frequency, duration):
    assert _written(said, dose, frequency, duration) == ""


def test_a_short_quote_does_not_hide_a_changed_number():
    assert _written("Dolo 650 twice a day for 3 days", duration="5 days", quote="Dolo 650")
    assert not _written("Dolo 650 twice a day for 3 days", duration="3 days", quote="Dolo 650")
