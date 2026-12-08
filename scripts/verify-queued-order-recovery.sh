#!/usr/bin/env bash
set -euo pipefail
set -a
. ./.env
set +a
base_url="http://localhost:$SERVER_PORT"
email="ci-queued-recovery-$(date +%s%N)-$RANDOM@example.invalid"
registration=$(curl -fsS -H "Content-Type: application/json" --data "{\"email\":\"$email\",\"userName\":\"CI Queued Recovery\",\"password\":\"ci-only\",\"phoneNumber\":\"0000000000\"}" "$base_url/client/register")
user_id=$(printf '%s' "$registration" | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
curl -fsS -H "Content-Type: application/json" --data "{\"email\":\"$email\",\"password\":\"ci-only\"}" "$base_url/client/login" >/dev/null
appointment=$(date -u -d '+3 minutes' '+%F %H:%M')
appointment_date=\${appointment% *}
appointment_time=\${appointment#* }
treatment_json=$(curl -fsS -H "Content-Type: application/json" --data "{\"userId\":$user_id,\"type\":\"Teeth Whitening\",\"date\":\"\${appointment_date}T00:00:00.000Z\",\"time\":\"\${appointment_time}:00\",\"notes\":\"Queued Kafka recovery CI scenario\"}" "$base_url/client/request-treatment")
treatment_id=$(printf '%s' "$treatment_json" | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["id"])')
curl -fsS -H "Content-Type: application/json" --data '{"approved":true}' "$base_url/client/treatments/$treatment_id/clinic-review" >/dev/null
curl -fsS -H "Content-Type: application/json" --data '{"comments":"CI Kafka outage before lab order"}' "$base_url/client/treatments/$treatment_id/clinic-decision" >/dev/null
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
docker compose start kafka
ready=false
for attempt in $(seq 1 60); do
  if docker compose exec -T kafka /opt/bitnami/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --list >/dev/null 2>&1; then ready=true; break; fi
  sleep 2
done
test "$ready" = true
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
echo "Queued order persisted during Kafka outage and completed once after recovery."
