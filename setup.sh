#!/bin/bash
# Run once on a new Ubuntu server, inside the BolRx folder:  sudo bash setup.sh
# Run it again to change the keys or the address. Records are never touched.
set -euo pipefail
cd "$(dirname "$0")"
[ "$(id -u)" = 0 ] || { echo "Please type: sudo bash setup.sh"; exit 1; }

if ! docker compose version >/dev/null 2>&1; then
  echo "Installing Docker. This takes a minute or two."
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -q >/dev/null
  apt-get install -yq docker.io docker-compose-v2 docker-buildx >/dev/null
fi

old() { [ -f .env ] && sed -n "s/^$1=//p" .env | tail -1 || true; }
secret() { # name, question: typing is not shown; Enter keeps the old value
  local was answer; was=$(old "$1")
  read -rsp "$2$([ -n "$was" ] && echo " (Enter keeps the one you have)"): " answer; echo >&2
  printf %s "${answer:-$was}" | tr -d ' "\r'
}
gemini=$(secret GEMINI_API_KEY "Paste your Gemini key. You will not see it")
groq=$(secret GROQ_API_KEY "Paste your Groq key. You will not see it")
[ -n "$gemini$groq" ] || { echo "BolRx needs at least one key."; exit 1; }

ip=$(curl -4fsS --max-time 10 https://checkip.amazonaws.com | tr -d '[:space:]' || true)
host=$(old BOLRX_HOST); host=${host:-${ip:+${ip//./-}.sslip.io}}
read -rp "Web address, without https:// (Enter for $host): " answer
host=$(printf %s "${answer:-$host}" | sed -E 's#^https?://##; s#/.*##' | tr -d '[:space:]' | tr 'A-Z' 'a-z')
[ -n "$host" ] || { echo "BolRx needs a web address."; exit 1; }

code=$(old BOLRX_SIGNUP_CODE)
[ -n "$code" ] || code=$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n' | sed 's/..../&-/g; s/-$//')

umask 077
printf 'GEMINI_API_KEY=%s\nGROQ_API_KEY=%s\nBOLRX_HOST=%s\nBOLRX_SIGNUP_CODE=%s\n' "$gemini" "$groq" "$host" "$code" > .env.new
mv .env.new .env

echo "Starting BolRx."
docker compose up -d --build
echo "Waiting for https. This can take two minutes."
for _ in $(seq 40); do
  if curl -fsS --max-time 5 "https://$host/healthz" >/dev/null 2>&1; then
    echo; echo "BolRx is ready:  https://$host"
    echo "Sign-up code for new doctors:  $code"
    echo "Give the code only to doctors you want. Every note costs you AI use."
    exit 0
  fi
  sleep 3
done
echo; echo "BolRx is running, but https://$host does not open yet."
echo "Check that ports 80 and 443 are open at your hosting company and that the address points to ${ip:-this server}. Then look at: docker compose logs https"
exit 1
