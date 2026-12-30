"""Puts a backup back. Runs at start-up, before the database is opened.

Put one bolrx-backup zip in the data folder and start BolRx. What was there before is moved aside, never deleted.
"""
import shutil
import sqlite3
import time
import zipfile
from pathlib import Path


def unpack(source, to):
    """Takes only the database and the reports out of the zip, and checks that the database is healthy."""
    (to / "records").mkdir(parents=True)
    with zipfile.ZipFile(source) as z:
        for name in z.namelist():
            folder, _, file = name.rpartition("/")
            if name == "bolrx.db" or (folder == "records" and file and file == Path(file).name and ":" not in file):
                with z.open(name) as a, open(to / name, "wb") as b:
                    shutil.copyfileobj(a, b)
    db = sqlite3.connect(to / "bolrx.db")
    try:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'patients'").fetchone():
            raise ValueError("not a BolRx database")
    finally:
        db.close()


def run(data):
    """Returns a sentence to show in the window, or nothing when there is no backup to restore."""
    found = list(data.glob("bolrx-backup*.zip"))
    if not found:
        return ""
    if len(found) > 1:
        return f"There are {len(found)} backups in {data}. Leave only the one you want there and start BolRx again. Nothing was changed."
    source, new = found[0], data / "restoring"
    shutil.rmtree(new, ignore_errors=True)
    try:
        unpack(source, new)
    except (OSError, ValueError, KeyError, RuntimeError, zipfile.BadZipFile, sqlite3.Error):
        shutil.rmtree(new, ignore_errors=True)
        source.rename(source.with_name("unreadable-" + source.name))
        return f"{source.name} could not be read, so nothing was changed."
    old = data / time.strftime("before-restore-%Y%m%d-%H%M%S")
    old.mkdir()
    for name in ("bolrx.db", "bolrx.db-wal", "bolrx.db-shm", "records"):
        if (data / name).exists():
            (data / name).rename(old / name)
    for name in ("bolrx.db", "records"):
        (new / name).rename(data / name)
    shutil.rmtree(new, ignore_errors=True)
    source.rename(source.with_name("restored-" + source.name))
    return f"Restored {source.name}. What was there before is in {old}."
