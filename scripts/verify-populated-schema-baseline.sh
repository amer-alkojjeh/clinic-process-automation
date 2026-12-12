#!/usr/bin/env bash
set -euo pipefail

# CI-only rehearsal: reapply migrations against already-populated test tables.
# This is not a substitute for testing a real legacy database backup.
set -a
. ./.env
set +a

db_count() {
  docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -tAc "SELECT count(*) FROM $1;" | tr -d '[:space:]'
}

before_users=$(db_count users)
before_treatments=$(db_count treatment)
before_staff=$(db_count clinic_staff_accounts)
before_feedback=$(db_count patient_feedback)
before_audit=$(db_count clinic_audit_events)
before_invoices=$(db_count clinic_invoices)
before_lab_orders=$(db_count lab_orders)
before_notifications=$(db_count patient_notifications)

docker compose stop clinic-server
docker compose exec -T postgres pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc \
  > /tmp/clinic-ci-before-rebaseline.dump

docker compose exec -T postgres psql -v ON_ERROR_STOP=1 \
  -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -c 'DROP TABLE public.flyway_schema_history;'

sed -i 's/^CLINIC_FLYWAY_BASELINE_ON_MIGRATE=false$/CLINIC_FLYWAY_BASELINE_ON_MIGRATE=true/' .env
grep -qx 'CLINIC_FLYWAY_BASELINE_ON_MIGRATE=true' .env

docker compose up --detach --force-recreate --no-deps clinic-server

server_ready=false
for attempt in $(seq 1 90); do
  if curl --fail --silent --show-error --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" \
      "http://localhost:$SERVER_PORT/engine-rest/process-definition?key=user_process" \
      2>/dev/null | python3 -c 'import json,sys; items=json.load(sys.stdin); assert any(x.get("key")=="user_process" for x in items)' 2>/dev/null; then
    server_ready=true
    break
  fi
  sleep 2
done
if [ "$server_ready" != true ]; then
  echo "Server failed to restart against the populated schema with Flyway baselining."
  docker compose logs --no-color clinic-server
  exit 1
fi

versions=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -tAc "SELECT string_agg(coalesce(version,'NULL'), ',' ORDER BY installed_rank) FROM public.flyway_schema_history WHERE success=true;" | tr -d '[:space:]')
test "$versions" = "0,1,2,3,4,5,6" || { echo "Unexpected migrated schema history: $versions"; exit 1; }

test "$before_users" = "$(db_count users)"
test "$before_treatments" = "$(db_count treatment)"
test "$before_staff" = "$(db_count clinic_staff_accounts)"
test "$before_feedback" = "$(db_count patient_feedback)"
test "$before_audit" = "$(db_count clinic_audit_events)"
test "$before_invoices" = "$(db_count clinic_invoices)"
test "$before_lab_orders" = "$(db_count lab_orders)"
test "$before_notifications" = "$(db_count patient_notifications)"

echo "Existing populated schema baselined and migrated with preserved application row counts."
