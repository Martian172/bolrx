"""A stand-in for Gemini and Groq, used by the tests and for trying the interface without keys.

It checks that requests follow the documented formats and answers with a made-up visit.
Keys choose the behaviour: "limit..." is out of quota, "bad..." is rejected, "down..." fails, anything else works.
"""
import asyncio
import base64
import io
import json
import os
import re
import wave

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI()
calls = []  # (service, model, body)
DELAY = float(os.getenv("FAKE_DELAY", "0"))

TURNS = [
    ("spk:0", "Good morning. What brings you in today?"),
    ("spk:1", "My name is Asha Verma, I am 34. My left ear has been hurting for four days and I cannot hear well."),
    ("spk:0", "Any discharge, fever or dizziness?"),
    ("spk:1", "A little fever yesterday. No discharge, no dizziness."),
    ("spk:0", "Temperature is 99.8. Left eardrum is red and bulging, right is normal. This is acute otitis media on the left. "
              "Take amoxicillin 500 three times a day after food for seven days, and paracetamol 650 if there is pain. "
              "Keep the ear dry. See me in a week."),
]


def problem(key):
    if not key or key.startswith("bad"):
        return JSONResponse({"error": {"message": "API key not valid. Please pass a valid API key."}}, 400)
    if key.startswith("limit"):
        return JSONResponse({"error": {"message": "Quota exceeded"}}, 429, {"retry-after": "600"})
    if key.startswith("down"):
        return JSONResponse({"error": {"message": "Internal error"}}, 500)


def reject(why):
    return JSONResponse({"error": {"message": why}}, 400)


def strict(schema):
    if schema.get("type") == "object":
        return schema.get("additionalProperties") is False and set(schema["required"]) == set(schema["properties"]) and all(map(strict, schema["properties"].values()))
    return strict(schema["items"]) if schema.get("type") == "array" else True


def loudness(data):
    with wave.open(io.BytesIO(data)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
        return max(memoryview(w.readframes(w.getnframes())).cast("h"), default=0)


def rows(prompt, quoted, typed=""):
    q = lambda said: {"said": said} if quoted else {}
    med = lambda *v: dict(zip(["name", "dose", "frequency", "timing", "duration", "notes"], v))
    blank = {"symptoms": [], "vitals": {k: "" for k in ("temp", "pulse", "bp", "spo2", "rr", "weight", "height", "sugar")}, "exam": [], "diagnosis": [], "meds": [], "tests": [], "advice": [],
             "refer": "", "followup_days": 0, "followup_said": "", "followup_note": "", "history": {k: [] for k in ("conditions", "medications", "allergies", "family", "lifestyle", "surgeries")}}
    if typed:
        low = typed.lower()
        if "fever" in low:
            blank["symptoms"] = [{"name": "Fever", "since": "3 days", "severity": "", "details": "", "absent": False, **q("fever")}]
        if "dolo" in low:
            blank["meds"] = [{**med("Tab. Dolo 650 mg", "1 tablet", "1-0-1", "", "3 days", ""), **q("dolo 650")}]
        if "htn" in low:
            blank["history"]["conditions"] = [{"name": "Hypertension", "present": True, "since": "5 years", "details": ""}]
        return blank
    return {**blank,
            "symptoms": [{"name": "Ear pain", "since": "4 days", "severity": "Moderate", "details": "Left", "absent": False, **q("My left ear has been hurting for four days")},
                         {"name": "Fever", "since": "1 day", "severity": "Mild", "details": "", "absent": False, **q("A little fever yesterday")},
                         {"name": "Dizziness", "since": "", "severity": "", "details": "", "absent": True, **q("no dizziness")}],
            "vitals": {**blank["vitals"], "temp": "99.8"},
            "exam": [{"name": "Ears", "details": "Left eardrum red and bulging, right normal", **q("Left eardrum is red and bulging")}],
            "diagnosis": [{"name": "Acute otitis media", "status": "Confirmed", "details": "Left", **q("acute otitis media on the left")}],
            "meds": [{**med("Cap. Amoxicillin 500 mg", "1 capsule", "1-1-1", "After food", "7 days", ""), **q("amoxicillin 500 three times a day after food")},
                     {**med("Tab. Paracetamol 650 mg", "1 tablet", "", "", "", "Only if pain"), **q("paracetamol 650 if there is pain")},
                     {**med("Tab. Cetirizine 10 mg", "1 tablet", "0-0-1", "", "5 days", ""), **q("cetirizine ten at night for five days")}],
            "advice": [{"name": "Keep the ear dry"}], "followup_days": 7, "followup_said": q("See me in a week").get("said", ""), "followup_note": "",
            "history": {**blank["history"], "allergies": []}}


def pad_answer(prompt, props):
    if "add" in props:
        said = prompt.rsplit("Doctor: ", 1)[1]
        if said.endswith("?"):
            return {"reply": "The patient is allergic to penicillin.", "add": rows("", False, " "), "remove": []}
        add = rows("", False, " ")
        add["tests"] = [{"name": "Complete blood count", "details": ""}]
        return {"reply": "I suggest adding a blood count.", "add": add, "remove": [{"part": "meds", "name": "Tab. Not On Pad"}]}
    if "patient" not in props:
        return rows("", True, re.search(r"<typed>\n(.*)\n</typed>", prompt, re.S)[1])
    labels = re.search(r"Speaker labels in the transcript: (.*)", prompt)
    roles = [{"id": x, "role": "Doctor" if x.startswith("Speaker 0") else "Patient"} for x in labels[1].split(", ")] if labels else []
    return {**rows(prompt, True), "checks": ["How often paracetamol may be taken was not said."], "patient": {"name": "Asha Verma", "age": "34", "sex": ""}, "speakers": roles}


def answer(prompt, schema):
    props = schema["properties"]
    med = lambda *v: dict(zip(["name", "dose", "frequency", "timing", "duration", "notes"], v))
    if "symptoms" in props or "add" in props:
        return pad_answer(prompt, props)
    if "points" in props:
        assert "<records>" in prompt
        return {"points": ["Diabetes for 3 years, on metformin", "Gastritis treated last month"], "alerts": ["Allergic to penicillin"]}
    if "lines" in props:
        lines = re.findall(r"^(\d+)\. (.*)$", prompt, re.M)
        return {"lines": [{"id": int(i), "text": "[" + prompt.split("into ")[1].split(".")[0] + "] " + (t.replace("7", "9") if "BREAK" in t else t)} for i, t in lines]}
    if "meals" in props:
        return {"title": "Light diet for reflux", "meals": [{"time": "8:00 am", "name": "Breakfast", "items": "2 idlis, sambar, no chutney"}, {"time": "1:00 pm", "name": "Lunch", "items": "2 rotis, dal, vegetables, curd"}],
                "avoid": ["Fried snacks", "More than 2 cups of tea"], "tips": ["Finish dinner by 8 pm"]}
    if "values" in props:
        return {"title": "Complete blood count", "date": "28 Dec 2026", "patient": "Asha Verma", "summary": "Mild anaemia. Other counts are normal.",
                "values": [{"name": "Haemoglobin", "value": "10.2", "unit": "g/dL", "range": "12 - 15", "flag": "Low"}, {"name": "Platelets", "value": "250000", "unit": "/uL", "range": "150000 - 400000", "flag": ""}]}
    if "ward_notes" in prompt:
        return {"sections": [{"title": "Reason for admission", "content": "Fever and breathlessness."}, {"title": "Hospital course", "content": "Improved on antibiotics."}, {"title": "Follow-up", "content": "In 1 week."}],
                "checks": ["Discharge medicines were not in the notes."]}
    if "edits" in props:
        said = prompt.rsplit("Doctor: ", 1)[1]
        if "remove" in said.lower():
            return {"reply": "I suggest removing the first section.", "edits": [{"action": "remove", "section_id": "s1", "title": "", "content": "", "medicines": []}]}
        if said.endswith("?"):
            return {"reply": "The left eardrum was red and bulging. The right was normal.", "edits": []}
        note = json.loads(re.search(r"<note>\n(.*)\n</note>", prompt)[1])
        target = next((x for x in note if "dvice" in x["title"]), note[0])
        return {"reply": "I suggest adding this to the advice.", "edits": [{"action": "replace", "section_id": target["id"], "title": target["title"],
                "content": (target["content"] + "\n- Return at once if there is swelling behind the ear").strip(), "medicines": []},
                {"action": "replace", "section_id": "s99", "title": "x", "content": "x", "medicines": []}]}
    if "about" in props:
        return {"name": "Ear, nose and throat visit", "about": "Ear, nose and throat findings with plan.", "sections": [
            {"title": "Complaints", "instruction": "Main complaint with side and duration.", "type": "text"},
            {"title": "Ear, nose and throat examination", "instruction": "Findings for each side.", "type": "text"},
            {"title": "Medicines", "instruction": "Everything prescribed.", "type": "meds"}]}
    text = {
        "complaint": "- Left ear pain for 4 days\n- Reduced hearing on the left", "history": "- Mild fever yesterday\n- No discharge or dizziness",
        "exam": "- Temperature 99.8 °F\n- Left eardrum red and bulging, right normal", "diagnosis": "- Acute otitis media, left",
        "advice": "- Keep the ear dry", "follow": "- Review in 1 week", "what you have": "You have an infection inside your left ear.",
        "medicines": "- Amoxicillin 500 mg: one capsule three times a day after food, for 7 days", "next visit": "In one week."}
    meds = [med("Cap. Amoxicillin 500 mg", "1 capsule", "1-1-1", "After food", "7 days", ""), med("Tab. Paracetamol 650 mg", "1 tablet", "", "", "", "Only if pain")]
    layout = re.findall(r"^(s\d+)\. (.*?)( \(medicines section: .*?\))?: ", prompt, re.M) or [("s1", "Complaints", ""), ("s2", "Prescription", " (")]
    sections = [{"id": i, "title": name, "content": "" if is_med else next((v for k, v in text.items() if k in name.lower()), ""), "medicines": meds if is_med else []}
                for i, name, is_med in layout]
    labels = re.search(r"Speaker labels in the transcript: (.*)", prompt)
    roles = [{"id": x, "role": "Doctor" if x.startswith("Speaker 0") else "Patient"} for x in labels[1].split(", ")] if labels else []
    return {"sections": sections, "checks": ["Paracetamol: how often it may be taken was not said."], "patient": {"name": "Asha Verma", "age": "34", "sex": ""}, "speakers": roles}


@app.get("/v1beta/models")
async def gemini_models(request: Request):
    return problem(request.headers.get("x-goog-api-key")) or {"models": []}


@app.get("/openai/v1/models")
async def groq_models(request: Request):
    return problem(request.headers.get("authorization", "").removeprefix("Bearer ")) or {"data": []}


@app.post("/v1beta/interactions")
async def interactions(request: Request):
    raw = await request.body()
    body = json.loads(raw)
    calls.append(("gemini", body["model"], body))
    if bad := problem(request.headers.get("x-goog-api-key")):
        return bad
    await asyncio.sleep(DELAY)
    if len(raw) > 20 * 1024 * 1024:
        return reject("Request is over 20 MB")
    if body.get("store") is not False:
        return reject("store must be false")
    if body["model"] == "gemini-transcribe-1":
        audio, config = body["input"][0], body["generation_config"]["transcription_config"]
        if audio["type"] != "audio" or audio["mime_type"] != "audio/wav" or len(config["custom_vocabulary"]) > 1000:
            return reject("Bad audio request")
        if loudness(base64.b64decode(audio["data"])) < 200:
            content = {"type": "text", "text": ""}
        elif config["mode"].get("diarization_mode") == "speaker":
            content = {"type": "text", "text": " ".join(t for _, t in TURNS), "annotations": [{"type": "word_info", "text": t, "speaker": s} for s, t in TURNS]}
        else:
            content = {"type": "text", "text": TURNS[sum(1 for c in calls if c[1] == "gemini-transcribe-1") % len(TURNS)][1]}
    else:
        fmt = body["response_format"]
        if fmt["mime_type"] != "application/json" or body["generation_config"]["thinking_level"] not in ("minimal", "low", "medium", "high"):
            return reject("Bad format request")
        prompt = body["input"]
        if isinstance(prompt, list):
            file, prompt = prompt[0], prompt[-1]["text"]
            if file["type"] != ("document" if file["mime_type"] == "application/pdf" else "image") or not base64.b64decode(file["data"]):
                return reject("Bad file")
        content = {"type": "text", "text": json.dumps(answer(prompt, fmt["schema"]))}
    return {"id": "x", "status": "completed", "steps": [{"type": "thought"}, {"type": "model_output", "content": [content]}]}


@app.post("/openai/v1/audio/transcriptions")
async def whisper(request: Request):
    form = await request.form()
    calls.append(("groq", form["model"], {k: v for k, v in form.items() if k != "file"}))
    if bad := problem(request.headers.get("authorization", "").removeprefix("Bearer ")):
        return bad
    if loudness(await form["file"].read()) < 200:
        return {"text": " Thank you.", "segments": [{"text": " Thank you.", "no_speech_prob": 0.9, "avg_logprob": -1.1}]}
    if "skips" in request.headers["authorization"] and ("all" in request.headers["authorization"] or "turbo" not in form["model"]):
        return {"text": "x", "segments": [{"text": " Since five years.", "start": 0, "end": 30}, {"text": " Come back in a week.", "start": 30, "end": 32}]}
    return {"text": "x", "segments": [{"start": 0, "end": 40, "text": " " + " ".join(t for _, t in TURNS), "no_speech_prob": 0.01, "avg_logprob": -0.1}]}


@app.post("/openai/v1/chat/completions")
async def chat(request: Request):
    body = await request.json()
    calls.append(("groq", body["model"], body))
    if bad := problem(request.headers.get("authorization", "").removeprefix("Bearer ")):
        return bad
    spec = body["response_format"]["json_schema"]
    if not (spec["strict"] and strict(spec["schema"])):
        return reject("Schema does not meet strict mode")
    made = answer(body["messages"][1]["content"], spec["schema"])
    key = request.headers["authorization"].removeprefix("Bearer ")
    if key.startswith("drops-"):  # real Groq does this now and then: it refuses its own answer because one field is absent
        gone = key.split("-")[1]
        if gone == "patient" or sum(c[0] == "groq" and "messages" in c[2] for c in calls) < 2:
            made.pop(gone, None)
            return JSONResponse({"error": {"message": "Generated JSON does not match the expected schema.", "code": "json_validate_failed", "failed_generation": json.dumps(made)}}, 400)
    return {"choices": [{"message": {"content": json.dumps(made)}}]}
