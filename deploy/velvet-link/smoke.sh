#!/usr/bin/env bash
# Runs both ends of the tunnel against a throwaway Postgres, in the order README.md gives, and reads
# one row through it. For CI: it needs Docker, and it leaves its containers behind for the runner to
# throw away. It refuses to run where Velvet's own network exists.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d)"
step() { echo "== $1"; }
fail() {
    echo "FAILED: $1" >&2
    docker logs velvet-link >&2 || true
    docker compose -f "$work/docker-compose.yml" logs >&2 || true
    exit 1
}

if docker network inspect velvet_default >/dev/null 2>&1; then
    echo "velvet_default exists: this looks like Velvet's server, so nothing was run." >&2
    exit 1
fi

step "a database like Velvet's: Postgres 15 without encryption"
docker network create velvet_default >/dev/null
docker run -d --name velvet_postgres --network velvet_default \
    -e POSTGRES_USER=velvet_user -e POSTGRES_DB=velvet_db -e POSTGRES_PASSWORD=smoke postgres:15-alpine >/dev/null
for _ in $(seq 30); do
    docker exec velvet_postgres psql -h 127.0.0.1 -U velvet_user -d velvet_db -c "select 1" >/dev/null 2>&1 && break
    sleep 1
done
docker exec velvet_postgres psql -q -U velvet_user -d velvet_db \
    -c "create role aura_ro login password 'smoke'" -c "create table stock (units int)" \
    -c "insert into stock values (42)" -c "grant select on stock to aura_ro"

step "the service refuses to start without the hash"
docker build -q -t velvet-link:ci "$here" >/dev/null
if docker run --rm velvet-link:ci; then fail "it started without a login"; fi

step "Velvet's end makes its password and shows only the hash"
sed 's#https://velvet-link.aureon-ai.tech#http://velvet-link:8080#' "$here/velvet-server/docker-compose.yml" \
    > "$work/docker-compose.yml"
docker compose -f "$work/docker-compose.yml" up -d
hash="$(docker compose -f "$work/docker-compose.yml" logs --no-log-prefix password | sed -n 's/^LINK_LOGIN_HASH=//p' | tail -n 1)"
[ -n "$hash" ] || fail "no hash in the log"

step "the service starts with that hash"
docker run -d --name velvet-link --network velvet_default -e LINK_LOGIN_HASH="$hash" velvet-link:ci >/dev/null
through() {
    docker exec -e PGPASSWORD=smoke velvet_postgres \
        psql "host=velvet-link port=5432 user=aura_ro dbname=velvet_db connect_timeout=5 sslmode=$1" -Atc "$2"
}
answer=""
for _ in $(seq 45); do
    answer="$(through require 'select units from stock' 2>/dev/null)" && break
    sleep 2
done
[ "$answer" = 42 ] || fail "no answer through the tunnel"

step "what has to be refused"
if through disable 'select 1' 2>/dev/null; then fail "an unencrypted connection was accepted"; fi
if through require 'insert into stock values (1)' 2>/dev/null; then fail "aura_ro could write"; fi
code() { docker exec velvet_postgres wget -S -O /dev/null "$@" 2>&1 | sed -n 's#.*HTTP/1.1 \([0-9]*\).*#\1#p' | tail -n 1; }
[ "$(code http://velvet-link:8080/health)" = 200 ] || fail "/health doesn't answer"
[ "$(code http://velvet-link:8080/)" = 401 ] || fail "no login was asked for"
[ "$(code --header 'Authorization: Basic dmVsdmV0OnZlbHZldA==' http://velvet-link:8080/)" = 401 ] \
    || fail "the inner login was accepted from outside"

step "the password stays in Velvet's volume"
header="$(docker run --rm -v velvet-link_login:/login:ro postgres:15-alpine cat /login/header)"
password="$(printf '%s' "$header" | base64 -d | cut -d: -f2)"
[ "${#password}" -eq 64 ] || fail "the password isn't 64 characters"
logs="$(docker logs velvet-link 2>&1; docker compose -f "$work/docker-compose.yml" logs 2>&1)"
case "$logs" in *"$password"*|*"$header"*) fail "the password is in a log" ;; esac

step "it comes back after the service restarts, with the same password"
docker restart velvet-link >/dev/null
answer=""
for _ in $(seq 45); do
    answer="$(through require 'select units from stock' 2>/dev/null)" && break
    sleep 2
done
[ "$answer" = 42 ] || fail "it didn't reconnect"

echo "The tunnel works."
