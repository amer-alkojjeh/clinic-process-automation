#!/usr/bin/env bash
set -euo pipefail
# Identify failed assertions in the long end-to-end workflow script.
# The cleanup EXIT trap is installed separately below and remains active.
trap 'exit_status=$?; echo "Runtime smoke test failed at line $LINENO (exit $exit_status): $BASH_COMMAND" >&2' ERR

set -a
. ./.env
set +a

# Every normal client API request uses the internal token; use "command curl"
# explicitly when verifying that an unauthenticated direct API request is rejected.
curl() {
  local header_args=(-H "X-Clinic-Internal-Token: $CLINIC_INTERNAL_TOKEN")
  if [ -n "${CLINIC_AUDIT_ACTOR_ID:-}" ]; then
    local args=("$@") method=GET url="" arg path timestamp signature
    local i
    for ((i=0; i<${#args[@]}; i++)); do
      arg="${args[$i]}"
      case "$arg" in
        -X|--request) method="${args[$((i+1))]}" ;;
        -XGET|-XPOST|-XPATCH|-XPUT|-XDELETE) method="${arg#-X}" ;;
        -d|--data|--data-raw|--data-binary|--data-urlencode)
          if [ "$method" = GET ]; then method=POST; fi ;;
        http://*|https://*) url="$arg" ;;
      esac
    done
    test -n "$url" || { echo "Cannot sign request without an absolute URL"; return 1; }
    path=$(python3 -c 'from urllib.parse import urlsplit; import sys; print(urlsplit(sys.argv[1]).path)' "$url")
    timestamp=$(date +%s)
    signature=$(python3 -c 'import sys,os,hmac,hashlib,base64; actor,timestamp,method,path=sys.argv[1:]; payload="\n".join((actor,timestamp,method.upper(),path)); digest=hmac.new(os.environ["CLINIC_STAFF_ASSERTION_SECRET"].encode(),payload.encode(),hashlib.sha256).digest(); print(base64.urlsafe_b64encode(digest).rstrip(b"=").decode())' "$CLINIC_AUDIT_ACTOR_ID" "$timestamp" "$method" "$path")
    header_args+=(-H "X-Clinic-Staff-Id: $CLINIC_AUDIT_ACTOR_ID"
      -H "X-Clinic-Staff-Timestamp: $timestamp"
      -H "X-Clinic-Staff-Signature: $signature")
  fi
  command curl "${header_args[@]}" "$@"
}

base_url="http://localhost:$SERVER_PORT"
client_url="http://localhost"

unauthorized_api_status=$(command curl --silent --output /dev/null --write-out '%{http_code}' \
  "$base_url/client/clinic/treatments")
test "$unauthorized_api_status" = "401"

appointment_date="$(date -u -d '+2 days' +%F)"
proposed_date="$(date -u -d '+3 days' +%F)"

clinic_cookie_jar="$(mktemp)"
patient_cookie_jar="$(mktemp)"
staff_cookie_jar="$(mktemp)"
disabled_staff_cookie_jar="$(mktemp)"
trap 'rm -f "$clinic_cookie_jar" "$patient_cookie_jar" "$staff_cookie_jar" "$disabled_staff_cookie_jar"' EXIT
csrf_token_from_html() {
  python3 -c 'import re,sys; html=sys.stdin.read(); match=re.search(r"<input[^>]*name=\"_csrf\"[^>]*value=\"([^\"]+)\"", html); assert match, "CSRF token input missing from rendered form"; print(match.group(1))'
}

login_web_user() {
  local login_page="$1"
  local cookie_jar="$2"
  local username="$3"
  local password="$4"
  local page_html csrf_token response_headers status location processing_url

  if [[ "$login_page" == */clinic/login ]]; then
    processing_url="$client_url/clinic/login"
  else
    processing_url="$client_url/loginUser"
  fi

  page_html=$(curl --fail --silent --show-error -c "$cookie_jar" "$login_page")
  csrf_token=$(printf '%s' "$page_html" | csrf_token_from_html)
  response_headers=$(mktemp)
  status=$(curl --silent --show-error --output /dev/null --write-out '%{http_code}' \
    -D "$response_headers" -b "$cookie_jar" -c "$cookie_jar" --referer "$login_page" \
    --data-urlencode "username=$username" \
    --data-urlencode "password=$password" \
    --data-urlencode "_csrf=$csrf_token" \
    "$processing_url")
  location=$(awk 'tolower($1)=="location:" {sub(/\r$/, "", $2); value=$2} END {print value}' "$response_headers")
  rm -f "$response_headers"

  if [[ "$status" != "302" ]]; then
    echo "Login POST to $processing_url returned HTTP $status."
    exit 1
  fi
  if [[ "$login_page" == */clinic/login ]]; then
    [[ "$location" == */clinic/dashboard ]] || { echo "Clinic login did not establish a staff session: $location"; exit 1; }
  else
    [[ "$location" == */dashboard ]] || { echo "Patient login did not establish a patient session: $location"; exit 1; }
  fi
}

unauthenticated_clinic_redirect=$(curl --silent --output /dev/null --write-out '%{redirect_url}' "$client_url/clinic/dashboard")
test "$unauthenticated_clinic_redirect" = "$client_url/clinic/login"
echo "Anonymous clinic-route redirect verified."

cookie_headers=$(curl --silent --show-error --dump-header - --output /dev/null "$client_url/login")
printf '%s' "$cookie_headers" | grep -Eiq 'Set-Cookie: JSESSIONID=.*HttpOnly'
printf '%s' "$cookie_headers" | grep -Eiq 'Set-Cookie: JSESSIONID=.*SameSite=Lax'
echo "Session cookie attributes verified."

missing_csrf_login_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  --data-urlencode "username=invalid@example.invalid" \
  --data-urlencode "password=invalid" \
  "$client_url/loginUser")
test "$missing_csrf_login_status" = "403"

missing_csrf_registration_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  --data-urlencode "email=csrf-check@example.invalid" \
  --data-urlencode "password=invalid" \
  "$client_url/registerUser")
test "$missing_csrf_registration_status" = "403"
echo "Anonymous patient POST requests are CSRF-protected."

login_web_user "$client_url/clinic/login" "$clinic_cookie_jar" "$CLINIC_STAFF_USERNAME" "$CLINIC_STAFF_PASSWORD"
echo "Bootstrap administrator login verified."

CLINIC_AUDIT_ACTOR_ID=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -tAc "SELECT id FROM clinic_staff_accounts WHERE username = lower('$CLINIC_STAFF_USERNAME');" | tr -d '[:space:]')
test -n "$CLINIC_AUDIT_ACTOR_ID"

# Direct business API calls without a staff actor must not modify clinic data.
missing_actor_status=$(command curl --silent --output /dev/null --write-out '%{http_code}' \
  -H "X-Clinic-Internal-Token: $CLINIC_INTERNAL_TOKEN" "$base_url/client/clinic/staff")
test "$missing_actor_status" = "403"
spoofed_actor_status=$(command curl --silent --output /dev/null --write-out '%{http_code}' \
  -H "X-Clinic-Internal-Token: $CLINIC_INTERNAL_TOKEN" \
  -H "X-Clinic-Staff-Id: $CLINIC_AUDIT_ACTOR_ID" "$base_url/client/clinic/staff")
test "$spoofed_actor_status" = "403"
# Clinic patient-data reads must also require proof of an authenticated staff actor.
for protected_path in /client/clinic/treatments /client/clinic/treatments/42; do
  unsigned_read_status=$(command curl --silent --output /dev/null --write-out '%{http_code}' \
    -H "X-Clinic-Internal-Token: $CLINIC_INTERNAL_TOKEN" \
    -H "X-Clinic-Staff-Id: $CLINIC_AUDIT_ACTOR_ID" "$base_url$protected_path")
  test "$unsigned_read_status" = "403"
done
echo "Unsigned staff identities cannot read clinic queue or treatment details."

assert_clinic_audit_event() {
  local expected_action="$1"
  local target_type="$2"
  local target_id="$3"
  local expected_actor="$4"
  local count
  count=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -tAc "SELECT count(*) FROM clinic_audit_events WHERE action='$expected_action' AND target_type='$target_type' AND target_id=$target_id AND actor_staff_id=$expected_actor AND outcome='SUCCESS';" | tr -d '[:space:]')
  test "$count" = "1" || { echo "Expected one audit event $expected_action for $target_type $target_id, got $count"; exit 1; }
}

applied_migrations=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -tAc "SELECT count(*) FROM flyway_schema_history WHERE version IN ('1','2','3','4','5','6') AND success=true;" | tr -d '[:space:]')
test "$applied_migrations" = "6"
echo "Versioned Flyway migrations and actor enforcement verified."
clinic_dashboard_page=$(curl --fail --silent --show-error -b "$clinic_cookie_jar" "$client_url/clinic/dashboard")
CLINIC_CSRF_TOKEN=$(printf '%s' "$clinic_dashboard_page" | csrf_token_from_html)
echo "Clinic dashboard and CSRF token loaded."

clinic_role_patient_page_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -b "$clinic_cookie_jar" "$client_url/dashboard")
test "$clinic_role_patient_page_status" = "403"

missing_csrf_clinic_action_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -b "$clinic_cookie_jar" --data-urlencode "approved=true" \
  "$client_url/clinic/treatments/0/review")
test "$missing_csrf_clinic_action_status" = "403"
missing_csrf_clinic_login_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  --data-urlencode "username=$CLINIC_STAFF_USERNAME" \
  --data-urlencode "password=$CLINIC_STAFF_PASSWORD" \
  "$client_url/clinic/login")
test "$missing_csrf_clinic_login_status" = "403"
echo "Clinic role isolation and login CSRF checks passed."

clinic_admin_page=$(curl --fail --silent --show-error -b "$clinic_cookie_jar" "$client_url/clinic/admin/staff")
printf '%s' "$clinic_admin_page" | grep -Fq "Create a staff account"
CLINIC_ADMIN_CSRF_TOKEN=$(printf '%s' "$clinic_admin_page" | csrf_token_from_html)
echo "Bootstrap administrator can access staff administration."

CI_STAFF_USERNAME="ci-staff-$(date +%s)-$RANDOM"
CI_STAFF_PASSWORD="ci-staff-password-123"
staff_create_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -b "$clinic_cookie_jar" -c "$clinic_cookie_jar" \
  --data-urlencode "_csrf=$CLINIC_ADMIN_CSRF_TOKEN" \
  --data-urlencode "username=$CI_STAFF_USERNAME" \
  --data-urlencode "displayName=CI Clinic Assistant" \
  --data-urlencode "password=$CI_STAFF_PASSWORD" \
  "$client_url/clinic/admin/staff")
test "$staff_create_status" = "302"
echo "New clinic staff account creation submitted."

clinic_staff_json=$(curl --fail --silent --show-error "$base_url/client/clinic/staff")
printf '%s' "$clinic_staff_json" | python3 -c 'import json,sys; items=json.load(sys.stdin); assert not any("password" in item or "passwordHash" in item for item in items), "Staff list exposed credentials"; print(next(item["id"] for item in items if item["username"]==sys.argv[1]))' "$CI_STAFF_USERNAME" > /tmp/clinic-ci-staff-id
CI_STAFF_ID=$(cat /tmp/clinic-ci-staff-id)
test -n "$CI_STAFF_ID"
assert_clinic_audit_event "STAFF_ACCOUNT_CREATED" "CLINIC_STAFF" "$CI_STAFF_ID" "$CLINIC_AUDIT_ACTOR_ID"
echo "New staff account persisted in PostgreSQL with an attributed audit event."

# The application DB role may append audit records, but ordinary UPDATE and
# DELETE operations must be rejected by the database trigger.
audit_row_id=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -tAc "SELECT id FROM clinic_audit_events WHERE action='STAFF_ACCOUNT_CREATED' AND target_id=$CI_STAFF_ID;" | tr -d '[:space:]')
test -n "$audit_row_id"
if docker compose exec -T postgres psql -v ON_ERROR_STOP=1 \
    -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -c "UPDATE clinic_audit_events SET outcome='FAILED' WHERE id=$audit_row_id;" >/dev/null 2>&1; then
  echo "Audit event was unexpectedly updateable"; exit 1
fi
if docker compose exec -T postgres psql -v ON_ERROR_STOP=1 \
    -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -c "DELETE FROM clinic_audit_events WHERE id=$audit_row_id;" >/dev/null 2>&1; then
  echo "Audit event was unexpectedly deletable"; exit 1
fi
assert_clinic_audit_event "STAFF_ACCOUNT_CREATED" "CLINIC_STAFF" "$CI_STAFF_ID" "$CLINIC_AUDIT_ACTOR_ID"
echo "Database audit mutation protection verified."

staff_auth_payload=$(printf '{"username":"%s","password":"%s"}' "$CI_STAFF_USERNAME" "$CI_STAFF_PASSWORD")
staff_auth_response=$(curl --silent --show-error -H "Content-Type: application/json" --data "$staff_auth_payload" \
  "$base_url/client/clinic/staff/authenticate")
staff_auth_api_status=$(printf '%s' "$staff_auth_response" | python3 -c 'import json,sys; print(json.load(sys.stdin)["role"])')
echo "Direct staff authentication API returned role $staff_auth_api_status."
test "$staff_auth_api_status" = "CLINIC_STAFF"

printf '%s' "$clinic_staff_json" | grep -Fq "$CI_STAFF_USERNAME"
echo "Staff account is present in the backend account list."

login_web_user "$client_url/clinic/login" "$staff_cookie_jar" "$CI_STAFF_USERNAME" "$CI_STAFF_PASSWORD"
echo "New staff account login verified."
staff_admin_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -b "$staff_cookie_jar" "$client_url/clinic/admin/staff")
echo "Ordinary clinic staff administration-route status: $staff_admin_status."
test "$staff_admin_status" = "403"

clinic_admin_page=$(curl --fail --silent --show-error -b "$clinic_cookie_jar" "$client_url/clinic/admin/staff")
CLINIC_ADMIN_CSRF_TOKEN=$(printf '%s' "$clinic_admin_page" | csrf_token_from_html)
echo "Administrator CSRF token refreshed before the account-disable action."

disable_staff_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -b "$clinic_cookie_jar" -c "$clinic_cookie_jar" \
  --data-urlencode "_csrf=$CLINIC_ADMIN_CSRF_TOKEN" \
  --data-urlencode "enabled=false" \
  "$client_url/clinic/admin/staff/$CI_STAFF_ID/enabled")
echo "Staff account disable endpoint returned HTTP $disable_staff_status."
test "$disable_staff_status" = "302"
assert_clinic_audit_event "STAFF_ACCOUNT_DISABLED" "CLINIC_STAFF" "$CI_STAFF_ID" "$CLINIC_AUDIT_ACTOR_ID"

existing_staff_redirect=$(curl --silent --output /dev/null --write-out '%{redirect_url}' \
  -b "$staff_cookie_jar" "$client_url/clinic/dashboard")
[[ "$existing_staff_redirect" == */clinic/login?expired ]] || {
  echo "Disabled staff session was not expired: $existing_staff_redirect"
  exit 1
}
echo "Disabling a staff account revoked its existing browser session."

disabled_login_page=$(curl --fail --silent --show-error -c "$disabled_staff_cookie_jar" "$client_url/clinic/login")
DISABLED_STAFF_CSRF_TOKEN=$(printf '%s' "$disabled_login_page" | csrf_token_from_html)
disabled_staff_headers=$(mktemp)
disabled_staff_login_status=$(curl --silent --show-error --output /dev/null --write-out '%{http_code}' \
  -D "$disabled_staff_headers" \
  -b "$disabled_staff_cookie_jar" -c "$disabled_staff_cookie_jar" \
  --data-urlencode "username=$CI_STAFF_USERNAME" \
  --data-urlencode "password=$CI_STAFF_PASSWORD" \
  --data-urlencode "_csrf=$DISABLED_STAFF_CSRF_TOKEN" \
  "$client_url/clinic/login")
disabled_staff_redirect=$(awk 'tolower($1)=="location:" {sub(/\r$/, "", $2); value=$2} END {print value}' "$disabled_staff_headers")
rm -f "$disabled_staff_headers"
test "$disabled_staff_login_status" = "302"
[[ "$disabled_staff_redirect" == */clinic/login?error ]]

clinic_admin_page=$(curl --fail --silent --show-error -b "$clinic_cookie_jar" "$client_url/clinic/admin/staff")
CLINIC_ADMIN_CSRF_TOKEN=$(printf '%s' "$clinic_admin_page" | csrf_token_from_html)
enable_staff_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -b "$clinic_cookie_jar" -c "$clinic_cookie_jar" \
  --data-urlencode "_csrf=$CLINIC_ADMIN_CSRF_TOKEN" \
  --data-urlencode "enabled=true" \
  "$client_url/clinic/admin/staff/$CI_STAFF_ID/enabled")
test "$enable_staff_status" = "302"
assert_clinic_audit_event "STAFF_ACCOUNT_ENABLED" "CLINIC_STAFF" "$CI_STAFF_ID" "$CLINIC_AUDIT_ACTOR_ID"
login_web_user "$client_url/clinic/login" "$disabled_staff_cookie_jar" "$CI_STAFF_USERNAME" "$CI_STAFF_PASSWORD"
echo "Bootstrap admin, individual staff accounts, role restrictions and account enable/disable are verified."


assert_task() {
  local process_id="$1"
  local task_key="$2"
  local tasks
  tasks=$(curl --fail --silent --show-error --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" "$base_url/engine-rest/task?processInstanceId=$process_id")
  printf '%s' "$tasks" | python3 -c 'import json,sys; key=sys.argv[1]; tasks=json.load(sys.stdin); assert any(t.get("taskDefinitionKey")==key for t in tasks), "Expected active task: "+key' "$task_key"
}

post_json() {
  local path="$1"
  local payload="$2"
  curl --fail --silent --show-error -H "Content-Type: application/json" --data "$payload" "$base_url$path" >/dev/null
}

assert_treatment_status() {
  local expected="$1"
  local treatment
  treatment=$(curl --fail --silent --show-error "$base_url/client/treatments/$TREATMENT_ID?userId=$USER_ID")
  printf '%s' "$treatment" | python3 -c 'import json,sys; expected=sys.argv[1]; actual=json.load(sys.stdin).get("status"); assert actual==expected, f"Expected status {expected}, got {actual}"' "$expected"
}

assert_patient_ownership() {
  local wrong_read_status wrong_response_status
  wrong_read_status=$(curl --silent --output /dev/null --write-out '%{http_code}' "$base_url/client/treatments/$TREATMENT_ID?userId=0")
  test "$wrong_read_status" = "404"

  wrong_response_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
    -H "Content-Type: application/json" \
    --data '{"userId":0,"accepted":true}' \
    "$base_url/client/treatments/$TREATMENT_ID/patient-response")
  test "$wrong_response_status" = "404"
  assert_treatment_status "AWAITING_PATIENT_RESPONSE"
}

get_runtime_variable() {
  local process_id="$1"
  local variable_name="$2"
  local variables
  variables=$(curl --fail --silent --show-error --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" "$base_url/engine-rest/variable-instance?processInstanceId=$process_id&variableName=$variable_name")
  printf '%s' "$variables" | python3 -c 'import json,sys; values=json.load(sys.stdin); assert values, "Missing runtime variable: "+sys.argv[1]; print(values[0]["value"])' "$variable_name"
}

assert_runtime_variable() {
  local process_id="$1"
  local variable_name="$2"
  local expected="$3"
  local variables
  variables=$(curl --fail --silent --show-error --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" "$base_url/engine-rest/variable-instance?processInstanceId=$process_id&variableName=$variable_name")
  printf '%s' "$variables" | python3 -c 'import json,sys; expected=sys.argv[2].lower()=="true"; values=json.load(sys.stdin); assert any(v.get("value") is expected for v in values), f"Variable {sys.argv[1]} did not equal {expected}"' "$variable_name" "$expected"
}

assert_history_variable() {
  local process_id="$1"
  local variable_name="$2"
  local expected="$3"
  local variables
  variables=$(curl --fail --silent --show-error --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" "$base_url/engine-rest/history/variable-instance?processInstanceId=$process_id&variableName=$variable_name")
  printf '%s' "$variables" | python3 -c 'import json,sys; expected=sys.argv[2].lower()=="true"; values=json.load(sys.stdin); assert any(v.get("value") is expected for v in values), f"Historic variable {sys.argv[1]} did not equal {expected}"' "$variable_name" "$expected"
}

assert_process_finished() {
  local process_id="$1"
  local history
  history=$(curl --fail --silent --show-error --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" "$base_url/engine-rest/history/process-instance?processInstanceId=$process_id")
  printf '%s' "$history" | python3 -c 'import json,sys; items=json.load(sys.stdin); assert any(item.get("endTime") for item in items), "Expected process to be finished"'
}

create_request() {
  local label="$1"
  local appointment_offset="${2:-+2 days}"
  local treatment_type="${3:-Routine Check Up / Consultancy}"
  local request_datetime request_date request_time
  request_datetime=$(date -u -d "$appointment_offset" '+%F %H:%M')
  request_date="${request_datetime% *}"
  request_time="${request_datetime#* }"
  local email="ci-$label-$(date +%s%N)-$RANDOM@example.invalid"
  local user_payload registration user_id login patient_process_id treatment_payload response

  user_payload=$(printf '{"email":"%s","userName":"CI %s","password":"ci-only","phoneNumber":"0000000000"}' "$email" "$label")
  registration=$(curl --fail --silent --show-error -H "Content-Type: application/json" --data "$user_payload" "$base_url/client/register")
  user_id=$(printf '%s' "$registration" | python3 -c 'import json,sys; data=json.load(sys.stdin); assert "password" not in data, "Registration response leaked password"; print(data["id"])')
  stored_password=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "SELECT password FROM users WHERE id=$user_id" | tr -d '[:space:]')
  case "$stored_password" in
    '$2a$'*|'$2b$'*|'$2y$'*) ;;
    *) echo "Password was not stored as a BCrypt hash"; exit 1 ;;
  esac

  login=$(curl --fail --silent --show-error -H "Content-Type: application/json" --data "$user_payload" "$base_url/client/login")
  patient_process_id=$(printf '%s' "$login" | python3 -c 'import json,sys; data=json.load(sys.stdin); assert "password" not in data["data"], "Login response leaked password"; print(data["processInstanceId"])')

  invalid_payload=$(printf '{"email":"%s","password":"wrong-password"}' "$email")
  invalid_status=$(curl --silent --output /dev/null --write-out '%{http_code}' -H "Content-Type: application/json" --data "$invalid_payload" "$base_url/client/login")
  test "$invalid_status" = "401"
  assert_task "$patient_process_id" "treatment_request"

  treatment_payload=$(printf '{"userId":%s,"type":"%s","date":"%sT00:00:00.000Z","time":"%s:00","notes":"CI workflow test"}' "$user_id" "$treatment_type" "$request_date" "$request_time")
  response=$(curl --fail --silent --show-error -H "Content-Type: application/json" --data "$treatment_payload" "$base_url/client/request-treatment")

  PATIENT_EMAIL="$email"
  USER_ID="$user_id"
  TREATMENT_ID=$(printf '%s' "$response" | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["id"])')
  CLINIC_PROCESS_ID=$(printf '%s' "$response" | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["processInstanceId"])')
  PATIENT_PROCESS_ID=$(printf '%s' "$response" | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["patientProcessInstanceId"])')

  test -n "$TREATMENT_ID"
  test -n "$CLINIC_PROCESS_ID"
  test -n "$PATIENT_PROCESS_ID"
  echo "Created $label treatment $TREATMENT_ID."
}

# Scenario 1: clinic confirms the requested appointment and the patient accepts.
create_request "confirmed-accepted"

# A newly authenticated browser session must be able to recover persisted treatment requests.
login_web_user "$client_url/login" "$patient_cookie_jar" "$PATIENT_EMAIL" "ci-only"

patient_dashboard=$(curl --fail --silent --show-error -b "$patient_cookie_jar" "$client_url/dashboard")
PATIENT_CSRF_TOKEN=$(printf '%s' "$patient_dashboard" | csrf_token_from_html)
patient_role_clinic_page_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -b "$patient_cookie_jar" "$client_url/clinic/dashboard")
test "$patient_role_clinic_page_status" = "403"
printf '%s' "$patient_dashboard" | grep -Fq "My treatment requests"
printf '%s' "$patient_dashboard" | grep -Fq "/treatments/$TREATMENT_ID"

restore_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -b "$patient_cookie_jar" "$client_url/treatments/$TREATMENT_ID")
test "$restore_status" = "302"
patient_status_page=$(curl --fail --silent --show-error -b "$patient_cookie_jar" "$client_url/treatmentStatus")
printf '%s' "$patient_status_page" | grep -Fq "awaiting clinic review"

patient_logout_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -b "$patient_cookie_jar" -c "$patient_cookie_jar" \
  --data-urlencode "_csrf=$PATIENT_CSRF_TOKEN" "$client_url/logout")
test "$patient_logout_status" = "302"
patient_after_logout_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -b "$patient_cookie_jar" "$client_url/dashboard")
test "$patient_after_logout_status" = "302"

login_web_user "$client_url/login" "$patient_cookie_jar" "$PATIENT_EMAIL" "ci-only"
patient_dashboard=$(curl --fail --silent --show-error -b "$patient_cookie_jar" "$client_url/dashboard")
printf '%s' "$patient_dashboard" | grep -Fq "/treatments/$TREATMENT_ID"
echo "Patient history, role isolation, CSRF protection and logout are verified."

clinic_dashboard=$(curl --fail --silent --show-error -b "$clinic_cookie_jar" "$client_url/clinic/dashboard")
printf '%s' "$clinic_dashboard" | grep -Fq "CI confirmed-accepted"
clinic_detail=$(curl --fail --silent --show-error -b "$clinic_cookie_jar" "$client_url/clinic/treatments/$TREATMENT_ID")
printf '%s' "$clinic_detail" | grep -Fq "Proceed with requested appointment"
assert_task "$CLINIC_PROCESS_ID" "Task_0ted7la"
clinic_review_status=$(curl --silent --output /dev/null --write-out '%{http_code}' -b "$clinic_cookie_jar" \
  --data-urlencode "_csrf=$CLINIC_CSRF_TOKEN" \
  --data-urlencode "approved=true" "$client_url/clinic/treatments/$TREATMENT_ID/review")
test "$clinic_review_status" = "302"
assert_treatment_status "AWAITING_CLINIC_DECISION"
assert_task "$CLINIC_PROCESS_ID" "Task_0lz8l9v"
clinic_detail=$(curl --fail --silent --show-error -b "$clinic_cookie_jar" "$client_url/clinic/treatments/$TREATMENT_ID")
printf '%s' "$clinic_detail" | grep -Fq "Confirm requested appointment"
clinic_decision_status=$(curl --silent --output /dev/null --write-out '%{http_code}' -b "$clinic_cookie_jar" \
  --data-urlencode "_csrf=$CLINIC_CSRF_TOKEN" \
  --data-urlencode "comments=CI clinic confirmation" "$client_url/clinic/treatments/$TREATMENT_ID/decision")
test "$clinic_decision_status" = "302"
assert_treatment_status "AWAITING_PATIENT_RESPONSE"
assert_runtime_variable "$PATIENT_PROCESS_ID" "confirmation" true
initial_duration=$(get_runtime_variable "$PATIENT_PROCESS_ID" "duration")
sleep 2
assert_patient_ownership
post_json "/client/treatments/$TREATMENT_ID/patient-response" "{\"userId\":$USER_ID,\"accepted\":true}"
assert_treatment_status "CONFIRMED"
updated_duration=$(get_runtime_variable "$PATIENT_PROCESS_ID" "duration")
test "$updated_duration" != "$initial_duration"
assert_runtime_variable "$PATIENT_PROCESS_ID" "accept" true
assert_runtime_variable "$CLINIC_PROCESS_ID" "decline" false
assert_clinic_audit_event "CLINIC_REQUEST_REVIEWED" "TREATMENT" "$TREATMENT_ID" "$CLINIC_AUDIT_ACTOR_ID"
assert_clinic_audit_event "CLINIC_APPOINTMENT_CONFIRMED" "TREATMENT" "$TREATMENT_ID" "$CLINIC_AUDIT_ACTOR_ID"
decision_notice=$(curl --fail --silent --show-error "$base_url/client/notifications?userId=$USER_ID")
printf '%s' "$decision_notice" | python3 -c 'import json,sys; v=json.load(sys.stdin); t=int(sys.argv[1]); assert sum(x["kind"]=="CLINIC_DECISION_AVAILABLE" and x["treatmentId"]==t and x["readAt"] is None for x in v)==1' "$TREATMENT_ID"
echo "Confirmed appointment acceptance correlated, audited, and patient-notified."

# Scenario 2: clinic proposes an alteration and the patient accepts it.
create_request "alteration-accepted"
clinic_detail=$(curl --fail --silent --show-error -b "$clinic_cookie_jar" "$client_url/clinic/treatments/$TREATMENT_ID")
printf '%s' "$clinic_detail" | grep -Fq "Propose an alternative"
assert_task "$CLINIC_PROCESS_ID" "Task_0ted7la"
clinic_review_status=$(curl --silent --output /dev/null --write-out '%{http_code}' -b "$clinic_cookie_jar" \
  --data-urlencode "_csrf=$CLINIC_CSRF_TOKEN" \
  --data-urlencode "approved=false" "$client_url/clinic/treatments/$TREATMENT_ID/review")
test "$clinic_review_status" = "302"
assert_task "$CLINIC_PROCESS_ID" "Task_161mlly"
clinic_detail=$(curl --fail --silent --show-error -b "$clinic_cookie_jar" "$client_url/clinic/treatments/$TREATMENT_ID")
printf '%s' "$clinic_detail" | grep -Fq "Proposed date"
clinic_decision_status=$(curl --silent --output /dev/null --write-out '%{http_code}' -b "$clinic_cookie_jar" \
  --data-urlencode "_csrf=$CLINIC_CSRF_TOKEN" \
  --data-urlencode "proposedDate=$proposed_date" \
  --data-urlencode "proposedTime=10:30" \
  --data-urlencode "comments=CI proposed alternative" \
  "$client_url/clinic/treatments/$TREATMENT_ID/decision")
test "$clinic_decision_status" = "302"
assert_task "$PATIENT_PROCESS_ID" "Task_PatientAlterationResponse"
assert_patient_ownership
post_json "/client/treatments/$TREATMENT_ID/patient-response" "{\"userId\":$USER_ID,\"accepted\":true}"
assert_treatment_status "CONFIRMED"
assert_runtime_variable "$PATIENT_PROCESS_ID" "accept" true
assert_runtime_variable "$CLINIC_PROCESS_ID" "decline" false
assert_clinic_audit_event "CLINIC_ALTERNATIVE_PROPOSED" "TREATMENT" "$TREATMENT_ID" "$CLINIC_AUDIT_ACTOR_ID"
echo "Alteration acceptance correlated in both processes with an attributed clinic audit event."

# Scenario 3: clinic proposes an alteration and the patient declines it.
create_request "alteration-declined"
assert_task "$CLINIC_PROCESS_ID" "Task_0ted7la"
post_json "/client/treatments/$TREATMENT_ID/clinic-review" '{"approved":false}'
assert_task "$CLINIC_PROCESS_ID" "Task_161mlly"
clinic_decision=$(printf '{"proposedDate":"%s","proposedTime":"11:00:00","comments":"CI proposed alternative"}' "$proposed_date")
post_json "/client/treatments/$TREATMENT_ID/clinic-decision" "$clinic_decision"
assert_task "$PATIENT_PROCESS_ID" "Task_PatientAlterationResponse"
assert_patient_ownership
post_json "/client/treatments/$TREATMENT_ID/patient-response" "{\"userId\":$USER_ID,\"accepted\":false}"
assert_treatment_status "CANCELED"
assert_history_variable "$CLINIC_PROCESS_ID" "decline" true
assert_process_finished "$CLINIC_PROCESS_ID"
assert_process_finished "$PATIENT_PROCESS_ID"
cancelled_invoice_count=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -tAc "SELECT COUNT(*) FROM clinic_invoices WHERE treatment_id=$TREATMENT_ID;" | tr -d '[:space:]')
test "$cancelled_invoice_count" = "0"
# A closed patient workflow must refuse a second decision and remain canceled.
repeated_rejection_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -H "Content-Type: application/json" \
  --data "{\"userId\":$USER_ID,\"accepted\":true}" \
  "$base_url/client/treatments/$TREATMENT_ID/patient-response")
test "$repeated_rejection_status" = "409"
assert_treatment_status "CANCELED"
echo "Alteration rejection closed both correlated processes, without invoicing or reopening a cancelled treatment."


# Scenario 4: a real non-routine treatment reaches the Kafka laboratory request
# through the existing BPMN special-treatment branch. Start its timer before the
# routine feedback case so the two appointment timers can run concurrently.
create_request "lab-special" "+3 minutes" "Teeth Whitening"
assert_task "$CLINIC_PROCESS_ID" "Task_0ted7la"
post_json "/client/treatments/$TREATMENT_ID/clinic-review" '{"approved":true}'
assert_task "$CLINIC_PROCESS_ID" "Task_0lz8l9v"
post_json "/client/treatments/$TREATMENT_ID/clinic-decision" '{"comments":"CI specialist workflow confirmation"}'
post_json "/client/treatments/$TREATMENT_ID/patient-response" "{\"userId\":$USER_ID,\"accepted\":true}"
assert_treatment_status "CONFIRMED"
LAB_TREATMENT_ID="$TREATMENT_ID"
LAB_USER_ID="$USER_ID"
LAB_CLINIC_PROCESS_ID="$CLINIC_PROCESS_ID"
lab_feedback_early=$(curl --fail --silent --show-error \
  "$base_url/client/treatments/$LAB_TREATMENT_ID/feedback-availability?userId=$LAB_USER_ID")
test "$lab_feedback_early" = "false"
echo "Specialist treatment accepted; feedback is unavailable before its BPMN timer."

# Scenario 5: a routine appointment reaches the patient feedback user task and persists feedback.
create_request "feedback" "+3 minutes"
assert_task "$CLINIC_PROCESS_ID" "Task_0ted7la"
post_json "/client/treatments/$TREATMENT_ID/clinic-review" '{"approved":true}'
assert_task "$CLINIC_PROCESS_ID" "Task_0lz8l9v"
post_json "/client/treatments/$TREATMENT_ID/clinic-decision" '{"comments":"CI feedback scenario confirmation"}'
post_json "/client/treatments/$TREATMENT_ID/patient-response" "{\"userId\":$USER_ID,\"accepted\":true}"
assert_treatment_status "CONFIRMED"
# An appointment scheduled three minutes ahead must not immediately grant feedback.
early_feedback=$(curl --fail --silent --show-error \
  "$base_url/client/treatments/$TREATMENT_ID/feedback-availability?userId=$USER_ID")
test "$early_feedback" = "false"

feedback_available=false
for attempt in $(seq 1 240); do
  availability=$(curl --fail --silent --show-error "$base_url/client/treatments/$TREATMENT_ID/feedback-availability?userId=$USER_ID")
  if [ "$availability" = "true" ]; then
    feedback_available=true
    break
  fi
  sleep 1
done
if [ "$feedback_available" != true ]; then
  echo "Patient feedback task did not become available."
  docker compose logs --no-color clinic-server clinic-client
  exit 1
fi

assert_runtime_variable "$PATIENT_PROCESS_ID" "feedbackRequested" true
assert_process_finished "$CLINIC_PROCESS_ID"
assert_history_variable "$CLINIC_PROCESS_ID" "routine" true
assert_history_variable "$CLINIC_PROCESS_ID" "special" false

wrong_availability_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  "$base_url/client/treatments/$TREATMENT_ID/feedback-availability?userId=999999")
test "$wrong_availability_status" = "404"

wrong_feedback_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -H "Content-Type: application/json" \
  --data "{\"userId\":999999,\"rating\":\"Excellent\",\"comments\":\"Wrong owner\"}" \
  "$base_url/client/treatments/$TREATMENT_ID/feedback")
test "$wrong_feedback_status" = "404"

post_json "/client/treatments/$TREATMENT_ID/feedback" \
  "{\"userId\":$USER_ID,\"rating\":\"Excellent\",\"comments\":\"CI feedback persistence test\"}"
assert_treatment_status "COMPLETED"

duplicate_feedback_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -H "Content-Type: application/json" \
  --data "{\"userId\":$USER_ID,\"rating\":\"Excellent\",\"comments\":\"Duplicate\"}" \
  "$base_url/client/treatments/$TREATMENT_ID/feedback")
test "$duplicate_feedback_status" = "409"

feedback_count=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -tAc "SELECT COUNT(*) FROM patient_feedback WHERE treatment_id=$TREATMENT_ID AND rating='Excellent';" | tr -d '[:space:]')
test "$feedback_count" = "1"
assert_process_finished "$PATIENT_PROCESS_ID"

# The demo checkout generates a draft only after the appointment's workflow
# reaches its checkout service task. Never treat this document as a payment.
checkout_json=$(curl --fail --silent --show-error \
  "$base_url/client/treatments/$TREATMENT_ID/invoice?userId=$USER_ID")
printf '%s' "$checkout_json" | python3 -c 'import json,decimal,sys; v=json.load(sys.stdin); D=decimal.Decimal; assert v["status"]=="DRAFT"; assert v["currency"]=="USD"; assert D(str(v["subtotal"]))==D("30.00"); assert D(str(v["discountRate"]))==D("0.1000"); assert D(str(v["discountAmount"]))==D("3.00"); assert D(str(v["total"]))==D("27.00"); assert v["treatmentId"]==int(sys.argv[1])' "$TREATMENT_ID"

draft_count=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -tAc "SELECT COUNT(*) FROM clinic_invoices WHERE treatment_id=$TREATMENT_ID;" | tr -d '[:space:]')
test "$draft_count" = "1"

other_patient_invoice_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  "$base_url/client/treatments/$TREATMENT_ID/invoice?userId=999999")
test "$other_patient_invoice_status" = "404"

login_web_user "$client_url/login" "$patient_cookie_jar" "$PATIENT_EMAIL" "ci-only"
patient_checkout_page=$(curl --fail --silent --show-error \
  -b "$patient_cookie_jar" "$client_url/treatments/$TREATMENT_ID/invoice")
printf '%s' "$patient_checkout_page" | grep -Fq "Demonstration only"
printf '%s' "$patient_checkout_page" | grep -Fq "27.00"
printf '%s' "$patient_checkout_page" | grep -Fq "No payment has been processed"
patient_checkout_history=$(curl --fail --silent --show-error -b "$patient_cookie_jar" "$client_url/dashboard")
printf '%s' "$patient_checkout_history" | grep -Fq "/treatments/$TREATMENT_ID/invoice"

notice_json=$(curl --fail --silent --show-error "$base_url/client/notifications?userId=$USER_ID")
notice_id=$(printf '%s' "$notice_json" | python3 -c 'import json,sys; v=json.load(sys.stdin); t=int(sys.argv[1]); hits=[x for x in v if x["kind"]=="FEEDBACK_AVAILABLE" and x["treatmentId"]==t]; assert len(hits)==1 and hits[0]["readAt"] is None; print(hits[0]["id"])' "$TREATMENT_ID")
other_owner_notice=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  --data "" "$base_url/client/notifications/$notice_id/read?userId=999999")
test "$other_owner_notice" = "404"
notice_page=$(curl --fail --silent --show-error -b "$patient_cookie_jar" "$client_url/notifications")
printf '%s' "$notice_page" | grep -Fq "Feedback is now available"
printf '%s' "$notice_page" | grep -Fq "Mark as read"
notice_csrf=$(printf '%s' "$notice_page" | csrf_token_from_html)
notice_read_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -b "$patient_cookie_jar" -c "$patient_cookie_jar" \
  --data-urlencode "_csrf=$notice_csrf" "$client_url/notifications/$notice_id/read")
test "$notice_read_status" = "302"
notice_read_count=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -tAc "SELECT COUNT(*) FROM patient_notifications WHERE id=$notice_id AND read_at IS NOT NULL AND patient_id=$USER_ID AND email_status='NOT_REQUESTED';" | tr -d '[:space:]')
test "$notice_read_count" = "1"
echo "Feedback, checkout, patient notification, read tracking and portal ownership verified."

# Assert durable order handling from the special-treatment BPMN path.
lab_completed=false
for attempt in $(seq 1 75); do
  lab_state=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -tAc "SELECT status FROM lab_orders WHERE treatment_id=$LAB_TREATMENT_ID;" | tr -d '[:space:]')
  if [ "$lab_state" = "LAB_WORKFLOW_COMPLETED" ]; then
    lab_completed=true
    break
  fi
  sleep 2
done
if [ "$lab_completed" != true ]; then
  echo "Specialist lab order did not complete its simulated BPMN workflow: $lab_state"
  docker compose logs --no-color clinic-server kafka
  exit 1
fi

lab_order_record=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -tAc "SELECT order_id, treatment_type, COALESCE(product_id, '<unspecified>'), status, published_at IS NOT NULL, completed_at IS NOT NULL FROM lab_orders WHERE treatment_id=$LAB_TREATMENT_ID;" | tr -d '\r')
printf '%s' "$lab_order_record" | python3 -c 'import sys; v=sys.stdin.read().strip().split("|"); assert len(v)==6 and v[1]=="Teeth Whitening" and v[2]=="<unspecified>" and v[3]=="LAB_WORKFLOW_COMPLETED" and v[4:]==["t","t"], v'
LAB_ORDER_ID=$(printf '%s' "$lab_order_record" | cut -d '|' -f1)
printf '%s' "$LAB_ORDER_ID" > /tmp/clinic-ci-lab-order-id
printf '%s' "$LAB_TREATMENT_ID" > /tmp/clinic-ci-lab-treatment-id

lab_order_count=$(docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -tAc "SELECT COUNT(*) FROM lab_orders WHERE treatment_id=$LAB_TREATMENT_ID;" | tr -d '[:space:]')
test "$lab_order_count" = "1"

lab_history=$(curl --fail --silent --show-error --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" \
  "$base_url/engine-rest/history/variable-instance?processDefinitionKey=lab_process&variableName=orderId")
printf '%s' "$lab_history" | python3 -c 'import json,sys; items=json.load(sys.stdin); expected=sys.argv[1]; assert sum(x.get("value")==expected for x in items)==1, "Expected exactly one started lab process"' "$LAB_ORDER_ID"

# A lab request must not be interpreted as a cancellation and return a confirmed
# appointment to the clinic-review task, which requires an ACTIVE treatment.
assert_process_finished "$LAB_CLINIC_PROCESS_ID"
lab_review_count=$(curl --fail --silent --show-error --user "$CAMUNDA_USER:$CAMUNDA_PASSWORD" \
  "$base_url/engine-rest/task?processInstanceId=$LAB_CLINIC_PROCESS_ID&taskDefinitionKey=Task_0ted7la" | \
  python3 -c 'import json,sys; print(len(json.load(sys.stdin)))')
test "$lab_review_count" = "0"
# Treatment.status is persisted as a JPA enum ordinal in this schema; verify
# the symbolic domain state through the API instead of comparing SQL to its name.
lab_treatment_json=$(curl --fail --silent --show-error \
  "$base_url/client/treatments/$LAB_TREATMENT_ID?userId=$LAB_USER_ID")
printf '%s' "$lab_treatment_json" | python3 -c 'import json,sys; assert json.load(sys.stdin)["status"]=="CONFIRMED"'
echo "Special-treatment clinic workflow terminated without an impossible second review or cancellation."
echo "Specialist BPMN order persisted once, dispatched via Kafka and completed in the laboratory process without claiming a physical shipment."



clinic_dashboard_page=$(curl --fail --silent --show-error -b "$clinic_cookie_jar" "$client_url/clinic/dashboard")
CLINIC_CSRF_TOKEN=$(printf '%s' "$clinic_dashboard_page" | csrf_token_from_html)
clinic_logout_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -b "$clinic_cookie_jar" -c "$clinic_cookie_jar" \
  --data-urlencode "_csrf=$CLINIC_CSRF_TOKEN" "$client_url/clinic/logout")
test "$clinic_logout_status" = "302"
clinic_after_logout_status=$(curl --silent --output /dev/null --write-out '%{http_code}' \
  -b "$clinic_cookie_jar" "$client_url/clinic/dashboard")
test "$clinic_after_logout_status" = "302"
echo "Clinic logout invalidated the staff session."
