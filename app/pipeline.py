"""From recorded pieces to finished notes.

The browser sends the recording as short 16 kHz mono WAV pieces, cut at pauses. Each piece is saved to disk
first, then transcribed for the live text. When the visit ends, "best" quality transcribes the whole recording
again in long stretches so the speakers can be told apart, and then each note is written.
"""
import array
import asyncio
import io
import logging
import shutil
import time
import wave
from difflib import SequenceMatcher

from . import ai, config, db, pad

log = logging.getLogger("bolrx")
RATE = 16_000
PART_MS = 7 * 60_000  # keeps one request under Gemini's 20 MB limit and well inside the 15 minute speaker limit

_live: dict[str, set[asyncio.Task]] = {}
_jobs: set[asyncio.Task] = set()


MISSED = "A part of the recording could not be heard, so something may be missing. Listen to it on the Transcript tab, then add what is missing."


class BadAudio(ValueError):
    pass


def read_wav(data: bytes) -> bytes:
    """Returns the samples of a 16 kHz mono 16-bit WAV, or raises BadAudio."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
                raise BadAudio("Audio must be 16 kHz mono 16-bit WAV.")
            return w.readframes(w.getnframes())
    except (wave.Error, EOFError):
        raise BadAudio("This is not a readable WAV file.")


def make_wav(samples: bytes) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
        w.writeframes(samples)
    return out.getvalue()


def spawn(coro):
    task = asyncio.create_task(coro)
    _jobs.add(task)
    task.add_done_callback(_jobs.discard)
    return task


def message(e: Exception) -> str:
    if isinstance(e, ai.AiError):
        return e.public
    log.exception("Unexpected error", exc_info=e)
    return "Something went wrong in the app. Try again."


def chunk_path(sid, seq):
    return db.audio() / sid / f"{seq:05d}.wav"


def full_audio(sid) -> bytes:
    return make_wav(b"".join(read_wav(p.read_bytes()) for p in sorted((db.audio() / sid).glob("*.wav"))))


def drop_audio(sid):
    shutil.rmtree(db.audio() / sid, ignore_errors=True)


# ---------- While recording ----------

def add_chunk(sid, seq, data, speech, live):
    ms = len(read_wav(data)) * 1000 // (RATE * 2)
    path = chunk_path(sid, seq)
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(data)
    db.run("INSERT INTO chunks (session_id, seq, ms, speech) VALUES (?, ?, ?, ?) ON CONFLICT(session_id, seq) DO UPDATE SET ms = excluded.ms, speech = excluded.speech, text = NULL, error = ''",
           sid, seq, ms, int(speech))
    if live and speech:
        task = asyncio.create_task(_live_text(sid, seq, data))
        _live.setdefault(sid, set()).add(task)
        task.add_done_callback(lambda t: _live.get(sid, set()).discard(t))


async def _live_text(sid, seq, data):
    options = db.one("SELECT options FROM sessions WHERE id = ?", sid)["options"]
    try:
        turns = await ai.transcribe(config.keys(), data, options.get("languages", []), db.settings()["words"])
        text, error = " ".join(x["text"] for x in turns), ""
    except Exception as e:
        text, error = None, message(e)
    db.run("UPDATE chunks SET text = ?, error = ? WHERE session_id = ? AND seq = ?", text, error, sid, seq)


# ---------- After the visit ----------

def _parts(chunks):
    """Groups pieces into stretches of up to PART_MS, leaving out silent ones."""
    parts, size = [[]], 0
    for c in chunks:
        if not c["speech"]:
            continue
        if parts[-1] and size + c["ms"] > PART_MS:
            parts.append([])
            size = 0
        parts[-1].append(c)
        size += c["ms"]
    return [p for p in parts if p]


def fill_gaps(turns, second, least=6):
    """Puts back what the first listener skipped and the second one heard. Spelling differs between the two, so only
    places where the second has clearly more words count."""
    words = [(i, j, w) for i, t in enumerate(turns) for j, w in enumerate(t["text"].split())]
    plain = lambda w: pad.unicodedata.normalize("NFC", w).lower().replace("\u093c", "").strip(".,?!।…\"'")
    other = second.split()
    same = SequenceMatcher(None, [plain(w) for _, _, w in words], [plain(w) for w in other], autojunk=False)
    # Single words that match by chance inside a skipped stretch must not cut it into pieces.
    solid = [b for b in same.get_matching_blocks() if b.size >= 2] + [same.get_matching_blocks()[-1]]
    gaps, a, b = [], 0, 0
    for m in solid:
        if (m.b - b) - 1.6 * (m.a - a) >= least:
            gaps.append((a, m.a, " ".join(other[b:m.b])))
        a, b = m.a + m.size, m.b + m.size
    for a, end, text in reversed(gaps):
        i, j = words[a][:2] if a < len(words) else (len(turns), 0)
        extra = [{"speaker": "", "text": text}]
        if i < len(turns) and j:
            t = turns[i]
            cut = t["text"].split()
            extra = [{**t, "text": " ".join(cut[:j])}, *extra, {**t, "text": " ".join(cut[j:])}]
            turns = turns[:i] + extra + turns[i + 1:]
        else:
            turns = turns[:i] + extra + turns[i:]
    return turns


async def _transcribe_all(s):
    chunks = s["chunks"]
    parts = _parts(chunks)
    if not parts:
        return []
    best = s["options"].get("quality") != "fast"
    have_live = all(c["text"] is not None for c in chunks if c["speech"])
    live = ai.merge_turns([{"speaker": "", "text": c["text"] or ""} for c in chunks])
    if not best and have_live:
        return live
    turns, second = [], []
    try:
        for i, part in enumerate(parts):
            wav = make_wav(b"".join(read_wav(chunk_path(s["id"], c["seq"]).read_bytes()) for c in part))
            languages = s["options"].get("languages", [])
            got, again = await asyncio.gather(ai.transcribe(config.keys(), wav, languages, db.settings()["words"], diarize=best),
                                              ai.listen_again(config.keys(), wav, languages) if best else asyncio.sleep(0, ""))
            # When one listener heard far less than the other, it missed a stretch. Never lose words: keep the fuller one.
            if len(again.split()) * 0.6 > sum(len(t["text"].split()) for t in got) and ai.NOT_HEARD not in again:
                got, again = [{"speaker": "", "text": again}], ""
            elif again and ai.NOT_HEARD not in again:
                got = await asyncio.to_thread(fill_gaps, got, again)
            second.append(again)
            # Speaker numbers restart in every part, so keep them apart until the note writer works out who is who.
            for t in got:
                speaker = t["speaker"].replace("spk:", "Speaker ")
                turns.append({**t, "speaker": f"{speaker} (part {i + 1})" if speaker and len(parts) > 1 else speaker})
    except ai.AiError:
        if have_live and live:
            return live
        raise
    again, words = " ".join(second), sum(len(t["text"].split()) for t in turns)
    if all(second) and len(again.split()) > words * 0.6:  # a second listener that missed much of the visit would doubt everything
        db.update("sessions", s["id"], second=again)
    return turns


def patient_line(p):
    return ", ".join(x for x in [p["name"], p["age"] and f"age {p['age']}", p["sex"]] if x) if p else ""


def note_text(note):
    if note["pad"]:
        return pad.text(note["pad"]["pad"])
    out = []
    for x in note["sections"]:
        body = "\n".join("- " + pad.med_line(m) for m in x["meds"]) if x["type"] == "meds" else x["content"]
        if body:
            out.append(f"{x['title']}:\n{body}")
    return "\n".join(out)


def _day(ms):
    return time.strftime("%d %b %Y", time.localtime(ms / 1000))


def record_text(r):
    s = r["summary"]
    if not s:
        return ""
    values = "; ".join(f"{v['name']} {v['value']} {v['unit']}{' (' + v['flag'] + ')' if v['flag'] else ''}" for v in s.get("values") or [])
    return f"Report: {s.get('title') or r['name']}{', ' + s['date'] if s.get('date') else ''}\n{s.get('summary', '')}\n{values}".strip()


def patient_context(pid, skip_visit="", visits=4):
    """What is already known about a patient, as text for the AI."""
    p = db.patient(pid)
    if not p:
        return ""
    out = [pad.history_text(p["history"])]
    for v in db.rows(f"SELECT * FROM visits v WHERE patient_id = ? AND id != ? AND status = 'done' AND {db.mine('v')} ORDER BY day DESC, created_at DESC LIMIT ?", pid, skip_visit or "", visits):
        out.append(f"Visit on {v['day']}:\n{pad.text(v['pad'])}")
    out += [record_text(r) for r in db.rows(f"SELECT * FROM records r WHERE patient_id = ? AND {db.mine('r')} AND summary != 'null' ORDER BY created_at DESC LIMIT 6", pid)]
    out += [f"{a['name']} on {_day(a['created_at'])}: {a['result']}. {a['alert']}" for a in db.rows(f"SELECT * FROM assessments a WHERE patient_id = ? AND {db.mine('a')} ORDER BY created_at DESC LIMIT 6", pid)]
    return "\n\n".join(x for x in out if x)


def context_for(s):
    out = [patient_context(s["patient_id"], s["visit_id"]) if s["patient_id"] else "", s["context"],
           f"Notes the doctor typed during the visit:\n{s['jotted']}" if s["jotted"] else ""]
    out += [record_text(r) for r in (db.get("records", i) for i in s["files"]) if r and r["patient_id"] != s["patient_id"]]
    for other in s["linked"]:
        n = db.one("SELECT n.*, s.created_at AS visit FROM notes n JOIN sessions s ON s.id = n.session_id WHERE n.session_id = ? AND n.status = 'ready' ORDER BY n.created_at LIMIT 1", other)
        if n:
            out.append(f"Earlier visit on {_day(n['visit'])}:\n{note_text(n)}")
    return "\n\n".join(x for x in out if x)


def sound_quality(chunks):
    """Judges the recording itself, so the doctor knows when to move the microphone."""
    peaks, power, count, clipped = [], 0, 0, 0
    for path in chunks:
        samples = array.array("h", read_wav(path.read_bytes()))[::16]
        if samples:
            peaks.append(max(max(samples), -min(samples)))
            power += sum(x * x for x in samples)
            clipped += sum(1 for x in samples if abs(x) > 32_000)
            count += len(samples)
    if not count:
        return ""
    level = (power / count) ** 0.5
    return "Too loud" if clipped / count > 0.01 else "Too quiet" if level < 250 or max(peaks) < 1500 else "Good"


async def write_note(note_id):
    n = db.one("SELECT * FROM notes WHERE id = ?", note_id)
    s = db.session(n["session_id"])
    db.update("notes", note_id, status="writing", error="")
    try:
        template = db.template(n["template_id"])
        if not template:
            raise ai.AiError("This note format was deleted. Choose another one.")
        o = s["options"]
        about = (s["transcript"], patient_line(s["patient"]), context_for(s), o.get("note_language", "English"), o.get("mode", "consultation"),
                 o.get("quality", "best"), db.settings()["style"])
        if template["kind"] == "pad":
            r = await ai.write_pad(config.keys(), *about)
            filled, history = pad.from_ai(r, " ".join(t["text"] for t in s["transcript"]) + " " + s["jotted"], second=s["second"] and s["second"] + " " + s["jotted"])
            db.update("notes", note_id, status="ready", pad={"pad": filled, "history": history}, checks=r["checks"], name=template["name"])
        else:
            r = await ai.write_note(config.keys(), template, *about)
            db.update("notes", note_id, status="ready", sections=r["sections"], checks=r["checks"], name=template["name"])
        if any(ai.NOT_HEARD in t["text"] for t in s["transcript"]):
            db.update("notes", note_id, checks=[MISSED, *r["checks"]])
        return r
    except Exception as e:
        db.update("notes", note_id, status="failed", error=message(e))
        return None


async def _finish(sid, again):
    try:
        s = db.session(sid)
        if again or not s["transcript"]:
            db.update("sessions", sid, stage="transcribing", second="", sound=await asyncio.to_thread(sound_quality, [chunk_path(sid, c["seq"]) for c in s["chunks"] if c["speech"]]))
            if _live.get(sid):
                await asyncio.gather(*_live.pop(sid), return_exceptions=True)
                s = db.session(sid)
            transcript = await _transcribe_all(s)
            if not transcript:
                raise ai.AiError("No speech was heard in this recording. Test your microphone, then record again.")
            db.update("sessions", sid, transcript=transcript)
        db.update("sessions", sid, stage="writing")
        todo = [n["id"] for n in s["notes"] if again or n["status"] != "ready"]
        for tid in s["options"].get("templates") or ["pad"]:
            t = db.template(tid)
            if t and not any(n["template_id"] == tid for n in s["notes"]):
                nid = db.new_id()
                db.insert("notes", id=nid, session_id=sid, template_id=tid, name=t["name"], status="writing", created_at=db.now() + len(todo))
                todo.append(nid)
        results = await asyncio.gather(*(write_note(i) for i in todo))
        good = next((r for r in results if r), None)
        if todo and not good:
            raise ai.AiError(db.one("SELECT error FROM notes WHERE id = ?", todo[0])["error"])
        if good:
            fresh = db.session(sid)
            roles = good["speakers"]
            if roles:
                db.update("sessions", sid, transcript=ai.merge_turns([{**t, "speaker": roles.get(t["speaker"], t["speaker"])} for t in fresh["transcript"]]))
            if not fresh["patient_id"] and good["patient"].get("name"):
                db.update("sessions", sid, suggested=good["patient"])
        db.update("sessions", sid, status="ready", stage="", error="")
        clean_audio()
    except Exception as e:
        db.update("sessions", sid, status="failed", stage="", error=message(e))


def finish(sid, again=False):
    db.update("sessions", sid, status="processing", stage="transcribing", error="")
    spawn(_finish(sid, again))


def clean_audio():
    """Deletes recordings older than the doctor chose to keep. Unfinished visits keep theirs."""
    limit = db.now() - int(db.settings()["audio_days"]) * 86_400_000
    for s in db.rows("SELECT id FROM sessions WHERE status = 'ready' AND created_at <= ?", limit):
        if (db.audio() / s["id"]).exists():
            drop_audio(s["id"])
