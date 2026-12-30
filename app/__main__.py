"""Starts BolRx and opens it in the browser. Run with: python -m app"""
import os
import socket
import threading
import time
import urllib.request
import webbrowser

import uvicorn

from .config import HOSTS, ONLINE, PORT

URL = f"http://localhost:{PORT}"


def port_busy():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def running():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/", timeout=2) as page:
            return b"<title>BolRx</title>" in page.read()
    except OSError:
        return False


def listeners():
    """This computer only. Both address types, because Windows tries ::1 first for "localhost"."""
    found = []
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        s = socket.socket(family)
        if os.name != "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, PORT))
            found.append(s)
        except OSError:
            s.close()
            if family == socket.AF_INET:
                raise
    return found


def open_when_ready():
    for _ in range(100):
        if running():
            break
        time.sleep(0.1)
    if not os.getenv("BOLRX_NO_BROWSER"):
        webbrowser.open(URL)


def serve():
    """The online version. The hosting company or Caddy adds https in front, so this only listens inside the server."""
    if not HOSTS:
        raise SystemExit("Set BOLRX_HOST to the address doctors will open, for example clinic.example.com")
    print(f"  BolRx online, answering to {', '.join(sorted(HOSTS))} on port {PORT}", flush=True)
    # One process only: recordings being written are followed in memory.
    uvicorn.run("app.main:app", host="0.0.0.0", port=PORT, log_level="warning", proxy_headers=False, server_header=False, timeout_graceful_shutdown=20)


if ONLINE:
    serve()
elif running():
    print(f"BolRx is already running at {URL}")
    open_when_ready()
elif port_busy():
    raise SystemExit(f"Another program is using port {PORT}. Close it, or set BOLRX_PORT to a different number.")
else:
    print(f"\n  BolRx is running at {URL}\n  Keep this window open while you work. Close it to stop.\n")
    threading.Thread(target=open_when_ready, daemon=True).start()
    uvicorn.Server(uvicorn.Config("app.main:app", log_level="warning")).run(sockets=listeners())
