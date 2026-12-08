#!/usr/bin/env bash
set -euo pipefail

# ONLY for disposable single-broker CI. NEVER reset real Kafka consumer offsets.
# Model a committed DB transaction followed by a lost Kafka offset acknowledgement:
# force-kill the consumer, rewind the inactive lab group, and verify idempotence.
# Require both GitHub Actions and an explicit per-step opt-in before ANY Kafka
# operation. This script changes offsets; it is not a general-purpose runbook.
if [ "${GITHUB_ACTIONS:-}" != "true" ] || [ "${CLINIC_ALLOW_OFFSET_RESET_IN_CI:-}" != "1" ]; then
  echo "Refusing Kafka offset reset outside an explicitly authorized disposable CI job." >&2
  exit 1
fi
set -a
. ./.env
set +a

base_url="http://localhost:$SERVER_PORT"
order_id=$(cat /tmp/clinic-ci-lab-order-id)
treatment_id=$(cat /tmp/clinic-ci-lab-treatment-id)

get_topic_offset() {
  docker compose exec -T kafka /opt/bitnami/kafka/bin/kafka-get-offsets.sh \
    --bootstrap-server kafka:9092 --topic "$1" |
    python3 -c 'import sys; v=[x.strip().split(":") for x in sys.stdin if x.strip()]; assert len(v)==1 and v[0][1]=="0"; print(v[0][2])'
}

get_committed_offset() {
  docker compose exec -T kafka /opt/bitnami/kafka/bin/kafka-consumer-groups.sh \
    --bootstrap-server kafka:9092 --describe --group lab |
    python3 -c 'import sys; rows=[s.split() for s in sys.stdin if s.strip()]; v=[r[3] for r in rows if len(r)>4 and r[:3]==["lab","order-topic","0"] and r[3].isdigit()]; assert len(v)==1, "Missing lab group offset"; print(v[0])'
}

lab_history_count() {
  curl --fail --silent --show-error --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" \
    "$base_url/engine-rest/history/variable-instance?processDefinitionKey=lab_process&variableName=orderId" |
    python3 -c 'import json,sys; items=json.load(sys.stdin); oid=sys.argv[1]; print(sum(x.get("value")==oid for x in items))' "$order_id"
}

order_state() {
  docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -tAc "SELECT status FROM lab_orders WHERE order_id='$order_id';" | tr -d '[:space:]'
}

test "$(order_state)" = "LAB_WORKFLOW_COMPLETED"
test "$(lab_history_count)" = "1"

before_dlt=$(get_topic_offset order-topic.DLT)
test "$before_dlt" -ge 1
end_offset=$(get_topic_offset order-topic)
test "$end_offset" -gt 0

# Ensure the consumer acknowledged all existing messages before simulation.
caught_up=false
for attempt in $(seq 1 40); do
  committed=$(get_committed_offset 2>/dev/null || true)
  if [[ "$committed" =~ ^[0-9]+$ ]] && [ "$committed" -ge "$end_offset" ]; then
    caught_up=true
    break
  fi
  sleep 2
done
if [ "$caught_up" != true ]; then
  echo "Lab consumer did not commit the topic end offset before crash injection." >&2
  exit 1
fi

echo "Force-killing clinic-server after the completed business transaction."
docker compose kill -s SIGKILL clinic-server
test "$(order_state)" = "LAB_WORKFLOW_COMPLETED"

# A lost offset acknowledgement is reproduced deterministically by rewinding
# the *inactive* synthetic test group, not by guessing SIGKILL timing.
reset_done=false
reset_output=""
for attempt in $(seq 1 50); do
  if reset_output=$(docker compose exec -T kafka /opt/bitnami/kafka/bin/kafka-consumer-groups.sh \
      --bootstrap-server kafka:9092 --group lab --topic order-topic \
      --reset-offsets --to-earliest --execute 2>&1); then
    rewound=$(get_committed_offset 2>/dev/null || true)
    if [[ "$rewound" =~ ^[0-9]+$ ]] && [ "$rewound" -lt "$committed" ]; then
      reset_done=true
      break
    fi
  fi
  sleep 2
done
if [ "$reset_done" != true ]; then
  echo "Failed to verify offset rewind of the inactive lab test group." >&2
  echo "$reset_output" >&2
  exit 1
fi
echo "Verified lab group offset rewound from $committed to $rewound."

docker compose start clinic-server
ready=false
for attempt in $(seq 1 90); do
  response=$(curl --silent --fail --max-time 10 --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" \
    "$base_url/engine-rest/process-definition?key=lab_process" 2>/dev/null || true)
  if [ -n "$response" ] &&
      printf '%s' "$response" | python3 -c 'import json,sys; items=json.load(sys.stdin); assert any(v.get("key")=="lab_process" for v in items)' 2>/dev/null; then
    ready=true
    break
  fi
  sleep 2
done
if [ "$ready" != true ]; then
  echo "Clinic server failed to restart after SIGKILL." >&2
  docker compose logs --no-color --tail=100 clinic-server
  exit 1
fi

# Confirm actual Kafka re-consumption: committed offset catches up and replayed
# malformed records are quarantined in the DLT again.
replayed=false
for attempt in $(seq 1 60); do
  resumed=$(get_committed_offset 2>/dev/null || true)
  dlt_offset=$(get_topic_offset order-topic.DLT)
  if [[ "$resumed" =~ ^[0-9]+$ ]] &&
      [ "$resumed" -ge "$end_offset" ] &&
      [ "$dlt_offset" -gt "$before_dlt" ]; then
    replayed=true
    break
  fi
  sleep 2
done
if [ "$replayed" != true ]; then
  echo "Consumer failed to catch up or re-quarantine malformed messages." >&2
  docker compose exec -T kafka /opt/bitnami/kafka/bin/kafka-consumer-groups.sh \
    --bootstrap-server kafka:9092 --describe --group lab || true
  docker compose logs --no-color --tail=100 clinic-server
  exit 1
fi

test "$(order_state)" = "LAB_WORKFLOW_COMPLETED"
test "$(lab_history_count)" = "1"
order_count=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -tAc "SELECT COUNT(*) FROM lab_orders WHERE treatment_id=$treatment_id;" | tr -d '[:space:]')
test "$order_count" = "1"

echo "SIGKILL and simulated lost Kafka offset acknowledgement recovered: one lab order and one completed BPMN process."
