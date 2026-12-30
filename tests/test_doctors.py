"""Doctors of one clinic do not see each other's patients. Also opening a clinic yourself, and sign-in codes."""
import re
import sqlite3

import pytest

from app import accounts, config, db
from tests.conftest import set_keys
from tests.test_online import GOOD, browser, clinic, every_route, finish, run_admin, server, staff, token_in, visit  # noqa: F401
from tests.test_scribe import tone

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40
SECRET = ("HIVSECRET", "MEDSECRET", "PRIVSECRET", "WARDSECRET", "SUMSECRET")


def doctor_id(b):
    return b.get("/api/boot").json()["me"]["doctor_id"]


@pytest.fixture
def three(client, clinic):  # noqa: F811
    owner = clinic()
    return owner, staff(client, owner, "doctor", "Dr A"), staff(client, owner, "doctor", "Dr B")


def full(b, name="Meera", phone="98200 11111"):
    """One patient with something of every kind."""
    v = b.post("/api/visits", json={"patient": {"name": name, "phone": phone}, "amount": 500, "status": "ongoing"}).json()
    pid, vid = v["patient_id"], v["id"]
    b.put(f"/api/patients/{pid}/history", json={"conditions": [{"name": "HIVSECRET"}], "allergies": [{"name": "Penicillin"}]})
    b.patch(f"/api/visits/{vid}", json={"pad": {"meds": [{"name": "MEDSECRET"}], "private": "PRIVSECRET"}})
    rid = b.post(f"/api/patients/{pid}/records?name=SUMSECRET&visit={vid}", content=PNG).json()["id"]
    sid = b.post("/api/sessions", json={"visit_id": vid}).json()["id"]
    b.post(f"/api/sessions/{sid}/audio?seq=0", content=tone())
    done = finish(b, sid)
    form = next(x for x in b.get("/api/boot").json()["assessments"])
    aid = b.post(f"/api/patients/{pid}/assessments", json={"id": form["id"], "picks": [0] * len(form["questions"])}).json()["id"]
    stay = b.post("/api/stays", json={"patient_id": pid, "ward": "A", "bed": name, "reason": "WARDSECRET"}).json()["id"]
    return {"pid": pid, "vid": vid, "rid": rid, "sid": sid, "aid": aid, "stay": stay, "nid": done["notes"][0]["id"]}


def address(path, x):
    ids = {**x, "sid": x["stay"]} if path.startswith("/api/stays") else x
    return re.sub(r"{(\w+)}", lambda m: ids.get(m[1], "x"), path)


ABOUT_A_PATIENT = [(m, p) for m, p in every_route() if re.search(r"{(pid|vid|rid|aid|nid)}|/api/(sessions|stays)/{sid}", p)]


def test_no_address_opens_a_colleagues_patient(client, three):
    owner, a, b = three
    x = full(a)
    before = a.get(f"/api/patients/{x['pid']}").text
    assert len(ABOUT_A_PATIENT) > 35
    front = {("GET", "/api/patients/{pid}"), ("PUT", "/api/patients/{pid}"), ("POST", "/api/patients/{pid}/records"), ("PATCH", "/api/visits/{vid}")}
    for who in (b, owner):
        for method, path in ABOUT_A_PATIENT:
            if who is owner and (method, path) in front:
                continue
            r = who.request(method, address(path, x), json={"name": "x", "text": "x", "given": True, "doctor_id": doctor_id(who)} if method != "GET" else None)
            assert r.status_code in (404, 422), (method, path, r.status_code)
            assert not any(s in r.text for s in SECRET)
        # and naming them inside a request
        mine = visit(who, "Own")
        s = who.post("/api/sessions", json={"visit_id": mine["id"]}).json()["id"]
        assert who.post("/api/sessions", json={"visit_id": x["vid"]}).status_code == 404 and who.post("/api/sessions", json={"patient_id": x["pid"]}).status_code == 404
        assert who.patch(f"/api/sessions/{s}", json={"patient_id": x["pid"]}).status_code == 404
        assert who.patch(f"/api/sessions/{s}", json={"linked": [x["sid"], s], "files": [x["rid"]]}).json()["linked"] == [s] and who.get(f"/api/sessions/{s}").json()["files"] == []
        assert who.post(f"/api/visits/{mine['id']}/add", json={"note_id": x["nid"]}).status_code == 404
        assert who.post("/api/stays", json={"patient_id": x["pid"]}).status_code == 404
        assert who.post(f"/api/patients/{mine['patient_id']}/records?visit={x['vid']}", content=PNG).status_code == 404
        seen = "".join(who.get(p).text for p in ("/api/patients", "/api/queue", "/api/sessions", "/api/sessions?search=SECRET", f"/api/sessions?patient={x['pid']}", "/api/stays", "/api/boot",
                                                  "/api/calendar?start=2000-01-01&end=2099-01-01", "/api/payments?start=2000-01-01&end=2099-01-01", f"/api/patients/{x['pid']}"))
        assert not any(s in seen for s in SECRET)
        assert not any("SECRET" in str(t) for t in who.get("/api/analytics?start=2020-01-01&end=2030-01-01").json()["top"].values())
    assert b.post("/api/visits", json={"patient_id": x["pid"]}).status_code == 404
    assert "Meera" not in b.get("/api/patients").text + b.get("/api/queue").text + b.get("/api/payments?start=2000-01-01&end=2099-01-01").text
    assert a.get(f"/api/patients/{x['pid']}").text == before


def test_the_owner_runs_the_clinic_without_reading_prescriptions(client, three):
    owner, a, b = three
    x = full(a, "Fee Payer")
    row = next(v for v in owner.get("/api/queue").json()["visits"] if v["id"] == x["vid"])
    assert row["other"] and row["name"] == "Fee Payer" and set(row["pad"]) == {"vitals"}
    path = f"/api/visits/{x['vid']}"
    assert owner.patch(path, json={"pad": {"meds": []}}).status_code == 403 and owner.patch(path, json={"status": "done"}).status_code == 403
    a.patch(path, json={"status": "done"})
    assert owner.patch(path, json={"paid": True, "pay_mode": "UPI"}).json() == {"ok": True}
    q = f"/api/analytics?start={db.today()}&end={db.today()}"
    assert owner.get(q).json()["income"] == 500 and a.get(q).json()["income"] == 500 and b.get(q).json()["income"] == 0
    p = owner.get(f"/api/patients/{x['pid']}").json()
    assert p["limited"] and p["history"] == {"allergies": [{"name": "Penicillin", "details": ""}]} and len(p["visits"]) == 1 and p["records"] == []
    assert owner.put(f"/api/patients/{x['pid']}", json={"name": "Fee Payer", "phone": "1"}).json()["limited"]


def test_one_patient_two_doctors(client, three):
    owner, a, b = three
    desk = staff(client, owner, "reception")
    x = full(a, "Shared Person")
    v = desk.post("/api/visits", json={"patient_id": x["pid"], "doctor_id": doctor_id(b)})  # the same day, for a second opinion
    assert v.status_code == 200, v.text
    p = b.get(f"/api/patients/{x['pid']}")
    assert not any(s in p.text for s in SECRET) and "Penicillin" in p.text and len(p.json()["visits"]) == 1
    b.put(f"/api/patients/{x['pid']}/history", json={"conditions": [{"name": "Asthma of B"}], "allergies": [{"name": "Penicillin"}, {"name": "Latex"}]})
    mine = a.get(f"/api/patients/{x['pid']}").json()["history"]
    assert [c["name"] for c in mine["conditions"]] == ["HIVSECRET"] and [c["name"] for c in mine["allergies"]] == ["Penicillin", "Latex"]
    assert b.delete(f"/api/patients/{x['pid']}").status_code == 200  # only B's part goes
    still = a.get(f"/api/patients/{x['pid']}").json()
    assert len(still["visits"]) == 1 and still["records"] and still["stays"] and still["sessions"] and still["assessments"]
    assert b.get(f"/api/patients/{x['pid']}").status_code == 404
    again = b.post("/api/patients", json={"name": "shared person", "phone": "+91 98200-11111"}).json()
    assert again["id"] == x["pid"]  # not entered twice, and still nothing of A's
    assert not any(s in b.get(f"/api/patients/{x['pid']}").text for s in SECRET)


def test_sharing_with_a_colleague(client, three):
    owner, a, b = three
    x = full(a, "Referred")
    assert a.post(f"/api/patients/{x['pid']}/share", json={"doctor_id": doctor_id(a)}).status_code == 404
    assert a.post(f"/api/patients/{x['pid']}/share", json={"doctor_id": doctor_id(b)}).status_code == 200
    got = b.get(f"/api/patients/{x['pid']}").json()
    assert got["history"]["conditions"][0]["name"] == "HIVSECRET" and got["visits"][0]["pad"]["meds"][0]["name"] == "MEDSECRET" and got["records"]
    assert b.get(f"/api/visits/{x['vid']}").json()["shared"] and b.get(f"/api/records/{x['rid']}/file").status_code == 200
    for method, path in ABOUT_A_PATIENT:
        if method != "GET" and "{pid}" not in path:
            assert b.request(method, address(path, x), json={}).status_code == 403, (method, path)
    assert owner.get(f"/api/visits/{x['vid']}").status_code == 404
    assert [d["name"] for d in a.get(f"/api/patients/{x['pid']}").json()["shared"]] == ["Dr B"]
    a.request("DELETE", f"/api/patients/{x['pid']}/share/{doctor_id(b)}")
    assert b.get(f"/api/visits/{x['vid']}").status_code == 404
    assert "Shared a patient with a colleague" in owner.get("/api/log").text


def test_a_doctor_leaves(client, three):
    owner, a, b = three
    x, did = full(a, "Orphan"), doctor_id(a)
    to_b = {"doctor_id": doctor_id(b)}
    assert owner.post(f"/api/doctors/{did}/handover", json=to_b).status_code == 409  # not behind a working doctor's back
    assert b.post(f"/api/doctors/{did}/handover", json=to_b).status_code == 403
    assert owner.post("/api/staff", json={"name": "Spy", "login": "spy@example.com", "role": "doctor", "doctor_id": did}).status_code == 409
    owner.patch(f"/api/staff/{a.uid}", json={"active": False})
    assert owner.post(f"/api/doctors/{did}/handover", json=to_b).json() == {"patients": 1}
    assert b.get(f"/api/visits/{x['vid']}").json()["pad"]["meds"][0]["name"] == "MEDSECRET" and owner.get(f"/api/visits/{x['vid']}").status_code == 404


def test_changing_the_doctor_before_the_visit(client, three):
    owner, a, b = three
    v = visit(a, "Moves Over")
    assert a.patch(f"/api/visits/{v['id']}", json={"doctor_id": doctor_id(b)}).status_code == 200
    assert a.get(f"/api/visits/{v['id']}").status_code == 404 and b.get(f"/api/visits/{v['id']}").status_code == 200
    x = full(a, "Written")
    assert a.patch(f"/api/visits/{x['vid']}", json={"doctor_id": doctor_id(b)}).status_code == 409


def test_admitting_is_for_the_doctor_who_does_it(client, three):
    owner, a, b = three
    s = a.post("/api/stays", json={"patient": {"name": "In"}, "doctor_id": doctor_id(owner)}).json()
    assert s["doctor_id"] == doctor_id(a) and [y["id"] for y in a.get("/api/stays").json()] == [s["id"]] and b.get("/api/stays").json() == [] == owner.get("/api/stays").json()


def test_an_owner_who_is_not_a_doctor(client, clinic):  # noqa: F811
    first = clinic()
    m, v = staff(client, first, "owner", "Manager"), visit(first, "Someone", amount=300)
    first.patch(f"/api/visits/{v['id']}", json={"pad": {"meds": [{"name": "MEDSECRET"}]}, "status": "done", "paid": True})
    day = f"?start={db.today()}&end={db.today()}"
    seen = [m.get(p) for p in ("/api/boot", "/api/queue", "/api/patients", f"/api/patients/{v['patient_id']}", "/api/payments" + day, "/api/analytics" + day, "/api/staff", "/api/log")]
    assert all(r.status_code == 200 for r in seen) and "MEDSECRET" not in "".join(r.text for r in seen) and seen[5].json()["income"] == 300
    assert m.get(f"/api/visits/{v['id']}").status_code == 403 and m.get("/api/sessions").status_code == 403
    assert m.patch("/api/settings", json={"clinic": {"phone": "1"}}).status_code == 200


def test_a_local_backup_becomes_the_doctors_own_patients(client, clinic, capsys, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "ONLINE", False)
    v = client.post("/api/visits", json={"patient": {"name": "Moved In"}}).json()
    client.put(f"/api/patients/{v['patient_id']}/history", json={"conditions": [{"name": "Gout"}], "allergies": [{"name": "Dust"}]})
    (tmp_path / "b.zip").write_bytes(client.get("/api/backup").content)
    monkeypatch.setattr(config, "ONLINE", True)
    owner = clinic("Import")
    other = staff(client, owner, "doctor", "Dr Else")
    run_admin("import", owner.title, str(tmp_path / "b.zip"), capsys=capsys)
    p = owner.get(f"/api/patients/{v['patient_id']}").json()
    assert "limited" not in p and p["history"]["conditions"][0]["name"] == "Gout" and other.get(f"/api/patients/{v['patient_id']}").status_code == 404


def test_older_files_are_brought_up_to_date(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ONLINE", False)
    d = sqlite3.connect(tmp_path / "old.db", isolation_level=None)
    db.prepare(d)
    for t in ("doctor_files", "shares"):
        d.execute(f"DROP TABLE {t}")
    d.executescript("ALTER TABLE sessions DROP COLUMN doctor_id; ALTER TABLE records DROP COLUMN doctor_id; ALTER TABLE assessments DROP COLUMN doctor_id; ALTER TABLE patients DROP COLUMN consent;")
    d.execute("INSERT INTO doctors (id, name, created_at) VALUES ('d1', 'One', 1), ('d2', 'Two', 2)")
    d.execute("""INSERT INTO patients (id, code, name, history, created_at) VALUES ('p', 'BR1', 'Old', '{"conditions": [{"name": "Gout"}], "allergies": [{"name": "Dust"}]}', 1), ('q', 'BR2', 'Never seen', '{}', 1)""")
    d.execute("INSERT INTO visits (id, patient_id, doctor_id, day, created_at) VALUES ('v', 'p', 'd2', '2026-01-01', 1)")
    d.execute("INSERT INTO sessions (id, patient_id, visit_id, created_at) VALUES ('s', 'p', 'v', 1), ('t', NULL, NULL, 1)")
    monkeypatch.setattr(config, "ONLINE", True)
    db.prepare(d), db.prepare(d)
    assert d.execute("SELECT id, doctor_id FROM sessions ORDER BY id").fetchall() == [("s", "d2"), ("t", "d1")]
    assert d.execute("SELECT patient_id, doctor_id FROM doctor_files ORDER BY 1").fetchall() == [("p", "d2"), ("q", "d1")]
    assert "Gout" not in d.execute("SELECT history FROM patients WHERE id = 'p'").fetchone()[0]
    d.close()


# ---------- Opening a clinic, and sign-in codes ----------

def test_opening_a_clinic_with_the_code(client, monkeypatch):
    b = browser(client)
    new = {"code": "open sesame 9", "clinic": "Self Made", "name": "Dr Self", "login": "self@example.com", "password": GOOD}
    assert "signup" not in b.get("/api/boot").json() and b.post("/api/signup", json=new).status_code == 404
    monkeypatch.setenv("BOLRX_SIGNUP_CODE", "short")
    assert b.post("/api/signup", json={**new, "code": "short"}).status_code == 404
    monkeypatch.setenv("BOLRX_SIGNUP_CODE", "open sesame 9")
    assert b.get("/api/boot").json()["signup"] and b.post("/api/signup", json={**new, "code": "wrong"}).status_code == 403 and b.post("/api/signup", json={**new, "password": "short"}).status_code == 422
    assert b.post("/api/signup", json=new).status_code == 200
    boot = b.get("/api/boot").json()
    assert boot["me"]["role"] == "owner" and boot["me"]["ai_per_day"] == 300 and boot["settings"]["clinic"]["name"] == "Self Made"
    assert b.post("/api/start", json={"doctor": {"name": "Dr Self"}, "examples": True}).status_code == 200
    assert len([p for p in b.get("/api/patients").json() if not p.get("limited")]) == 2 and b.get("/api/queue").json()["visits"]
    assert browser(client).post("/api/signup", json={**new, "clinic": "Other"}).status_code == 409 and browser(client).post("/api/signup", json={**new, "login": "x@example.com"}).status_code == 409
    c = browser(client)
    for _ in range(6):
        last = c.post("/api/signup", json={**new, "code": "guess"}).status_code
    assert last == 429


def test_sign_in_codes(client, clinic, capsys, monkeypatch):  # noqa: F811
    assert accounts._code("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", 1) == "287082"  # from RFC 6238
    owner = clinic()
    doc = staff(client, owner, "doctor", "Dr Code")
    made = doc.post("/api/me/second").json()
    clock = [accounts._now()]
    monkeypatch.setattr(accounts, "_now", lambda: clock[0])
    code = lambda: accounts._code(made["secret"], clock[0] // 30)
    on = {"password": GOOD, "secret": made["secret"]}
    assert doc.put("/api/me/second", json={**on, "code": "000000"}).status_code == 422 and doc.put("/api/me/second", json={**on, "code": code(), "password": "no"}).status_code == 403
    assert doc.put("/api/me/second", json={**on, "code": code()}).status_code == 200 and doc.get("/api/boot").json()["me"]["second"]
    b, login = browser(client), {"login": doc.login, "password": GOOD}
    assert b.post("/api/signin", json=login).json() == {"need_code": True} and b.get("/api/queue").status_code == 401
    assert b.post("/api/signin", json={**login, "code": code()}).status_code == 403  # already used when it was turned on
    clock[0] += 30
    assert b.post("/api/signin", json={**login, "code": code()}).json() == {"ok": True} and b.get("/api/queue").status_code == 200
    assert browser(client).post("/api/signin", json={**login, "code": code()}).status_code == 403
    # an owner's password link does not get past the codes
    t = owner.post(f"/api/staff/{doc.uid}/link").json()["token"]
    c = browser(client)
    assert c.post("/api/join", json={"token": t, "password": GOOD}).json()["sign_in"] and c.get("/api/queue").status_code == 401
    token_in(run_admin("link", doc.login, capsys=capsys))  # the provider's link does, for a lost phone
    assert c.post("/api/signin", json=login).json() == {"ok": True}
    text = "".join(owner.get(p).text for p in ("/api/staff", "/api/log", "/api/boot")) + doc.get("/api/boot").text
    assert made["secret"] not in text
