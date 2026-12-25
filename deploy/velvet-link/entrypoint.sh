#!/bin/sh
# Starts the AURA end of the tunnel (README.md). It refuses to start rather than run open.
set -eu

fail() {
    echo "velvet-link: $1" >&2
    exit 1
}

# The server's own key: Velvet's server checks its fingerprint, so it has to stay the same.
case "${LINK_KEY:-}" in
    ck-?*) ;;
    *) fail "LINK_KEY is missing or isn't a key printed by velvet-server/setup.sh" ;;
esac

password="${LINK_PASSWORD:-}"
[ "${#password}" -ge 32 ] || fail "LINK_PASSWORD is missing or shorter than 32 characters"
case "$password" in
    *[!A-Za-z0-9]*) fail "LINK_PASSWORD may hold letters and digits only" ;;
esac

# One login, one door. Chisel's simpler --auth gives a login full access, and with --reverse that
# would let Velvet's server reach everything on AURA's private network. Never use it here.
umask 077
users="$(mktemp)"
printf '{"velvet:%s": ["^R:0\\\\.0\\\\.0\\\\.0:5432$"]}\n' "$password" > "$users"

export CHISEL_KEY_FILE="$LINK_KEY"
unset LINK_KEY LINK_PASSWORD AUTH CHISEL_KEY password
exec chisel server --port 8080 --reverse --keepalive 25s --authfile "$users"
