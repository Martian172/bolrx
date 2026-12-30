"""For whoever runs BolRx, never for the doctor: is the AI connected, how much was used, what went wrong lately.

Run with: python -m app.check   (or double-click check-ai.bat). It never prints a key.
"""
import asyncio
from collections import Counter

from . import ai, config, db, upkeep

NAMES = {"gemini": "Gemini", "groq": "Groq"}


async def main():
    config.same_person()
    used = Counter()
    for store in upkeep.stores():
        used.update({r["service"]: r["times"] for r in store.db.execute("SELECT * FROM ai_use WHERE day = ?", (db.today(),))})
    for name, key in config.keys().items():
        state = "no key set"
        if key:
            try:
                await ai.test_key(name, key)
                state = "connected and working"
            except ai.AiError as e:
                state = e.message
        print(f"  {NAMES[name]}: {state}. {used[NAMES[name]]} requests today.")
    if config.LOG.exists():
        lines = config.LOG.read_text("utf-8", "replace").splitlines()[-10:]
        print("\n  Latest trouble:" if lines else "", *lines, sep="\n  ")


if __name__ == "__main__":
    asyncio.run(main())
