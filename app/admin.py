"""For whoever provides BolRx: adds clinics and helps when someone is locked out. Online version only.

  python -m app.admin add "Sunrise Clinic" owner@example.com "Dr Asha Rao"    a new clinic, prints the link to send to its owner
  python -m app.admin list                                                    clinics, people and AI use today
  python -m app.admin link owner@example.com                                  a new password link for one person, also turns off their sign-in codes
  python -m app.admin pause "Sunrise Clinic"      (or resume)                 nobody there can sign in, nothing is deleted
  python -m app.admin limit "Sunrise Clinic" 800                              AI requests a day
  python -m app.admin import "Sunrise Clinic" bolrx-backup.zip                brings in a backup from the version on a doctor's computer
"""
import argparse
import shutil
import sqlite3
import sys
import time
from pathlib import Path

from . import accounts, config, db, restore, upkeep


def stop(text):
    raise SystemExit(f"  {text}")


def find_clinic(name):
    found = accounts.rows("SELECT * FROM clinics WHERE lower(name) = lower(?) OR id = ?", name.strip(), name.strip())
    if len(found) != 1:
        stop(f"There is no clinic called {name}. Run: python -m app.admin list" if not found else "Several clinics have this name. Use the long id from the list.")
    return found[0]


def show_link(uid, name):
    host = next(iter(sorted(config.HOSTS)), "your-address")
    print(f"\n  Send this link to {name}. It works once, for 3 days. Send it only to them:\n\n  https://{host}/#/join/{accounts.new_link(uid)}\n")


def add(a):
    if len(a.login.strip()) < 3 or " " in a.login.strip():
        stop("The sign-in name must be an email address or a mobile number.")
    if accounts.one("SELECT 1 AS x FROM users WHERE login = ?", a.login.strip().lower()):
        stop("Someone already signs in with this name.")
    if accounts.one("SELECT 1 AS x FROM clinics WHERE lower(name) = lower(?)", a.clinic.strip()):
        stop("There is already a clinic with this name. Add the town, so you can tell them apart.")
    cid = accounts.add_clinic(a.clinic.strip())
    print(f"  {a.clinic} was added.")
    show_link(accounts.add_user(cid, a.login, a.name, "owner"), a.name)


def show(a):
    clinics = accounts.rows("SELECT * FROM clinics ORDER BY created_at")
    for c in clinics:
        d = db.clinic_store(c["id"]).db
        used = d.execute("SELECT COALESCE(SUM(times), 0) FROM ai_use WHERE day = ?", (db.today(),)).fetchone()[0]
        print(f"\n  {c['name']}{'' if c['active'] else ' (paused)'}   id {c['id']}\n    AI requests today: {used} of {c['ai_per_day']}")
        for u in accounts.rows("SELECT * FROM users WHERE clinic_id = ? ORDER BY created_at", c["id"]):
            print(f"    {u['role']:<10} {u['name']}, {u['login']}{'' if u['password'] else ', has not joined yet'}{'' if u['active'] else ', no access'}")
    print("" if clinics else "  No clinics yet.")


def link(a):
    u = accounts.one("SELECT * FROM users WHERE login = ?", a.login.strip().lower())
    if not u or not u["active"]:
        stop("Nobody with access signs in with this name.")
    accounts.set_second(u["id"], "")  # they may have lost the phone with the codes
    show_link(u["id"], u["name"])


def pause(a):
    c = find_clinic(a.clinic)
    accounts.run("UPDATE clinics SET active = ? WHERE id = ?", int(a.what == "resume"), c["id"])
    print(f"  {c['name']} is {'open again' if a.what == 'resume' else 'paused. Nothing was deleted'}.")


def limit(a):
    c = find_clinic(a.clinic)
    accounts.run("UPDATE clinics SET ai_per_day = ? WHERE id = ?", max(0, a.requests), c["id"])
    print(f"  {c['name']} may use {max(0, a.requests)} AI requests a day.")


def bring_in(a):
    c, source = find_clinic(a.clinic), Path(a.file)
    store = db.clinic_store(c["id"])
    if store.db.execute("SELECT 1 FROM patients WHERE sample = 0").fetchone() and not a.replace:
        stop("This clinic already has patients. Add --replace to put the backup in their place. What is there now is kept as a zip file.")
    new = store.folder / "importing"
    shutil.rmtree(new, ignore_errors=True)
    try:
        restore.unpack(source, new)
        with_new = sqlite3.connect(new / "bolrx.db", isolation_level=None)
        db.prepare(with_new)
        with_new.execute("DELETE FROM settings WHERE key = 'passcode'")
        db.separate(with_new)
        before = upkeep.pack(store.folder, store.folder / time.strftime("before-import-%Y%m%d-%H%M%S.zip"))
        for f in (new / "records").iterdir():
            shutil.copyfile(f, store.files / f.name)
        with_new.backup(store.db)  # one step, and safe while the server is running
        with_new.close()
    except (OSError, ValueError, KeyError, restore.zipfile.BadZipFile, sqlite3.Error) as e:
        stop(f"This backup could not be read, so nothing was changed. ({e})")
    finally:
        shutil.rmtree(new, ignore_errors=True)
    doctors = {r["id"]: r["name"] for r in store.db.execute("SELECT id, name FROM doctors WHERE active = 1 ORDER BY created_at, rowid")}
    for u in accounts.rows("SELECT * FROM users WHERE clinic_id = ? AND role != 'reception'", c["id"]):  # each doctor keeps their own name on prescriptions
        if u["doctor_id"] not in doctors:
            same = next((i for i, n in doctors.items() if n.lower() == u["name"].lower()), "")
            if not same and u["role"] == "doctor":
                same = db.new_id()
                store.db.execute("INSERT INTO doctors (id, name, created_at) VALUES (?, ?, ?)", (same, u["name"], db.now()))
            accounts.run("UPDATE users SET doctor_id = ? WHERE id = ?", same or next(iter(doctors), ""), u["id"])
    n = store.db.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
    print(f"  Brought in {n} patients. What was there before is in {before}.")


def main():
    if not config.ONLINE:
        stop("This is for the online version. Set BOLRX_ONLINE=1 first (see DEPLOY.md).")
    config.same_person()
    p = argparse.ArgumentParser(prog="python -m app.admin", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="what", required=True)

    def command(name, run, *args):
        c = s.add_parser(name)
        for x in args:
            c.add_argument(x, **({"type": int} if x == "requests" else {}))
        c.set_defaults(run=run)
        return c

    command("add", add, "clinic", "login", "name"), command("list", show), command("link", link, "login")
    command("pause", pause, "clinic"), command("resume", pause, "clinic"), command("limit", limit, "clinic", "requests")
    command("import", bring_in, "clinic", "file").add_argument("--replace", action="store_true")
    a = p.parse_args()
    a.run(a)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
