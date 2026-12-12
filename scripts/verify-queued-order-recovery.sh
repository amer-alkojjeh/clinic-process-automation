#!/usr/bin/env bash
set -euo pipefail
set -a
. ./.env
set +a
base_url="http://localhost:$SERVER_PORT"

# The clinic backend's /client routes require the internal service token.
curl() {
  command curl -H "X-Clinic-Internal-Token: $CLINIC_INTERNAL_TOKEN" "$@"
}

# Staff actions additionally require HMAC-attested identity. Use the same
# request contract as runtime-workflow-smoke.sh, with no bypass of authorization.
staff_id=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -tAc "SELECT id FROM clinic_staff_accounts WHERE username = lower('$CLINIC_STAFF_USERNAME');" | tr -d '[:space:]')
test -n "$staff_id"
clinic_post() {
  local request_path="$1" payload="$2" timestamp signature
  timestamp=$(date +%s)
  signature=$(python3 -c 'import sys,os,hmac,hashlib,base64; actor,stamp,method,path=sys.argv[1:]; body="\n".join((actor,stamp,method.upper(),path)); digest=hmac.new(os.environ["CLINIC_STAFF_ASSERTION_SECRET"].encode(),body.encode(),hashlib.sha256).digest(); print(base64.urlsafe_b64encode(digest).rstrip(b"=").decode())' "$staff_id" "$timestamp" "POST" "$request_path")
  curl -fsS -H "Content-Type: application/json" \
    -H "X-Clinic-Staff-Id: $staff_id" \
    -H "X-Clinic-Staff-Timestamp: $timestamp" \
    -H "X-Clinic-Staff-Signature: $signature" \
    --data "$payload" "$base_url$request_path" >/dev/null
}

email="ci-queued-recovery-$(date +%s%N)-$RANDOM@example.invalid"
registration=$(curl -fsS -H "Content-Type: application/json" --data "{\"email\":\"$email\",\"userName\":\"CI Queued Recovery\",\"password\":\"ci-only\",\"phoneNumber\":\"0000000000\"}" "$base_url/client/register")
user_id=$(printf '%s' "$registration" | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
curl -fsS -H "Content-Type: application/json" --data "{\"email\":\"$email\",\"password\":\"ci-only\"}" "$base_url/client/login" >/dev/null
appointment=$(date -u -d '+3 minutes' '+%F %H:%M')
appointment_date=${appointment% *}
appointment_time=${appointment#* }
treatment_json=$(curl -fsS -H "Content-Type: application/json" --data "{\"userId\":$user_id,\"type\":\"Teeth Whitening\",\"date\":\"${appointment_date}T00:00:00.000Z\",\"time\":\"${appointment_time}:00\",\"notes\":\"Queued Kafka recovery CI scenario\"}" "$base_url/client/request-treatment")
treatment_id=$(printf '%s' "$treatment_json" | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["id"])')
clinic_post "/client/treatments/$treatment_id/clinic-review" '{"approved":true}'
clinic_post "/client/treatments/$treatment_id/clinic-decision" '{"comments":"CI Kafka outage before lab order"}'
curl -fsS -H "Content-Type: application/json" --data "{\"userId\":$user_id,\"accepted\":true}" "$base_url/client/treatments/$treatment_id/patient-response" >/dev/null
curl -fsS "$base_url/client/treatments/$treatment_id?userId=$user_id" | python3 -c 'import json,sys; assert json.load(sys.stdin)["status"]=="CONFIRMED"'
count=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "SELECT COUNT(*) FROM lab_orders WHERE treatment_id=$treatment_id" | tr -d '[:space:]')
test "$count" = "0"
echo "Stopping Kafka before confirmed special-treatment timer fires."
docker compose stop kafka
queued=false
for attempt in $(seq 1 190); do
  state=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "SELECT status FROM lab_orders WHERE treatment_id=$treatment_id" | tr -d '[:space:]')
  if [ "$state" = "QUEUED" ]; then queued=true; break; fi
  if [ -n "$state" ]; then echo "Unexpected status during outage: $state" >&2; exit 1; fi
  sleep 2
done
if [ "$queued" != true ]; then echo "BPMN did not persist QUEUED order during outage" >&2; docker compose logs --no-color --tail=100 clinic-server; exit 1; fi
order_id=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "SELECT order_id FROM lab_orders WHERE treatment_id=$treatment_id" | tr -d '[:space:]')
test -n "$order_id"

# A crash before publishing must not erase the committed outbox-style row.
# Kafka remains down while the clinic service is killed without graceful shutdown.
echo "SIGKILL clinic-server with a persisted QUEUED order while Kafka is offline."
docker compose kill -s SIGKILL clinic-server
persisted_state=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "SELECT status FROM lab_orders WHERE order_id='$order_id'" | tr -d '[:space:]')
test "$persisted_state" = "QUEUED" || {
  echo "Queued laboratory order did not survive the unclean server shutdown: $persisted_state" >&2
  exit 1
}

docker compose start kafka
ready=false
for attempt in $(seq 1 60); do
  if docker compose exec -T kafka /opt/bitnami/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --list >/dev/null 2>&1; then ready=true; break; fi
  sleep 2
done
test "$ready" = true

# Resume the scheduled publisher after both the database and Kafka recover.
docker compose start clinic-server
server_ready=false
for attempt in $(seq 1 90); do
  response=$(command curl --silent --fail --max-time 10 --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" \
    "$base_url/engine-rest/process-definition?key=lab_process" 2>/dev/null || true)
  if [ -n "$response" ] &&
      printf '%s' "$response" | python3 -c 'import json,sys; v=json.load(sys.stdin); assert any(x.get("key")=="lab_process" for x in v)' 2>/dev/null; then
    server_ready=true
    break
  fi
  sleep 2
done
if [ "$server_ready" != true ]; then
  echo "Clinic server did not recover from an unclean shutdown with a queued lab order." >&2
  docker compose logs --no-color --tail=120 clinic-server
  exit 1
fi

completed=false
for attempt in $(seq 1 90); do
  state=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "SELECT status FROM lab_orders WHERE treatment_id=$treatment_id" | tr -d '[:space:]')
  if [ "$state" = "LAB_WORKFLOW_COMPLETED" ]; then completed=true; break; fi
  sleep 2
done
if [ "$completed" != true ]; then echo "Queued order not completed after recovery: $state" >&2; docker compose logs --no-color --tail=150 clinic-server kafka; exit 1; fi
count=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "SELECT COUNT(*) FROM lab_orders WHERE treatment_id=$treatment_id" | tr -d '[:space:]')
test "$count" = "1"
history=$(curl -fsS --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" "$base_url/engine-rest/history/variable-instance?processDefinitionKey=lab_process&variableName=orderId")
printf '%s' "$history" | python3 -c 'import json,sys; vals=json.load(sys.stdin); oid=sys.argv[1]; assert sum(x.get("value")==oid for x in vals)==1, "Duplicate lab process"' "$order_id"
echo "Queued order survived Kafka outage and SIGKILL of the publisher, then completed once after recovery."
