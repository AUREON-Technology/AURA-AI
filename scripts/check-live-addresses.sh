#!/usr/bin/env bash
# Refuse to build against an address that is not live.
#
#   check-live-addresses.sh <backend-url> [<site-url>]
#
# A build has the server's address inside it. Built for a name that does not answer yet, the web app
# and the installer would replace working ones with copies that reach nothing. So every workflow that
# publishes a build runs this first: it stops there, and what is live stays live
# (docs/plans/aura-new-addresses_plan.md). Read-only: two GETs and one preflight.
set -uo pipefail
api="${1:?usage: check-live-addresses.sh <backend-url> [<site-url>]}"
site="${2:-}"
tries="${CHECK_TRIES:-3}"
pause="${CHECK_PAUSE:-10}"

answers() { # <url>
  local status n
  for ((n = 1; n <= tries; n++)); do
    status="$(curl -sS -o /dev/null -m 20 -w '%{http_code}' "$1" 2>/dev/null || true)"
    [[ "${status}" == "200" ]] && return 0
    echo "attempt ${n}: $1 answered ${status:-nothing}"
    ((n < tries)) && sleep "${pause}"
  done
  return 1
}

if ! answers "${api%/}/health/live"; then
  echo "::error::${api} is not live, so nothing was built for it and nothing live was changed. Add the name in DNS and Railway first (docs/plans/aura-new-addresses_plan.md, stage 3)."
  exit 1
fi
[[ -z "${site}" ]] && exit 0
if ! answers "${site%/}/healthz"; then
  echo "::error::${site} is not live, so nothing was published and nothing live was changed. Add the name in DNS and Railway first (docs/plans/aura-new-addresses_plan.md, stage 3)."
  exit 1
fi
allowed="$(curl -sS -o /dev/null -m 20 -D - -X OPTIONS "${api%/}/api/v3/chat" -H "Origin: ${site%/}" \
  -H 'Access-Control-Request-Method: POST' -H 'Access-Control-Request-Headers: authorization,content-type' 2>/dev/null |
  tr -d '\r' | awk -F': ' 'tolower($1)=="access-control-allow-origin"{print $2; exit}')"
if [[ "${allowed}" != "${site%/}" ]]; then
  echo "::error::${api} does not allow the site ${site} (got '${allowed}'): the web app would open and every request would fail. Add it to the gateway's ALLOWED_ORIGINS."
  exit 1
fi
echo "${api} and ${site} are live, and the server allows the site."
