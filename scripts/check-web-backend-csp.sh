#!/usr/bin/env bash
# Fails when the host of a backend URL is not allowed by connect-src in the web app's CSP.
#
#   scripts/check-web-backend-csp.sh <backend-url> [csp-file]
#
# Called by scripts/build-web-app.sh, and by aura_backend/tests/unit/test_web_edge_guards.py.
set -euo pipefail
url="${1:?usage: check-web-backend-csp.sh <backend-url> [csp-file]}"
csp_file="${2:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/aura_web/nginx/security-headers-app.conf}"

host="${url#*://}"; host="${host%%[/?#]*}"; host="${host##*@}"; host="${host%%:*}"
if [[ -z "${host}" ]]; then echo "cannot read a host from '${url}'" >&2; exit 1; fi

csp="$(grep -h 'Content-Security-Policy' "${csp_file}" | head -1)"
connect="$(printf '%s' "${csp}" | sed -n "s/.*connect-src \([^;]*\);.*/\1/p")"
if [[ -z "${connect}" ]]; then echo "no connect-src in ${csp_file}" >&2; exit 1; fi

for src in ${connect}; do
  src_host="${src#*://}"
  case "${src}" in https://*|wss://*) ;; *) continue ;; esac
  # Exact host, or a leading wildcard label (https://*.example.com) matching one or more labels.
  if [[ "${src_host}" == "${host}" ]]; then exit 0; fi
  if [[ "${src_host}" == \*.* && "${host}" == *".${src_host#\*.}" ]]; then exit 0; fi
done
echo "BACKEND_URL host '${host}' is not in connect-src of ${csp_file}; the built app could not reach it. Add it there deliberately (and to docs/deployment/web-app.md) or fix BACKEND_URL." >&2
exit 1
