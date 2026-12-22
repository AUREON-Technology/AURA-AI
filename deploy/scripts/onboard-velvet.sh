#!/usr/bin/env bash
# Drive AURA's side of attaching VELVET (Postgres connector). VELVET only runs docs/guides/velvet/aura_ro.sql.
# Usage: onboard-velvet.sh <step>   steps: register activate snapshot compile review evaluate approve deploy
# Env:   AURA (https://host/api/v3), ADMIN_JWT, and for register: VELVET_DB_URL, VELVET_DB_PASSWORD
#        optional: CONNECTOR_ID (velvet-db), SSLMODE (verify-full), ALLOW_PERSONAL (comma-separated twin entity ids), DRY_RUN=1 prints calls
# Approvals are decided by a person (POST /admin/approvals/<id>/decide); this script never decides one.
set -euo pipefail
: "${AURA:?}" "${ADMIN_JWT:?}"
ID="${CONNECTOR_ID:-velvet-db}"; STATE_DIR="${STATE_DIR:-.velvet-onboard}"; mkdir -p "$STATE_DIR"

call() { # method path [json]
  if [ "${DRY_RUN:-}" = 1 ]; then echo "DRY: $1 $AURA$2 ${3:-}" >&2; echo '{}'; return; fi
  curl -fsS -X "$1" "$AURA$2" -H "Authorization: Bearer $ADMIN_JWT" -H "Content-Type: application/json" ${3:+-d "$3"}
}
need() { [ -s "$STATE_DIR/$1" ] || { echo "missing $STATE_DIR/$1: run the earlier step first" >&2; exit 1; }; cat "$STATE_DIR/$1"; }

case "${1:-}" in
register)
  : "${VELVET_DB_URL:?}" "${VELVET_DB_PASSWORD:?}"
  body=$(jq -n --arg id "$ID" --arg url "$VELVET_DB_URL" --arg pw "$VELVET_DB_PASSWORD" --arg ssl "${SSLMODE:-verify-full}" \
    '{id:$id,kind:"postgres",identity_mode:"service_account",display_name:"VELVET",endpoint:$url,secret:$pw,
      options:{user:"aura_ro",sslmode:$ssl,schemas:"public"}}')
  out=$(call POST /admin/connectors "$body"); echo "$out" | jq -r '.approval.approval_id // empty' > "$STATE_DIR/connector_approval"
  echo "Registered. A person must now decide approval $(cat "$STATE_DIR/connector_approval"): POST /admin/approvals/<id>/decide {\"approved\":true}" ;;
activate)
  call POST "/admin/connectors/$ID/activate" "$(jq -n --arg a "$(need connector_approval)" '{approval_id:$a}')" | jq '.connector.state // .' ;;
snapshot)
  call POST /admin/twin/snapshot "$(jq -n --arg c "$ID" '{connector_ids:[$c]}')" | tee "$STATE_DIR/snapshot.json" \
    | jq '{created, version: (.version.version // .version.id)}'
  jq -r '.version.version // .version.id' "$STATE_DIR/snapshot.json" > "$STATE_DIR/twin" ;;
compile)
  body=$(jq -n --arg a "${ALLOW_PERSONAL:-}" '{allow_personal: ($a | split(",") | map(select(length>0)))}')
  call POST "/admin/twin/versions/$(need twin)/compile" "$body" | tee "$STATE_DIR/compile.json" | jq .summary
  jq -r '.summary.version // empty' "$STATE_DIR/compile.json" > "$STATE_DIR/blueprint" ;;
review)   call GET "/admin/blueprints/$(need blueprint)" | jq '{version, data_access, dropped}' ;;
evaluate) call POST "/admin/blueprints/$(need blueprint)/evaluate" | jq . ;;
approve)
  if [ ! -s "$STATE_DIR/blueprint_approval" ]; then
    call POST "/admin/blueprints/$(need blueprint)/request-approval" | jq -r '.approval.approval_id' > "$STATE_DIR/blueprint_approval"
    echo "Approval $(cat "$STATE_DIR/blueprint_approval") requested. A person decides it, then run this step again."
  else
    call POST "/admin/blueprints/$(need blueprint)/approve" "$(jq -n --arg a "$(cat "$STATE_DIR/blueprint_approval")" '{approval_id:$a}')" | jq .
  fi ;;
deploy)   call POST "/admin/blueprints/$(need blueprint)/deploy" | jq . ;;
*) sed -n 2,7p "$0"; exit 2 ;;
esac
