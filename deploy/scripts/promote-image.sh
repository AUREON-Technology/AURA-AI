#!/bin/sh
# Deploy one tested backend image, by digest, to every backend service of a Railway environment.
#
#   RAILWAY_TOKEN=... promote-image.sh <environment> <image@sha256:...> <health-origin> <sha> \
#       <gateway-service> [worker-and-beat-services...]
#
# The gateway goes first: its pre-deploy command (a Railway dashboard setting,
# `sh /app/scripts/railway-predeploy.sh`) migrates the database, and workers must not run new code
# against the old schema. Nothing here builds anything.
set -eu

[ $# -ge 5 ] || { echo "usage: $0 <environment> <image@sha256:...> <health-origin> <sha> <gateway> [others...]" >&2; exit 2; }
environment=$1 image=$2 origin=${3%/} sha=$4 gateway=$5
shift 5

case $image in
    *@sha256:????????????????????????????????????????????????????????????????) ;;
    *) echo "refusing to deploy an image that is not pinned by digest: $image" >&2; exit 2 ;;
esac

deploy() {
    echo "deploying $image to $1 ($environment)"
    railway service source connect --image "$image" --service "$1" --environment "$environment"
    railway redeploy --from-source --yes --service "$1" --environment "$environment"
}

deploy "$gateway"
i=0
while :; do
    served=$(curl -fsS --max-time 10 "$origin/health/version" 2>/dev/null |
        sed -n 's/.*"git_sha"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -1) || served=""
    [ "$served" = "$sha" ] && break
    i=$((i + 1))
    [ "$i" -lt 90 ] || { echo "$origin never served $sha (last: ${served:-none})" >&2; exit 1; }
    sleep 10
done
curl -fsS --max-time 30 "$origin/health/ready" | grep -q '"healthy"[[:space:]]*:[[:space:]]*true' ||
    { echo "$origin serves $sha but is not ready" >&2; exit 1; }
echo "$origin serves $sha and is ready"

for service in "$@"; do
    deploy "$service"
done
