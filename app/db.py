"""Storage: one SQLite file plus audio and record folders for each clinic, kept outside the program folder so updates never touch them.

On a doctor's own computer there is one clinic, right in the data folder. Online, every clinic has its own folder and its
own database file under data/clinics, so one clinic's records can never appear in another's.
"""
import json
import re
import sqlite3
import time
import uuid
from datetime import date

from . import config, here, restore
from .templates import BUILT_IN

SCHEMA = """
PRAGMA journal_mode = WAL; PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS doctors (id TEXT PRIMARY KEY, name TEXT NOT NULL, qualification TEXT NOT NULL DEFAULT '', speciality TEXT NOT NULL DEFAULT '',
  reg_no TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS patients (id TEXT PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL, age TEXT NOT NULL DEFAULT '', dob TEXT NOT NULL DEFAULT '',
  sex TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '', address TEXT NOT NULL DEFAULT '', blood TEXT NOT NULL DEFAULT '', abha TEXT NOT NULL DEFAULT '',
  history TEXT NOT NULL DEFAULT '{}', summary TEXT NOT NULL DEFAULT 'null', sample INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS visits (id TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id) ON DELETE CASCADE, doctor_id TEXT REFERENCES doctors(id),
  day TEXT NOT NULL, slot TEXT NOT NULL DEFAULT '', token INTEGER NOT NULL DEFAULT 0, kind TEXT NOT NULL DEFAULT 'walkin', status TEXT NOT NULL DEFAULT 'waiting',
  service TEXT NOT NULL DEFAULT '', amount INTEGER NOT NULL DEFAULT 0, paid INTEGER NOT NULL DEFAULT 0, pay_mode TEXT NOT NULL DEFAULT 'Cash',
  tags TEXT NOT NULL DEFAULT '[]', desk_note TEXT NOT NULL DEFAULT '', pad TEXT NOT NULL DEFAULT '{}', lang TEXT NOT NULL DEFAULT 'English',
  tr TEXT NOT NULL DEFAULT '{}', canvas TEXT NOT NULL DEFAULT '[]', diet TEXT NOT NULL DEFAULT 'null', no_rx INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL, arrived_at INTEGER, started_at INTEGER, ended_at INTEGER);
CREATE INDEX IF NOT EXISTS visits_day ON visits(day);
CREATE INDEX IF NOT EXISTS visits_patient ON visits(patient_id);
CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, patient_id TEXT REFERENCES patients(id) ON DELETE CASCADE, visit_id TEXT REFERENCES visits(id) ON DELETE SET NULL,
  status TEXT NOT NULL DEFAULT 'draft', stage TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '', options TEXT NOT NULL DEFAULT '{}',
  context TEXT NOT NULL DEFAULT '', jotted TEXT NOT NULL DEFAULT '', linked TEXT NOT NULL DEFAULT '[]', files TEXT NOT NULL DEFAULT '[]',
  transcript TEXT NOT NULL DEFAULT '[]', suggested TEXT NOT NULL DEFAULT 'null', sound TEXT NOT NULL DEFAULT '', rating INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS sessions_time ON sessions(created_at DESC);
CREATE TABLE IF NOT EXISTS chunks (session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE, seq INTEGER NOT NULL,
  ms INTEGER NOT NULL, speech INTEGER NOT NULL, text TEXT, error TEXT NOT NULL DEFAULT '', PRIMARY KEY (session_id, seq));
CREATE TABLE IF NOT EXISTS notes (id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  template_id TEXT NOT NULL, name TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'ready', error TEXT NOT NULL DEFAULT '',
  sections TEXT NOT NULL DEFAULT '[]', pad TEXT NOT NULL DEFAULT 'null', checks TEXT NOT NULL DEFAULT '[]', created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS chat (id INTEGER PRIMARY KEY, owner TEXT NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS templates (id TEXT PRIMARY KEY, body TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sets (id TEXT PRIMARY KEY, name TEXT NOT NULL, pad TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS used (kind TEXT NOT NULL, name TEXT NOT NULL COLLATE NOCASE, row TEXT NOT NULL, times INTEGER NOT NULL DEFAULT 1, at INTEGER NOT NULL, PRIMARY KEY (kind, name));
CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id) ON DELETE CASCADE, visit_id TEXT, name TEXT NOT NULL,
  mime TEXT NOT NULL, size INTEGER NOT NULL, summary TEXT NOT NULL DEFAULT 'null', created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS assessments (id TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id) ON DELETE CASCADE, visit_id TEXT, name TEXT NOT NULL,
  answers TEXT NOT NULL DEFAULT '[]', result TEXT NOT NULL DEFAULT '', alert TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS stays (id TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id) ON DELETE CASCADE, doctor_id TEXT, ward TEXT NOT NULL DEFAULT '',
  bed TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '', rounds TEXT NOT NULL DEFAULT '[]', sections TEXT NOT NULL DEFAULT '[]',
  admitted_at INTEGER NOT NULL, discharged_at INTEGER);
CREATE TABLE IF NOT EXISTS doctor_files (patient_id TEXT NOT NULL REFERENCES patients(id) ON DELETE CASCADE, doctor_id TEXT NOT NULL, history TEXT NOT NULL DEFAULT '{}',
  summary TEXT NOT NULL DEFAULT 'null', PRIMARY KEY (patient_id, doctor_id));
CREATE TABLE IF NOT EXISTS shares (patient_id TEXT NOT NULL REFERENCES patients(id) ON DELETE CASCADE, from_doctor TEXT NOT NULL, to_doctor TEXT NOT NULL, at INTEGER NOT NULL,
  PRIMARY KEY (patient_id, from_doctor, to_doctor));
CREATE TABLE IF NOT EXISTS papers (doctor_id TEXT PRIMARY KEY REFERENCES doctors(id), mime TEXT NOT NULL, data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS ai_use (day TEXT NOT NULL, service TEXT NOT NULL, times INTEGER NOT NULL, PRIMARY KEY (day, service));
"""


class Store:
    """One clinic's records."""

    def __init__(self, folder):
        self.folder, self.audio, self.files = folder, folder / "audio", folder / "records"
        for f in (self.audio, self.files):
            f.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(folder / "bolrx.db", check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        prepare(self.db)


def prepare(d):
    """Creates what is missing, and brings files from earlier versions up to date."""
    new = config.ONLINE and not d.execute("SELECT 1 FROM sqlite_master WHERE name = 'doctor_files'").fetchone()
    d.executescript(SCHEMA)
    has = lambda table: {r[1] for r in d.execute(f"PRAGMA table_info({table})")}
    if "second" not in has("sessions"):
        d.execute("ALTER TABLE sessions ADD COLUMN second TEXT NOT NULL DEFAULT ''")
    if "signature" not in has("doctors"):  # it used to be one signature for the whole clinic, whoever the doctor was
        d.execute("ALTER TABLE doctors ADD COLUMN signature TEXT NOT NULL DEFAULT ''")
        saved = d.execute("SELECT value FROM settings WHERE key = 'print'").fetchone()
        look = json.loads(saved[0]) if saved else {}
        if look.pop("signature", ""):
            d.execute("UPDATE doctors SET signature = ? WHERE id = (SELECT id FROM doctors WHERE active = 1 ORDER BY created_at, rowid LIMIT 1)", (json.loads(saved[0])["signature"],))
        if saved:
            d.execute("UPDATE settings SET value = ? WHERE key = 'print'", (json.dumps(look, ensure_ascii=False),))
    if "paper" not in has("doctors"):  # how a doctor's own prescription pad is used. The picture of it is in papers.
        d.execute("ALTER TABLE doctors ADD COLUMN paper TEXT NOT NULL DEFAULT '{}'")
    d.executescript("CREATE INDEX IF NOT EXISTS records_visit ON records(visit_id); CREATE INDEX IF NOT EXISTS records_patient ON records(patient_id);")
    if "consent" not in has("patients"):
        d.execute("ALTER TABLE patients ADD COLUMN consent INTEGER NOT NULL DEFAULT 0")
    for table in ("sessions", "records", "assessments"):  # whose it is: the doctor of the visit, or else of the patient's latest visit
        if "doctor_id" not in has(table):
            d.execute(f"ALTER TABLE {table} ADD COLUMN doctor_id TEXT NOT NULL DEFAULT ''")
            d.execute(f"""UPDATE {table} SET doctor_id = COALESCE((SELECT v.doctor_id FROM visits v WHERE v.id = {table}.visit_id),
                (SELECT v.doctor_id FROM visits v WHERE v.patient_id = {table}.patient_id ORDER BY v.day DESC, v.created_at DESC LIMIT 1), {FIRST}, '')""")
    if new:
        separate(d)


FIRST = "(SELECT id FROM doctors WHERE active = 1 ORDER BY created_at, rowid LIMIT 1)"


def separate(d):
    """Online, each doctor has their own file for a patient. Patients who have none yet, such as those from a doctor's own
    computer, get one for every doctor who saw them. Only allergies stay common to the clinic, because they keep patients safe."""
    for p in d.execute("SELECT id, history, summary FROM patients p WHERE NOT EXISTS (SELECT 1 FROM doctor_files f WHERE f.patient_id = p.id)").fetchall():
        seen = {r[0] for t in ("visits", "stays", "sessions", "records", "assessments") for r in d.execute(f"SELECT DISTINCT doctor_id FROM {t} WHERE patient_id = ?", (p[0],)) if r[0]}
        for doctor in seen or {r[0] for r in d.execute(f"SELECT {FIRST}") if r[0]}:
            d.execute("INSERT INTO doctor_files VALUES (?, ?, ?, ?)", (p[0], doctor, p[1], p[2]))
        d.execute("UPDATE patients SET history = ?, summary = 'null' WHERE id = ?", (json.dumps({"allergies": json.loads(p[1]).get("allergies") or []}, ensure_ascii=False), p[0]))


def recover(d):
    """Only when the server starts: anything interrupted can be finished again; the audio is already on disk."""
    d.execute("UPDATE sessions SET status = 'failed', stage = '', error = 'BolRx was closed before this note was finished. Press Try again.' WHERE status = 'processing'")
    d.execute("UPDATE notes SET status = 'failed', error = 'BolRx was closed before this note was finished.' WHERE status = 'writing'")


_open = {}  # clinic id -> Store
if not config.ONLINE:
    if said := restore.run(config.DATA):
        print(f"  {said}\n", flush=True)
    _open[""] = Store(config.DATA)


def clinic_store(cid):
    if cid not in _open:
        if not re.fullmatch(r"[0-9a-f-]{36}", cid):
            raise ValueError("not a clinic id")
        _open[cid] = Store(config.DATA / "clinics" / cid)
    return _open[cid]


def _store():
    """The clinic this request belongs to. Online there is no default: without a signed-in clinic this fails."""
    found = here.store.get()
    if found is None:
        if config.ONLINE:
            raise RuntimeError("No clinic is set for this request.")
        found = _open[""]
    return found


def folder():
    return _store().folder


def audio():
    return _store().audio


def files():
    return _store().files


JSON_COLUMNS = {"paper", "options", "linked", "files", "transcript", "suggested", "sections", "checks", "pad", "history", "tags", "canvas", "diet", "tr", "summary",
                "rounds", "answers", "row"}


def now():
    return int(time.time() * 1000)


def today():
    return date.today().isoformat()


def new_id():
    return str(uuid.uuid4())


def _row(r):
    return {k: json.loads(r[k]) if k in JSON_COLUMNS and r[k] is not None else r[k] for k in r.keys()} if r else None


def rows(sql, *args):
    return [_row(r) for r in _store().db.execute(sql, args)]


def one(sql, *args):
    return _row(_store().db.execute(sql, args).fetchone())


def get(table, id):
    return one(f"SELECT * FROM {table} WHERE id = ?", id)


def run(sql, *args):
    return _store().db.execute(sql, args)


def _encode(k, v):
    return json.dumps(v, ensure_ascii=False) if k in JSON_COLUMNS else v


def insert(table, **fields):
    run(f"INSERT INTO {table} ({', '.join(fields)}) VALUES ({', '.join('?' * len(fields))})", *[_encode(k, v) for k, v in fields.items()])


def update(table, id, **fields):
    if fields:
        run(f"UPDATE {table} SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?", *[_encode(k, v) for k, v in fields.items()], id)


def backup_to(path, folder):
    """Safe while the clinic is working, and from another thread."""
    copy, live = sqlite3.connect(path), sqlite3.connect(folder / "bolrx.db")
    live.backup(copy)
    copy.close(), live.close()


# ---------- Each doctor's own patients. Online only: on one doctor's own computer there are no such limits. ----------

def mine(t, shared=True):
    """The SQL condition for rows of table alias `t` that this person may read: their own, and what a colleague shared with them."""
    who = here.scope()
    if who is None:
        return "1"
    if not re.fullmatch(r"[0-9a-f-]{36}", who):
        return "0"
    own = f"{t}.doctor_id = '{who}'"
    return f"({own} OR EXISTS (SELECT 1 FROM shares x WHERE x.patient_id = {t}.patient_id AND x.from_doctor = {t}.doctor_id AND x.to_doctor = '{who}'))" if shared else own


def readable(table, id, shared=True):
    return bool(one(f"SELECT 1 AS x FROM {table} t WHERE t.id = ? AND {mine('t', shared)}", id))


def knows(pid):
    """Is this one of the doctor's own patients?"""
    who = here.scope()
    return who is None or bool(one("SELECT 1 AS x FROM doctor_files WHERE patient_id = ? AND doctor_id = ?", pid, who))


def open_file(pid, doctor):
    if config.ONLINE and doctor:
        run("INSERT OR IGNORE INTO doctor_files (patient_id, doctor_id) VALUES (?, ?)", pid, doctor)


def patient(pid):
    """A patient with this doctor's own medical history and summary."""
    p = get("patients", pid)
    if p and here.scope() is not None:
        f = one("SELECT history, summary FROM doctor_files WHERE patient_id = ? AND doctor_id = ?", pid, here.scope()) or {"history": {}, "summary": None}
        p["history"], p["summary"] = {**f["history"], "allergies": p["history"].get("allergies") or []}, f["summary"]
    return p


def save_history(pid, history, doctor=""):
    who = doctor or here.scope()
    if who is None:
        return update("patients", pid, history=history)
    open_file(pid, who)
    update("patients", pid, history={"allergies": history.get("allergies") or []})
    run("UPDATE doctor_files SET history = ? WHERE patient_id = ? AND doctor_id = ?", _encode("history", history), pid, who)


def save_summary(pid, made):
    if here.scope() is None:
        return update("patients", pid, summary=made)
    run("UPDATE doctor_files SET summary = ? WHERE patient_id = ? AND doctor_id = ?", _encode("summary", made), pid, here.scope())


def author(pid=None, vid=None):
    """Whose record something new is: the doctor's who adds it or, when the desk adds it, the doctor's of the visit."""
    if here.scope():
        return here.scope()
    r = one("SELECT doctor_id FROM visits WHERE id = ?", vid) if vid else one("SELECT doctor_id FROM visits WHERE patient_id = ? ORDER BY day DESC, created_at DESC LIMIT 1", pid) if pid else None
    return (r or {}).get("doctor_id") or next((d["id"] for d in doctors()), "")


# ---------- Settings ----------

DEFAULTS = {
    "onboarded": False,
    "clinic": {"name": "", "address": "", "phone": "", "logo": "", "upi": "", "upi_name": ""},
    "print": {"style": "modern", "color": "#0b6b5d", "size": "A4", "text": 11, "top": 0, "footer": "", "header": True, "said_no": True, "generic": True, "hide": []},
    "defaults": {"languages": [], "note_language": "English", "templates": ["pad"], "quality": "best", "mode": "consultation"},
    "conditions": ["Diabetes mellitus", "Hypertension", "Thyroid disorder", "Asthma", "Heart disease", "Kidney disease", "Smoking", "Alcohol"],
    "vitals": ["temp", "pulse", "bp", "spo2", "rr", "weight", "height", "sugar"],
    "services": [{"name": "Consultation", "price": 500}, {"name": "Follow-up", "price": 300}],
    "tags": ["Urgent", "Senior citizen", "Insurance"],
    "library": [x["id"] for x in BUILT_IN if x["starter"]],
    "words": [], "style": "", "live_text": True, "consent": True, "audio_days": 7, "chime": True, "notify": False, "mic": "", "lock_minutes": 15,
}


# Online these belong to each person. Everything else is the clinic's.
PERSONAL = {"defaults", "style", "live_text", "chime", "notify", "mic"}


def _saved(key):
    r = _store().db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return json.loads(r["value"]) if r else None


def settings():
    out = {}
    for k, default in DEFAULTS.items():
        saved = _saved(k)
        if k in PERSONAL and here.me("id"):
            mine = _saved(f"{k}:{here.me('id')}")
            saved = saved if mine is None else mine
        out[k] = default if saved is None else {**default, **saved} if isinstance(default, dict) else saved
    return out


def save_setting(key, value):
    run("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", key, json.dumps(value, ensure_ascii=False))


def save_settings(patch):
    current = settings()
    for k, v in patch.items():
        if k in DEFAULTS:
            save_setting(f"{k}:{here.me('id')}" if k in PERSONAL and here.me("id") else k, {**current[k], **v} if isinstance(DEFAULTS[k], dict) else v)
    return settings()


def count_use(service):
    if config.ONLINE and here.store.get() is None:  # the provider checking the keys
        return
    run("INSERT INTO ai_use VALUES (?, ?, 1) ON CONFLICT(day, service) DO UPDATE SET times = times + 1", today(), service)


def used_today():
    return one("SELECT COALESCE(SUM(times), 0) AS n FROM ai_use WHERE day = ?", today())["n"]


def over_limit():
    """Online, each clinic has a daily limit, so that one clinic cannot spend everything."""
    limit = here.me("ai_per_day")
    return limit is not None and used_today() >= limit


# ---------- Shared look-ups ----------

def doctors():
    return rows("SELECT * FROM doctors WHERE active = 1 ORDER BY created_at, rowid")


def next_code():
    n = _store().db.execute("SELECT COALESCE(MAX(CAST(SUBSTR(code, 3) AS INTEGER)), 1000) + 1 FROM patients").fetchone()[0]
    return f"BR{n}"


def templates():
    mine = [{**json.loads(r["body"]), "id": r["id"], "mine": True, "saved": True, "group": "My formats"}
            for r in _store().db.execute("SELECT id, body FROM templates ORDER BY created_at")]
    library = set(settings()["library"]) | {"pad"}
    return mine + [{**x, "saved": x["id"] in library} for x in BUILT_IN]


def template(id):
    return next((x for x in templates() if x["id"] == id), None)


def chat(owner):
    return rows("SELECT role, text FROM chat WHERE owner = ? ORDER BY id", owner)


def session(id):
    s = get("sessions", id)
    if not s:
        return None
    s["patient"] = patient(s["patient_id"]) if s["patient_id"] else None
    s["notes"] = rows("SELECT * FROM notes WHERE session_id = ? ORDER BY created_at, rowid", id)
    s["chunks"] = rows("SELECT seq, ms, speech, text, error FROM chunks WHERE session_id = ? ORDER BY seq", id)
    s["chat"] = chat(id)
    s["has_audio"] = any((audio() / id).glob("*.wav"))
    return s


def session_list(search="", patient="", visit=""):
    like = f"%{search}%"
    return rows(f"""
        SELECT s.id, s.status, s.stage, s.error, s.created_at, s.patient_id, s.visit_id, p.name, p.age, p.sex,
          (SELECT COALESCE(SUM(ms), 0) FROM chunks c WHERE c.session_id = s.id) AS ms
        FROM sessions s LEFT JOIN patients p ON p.id = s.patient_id
        WHERE {mine("s")} AND (?1 = '' OR s.patient_id = ?1) AND (?3 = '' OR s.visit_id = ?3) AND (?2 = '%%' OR p.name LIKE ?2 OR p.phone LIKE ?2 OR s.transcript LIKE ?2
          OR EXISTS (SELECT 1 FROM notes n WHERE n.session_id = s.id AND (n.sections LIKE ?2 OR n.pad LIKE ?2)))
        ORDER BY s.created_at DESC LIMIT 300""", patient, like, visit)
