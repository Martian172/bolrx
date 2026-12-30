"""Where things live, and the AI keys. Keys are read from .env and never leave the server."""
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
ENV_FILE = Path(os.getenv("BOLRX_ENV") or ROOT / ".env")
ONLINE = os.getenv("BOLRX_ONLINE", "").strip().lower() in ("1", "yes", "true")  # many clinics, with logins, on a server
PORT = int(os.getenv("BOLRX_PORT") or (os.getenv("PORT") if ONLINE else "") or "4800")


def _data_dir():
    if os.getenv("BOLRX_DATA"):
        return Path(os.environ["BOLRX_DATA"])
    if sys.platform == "win32":
        return Path(os.getenv("LOCALAPPDATA", Path.home())) / "BolRx" / "data"
    return Path.home() / ".bolrx" / "data"


DATA = _data_dir()
# The addresses the online version answers to. Render and Railway say theirs by themselves.
HOSTS = {h.strip().lower() for name in ("BOLRX_HOST", "RENDER_EXTERNAL_HOSTNAME", "RAILWAY_PUBLIC_DOMAIN") for h in os.getenv(name, "").split(",") if h.strip()}
if ONLINE:
    os.umask(0o077)  # nobody else on the server can read the records
    # "today" means the clinic's day, not the server's
    os.environ["TZ"] = os.getenv("BOLRX_TZ") or "Asia/Kolkata"
    getattr(time, "tzset", lambda: None)()
LOG = DATA / "problems.log"  # technical trouble, for whoever runs BolRx


def same_person():
    """Commands typed on the server run as root. Work as the owner of the records instead, or BolRx could not open what they make."""
    if ONLINE and hasattr(os, "geteuid") and os.geteuid() == 0 and DATA.exists() and DATA.stat().st_uid:
        os.setgid(DATA.stat().st_gid), os.setuid(DATA.stat().st_uid)


_cache = {"stamp": None, "values": {}}


def env():
    """Reads .env again whenever it changes, so a new key works without a restart."""
    try:
        stat = ENV_FILE.stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        return {}
    if stamp != _cache["stamp"]:
        values = {}
        for line in ENV_FILE.read_text("utf-8-sig", "replace").splitlines():
            name, eq, value = line.strip().partition("=")
            if eq and not name.startswith("#"):
                values[name.removeprefix("export ").strip()] = value.strip().strip("\"'").strip()
        _cache.update(stamp=stamp, values=values)
    return _cache["values"]


def signup_code():
    """Doctors who have this code can open their own clinic on the sign-in page. Empty or too short: only you can add clinics."""
    code = (env().get("BOLRX_SIGNUP_CODE") or os.getenv("BOLRX_SIGNUP_CODE", "")).strip()
    return code if len(code) >= 8 else ""


def keys():
    values = env()
    return {"gemini": values.get("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEY", ""),
            "groq": values.get("GROQ_API_KEY") or os.getenv("GROQ_API_KEY", "")}
