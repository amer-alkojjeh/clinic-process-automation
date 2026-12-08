#!/usr/bin/env bash
set -euo pipefail

# CI recovery rehearsal with synthetic data; not a multi-broker failover test.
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

before_dlt=$(get_topic_offset order-topic.DLT)
test "$before_dlt" -ge 1

echo "Stopping the clinic consumer and Kafka broker to rehearse a service outage."
docker compose stop clinic-server
docker compose stop kafka

# Kafka was stopped cleanly, so its existing topic data and offsets should survive.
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
  echo "Kafka did not recover from broker restart." >&2
  docker compose logs --no-color --tail=100 kafka
  exit 1
fi

after_restart=$(get_topic_offset order-topic.DLT)
test "$after_restart" = "$before_dlt" || {
  echo "Dead-letter records were lost across the broker restart." >&2
  exit 1
}

docker compose start clinic-server
server_ready=false
for attempt in $(seq 1 90); do
  if curl --fail --silent --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" \
      "$base_url/engine-rest/process-definition?key=lab_process" |
      python3 -c 'import json,sys; items=json.load(sys.stdin); assert any(x.get("key")=="lab_process" for x in items)' 2>/dev/null; then
    server_ready=true
    break
  fi
  sleep 2
done
if [ "$server_ready" != true ]; then
  echo "Clinic server did not recover after the Kafka restart." >&2
  docker compose logs --no-color --tail=120 clinic-server
  exit 1
fi

# Replay a completed order and a second malformed record. A DLT offset
# increase proves the restarted listener consumed and handled new input.
printf '{"orderId":"%s","treatmentId":%s,"treatmentType":"Teeth Whitening"}\\n' \
  "$order_id" "$treatment_id" |
  docker compose exec -T kafka /opt/bitnami/kafka/bin/kafka-console-producer.sh \
    --bootstrap-server kafka:9092 --topic order-topic
printf '{recovery-test-invalid\\n' |
  docker compose exec -T kafka /opt/bitnami/kafka/bin/kafka-console-producer.sh \
    --bootstrap-server kafka:9092 --topic order-topic

recovered=false
for attempt in $(seq 1 40); do
  current_dlt=$(get_topic_offset order-topic.DLT)
  if [ "$current_dlt" -gt "$before_dlt" ]; then
    recovered=true
    break
  fi
  sleep 2
done
if [ "$recovered" != true ]; then
  echo "Restarted consumer did not quarantine the new invalid record." >&2
  docker compose logs --no-color --tail=100 clinic-server
  exit 1
fi

history=$(curl --fail --silent --show-error \
  --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" \
  "$base_url/engine-rest/history/variable-instance?processDefinitionKey=lab_process&variableName=orderId")
printf '%s' "$history" |
  python3 -c 'import json,sys; items=json.load(sys.stdin); oid=sys.argv[1]; assert sum(x.get("value")==oid for x in items)==1, "Replay created duplicate lab process"' "$order_id"
status=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -tAc "SELECT status FROM lab_orders WHERE order_id='$order_id';" | tr -d '[:space:]')
test "$status" = "LAB_WORKFLOW_COMPLETED"

echo "Kafka and clinic consumer restarted, persisted DLT survived, new invalid event quarantined, replay remained idempotent."
