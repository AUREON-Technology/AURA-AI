#!/bin/sh
# Does this finished report authorise deploying this commit (and image)?
#   ./scripts/verify-release.sh qa/reports/runs/<id>/report.json <commit-sha> [image-digest]
# Exit 0 only for an unfiltered release/full run of exactly that commit whose gate passed.
set -eu
[ $# -ge 2 ] || { echo "usage: $0 <report.json> <sha> [image-digest]" >&2; exit 2; }
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "$here/aura-test.sh" --verify-report "$1" --sha "$2" --image-digest "${3:-}"
