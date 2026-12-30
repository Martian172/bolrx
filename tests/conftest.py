import os
import socket
import tempfile
import threading
import time

import pytest
import uvicorn

with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    PORT = sock.getsockname()[1]
os.environ.update(BOLRX_DATA=(HOME := tempfile.mkdtemp(prefix="bolrx-test-")), BOLRX_ENV=HOME + "/.env", GEMINI_BASE=f"http://127.0.0.1:{PORT}",
                  GROQ_BASE=f"http://127.0.0.1:{PORT}", AI_RETRY_SECONDS="0.01")
os.environ.pop("GEMINI_API_KEY", None), os.environ.pop("GROQ_API_KEY", None)

from fastapi.testclient import TestClient  # noqa: E402
from app import db, main  # noqa: E402
from tests import fake_ai  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def fake_server():
    server = uvicorn.Server(uvicorn.Config(fake_ai.app, port=PORT, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.01)
    yield
    server.should_exit = True


@pytest.fixture(scope="session")
def client():
    with TestClient(main.app, base_url="http://localhost", headers={"x-bolrx": "1"}) as c:
        yield c


def set_keys(gemini="good-gemini-key", groq="good-groq-key"):
    """Keys only ever come from the .env file, so the tests write one too."""
    with open(os.environ["BOLRX_ENV"], "w") as f:
        f.write(f"# comment\nGEMINI_API_KEY = \"{gemini}\"\nGROQ_API_KEY={groq}\n")


@pytest.fixture(autouse=True)
def fresh(client):
    db.run("DELETE FROM settings")
    set_keys()
    client.cookies.clear()
    if not db.doctors():
        client.post("/api/start", json={"doctor": {"name": "Dr Test"}})
    db.save_settings({"onboarded": True})
    fake_ai.calls.clear()
