#!/usr/bin/env bash
# NOT USED ANY MORE. docker-compose.yml in this folder now makes and keeps the tunnel's password by
# itself (../README.md). This was the first version's setup, and the file can be deleted.
# shellcheck disable=SC2317  # everything after the exit is kept only until the file is deleted
set -euo pipefail

echo "This setup isn't used any more. See deploy/velvet-link/README.md." >&2
exit 1

cd "$(dirname "$0")"
database=velvet_postgres
image="$(sed -n 's/^ *image: *//p' docker-compose.yml)"

if [ -e .env ]; then
    echo "Already set up here. To start over: docker compose down, delete .env, then run this again." >&2
    exit 1
fi

network="$(docker inspect "$database" --format '{{range $name, $_ := .NetworkSettings.Networks}}{{println $name}}{{end}}' | sed -n 1p)"
[ -n "$network" ] || { echo "The database container $database has no network." >&2; exit 1; }

password="$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')"
key="$(docker run --rm "$image" server --keygen - 2>/dev/null | tr -d '\r\n')"
case "$key" in ck-?*) ;; *) echo "Couldn't make the tunnel key." >&2; exit 1 ;; esac

# The fingerprint is public. Chisel prints it when a server starts with the key, so start one briefly.
probe="$(CHISEL_KEY_FILE="$key" docker run --rm -d -e CHISEL_KEY_FILE "$image" server --port 8080)"
fingerprint=""
for _ in 1 2 3 4 5 6 7 8 9 10; do
    fingerprint="$(docker logs "$probe" 2>&1 | sed -n 's/.*Fingerprint //p' | tr -d '\r' | sed -n 1p)"
    [ -z "$fingerprint" ] || break
    sleep 1
done
docker stop -t 1 "$probe" >/dev/null
[ -n "$fingerprint" ] || { echo "Couldn't read the tunnel key's fingerprint." >&2; exit 1; }

(umask 077 && printf 'LINK_PASSWORD=%s\nLINK_FINGERPRINT=%s\nVELVET_NETWORK=%s\n' \
    "$password" "$fingerprint" "$network" > .env)

# shellcheck disable=SC2016  # expanded inside the database container, not here
encryption="$(docker exec "$database" sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "show ssl"' || echo unknown)"

cat <<REPORT

Database encryption: $encryption   (has to be on before AURA can use the tunnel)
Database port open to the internet: $(docker port "$database" 5432/tcp 2>/dev/null | sed -n 1p | grep . || echo no)

Paste these two lines into Railway, service velvet-link, Variables, Raw Editor.
Don't send them to anyone or put them in a chat.

LINK_PASSWORD=$password
LINK_KEY=$key

Then start the tunnel here with: docker compose up -d
REPORT
