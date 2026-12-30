"""Clinics and the people who sign in to them. Only used online.

This is a separate file from every clinic's records. It holds no patient data. Passwords and sign-in tokens are kept only
as hashes, so this file alone lets nobody in.
"""
import asyncio
import base64
import hashlib
import hmac
import secrets
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

from . import config, db

ROLES = ("owner", "doctor", "reception")
IDLE, LONGEST, INVITE = 12 * 3600, 7 * 86400, 3 * 86400
SCHEMA = """
PRAGMA journal_mode = WAL; PRAGMA foreign_keys = ON; PRAGMA busy_timeout = 5000;
CREATE TABLE IF NOT EXISTS clinics (id TEXT PRIMARY KEY, name TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, ai_per_day INTEGER NOT NULL DEFAULT 1500, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, clinic_id TEXT NOT NULL REFERENCES clinics(id), login TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
  role TEXT NOT NULL, doctor_id TEXT NOT NULL DEFAULT '', password TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS signins (hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), created_at INTEGER NOT NULL, seen_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS links (hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS log (id INTEGER PRIMARY KEY, at INTEGER NOT NULL, clinic_id TEXT NOT NULL, user_id TEXT NOT NULL, who TEXT NOT NULL, what TEXT NOT NULL, about TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS log_clinic ON log(clinic_id, id DESC);
"""


@lru_cache(1)
def _db():
    config.DATA.mkdir(parents=True, exist_ok=True)
    d = sqlite3.connect(config.DATA / "accounts.db", check_same_thread=False, isolation_level=None)
    d.row_factory = sqlite3.Row
    d.executescript(SCHEMA)
    if "totp" not in {r[1] for r in d.execute("PRAGMA table_info(users)")}:
        d.execute("ALTER TABLE users ADD COLUMN totp TEXT NOT NULL DEFAULT ''")
        d.execute("ALTER TABLE users ADD COLUMN totp_last INTEGER NOT NULL DEFAULT 0")
    return d


def rows(sql, *args):
    return [dict(r) for r in _db().execute(sql, args)]


def one(sql, *args):
    return next(iter(rows(sql, *args)), None)


def run(sql, *args):
    return _db().execute(sql, args).rowcount


def _now():
    return int(time.time())


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


# ---------- Passwords ----------

_hashing = ThreadPoolExecutor(2)  # hashing is slow on purpose, so a flood of sign-ins must not take the whole server
_queued = 0


class Busy(Exception):
    pass


def _scrypt(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2 ** 15, r=8, p=1, maxmem=64 * 1024 * 1024).hex()


async def _slow(password, salt):
    global _queued
    if _queued >= 40:
        raise Busy
    _queued += 1
    try:
        return await asyncio.get_running_loop().run_in_executor(_hashing, _scrypt, password, salt)
    finally:
        _queued -= 1


async def matches(password, saved):
    salt, _, good = (saved or "00:none").partition(":")  # someone unknown takes just as long, so names cannot be guessed by timing
    return hmac.compare_digest(await _slow(password, bytes.fromhex(salt)), good)


def weak(password, login, name):
    plain = password.lower()
    if len(password) < 10:
        return "Use at least 10 characters. A few words in a row are easy to remember."
    if len(set(plain)) < 5 or login.split("@")[0] in plain or plain.startswith(("password", "1234567890", "qwerty")):
        return "This password is too easy to guess. Try a few words in a row."
    return ""


# ---------- The second step: a 6-digit code from an authenticator app (TOTP, RFC 6238) ----------

def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode()


def _code(secret, step):
    h = hmac.new(base64.b32decode(secret), step.to_bytes(8, "big"), hashlib.sha1).digest()
    at = h[-1] & 15
    return f"{(int.from_bytes(h[at:at + 4], 'big') & 0x7FFFFFFF) % 1_000_000:06d}"


def code_step(secret, code, after=0):
    """The 30-second step this code belongs to, or 0. A phone's clock may be one step off."""
    now, code = _now() // 30, "".join(c for c in code if c in "0123456789")
    return next((s for s in (now, now - 1, now + 1) if s > after and hmac.compare_digest(_code(secret, s), code)), 0)


def use_code(uid, code):
    """Each code works once, even when two sign-ins arrive together."""
    u = one("SELECT totp, totp_last FROM users WHERE id = ?", uid)
    step = code_step(u["totp"], code, u["totp_last"])
    return bool(step and run("UPDATE users SET totp_last = ? WHERE id = ? AND totp_last < ?", step, uid, step))


def set_second(uid, secret, step=0):
    run("UPDATE users SET totp = ?, totp_last = ? WHERE id = ?", secret, step, uid)


# ---------- Clinics, people and links ----------

def add_clinic(name, per_day=1500):
    cid = db.new_id()
    run("INSERT INTO clinics (id, name, ai_per_day, created_at) VALUES (?, ?, ?, ?)", cid, name, per_day, _now())
    db.clinic_store(cid).db.execute("INSERT INTO settings (key, value) VALUES ('clinic', json_object('name', ?))", (name,))
    return cid


def add_user(clinic_id, login, name, role, doctor_id=""):
    """Raises sqlite3.IntegrityError when the sign-in name is taken."""
    uid = db.new_id()
    run("INSERT INTO users (id, clinic_id, login, name, role, doctor_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)", uid, clinic_id, login.strip().lower(), name.strip(), role, doctor_id, _now())
    return uid


def new_link(uid):
    """A one-time link to choose a password. An older link for the same person stops working."""
    token = secrets.token_urlsafe(32)
    run("DELETE FROM links WHERE user_id = ? OR expires_at < ?", uid, _now())
    run("INSERT INTO links VALUES (?, ?, ?)", _hash(token), uid, _now() + INVITE)
    return token


def link_owner(token):
    return one("""SELECT u.*, c.name AS clinic FROM links l JOIN users u ON u.id = l.user_id JOIN clinics c ON c.id = u.clinic_id
        WHERE l.hash = ? AND l.expires_at > ? AND u.active = 1 AND c.active = 1""", _hash(token), _now())


async def use_link(token, password):
    saved = await new_password(password)
    if not run("DELETE FROM links WHERE hash = ?", _hash(token)):  # used in another window meanwhile
        return False
    return saved


async def new_password(password):
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{await _slow(password, salt)}"


def set_password(uid, saved):
    run("UPDATE users SET password = ? WHERE id = ?", saved, uid)
    sign_out_everywhere(uid)


# ---------- Being signed in ----------

def give(uid):
    token = secrets.token_urlsafe(32)
    run("DELETE FROM signins WHERE seen_at < ? OR created_at < ?", _now() - IDLE, _now() - LONGEST)
    run("INSERT INTO signins VALUES (?, ?, ?, ?)", _hash(token), uid, _now(), _now())
    return token


def who(token):
    """The person behind a sign-in cookie, or None. Checked on every request, so removing someone works at once."""
    if not token:
        return None
    u = one("""SELECT u.id, u.clinic_id, u.login, u.name, u.role, u.doctor_id, u.totp != '' AS second, c.name AS clinic, c.ai_per_day, s.seen_at FROM signins s JOIN users u ON u.id = s.user_id
        JOIN clinics c ON c.id = u.clinic_id WHERE s.hash = ? AND s.seen_at > ? AND s.created_at > ? AND u.active = 1 AND c.active = 1""", _hash(token), _now() - IDLE, _now() - LONGEST)
    if u and _now() - u.pop("seen_at") > 60:
        run("UPDATE signins SET seen_at = ? WHERE hash = ?", _now(), _hash(token))
    return u


def sign_out(token):
    run("DELETE FROM signins WHERE hash = ?", _hash(token or ""))


def sign_out_everywhere(uid):
    run("DELETE FROM signins WHERE user_id = ?", uid)


# ---------- Guessing passwords is slowed down ----------

_wrong = {}  # (login, address) or login -> [times, blocked until]


def wait(login, address):
    return max(0, *(round(_wrong.get(k, (0, 0))[1] - time.time()) for k in ((login, address), login)))


def wrong(login, address):
    if len(_wrong) > 20_000:
        _wrong.clear()
    for key, free, base in (((login, address), 5, 60), (login, 30, 900)):  # the second slows down guessing from many addresses at once
        tries = _wrong.get(key, (0, 0))[0] + 1
        _wrong[key] = (tries, time.time() + min(base * 2 ** (tries - free), 3600) if tries >= free else 0)


def right(login, address):
    _wrong.pop((login, address), None), _wrong.pop(login, None)


# ---------- What happened ----------

def note(user, what, about="", again_after=0):
    """`again_after`: the same thing by the same person is written once in this many seconds."""
    if again_after and one("SELECT 1 AS x FROM log WHERE clinic_id = ? AND id > (SELECT MAX(id) FROM log) - 2000 AND user_id = ? AND what = ? AND about = ? AND at > ?",
                           user["clinic_id"], user["id"], what, about[:200], int((time.time() - again_after) * 1000)):
        return
    run("INSERT INTO log (at, clinic_id, user_id, who, what, about) VALUES (?, ?, ?, ?, ?, ?)", int(time.time() * 1000), user["clinic_id"], user["id"], user["name"], what, about[:200])


def recent(clinic_id, before=0):
    return rows("SELECT id, at, who, what, about FROM log WHERE clinic_id = ? AND (? = 0 OR id < ?) ORDER BY id DESC LIMIT 100", clinic_id, before, before)
