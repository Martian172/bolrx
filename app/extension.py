"""Makes a copy of the Chrome extension for your online address. Run with: python -m app.extension https://clinic.example.com"""
import re
import shutil
import sys

from .config import ROOT


def make(address):
    found = re.fullmatch(r"(https://[a-z0-9.-]+\.[a-z]+)/?", address.strip().lower())
    if not found:
        raise SystemExit("  Give the full address, for example https://clinic.example.com")
    to = ROOT / "extension-online"
    shutil.rmtree(to, ignore_errors=True)
    shutil.copytree(ROOT / "extension", to)
    for name, old, new in (("background.js", "http://localhost:4800/", found[1] + "/"), ("manifest.json", "http://localhost/*", found[1] + "/*"),
                           ("bridge.js", "location.port === '4800' && ", "")):
        text = (to / name).read_text("utf-8")
        assert old in text, name
        (to / name).write_text(text.replace(old, new), "utf-8")
    return to


if __name__ == "__main__":
    print(f"  Made {make(sys.argv[1] if len(sys.argv) > 1 else '')}. Give this folder to doctors who use another record system.")
