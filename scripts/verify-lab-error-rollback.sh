#!/usr/bin/env bash
set -euo pipefail

# Verify that a synchronous Camunda lab-process failure cannot leave another
# committed process behind. This exercises the real PostgreSQL/Camunda runtime.
set -a
. ./.env
set +a

base_url="http://localhost:$SERVER_PORT"
order_id=$(cat /tmp/clinic-ci-lab-order-id)
treatment_id=$(cat /tmp/clinic-ci-lab-treatment-id)

history_for_order() {
  local data
  data=$(curl --fail --silent --show-error --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" \
    "$base_url/engine-rest/history/variable-instance?processDefinitionKey=lab_process&variableName=orderId")
  printf '%s' "$data" | python3 -c 'import json,sys; items=json.load(sys.stdin); target=sys.argv[1]; print(sum(x.get("value")==target for x in items))' "$order_id"
}

before_history=$(history_for_order)
test "$before_history" = "1" || {
  echo "Expected exactly one completed lab process before failure injection, got $before_history" >&2
  exit 1
}
before_order_state=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -tAc "SELECT status FROM lab_orders WHERE order_id='$order_id';" | tr -d '[:space:]')
test "$before_order_state" = "LAB_WORKFLOW_COMPLETED"

# Directly correlate the existing lab start message with a completed order.
# Its synchronous completion delegate must reject the terminal status and
# Camunda must roll back this second attempted process start.
payload=$(python3 -c 'import json,sys; oid,tid=sys.argv[1:]; print(json.dumps({"messageName":"LabProcessStartMessage","processVariables":{"orderId":{"value":oid,"type":"String"},"treatmentId":{"value":int(tid),"type":"Long"},"treatmentType":{"value":"Teeth Whitening","type":"String"}}}))' "$order_id" "$treatment_id")
response_file=$(mktemp)
trap 'rm -f "$response_file"' EXIT

http_status=$(curl --silent --show-error \
  --output "$response_file" --write-out '%{http_code}' \
  --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" \
  --header 'Content-Type: application/json' \
  --data "$payload" \
  "$base_url/engine-rest/message")
if [ "$http_status" -lt 400 ]; then
  echo "The duplicate direct BPMN process unexpectedly succeeded (HTTP $http_status)." >&2
  cat "$response_file" >&2
  exit 1
fi

after_history=$(history_for_order)
if [ "$after_history" != "$before_history" ]; then
  echo "A failed BPMN lab start left another persistent process: $before_history -> $after_history" >&2
  exit 1
fi
after_order_state=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -tAc "SELECT status FROM lab_orders WHERE order_id='$order_id';" | tr -d '[:space:]')
test "$after_order_state" = "$before_order_state" || {
  echo "Failed BPMN start changed the persisted terminal state." >&2
  exit 1
}
echo "Rejected attempted duplicate synchronous BPMN start (HTTP $http_status); Camunda history and lab state unchanged."
