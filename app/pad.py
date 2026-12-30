"""The prescription pad: its shape, how AI output is merged into it, and the check against what was actually said."""
import re
import unicodedata
from datetime import date, timedelta
from difflib import SequenceMatcher

from . import medical

VITALS = [
    {"key": "temp", "name": "Temperature", "unit": "°F"}, {"key": "pulse", "name": "Pulse", "unit": "/min"}, {"key": "bp", "name": "Blood pressure", "unit": "mmHg"},
    {"key": "spo2", "name": "SpO₂", "unit": "%"}, {"key": "rr", "name": "Breathing rate", "unit": "/min"}, {"key": "weight", "name": "Weight", "unit": "kg"},
    {"key": "height", "name": "Height", "unit": "cm"}, {"key": "sugar", "name": "Blood sugar", "unit": "mg/dL"},
]
ROWS = {
    "symptoms": ["name", "since", "severity", "details"], "exam": ["name", "details"], "diagnosis": ["name", "code", "status", "details"],
    "meds": ["name", "dose", "frequency", "timing", "duration", "notes"], "tests": ["name", "details"], "advice": ["name"],
}
HISTORY = {"conditions": ["name", "status", "since", "details"], "medications": ["name", "details"], "allergies": ["name", "details"],
           "family": ["name", "details"], "lifestyle": ["name", "details"], "surgeries": ["name", "details"]}
TITLES = {"symptoms": "Symptoms", "exam": "Examination", "diagnosis": "Diagnosis", "meds": "Medicines", "tests": "Tests", "advice": "Advice"}


def _s(v, limit=2000):
    return str(v if v is not None else "").strip()[:limit]


def _rows(items, fields):
    out = []
    for x in items if isinstance(items, list) else []:
        x = {"name": x} if isinstance(x, str) else x
        if not isinstance(x, dict) or not _s(x.get("name")):
            continue
        row = {f: _s(x.get(f)) for f in fields}
        if x.get("absent") is True:
            row["absent"] = True
        for extra in ("said", "unsure"):
            if _s(x.get(extra)):
                row[extra] = _s(x[extra], 400)
        out.append(row)
    return out[:80]


def clean(pad):
    """Accepts anything and returns a well-formed pad."""
    pad = pad if isinstance(pad, dict) else {}
    vitals = pad.get("vitals") if isinstance(pad.get("vitals"), dict) else {}
    follow = pad.get("followup") if isinstance(pad.get("followup"), dict) else {}
    out = {k: _rows(pad.get(k), f) for k, f in ROWS.items()}
    out["vitals"] = {v["key"]: _s(vitals.get(v["key"]), 20) for v in VITALS}
    out["followup"] = {"date": _s(follow.get("date"), 10), "note": _s(follow.get("note"), 500)}
    if _s(follow.get("unsure")):
        out["followup"]["unsure"] = _s(follow["unsure"], 400)
    out["refer"], out["private"] = _s(pad.get("refer")), _s(pad.get("private"), 5000)
    return out


def clean_history(h):
    h = h if isinstance(h, dict) else {}
    out = {k: _rows(h.get(k), f) for k, f in HISTORY.items()}
    for c in out["conditions"]:
        c["status"] = "N" if c["status"] == "N" else "Y"
    out["none"] = bool(h.get("none"))
    return out


def _key(part, name):
    return medical.generic(name) if part in ("meds", "medications") else re.sub(r"\W+", " ", name.lower()).strip()


def _merge_rows(part, old, new):
    added = []
    for row in new:
        match = next((o for o in old if _key(part, o["name"]) == _key(part, row["name"])), None)
        if match is None:
            old.append(row)
            added.append(row["name"])
        else:  # keep what the doctor typed; only fill what is still blank
            filled = [k for k, v in row.items() if v and not match.get(k) and k not in ("unsure", "said")]
            for k in filled:
                match[k] = row[k]
            if filled:
                added.append(row["name"])
    return added


def merge(pad, new):
    """Adds `new` to `pad`. Returns (pad, names added)."""
    pad, new, added = clean(pad), clean(new), {}
    for part in ROWS:
        got = _merge_rows(part, pad[part], new[part])
        if got:
            added[part] = got
    for k, v in new["vitals"].items():
        if v and not pad["vitals"][k]:
            pad["vitals"][k] = v
            added.setdefault("vitals", []).append(k)
    for k in ("date", "note"):
        if new["followup"][k] and not pad["followup"][k]:
            pad["followup"][k] = new["followup"][k]
            added["followup"] = [k]
            if k == "date" and new["followup"].get("unsure"):
                pad["followup"]["unsure"] = new["followup"]["unsure"]
    if new["refer"] and not pad["refer"]:
        pad["refer"], added["refer"] = new["refer"], ["refer"]
    return pad, added


def merge_history(old, new):
    old, new, added = clean_history(old), clean_history(new), []
    for part in HISTORY:
        added += _merge_rows(part, old[part], new[part])
    if added:
        old["none"] = False
    return old, added


def empty(pad):
    pad = clean(pad)
    return not (any(pad[k] for k in ROWS) or any(pad["vitals"].values()) or pad["followup"]["date"] or pad["followup"]["note"] or pad["refer"])


# ---------- What the AI wrote, against what was said ----------

def _words(text):
    kept = "".join(c if unicodedata.category(c)[0] in "LMN" or c == "." else " " for c in text.lower())
    return [w.strip(".") for w in kept.split() if w.strip(".")]


def heard(said, spoken):
    """True when the quoted words really occur close together in the transcript."""
    want = _words(said)
    if not want:
        return False
    if " ".join(want) in " ".join(spoken):
        return True
    size, need = len(want) + 6, max(1, round(len(want) * 0.7))
    pool = set(want)
    return any(len(pool & set(spoken[i:i + size])) >= min(need, len(pool)) for i in range(0, max(1, len(spoken) - 2)))


NUMBERS = """0 zero शून्य|1 one a an once ek एक|2 two twice do दो|3 three thrice teen tin तीन|4 four char chaar चार|5 five paanch panch पांच पाँच|6 six chhe chhah chah छह छः छे|7 seven saat सात
8 eight aath आठ|9 nine nau नौ|10 ten das दस|12 twelve barah बारह|15 fifteen pandrah पंद्रह पन्द्रह|20 twenty bees बीस|30 thirty tees तीस"""
NUMBERS = {w: line.split()[0] for line in re.split(r"[|\n]", NUMBERS) for w in line.split()}
UNITS = """day days din dino dinon दिन दिनों|week weeks hafte hafta haphte हफ्ते हफ्ता हफ्तों हफते हफता सप्ताह|month months mahine mahina maheene महीने महीना माह|year years saal sal साल|hour hours ghante ghanta घंटे घंटा
ml millilitre millilitres milliliter एमएल मिली|mg milligram milligrams मिलीग्राम एमजी"""
UNITS = {w: line.split()[0] for line in re.split(r"[|\n]", UNITS) for w in line.split()}


def _plain(text):
    """Words with numbers as digits and units in English, so that "एक महीने" and "1 month" are the same."""
    text = unicodedata.normalize("NFC", text).replace("\u093c", "")  # "हफ़्ते" and "हफ्ते" are the same word
    text = re.sub(r"(\d)([^\W\d])", r"\1 \2", re.sub(r"(\d),(?=\d)", r"\1", text.replace("/", " ")))  # 5ml, 1,200
    return [UNITS.get(w, NUMBERS.get(w, w)) for w in _words(text)]


def _amounts(words):
    """[(place, amount)] for every length of time, dose or larger number. Small bare numbers are left out: "do" is also "give" in Hindi."""
    out = []
    for i, w in enumerate(words):
        if re.fullmatch(r"\d+(\.\d+)?", w):
            unit = words[i + 1] if i + 1 < len(words) and words[i + 1] in UNITS.values() else ""
            if unit in ("day", "week", "month", "year", "hour", "ml") and (w, unit) != ("1", "day"):  # "twice a day" is not a length of time
                out.append((i, f"{w} {unit}"))
            elif float(w) >= 10 or "." in w or unit == "mg":
                out.append((i, w))
    return out


def doubts(first, second):
    """Amounts in `first` that the second listener heard differently at the same point of the conversation."""
    if not second.strip():
        return []
    one, two = _plain(first), _plain(second)
    a, b = _amounts(one), _amounts(two)
    same = SequenceMatcher(None, [x for _, x in a], [x for _, x in b], autojunk=False)
    odd = [x for op, i, j, _, _ in same.get_opcodes() if op in ("replace", "delete") for x in a[i:j]]
    if not odd:
        return []
    # When an amount is said more than once, the words around it show which one was heard differently.
    agreed = {i for m in SequenceMatcher(None, one, two, autojunk=False).get_matching_blocks() for i in range(m.a, m.a + m.size)}
    out = []
    for place, amount in odd:
        others = [(i, x) for i, x in a if x == amount and not {i, i + (" " in x)} <= agreed]
        out += others or [(place, amount)]
    return sorted(set(out))


def doubted(said, first, found):
    """The doubted amount inside the words a row was taken from, or ""."""
    want, words = _plain(said), _plain(first)
    places = [i for i in range(len(words) - len(want) + 1) if words[i:i + len(want)] == want] if want else []  # a short quote can occur twice
    inside = {x for _, x in _amounts(want)}
    hit = next((x for i, x in found if (any(at <= i < at + len(want) for at in places) if places else x in inside)), "")
    n, _, unit = hit.partition(" ")
    return f"{n} {unit}{'' if n == '1' or unit == 'ml' else 's'}" if unit else hit


# ---------- A medicine line against the words it was taken from ----------

MORE = """11 eleven gyarah gyaarah ग्यारह|14 fourteen chaudah चौदह|18 eighteen atharah अठारह|21 twentyone ikkis इक्कीस|25 pachees pachis पच्चीस|45 paintalis पैंतालीस|60 sixty saath साठ|90 ninety nabbe नब्बे
day d रोज़ाना|week wk wks|month mth mths|hour hr hrs ghante ghanta ghanton घंटे घंटा घंटों घण्टे"""
MORE = {w.replace("\u093c", ""): line.split()[0] for line in re.split(r"[|\n]", MORE) for w in line.split()}
SLOTS = {w: line.split()[0] for line in """morning subah subha savere सुबह सवेरे breakfast|noon afternoon dopahar dopeher dophar दोपहर lunch|evening shaam sham शाम
night raat raatko रात bedtime dinner sote सोते""".replace("\n", "|").split("|") for w in line.split()}
PER = r"(day|week|month)"
IN = r"(?:mein|main|me|mai|में|मे)"
TIMES = r"(?:times?|baar|bar|बार|टाइम|दफा|dafa)"
OFTEN = [rf"\b(\d) (?:{TIMES} )?(?:in )?(?:1|per|every|each|har|हर) {PER}\b", rf"\b{PER} {IN} (\d)\b", rf"\b(\d) (?:{TIMES} )?(daily|weekly|monthly)\b"]
DOSE = """tablet tablets tab tabs goli goliyan golian गोली गोलियां गोलियाँ capsule capsules cap caps कैप्सूल|ml|mg|spoon spoons teaspoon teaspoons tsp chammach chamach चम्मच|drop drops boond बूंद बूँद
puff puffs पफ|sachet sachets|unit units यूनिट"""
DOSE = {w: line.split()[0] for line in re.split(r"[|\n]", DOSE) for w in line.split()}


def _line(text):
    """Like _plain, and also reads the short forms doctors type, such as "x5d"."""
    return " ".join(MORE.get(w, w) for w in _plain(re.sub(r"\bx\s*(?=\d)", " ", text.lower())))


def _often(text):
    """{(how many times, "day" or "week" or "month")} said in this text, and the text without those words."""
    out, rest = set(), text
    for m in re.finditer(r"\b(?:every|har|हर) (\d+) hour\b", rest):
        if 0 < int(m[1]) <= 24:
            out.add((24 // int(m[1]), "day"))
    for rule in OFTEN:
        for m in re.finditer(rule, rest):
            a, b = m.groups()
            n, per = (a, b) if a.isdigit() else (b, a)
            out.add((int(n), {"daily": "day", "weekly": "week", "monthly": "month"}.get(per, per)))
        rest = re.sub(rule, " ", rest)
    for m in re.finditer(r"\b[0-3](?: [0-3]){2,3}\b", rest):  # 1-0-1
        out.add((sum(x != "0" for x in m[0].split()), "day"))
    for w in rest.split():
        plain = HOW_OFTEN.get(w) if w in ("bd", "bid", "bds", "tds", "tid", "qid", "qds", "od", "qd", "hs") else None
        if plain:
            out.add((1 if plain == "Once a day" else sum(x != "0" for x in plain.split("-")), "day"))
    if not out:
        out = {(int(n), "day") for n in re.findall(rf"\b([2-6]) {TIMES}\b", rest)}
    if not out and (parts := {SLOTS[w] for w in rest.split() if w in SLOTS}):
        out = {(len(parts), "day")}
    return out, rest


def _lengths(text):
    """Every length of time in days. "A week" and "1 week" and "7 days" are the same."""
    out, words = set(), text.split()
    for i, w in enumerate(words):
        if w in ("day", "week", "month"):
            n = words[i - 1] if i and re.fullmatch(r"\d{1,3}", words[i - 1]) else "1" if w != "day" else ""
            if n:
                out.add(int(n) * {"day": 1, "week": 7, "month": 30}[w])
    return out


def _doses(text):
    words = [DOSE.get(w, w) for w in text.split()]
    return {(float(n), unit) for n, unit in zip(words, words[1:]) if unit in DOSE.values() and re.fullmatch(r"\d+(\.\d+)?", n)}


def differs(m, source):
    """The part of a medicine line that is not what was said, or "". The AI can write another number than the one it quotes."""
    said, whole = _line(_s(m.get("said"))), _line(source)
    if not said:
        return ""
    at = whole.find(said)
    near = " ".join(whole[at + len(said):].split()[:20]) if at >= 0 else ""  # a short quote stops before the days

    def wrong(find, written):
        want = find(_line(written))
        heard_here = find(said) or find(near)
        return bool(want and heard_here and not want & heard_here)

    often, length, dose = _s(m.get("frequency")), _s(m.get("duration")), _s(m.get("dose"))
    if wrong(lambda t: _often(t)[0], HOW_OFTEN.get(often.lower().replace(".", ""), often)):
        return often
    times = re.fullmatch(r"(\S)-(\S)-(\S)", HOW_OFTEN.get(often.lower().replace(".", ""), often))  # "at night" is not 1-0-0
    heard_at = {"night" if x == "evening" else x for x in (SLOTS.get(w) for w in said.split()) if x}
    if times and heard_at and len(heard_at) == sum(x != "0" for x in times.groups()) and heard_at != {x for x, n in zip(("morning", "noon", "night"), times.groups()) if n != "0"}:
        return often
    if wrong(lambda t: _lengths(_often(t)[1]), length):
        return length
    readable = all("LATIN" in (n := unicodedata.name(c, "")) or "DEVANAGARI" in n for c in whole if c.isalpha())
    if readable and (want := _lengths(_line(length))) and not want & _lengths(whole):
        return length
    # "10 mg" and "1 tablet" can both be true, so only the same kind of amount is compared.
    return dose if any(wrong(lambda t: {n for n, u in _doses(t) if u == unit}, dose) for _, unit in _doses(_line(dose))) else ""


FORMS = {"tablet": "Tab.", "tablets": "Tab.", "tab": "Tab.", "capsule": "Cap.", "capsules": "Cap.", "cap": "Cap.", "syrup": "Syp.", "syp": "Syp.", "injection": "Inj.", "inj": "Inj."}


def _neat(name):
    """"tablet dolo 650" as a doctor writes it: "Tab. Dolo 650"."""
    first, _, rest = name.partition(" ")
    form = FORMS.get(first.lower().strip(".")) if rest else None
    return f"{form} {rest[:1].upper() + rest[1:]}" if form else name[:1].upper() + name[1:]


HOW_OFTEN = {"1-0-1": "bd|bid|bds|twice a day|twice daily|two times a day|2 times a day", "1-1-1": "tds|tid|thrice a day|thrice daily|three times a day|three times daily|3 times a day",
             "1-1-1-1": "qid|qds|four times a day|four times daily|4 times a day", "0-0-1": "hs|at bedtime|at night|once at night", "Once a day": "od|qd|once daily",
             "Only when needed": "sos|prn"}
HOW_OFTEN = {word: plain for plain, words in HOW_OFTEN.items() for word in words.split("|")}


def from_ai(raw, source, day=None, second=""):
    """Turns the AI's answer into a pad, adds codes from our own list, and marks whatever cannot be traced to `source`,
    or was heard differently by the `second` listener."""
    spoken = _words(source)
    digits = set(re.findall(r"\d+(?:\.\d+)?", " ".join(spoken)))
    found = doubts(source, second or "")
    for part in ("symptoms", "exam", "diagnosis", "meds", "tests"):
        for row in raw.get(part) or []:
            row.pop("unsure", None)
            if not heard(row.get("said") or "", spoken):
                row["unsure"] = "Not found in the recording. Please confirm."
            elif part == "meds":
                missing = [n for n in re.findall(r"\d+(?:\.\d+)?", row.get("name") or "") if n not in digits]
                if missing:
                    row["unsure"] = f"The strength ({', '.join(missing)}) was not heard clearly. Please confirm."
            if part == "meds" and not row.get("unsure") and (odd := differs(row, source)):
                row["unsure"] = f"This line says “{odd}”, but something else was heard. Please confirm."
            if not row.get("unsure") and (odd := doubted(row["said"], source, found)):
                row["unsure"] = f"“{odd}” was not heard clearly. Please confirm."
    for row in raw.get("meds") or []:
        if not row.get("unsure") and (like := medical.nearest(_s(row.get("name")))):
            row["unsure"] = f"BolRx does not know this name. Did you mean {like}?"
    for row in raw.get("meds") or []:  # patients cannot read "BD" or "TDS"
        often = _s(row.get("frequency"))
        row["frequency"] = HOW_OFTEN.get(often.lower().replace(".", ""), often)
    for row in raw.get("diagnosis") or []:
        row["code"] = medical.code_for("diagnosis", row.get("name"))
    pad = clean(raw)
    for part in ("symptoms", "exam", "diagnosis", "meds", "tests"):
        for row in pad[part]:
            row["name"] = _neat(row["name"]) if part == "meds" else row["name"][:1].upper() + row["name"][1:]
    for v in VITALS:
        value = pad["vitals"][v["key"]]
        if value and any(n not in digits or n in {x.split()[0] for _, x in found} for n in re.findall(r"\d+(?:\.\d+)?", value)):
            raw.setdefault("checks", []).append(f"{v['name']} {value} {v['unit']} was not heard clearly.")
    days = raw.get("followup_days")
    if isinstance(days, int) and 0 < days <= 730:
        pad["followup"]["date"] = ((date.fromisoformat(day) if day else date.today()) + timedelta(days=days)).isoformat()
        said = _s(raw.get("followup_said"))
        odd = doubted(said, source, found)
        if odd or not heard(said, spoken):
            pad["followup"]["unsure"] = f"“{odd or said or 'When to come back'}” was not heard clearly. Please confirm the date."
    pad["followup"]["note"] = pad["followup"]["note"] or _s(raw.get("followup_note"), 500)
    h = raw.get("history") if isinstance(raw.get("history"), dict) else {}
    for c in h.get("conditions") or []:
        c["status"] = "Y" if c.get("present", True) else "N"
    return pad, clean_history(h)


# ---------- As text ----------

def med_line(m):
    return ", ".join(x for x in [m["name"], m["dose"], m["frequency"], m["timing"], m["duration"] and f"for {m['duration']}", m["notes"]] if x)


def row_line(part, r):
    if part == "meds":
        return med_line(r)
    if part == "symptoms" and r.get("absent"):
        return f"No {r['name'][:1].lower() + r['name'][1:]}"
    extra = [r.get("since") and f"since {r['since']}", r.get("severity"), r.get("status"), r.get("details")]
    return r["name"] + (f" ({', '.join(x for x in extra if x)})" if any(extra) else "")


def text(pad):
    pad, out = clean(pad), []
    vit = [f"{v['name']} {pad['vitals'][v['key']]} {v['unit']}" for v in VITALS if pad["vitals"][v["key"]]]
    for part in ROWS:
        if part == "exam" and vit:
            out.append("Vitals: " + ", ".join(vit))
        if pad[part]:
            out.append(TITLES[part] + ":\n" + "\n".join(f"- {row_line(part, r)}" for r in pad[part]))
    if pad["refer"]:
        out.append("Refer to: " + pad["refer"])
    if pad["followup"]["date"] or pad["followup"]["note"]:
        out.append("Follow-up: " + " ".join(x for x in (pad["followup"]["date"], pad["followup"]["note"]) if x))
    return "\n".join(out)


def history_text(h):
    h = clean_history(h)
    out = []
    for part, title in [("conditions", "Known conditions"), ("medications", "Takes regularly"), ("allergies", "ALLERGIES"), ("surgeries", "Operations"),
                        ("family", "Family history"), ("lifestyle", "Habits")]:
        items = [f"{r['name']}{' since ' + r['since'] if r.get('since') else ''}{' (' + r['details'] + ')' if r['details'] else ''}" for r in h[part] if r.get("status") != "N"]
        if items:
            out.append(f"{title}: " + "; ".join(items))
        no = [r["name"] for r in h[part] if r.get("status") == "N"]
        if no:
            out.append("Does not have: " + ", ".join(no))
    return "\n".join(out)
