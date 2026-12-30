"""Daily housekeeping: old recordings are deleted as each clinic chose and, online, every clinic is backed up."""
import asyncio
import logging
import time
import zipfile

from . import accounts, config, db, here, pipeline

log = logging.getLogger("bolrx")
KEEP = 7  # daily backups per clinic


def pack(folder, to=None):
    """Everything in one clinic except the recordings, as one zip."""
    name = db.new_id()
    copy, part = folder / f"packing-{name}.tmp", folder / f"backup-{name}.tmp"
    try:
        db.backup_to(copy, folder)
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(copy, "bolrx.db")
            for f in sorted((folder / "records").iterdir()):
                z.write(f, f"records/{f.name}")
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    finally:
        copy.unlink(missing_ok=True)
    return part.replace(to) if to else part


def stores():
    return [db.clinic_store(c["id"]) for c in accounts.rows("SELECT id FROM clinics")] if config.ONLINE else [db.clinic_store("")]


async def once():
    for store in stores():
        mark = here.store.set(store)
        try:
            for old in [*store.folder.glob("backup-*.tmp"), *store.folder.glob("packing-*.tmp")]:
                if time.time() - old.stat().st_mtime > 3600:  # left behind when a download was cut off
                    old.unlink(missing_ok=True)
            pipeline.clean_audio()
            if config.ONLINE:
                (store.folder / "backups").mkdir(exist_ok=True)
                today = store.folder / "backups" / f"bolrx-backup-{db.today()}.zip"
                if not today.exists():
                    await asyncio.to_thread(pack, store.folder, today)
                for old in sorted((store.folder / "backups").glob("bolrx-backup-*.zip"))[:-KEEP]:
                    old.unlink(missing_ok=True)
        except Exception:
            log.exception("Daily housekeeping failed for %s", store.folder.name)
        finally:
            here.store.reset(mark)
    if config.ONLINE:
        accounts.run("DELETE FROM log WHERE at < ?", int((time.time() - 365 * 86400) * 1000))


async def every_day():
    while True:
        await once()
        await asyncio.sleep(6 * 3600)
