"""The online version: many clinics on one server, with logins."""
import io
import re
import sys
import zipfile

import pytest
from fastapi.testclient import TestClient

from app import accounts, admin, config, db, here, main, online, pipeline, upkeep
from tests.conftest import set_keys
from tests.test_scribe import tone

HOST, GOOD = "clinic.test", "blue river seven stones"


@pytest.fixture(autouse=True)
def server(client, monkeypatch):
    set_keys()
    monkeypatch.setattr(config, "ONLINE", True)
    monkeypatch.setattr(config, "HOSTS", {HOST})
    accounts._wrong.clear()


def browser(client):
    """A new browser that shares the running app."""
    b = TestClient(main.app, base_url=f"https://{HOST}", headers={"x-bolrx": "1"})
    b.portal = client.portal  # same event loop as the server, so background work is shared too
    return b


def run_admin(*args, capsys):
    sys.argv = ["admin", *args]
    admin.main()
    return capsys.readouterr().out


def token_in(text):
    return re.search(r"#/join/([\w-]+)", text)[1]


n = 0


@pytest.fixture
def clinic(client, capsys):
    """Makes a clinic with an owner who has joined and set it up."""
    def make(name="Clinic"):
        global n
        n += 1
        login = f"owner{n}@example.com"
        token = token_in(run_admin("add", f"{name} {n}", login, "Dr Owner", capsys=capsys))
        b = browser(client)
        assert b.post("/api/join/look", json={"token": token}).json()["login"] == login
        assert b.post("/api/join", json={"token": token, "password": GOOD}).status_code == 200
        assert b.post("/api/start", json={"doctor": {"name": "Dr Owner"}, "clinic": {"name": f"{name} {n}"}}).status_code == 200
        b.login, b.title = login, f"{name} {n}"
        return b
    return make


def staff(client, owner, role, name="Asha"):
    global n
    n += 1
    r = owner.post("/api/staff", json={"name": name, "login": f"98{n:08d}", "role": role})
    assert r.status_code == 200, r.text
    b = browser(client)
    assert b.post("/api/join", json={"token": r.json()["token"], "password": GOOD}).status_code == 200
    b.login, b.uid = f"98{n:08d}", b.get("/api/boot").json()["me"]["id"]
    return b


def visit(b, name="Ravi", **more):
    r = b.post("/api/visits", json={"patient": {"name": name}, **more})
    assert r.status_code == 200, r.text
    return r.json()


def every_route():
    return [(m, r.path) for part in (main.app, main.clinic.api, main.scribe.api, online.api) for r in part.routes if getattr(r, "methods", None) for m in r.methods if r.path.startswith("/api")]


def test_nothing_without_signing_in(client):
    b = browser(client)
    assert b.get("/api/boot").json() == {"online": True}
    tried = 0
    for method, path in every_route():
        if (method, path) not in online.OPEN:
            r = b.request(method, re.sub(r"{\w+}", "x", path), json={} if method != "GET" else None)
            assert r.status_code == 401, (method, path, r.status_code)
            tried += 1
    assert tried > 60
    b.cookies.set(online.COOKIE, "made-up", domain=HOST, path="/")
    assert b.get("/api/patients").status_code == 401


def test_clinics_never_see_each_other(client, clinic):
    a, b = clinic("One"), clinic("Two")
    v = visit(a, "Secret Patient")
    pid, vid = v["patient_id"], v["id"]
    rec = a.post(f"/api/patients/{pid}/records?name=x.png", content=b"\x89PNG\r\n\x1a\n" + b"0" * 40).json()["id"]
    s = a.post("/api/sessions", json={"visit_id": vid}).json()["id"]
    a.post(f"/api/sessions/{s}/audio?seq=0", content=tone())
    assert b.get("/api/patients").json() == [] and b.get("/api/queue").json()["visits"] == [] and b.get("/api/sessions").json() == []
    for path in (f"patients/{pid}", f"visits/{vid}", f"visits/{vid}/pad", f"records/{rec}/file", f"sessions/{s}", f"sessions/{s}/audio"):
        assert a.get(f"/api/{path}").status_code == 200 and b.get(f"/api/{path}").status_code == 404, path
    assert b.patch(f"/api/visits/{vid}", json={"pad": {"private": "x"}}).status_code == 404
    assert b.delete(f"/api/patients/{pid}").status_code == 404 and a.get(f"/api/patients/{pid}").status_code == 200
    b.delete(f"/api/sessions/{s}")
    assert a.get(f"/api/sessions/{s}/audio").status_code == 200
    assert "Secret Patient" not in zip_text(b) and "Secret Patient" in zip_text(a)
    assert "Secret" not in b.get("/api/log").text and "Secret" in a.get("/api/log").text
    ids = [x["id"] for x in a.get("/api/staff").json()]
    assert b.patch(f"/api/staff/{ids[0]}", json={"active": False}).status_code == 404 and b.post(f"/api/staff/{ids[0]}/link").status_code == 404


def zip_text(b):
    r = b.get("/api/backup")
    assert r.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        return z.read("bolrx.db").decode("latin-1")


def finish(b, sid):
    import time
    b.post(f"/api/sessions/{sid}/finish")
    for _ in range(400):
        s = b.get(f"/api/sessions/{sid}").json()
        if s["status"] in ("ready", "failed"):
            return s
        time.sleep(0.02)
    raise AssertionError("never finished")


def test_notes_written_in_the_background_stay_in_their_clinic(client, clinic):
    clinics = [clinic("Busy") for _ in range(4)]
    made = []
    for b in clinics:
        s = b.post("/api/sessions", json={"visit_id": visit(b, "P")["id"]}).json()["id"]
        b.post(f"/api/sessions/{s}/audio?seq=0", content=tone())
        made.append(s)
    for b, s in zip(clinics, made):
        assert b.post(f"/api/sessions/{s}/finish").status_code == 200
    for b, s in zip(clinics, made):
        done = finish(b, s)
        assert done["status"] == "ready" and done["notes"][0]["pad"]["pad"]["meds"], done["error"]
        assert [x["id"] for x in b.get("/api/sessions").json()] == [s]
    assert here.store.get() is None and here.user.get() is None


def test_without_a_clinic_the_storage_refuses(client):
    with pytest.raises(RuntimeError):
        db.rows("SELECT * FROM patients")


def test_reception_may_do_exactly_this(client, clinic):
    desk = {(m, p) for m, p in every_route() if (m, p) not in online.OPEN and online.may("reception", m, re.sub(r"{\w+}", "x", p))}
    assert desk == {("PUT", "/api/me/password"), ("POST", "/api/me/second"), ("PUT", "/api/me/second"), ("POST", "/api/me/second/off"), ("GET", "/api/upi"), ("GET", "/api/queue"), ("GET", "/api/calendar"), ("GET", "/api/payments"), ("GET", "/api/patients"), ("POST", "/api/patients"),
                    ("GET", "/api/patients/{pid}"), ("PUT", "/api/patients/{pid}"), ("POST", "/api/patients/{pid}/records"), ("POST", "/api/visits"), ("PATCH", "/api/visits/{vid}")}


def test_reception_never_sees_or_writes_a_prescription(client, clinic):
    owner = clinic()
    desk, v = staff(client, owner, "reception"), visit(owner, "Meera", amount=500)
    owner.put(f"/api/patients/{v['patient_id']}/history", json={"conditions": [{"name": "HIVSECRET"}], "allergies": [{"name": "Penicillin"}]})
    owner.patch(f"/api/visits/{v['id']}", json={"pad": {"meds": [{"name": "MEDSECRET"}], "private": "PRIVSECRET", "vitals": {"bp": "120/80"}}, "diet": {"meals": [], "x": "DIETSECRET"}})
    seen = "".join(desk.get(p).text for p in ("/api/boot", "/api/queue", "/api/patients", f"/api/patients/{v['patient_id']}", "/api/payments?start=2000-01-01&end=2099-01-01", "/api/calendar?start=2000-01-01&end=2099-01-01"))
    assert "SECRET" not in seen and "Penicillin" in seen and "120/80" in seen
    path = f"/api/visits/{v['id']}"
    assert "SECRET" not in desk.patch(path, json={"amount": 300}).text
    assert "SECRET" not in desk.put(f"/api/patients/{v['patient_id']}", json={"name": "Meera J", "phone": "98"}).text
    for bad in ({"pad": {"meds": []}}, {"pad": {"private": ""}}, {"canvas": []}, {"diet": {}}, {"status": "ongoing"}, {"status": "done"}, {"lang": "Hindi"}):
        assert desk.patch(path, json=bad).status_code == 403, bad
    assert desk.patch(path, json={"pad": {"vitals": {"pulse": "90"}}, "tags": ["Urgent"]}).status_code == 200
    now = owner.get(path).json()
    assert now["pad"]["meds"][0]["name"] == "MEDSECRET" and now["pad"]["vitals"]["pulse"] == "90" and now["pad"]["vitals"]["bp"] == "120/80" and now["amount"] == 300
    owner.patch(path, json={"status": "done"})
    assert desk.patch(path, json={"pad": {"vitals": {"pulse": "1"}}}).status_code == 403 and desk.patch(path, json={"status": "waiting"}).status_code == 403
    assert desk.patch(path, json={"paid": True, "pay_mode": "UPI"}).status_code == 200
    new = visit(desk, "Walk In")
    assert new["token"] == 2 and desk.post("/api/visits", json={"patient": {"name": "Z"}, "status": "ongoing"}).status_code == 403


def test_doctors_do_not_run_the_clinic(client, clinic):
    owner = clinic()
    doc = staff(client, owner, "doctor", "Dr Two")
    boot = doc.get("/api/boot").json()
    mine = next(d for d in boot["doctors"] if d["name"] == "Dr Two")
    assert boot["me"]["doctor_id"] == mine["id"] and visit(doc, "Hers")["doctor_id"] == mine["id"]
    other = next(d for d in boot["doctors"] if d["id"] != mine["id"])
    for r in (doc.get("/api/staff"), doc.get("/api/log"), doc.get("/api/backup"), doc.post("/api/staff", json={}), doc.patch("/api/settings", json={"clinic": {"name": "x"}}),
              doc.put(f"/api/doctors/{other['id']}", json={"name": "x"}), doc.post("/api/doctors", json={"name": "x"}), doc.delete(f"/api/doctors/{other['id']}")):
        assert r.status_code == 403
    sign = "data:image/png;base64,AAAA"
    assert doc.put(f"/api/doctors/{mine['id']}", json={"name": "Dr Two", "signature": sign}).status_code == 200
    assert doc.put(f"/api/doctors/{mine['id']}", json={"name": "Dr Two", "signature": "javascript:x"}).status_code == 422
    assert {d["name"]: d["signature"] for d in owner.get("/api/boot").json()["doctors"]} == {"Dr Owner": "", "Dr Two": sign}
    picture = b"\x89PNG\r\n\x1a\n" + b"0" * 40
    assert doc.post(f"/api/doctors/{mine['id']}/paper/picture", content=picture).status_code == 200
    assert doc.put(f"/api/doctors/{mine['id']}/paper", json={"on": True}).status_code == 200
    assert owner.get(f"/api/doctors/{mine['id']}/paper/picture").content == picture
    for bad in (doc.post(f"/api/doctors/{other['id']}/paper/picture", content=picture), doc.put(f"/api/doctors/{other['id']}/paper", json={}), doc.delete(f"/api/doctors/{other['id']}/paper")):
        assert bad.status_code == 403
    doc.patch("/api/settings", json={"style": "Short notes", "mic": "abc"})  # personal
    assert doc.get("/api/boot").json()["settings"]["style"] == "Short notes" and owner.get("/api/boot").json()["settings"]["style"] == ""


def test_links_work_once_and_expire(client, clinic, monkeypatch):
    owner = clinic()
    t = owner.post("/api/staff", json={"name": "Leela", "login": "leela@example.com", "role": "reception"}).json()["token"]
    b = browser(client)
    for bad in ("short", "aaaaaaaaaaaa", "leela-leela-1", "password12345"):
        assert b.post("/api/join", json={"token": t, "password": bad}).status_code == 422
    assert b.post("/api/join", json={"token": t, "password": GOOD}).status_code == 200
    assert browser(client).post("/api/join", json={"token": t, "password": GOOD}).status_code == 404
    uid = b.get("/api/boot").json()["me"]["id"]
    old, new = (owner.post(f"/api/staff/{uid}/link").json()["token"] for _ in range(2))
    assert b.post("/api/join/look", json={"token": old}).status_code == 404 and b.post("/api/join/look", json={"token": new}).status_code == 200
    real = accounts._now
    monkeypatch.setattr(accounts, "_now", lambda: real() + accounts.INVITE + 1)
    assert b.post("/api/join/look", json={"token": new}).status_code == 404
    assert owner.post("/api/staff", json={"name": "X", "login": " LEELA@example.com ", "role": "reception"}).status_code == 401  # and by now everyone is signed out too


def test_removing_someone_works_at_once(client, clinic):
    owner = clinic()
    desk = staff(client, owner, "reception")
    assert desk.get("/api/queue").status_code == 200
    assert owner.patch(f"/api/staff/{desk.uid}", json={"active": False}).status_code == 200
    assert desk.get("/api/queue").status_code == 401 and desk.post("/api/signin", json={"login": desk.login, "password": GOOD}).status_code == 403
    me = owner.get("/api/boot").json()["me"]["id"]
    assert owner.patch(f"/api/staff/{me}", json={"active": False}).status_code == 409 and owner.patch(f"/api/staff/{me}", json={"role": "reception"}).status_code == 409


def test_guessing_passwords(client, clinic):
    owner = clinic()
    b = browser(client)
    say = lambda login, password="nope nope nope", ip="1.1.1.1": b.post("/api/signin", json={"login": login, "password": password}, headers={"x-forwarded-for": f"9.9.9.9, {ip}"})
    known, unknown = say(owner.login), say("nobody@example.com")
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    for _ in range(4):
        say(owner.login)
    assert say(owner.login, GOOD).status_code == 429 and say(owner.login, GOOD, "2.2.2.2").status_code == 200
    for i in range(40):
        accounts.wrong(owner.login, str(i))
    assert say(owner.login, GOOD, "3.3.3.3").status_code == 429


def test_cookie_and_password_change(client, clinic):
    owner = clinic()
    second = browser(client)
    r = second.post("/api/signin", json={"login": owner.login.upper(), "password": GOOD})
    flags = r.headers["set-cookie"].lower()
    assert all(x in flags for x in ("__host-bolrx=", "httponly", "secure", "samesite=strict", "path=/")) and "domain" not in flags
    assert r.headers["strict-transport-security"]
    assert owner.put("/api/me/password", json={"current": "wrong", "password": "another good one 55"}).status_code == 403
    assert owner.put("/api/me/password", json={"current": GOOD, "password": "another good one 55"}).status_code == 200
    assert owner.get("/api/queue").status_code == 200 and second.get("/api/queue").status_code == 401
    owner.post("/api/signout")
    assert owner.get("/api/queue").status_code == 401
    text = "".join(str(tuple(r)) for t in ("users", "signins", "links") for r in accounts._db().execute(f"SELECT * FROM {t}"))
    assert GOOD not in text and "another good one" not in text


def test_requests_from_elsewhere_are_refused(client, clinic):
    owner = clinic()
    assert owner.get("/api/queue", headers={"host": "evil.example"}).status_code == 400 and owner.get("/", headers={"host": "localhost"}).status_code == 400
    assert owner.post("/api/patients", json={"name": "x"}, headers={"x-bolrx": ""}).status_code == 403
    assert owner.post("/api/patients", content=(b"x" * 1024 * 1024 for _ in range(20))).status_code >= 400  # no size given, and too big
    assert owner.post("/api/patients", content=b"x" * (main.BIGGEST + 1)).status_code == 413
    assert owner.get("/healthz", headers={"host": "10.0.0.1"}).status_code == 200
    assert owner.get("/api/about").json() == {"data": ""} and owner.put("/api/lock", json={"passcode": "4821"}).status_code == 404


def test_pause_and_daily_ai_limit(client, clinic, capsys):
    a, b = clinic("Limit"), clinic("Free")
    run_admin("limit", a.title, "0", capsys=capsys)
    for x, want in ((a, "failed"), (b, "ready")):
        s = x.post("/api/sessions", json={"visit_id": visit(x)["id"]}).json()["id"]
        x.post(f"/api/sessions/{s}/audio?seq=0&live=false", content=tone())
        done = finish(x, s)
        assert done["status"] == want
        assert want == "ready" or "all its AI notes for today" in done["error"]
    run_admin("pause", a.title, capsys=capsys)
    assert a.get("/api/queue").status_code == 401 and b.get("/api/queue").status_code == 200
    assert "paused" in a.post("/api/signin", json={"login": a.login, "password": GOOD}).json()["detail"]
    run_admin("resume", a.title, capsys=capsys)
    assert a.get("/api/queue").status_code == 200
    assert a.title in run_admin("list", capsys=capsys)


def test_bringing_in_a_local_backup(client, clinic, capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ONLINE", False)
    client.post("/api/patients", json={"name": "From The Desk Computer"})
    client.put("/api/lock", json={"passcode": "4821"})
    (tmp_path / "b.zip").write_bytes(client.get("/api/backup").content)
    client.put("/api/lock", json={"current": "4821", "passcode": ""})
    monkeypatch.setattr(config, "ONLINE", True)
    owner = clinic("Moves")
    desk = staff(client, owner, "doctor", "Dr New")
    assert "Brought in" in run_admin("import", owner.title, str(tmp_path / "b.zip"), capsys=capsys)
    assert owner.get("/api/patients?search=From The Desk").json()[0]["name"] == "From The Desk Computer"
    boot = desk.get("/api/boot").json()
    assert boot["me"]["doctor_id"] in {d["id"] for d in boot["doctors"] if d["name"] == "Dr New"} and visit(desk)["doctor_id"] == boot["me"]["doctor_id"]
    with pytest.raises(SystemExit):
        run_admin("import", owner.title, str(tmp_path / "b.zip"), capsys=capsys)
    (tmp_path / "bad.zip").write_bytes(b"no")
    with pytest.raises(SystemExit):
        run_admin("import", owner.title, str(tmp_path / "bad.zip"), "--replace", capsys=capsys)
    assert owner.get("/api/patients?search=From The Desk").json()


def test_daily_backups(client, clinic):
    owner = clinic()
    visit(owner, "Backed Up")
    folder = db.clinic_store(owner.get("/api/boot").json()["me"]["clinic_id"]).folder
    (folder / "backups").mkdir()
    for d in range(10, 20):
        (folder / "backups" / f"bolrx-backup-2020-01-{d}.zip").write_bytes(b"old")
    client.portal.call(upkeep.once)
    kept = sorted(p.name for p in (folder / "backups").iterdir())
    assert len(kept) == upkeep.KEEP and kept[0] == "bolrx-backup-2020-01-14.zip" and zipfile.ZipFile(folder / "backups" / kept[-1]).testzip() is None
    assert not list(folder.glob("*.tmp")) and not pipeline._jobs
