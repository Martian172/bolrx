# The online version. See DEPLOY.md.
ARG BASE=python:3.13-slim
FROM ${BASE}
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 BOLRX_ONLINE=1 BOLRX_DATA=/data
COPY requirements.txt .
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt && useradd --uid 10001 --no-create-home bolrx && mkdir /data && chown bolrx:bolrx /data
COPY app app
COPY web web
VOLUME /data
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD ["python", "-c", "import os,urllib.request as u; u.urlopen(f\"http://127.0.0.1:{os.getenv('BOLRX_PORT') or os.getenv('PORT') or 4800}/healthz\", timeout=4)"]
# Hosting companies attach the disk as root. Take it over, then run without root rights.
CMD ["sh", "-c", "[ \"$(stat -c %u /data)\" = 10001 ] || chown -R bolrx:bolrx /data; exec setpriv --reuid=bolrx --regid=bolrx --clear-groups python -m app"]
