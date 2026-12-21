# Laboratory queue monitoring — operator runbook

## Scope and safeguards

This document covers the Docker Compose **development** stack. It does not configure
a production monitoring service, a real laboratory vendor, or a clinical escalation
policy. The commands report aggregate state, not patient identities. The default
mode **does not** send webhook requests and does not change alert state.

Only an operator may enable webhook delivery by supplying --send and a valid
CLINIC_LAB_ALERT_WEBHOOK_URL environment value. No URL or secret is committed.

## Manual single-command check

Start the Docker Compose stack as described in README.md, then from the repository root:

    set -a
    . ./.env
    set +a
    mkdir -p "$HOME/.local/state/clinic-lab"
    chmod 700 "$HOME/.local/state/clinic-lab"
    python3 scripts/lab-ops-check.py \
      --state-file "$HOME/.local/state/clinic-lab/alerts.json"

This checks the database, reads Kafka consumer lag and DLT offsets, and previews
warning and recovery transitions using the stored state (if present). It emits
one JSON response containing "report" and "alerts". Preview never writes state.

Optional thresholds in seconds: --queued-age 300, --published-age 600,
--processing-age 600. Use --max-lag 0 to warn about outstanding consumer lag.
Tune these to business expectations rather than treating defaults as clinical SLAs.

## Enabling delivery deliberately

Provision a generic HTTPS webhook **that accepts the JSON structure specified
in README.md** and ensure its service access tokens are stored in an operator
secret manager or a 0600 permissions-restricted environment file outside the
repository. Set CLINIC_LAB_ALERT_WEBHOOK_URL and optionally
CLINIC_LAB_ALERT_WEBHOOK_TOKEN in the process environment. Only then run:

    python3 scripts/lab-ops-check.py \
      --state-file "$HOME/.local/state/clinic-lab/alerts.json" \
      --send

The dispatcher records a local state file after successful delivery (or a clean
no-event check), so subsequent checks send only new transitions. A failed
webhook leaves the previous state unchanged. A crash between successful delivery
and writing state can resend the same transition; downstream systems should
handle duplicate notifications.

**Never** store webhook secrets in Git, CI logs, command-line flags, or the
generated JSON report. Production use requires external secret rotation,
observability of delivery failures and an incident response owner.

## Scheduling

Use a scheduler appropriate to the deployment host (systemd timer, cron or an
enterprise task scheduler). Schedule the *single-check* command rather than
implementing an unattended polling loop inside the clinic services. The job
requires access to the Docker Compose project, exported POSTGRES_USER and
POSTGRES_DB, and a persistent writable alert state directory. Avoid overlapping
runs (the dispatcher will refuse concurrent state mutation). A five-minute
interval is an illustrative operations setting, not a medical response SLA.

The scheduler must explicitly supply --send to activate delivery. Test the
default dry run first, then test against an operator-controlled webhook. Do not
point a scheduler at CI's disposable Docker environment, and do not give
patient-facing web traffic access to Docker or the alert state directory.

## Incidents

If "stale_queued" fires, verify Kafka broker health, publisher logs and
the database QUEUED count. If "stale_published" fires, inspect the lab
consumer group and database order progression. If "stale_processing" fires,
inspect Camunda history and do not automatically replay uncertain work.
If "kafka_consumer_lag" fires, inspect consumer status and Kafka offsets.
If Kafka metrics are unavailable, treat them as unavailable rather than zero.

If "new_dead_letter_records" fires, inspect the DLT without automatically
republishing. Use the reviewed DLT replay script only for an eligible matching
persisted order, with a specific source partition and offset and a human
decision. The DLT end offset measures historical records, not the unresolved
case count; replay and quarantine may increase it.

For successful service recovery, verify the read-only report, order status and
Camunda history. Database and Kafka recoverability do not demonstrate physical
lab fulfillment. For real deployments, document on-call ownership, notification
channels, escalation, audit retention and privacy procedures before activation.
