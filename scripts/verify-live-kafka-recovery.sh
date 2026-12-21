#!/usr/bin/env bash
set -euo pipefail

# Single-broker development outage rehearsal while clinic-server stays running.
set -a
. ./.env
set +a

base_url="http://localhost:$SERVER_PORT"
order_id=$(cat /tmp/clinic-ci-lab-order-id)
treatment_id=$(cat /tmp/clinic-ci-lab-treatment-id)

get_topic_offset() {
  docker compose exec -T kafka /opt/bitnami/kafka/bin/kafka-get-offsets.sh \
    --bootstrap-server kafka:9092 --topic "$1" |
    python3 -c 'import sys; items=[x.strip().split(":") for x in sys.stdin if x.strip()]; assert len(items)==1, "Expected single partition"; print(items[0][2])'
}

check_server() {
  curl --fail --silent --show-error --max-time 10 \
    --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" \
    "$base_url/engine-rest/process-definition?key=lab_process" |
    python3 -c 'import json,sys; items=json.load(sys.stdin); assert any(x.get("key")=="lab_process" for x in items)'
}

before_dlt=$(get_topic_offset order-topic.DLT)
before_process=$(docker compose ps -q clinic-server)
test -n "$before_process"
check_server

echo "Stopping only Kafka; clinic-server must stay running and respond independently."
docker compose stop kafka
sleep 5
after_stop_process=$(docker compose ps -q clinic-server)
test "$after_stop_process" = "$before_process" || {
  echo "Clinic server unexpectedly stopped during Kafka outage." >&2
  exit 1
}
check_server

# Assert the already completed lab request did not regress while the broker was offline.
status=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -tAc "SELECT status FROM lab_orders WHERE order_id='$order_id';" | tr -d '[:space:]')
test "$status" = "LAB_WORKFLOW_COMPLETED"

docker compose start kafka
ready=false
for attempt in $(seq 1 60); do
  if docker compose exec -T kafka /opt/bitnami/kafka/bin/kafka-topics.sh \
      --bootstrap-server kafka:9092 --list >/dev/null 2>&1; then
    ready=true
    break
  fi
  sleep 2
done
if [ "$ready" != true ]; then
  echo "Kafka broker did not restart after the live outage." >&2
  docker compose logs --no-color --tail=100 kafka
  exit 1
fi

test "$(docker compose ps -q clinic-server)" = "$before_process"
check_server

# A replay and a poison message exercise the already-running consumer after
# re-connection. The DLT offset increase is evidence it resumed consumption.
printf '{"orderId":"%s","treatmentId":%s,"treatmentType":"Teeth Whitening"}\n' \
  "$order_id" "$treatment_id" |
  docker compose exec -T kafka /opt/bitnami/kafka/bin/kafka-console-producer.sh \
    --bootstrap-server kafka:9092 --topic order-topic
printf '{live-broker-outage-probe\n' |
  docker compose exec -T kafka /opt/bitnami/kafka/bin/kafka-console-producer.sh \
    --bootstrap-server kafka:9092 --topic order-topic

reconnected=false
for attempt in $(seq 1 45); do
  offset=$(get_topic_offset order-topic.DLT)
  if [ "$offset" -gt "$before_dlt" ]; then
    reconnected=true
    break
  fi
  sleep 2
done
if [ "$reconnected" != true ]; then
  echo "Live consumer failed to resume DLT processing following Kafka outage." >&2
  docker compose logs --no-color --tail=120 clinic-server
  exit 1
fi

history=$(curl --fail --silent --show-error \
  --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" \
  "$base_url/engine-rest/history/variable-instance?processDefinitionKey=lab_process&variableName=orderId")
printf '%s' "$history" |
  python3 -c 'import json,sys; items=json.load(sys.stdin); oid=sys.argv[1]; assert sum(x.get("value")==oid for x in items)==1, "Duplicate lab process after Kafka outage"' "$order_id"

status=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -tAc "SELECT status FROM lab_orders WHERE order_id='$order_id';" | tr -d '[:space:]')
test "$status" = "LAB_WORKFLOW_COMPLETED"
test "$(docker compose ps -q clinic-server)" = "$before_process"
echo "Kafka recovered while clinic-server stayed running; live consumer resumed, quarantined invalid input and preserved lab idempotence."
