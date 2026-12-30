"""An optional passcode. It stops people from opening the app; it does not encrypt the files on disk."""
import hashlib
import hmac
import secrets
import time

from . import config, db

COOKIE = "bolrx"
_open = {}  # token -> time it was given
_wrong = {"times": 0, "until": 0.0}
HOURS = 12


def _hash(passcode, salt):
    return hashlib.scrypt(passcode.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1).hex()


def is_set():
    return bool(db._saved("passcode"))


def allowed(token):
    if not is_set():
        return True
    given = _open.get(token or "")
    return given is not None and time.time() - given < HOURS * 3600


def wait_seconds():
    return max(0, round(_wrong["until"] - time.time()))


def matches(passcode):
    saved = db._saved("passcode")
    ok = bool(saved) and hmac.compare_digest(_hash(passcode, saved["salt"]), saved["hash"])
    _wrong["times"] = 0 if ok else _wrong["times"] + 1
    if _wrong["times"] >= 5:  # slows down guessing
        _wrong["until"] = time.time() + 30
    return ok


def give():
    token = secrets.token_urlsafe(32)
    _open[token] = time.time()
    return token


def close(token):
    _open.pop(token or "", None)


def change(passcode):
    _open.clear()
    if passcode:
        salt = secrets.token_hex(16)
        db.save_setting("passcode", {"salt": salt, "hash": _hash(passcode, salt)})
    else:
        db.run("DELETE FROM settings WHERE key = 'passcode'")


if config.env().get("RESET_PASSCODE", "").lower() == "yes":
    change("")
