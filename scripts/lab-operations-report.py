#!/usr/bin/env python3
"""Read-only, aggregate laboratory queue and Kafka diagnostics for Docker Compose.

No patient identities or event payloads are exported. This is a snapshot, not
a monitoring daemon, alert delivery system or proof of complete DLT remediation.
"""
import argparse
from datetime import datetime, timezone
import json
import os
import subprocess
import sys


class ReportError(Exception):
    pass


STATES = ("QUEUED", "PUBLISHED", "PROCESSING", "LAB_WORKFLOW_COMPLETED")
AGE_STATES = ("QUEUED", "PUBLISHED", "PROCESSING")


def command(args, *, timeout=40):
    try:
        return subprocess.run(args, text=True, capture_output=True,
                              timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ReportError("Required database/Kafka command unavailable") from exc


def database_snapshot():
    user, database = os.environ.get("POSTGRES_USER"), os.environ.get("POSTGRES_DB")
    if not user or not database:
        raise ReportError("Export POSTGRES_USER and POSTGRES_DB from .env")
    sql = """
    SELECT json_build_object(
      'states', json_build_object(
        'QUEUED', COUNT(*) FILTER (WHERE status='QUEUED'),
        'PUBLISHED', COUNT(*) FILTER (WHERE status='PUBLISHED'),
        'PROCESSING', COUNT(*) FILTER (WHERE status='PROCESSING'),
        'LAB_WORKFLOW_COMPLETED', COUNT(*) FILTER (WHERE status='LAB_WORKFLOW_COMPLETED')
      ),
      'oldest_age_seconds', json_build_object(
        'QUEUED', COALESCE(MAX(GREATEST(0, EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - created_at))))
                           FILTER (WHERE status='QUEUED'), 0),
        'PUBLISHED', COALESCE(MAX(GREATEST(0, EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - COALESCE(published_at, created_at)))))
                              FILTER (WHERE status='PUBLISHED'), 0),
        'PROCESSING', COALESCE(MAX(GREATEST(0, EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - COALESCE(published_at, created_at)))))
                               FILTER (WHERE status='PROCESSING'), 0)
      )
    ) FROM lab_orders;
    """
    result = command(["docker", "compose", "exec", "-T", "postgres",
                      "psql", "-v", "ON_ERROR_STOP=1", "-U", user,
                      "-d", database, "-tA", "-c", sql])
    if result.returncode != 0:
        raise ReportError("Could not read lab_orders aggregates from PostgreSQL")
    try:
        value = json.loads(result.stdout.strip())
        states, ages = value["states"], value["oldest_age_seconds"]
        for name in STATES:
            if type(states[name]) is not int or states[name] < 0:
                raise ValueError("Invalid database status count")
        for name in AGE_STATES:
            if not isinstance(ages[name], (int, float)) or ages[name] < 0:
                raise ValueError("Invalid queue age")
    except (ValueError, KeyError, TypeError) as exc:
        raise ReportError("Unexpected PostgreSQL aggregate result") from exc
    return {"states": {key: states[key] for key in STATES},
            "oldest_age_seconds": {key: float(ages[key]) for key in AGE_STATES}}


def parse_topic_offsets(output, topic):
    offsets = []
    for line in output.splitlines():
        bits = line.strip().split(":")
        if len(bits) == 3 and bits[0] == topic and bits[1].isdigit() and bits[2].isdigit():
            offsets.append(int(bits[2]))
    if not offsets:
        raise ReportError("Kafka topic offset information is unavailable")
    return sum(offsets)


def dead_letter_end_offset_sum():
    result = command(["docker", "compose", "exec", "-T", "kafka",
                      "/opt/bitnami/kafka/bin/kafka-get-offsets.sh",
                      "--bootstrap-server", "kafka:9092",
                      "--topic", "order-topic.DLT"])
    if result.returncode != 0:
        raise ReportError("Kafka dead-letter topic is unavailable")
    # End offsets are historical counters, not a count of unresolved DLT cases.
    return parse_topic_offsets(result.stdout, "order-topic.DLT")


def parse_lab_consumer_lag(output):
    lags = []
    for line in output.splitlines():
        columns = line.split()
        if len(columns) >= 6 and columns[:2] == ["lab", "order-topic"]:
            if not columns[5].isdigit():
                raise ReportError("Kafka consumer lag value is not available")
            lags.append(int(columns[5]))
    if not lags:
        raise ReportError("Lab Kafka consumer group is not initialized")
    return sum(lags)


def lab_consumer_lag():
    result = command(["docker", "compose", "exec", "-T", "kafka",
                      "/opt/bitnami/kafka/bin/kafka-consumer-groups.sh",
                      "--bootstrap-server", "kafka:9092",
                      "--describe", "--group", "lab"])
    if result.returncode != 0:
        raise ReportError("Lab Kafka consumer group cannot be inspected")
    return parse_lab_consumer_lag(result.stdout)


def classify(snapshot, limits):
    warnings = []
    ages = snapshot["oldest_age_seconds"]
    for state, threshold in (("QUEUED", limits.queued_age),
                             ("PUBLISHED", limits.published_age),
                             ("PROCESSING", limits.processing_age)):
        if ages[state] > threshold:
            warnings.append("stale_" + state.lower())
    lag = snapshot["kafka"]["lab_consumer_lag"]
    if lag is None:
        warnings.append("kafka_lag_unavailable")
    elif lag > limits.max_lag:
        warnings.append("kafka_consumer_lag")
    if snapshot["kafka"]["dead_letter_end_offset_sum"] is None:
        warnings.append("dead_letter_offset_unavailable")
    return warnings


def create_report(limits):
    report = database_snapshot()
    kafka = {"dead_letter_end_offset_sum": None, "lab_consumer_lag": None}
    for metric, func in (("dead_letter_end_offset_sum", dead_letter_end_offset_sum),
                         ("lab_consumer_lag", lab_consumer_lag)):
        try:
            kafka[metric] = func()
        except ReportError:
            pass
    report["kafka"] = kafka
    report["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    report["warnings"] = classify(report, limits)
    report["status"] = "warning" if report["warnings"] else "ok"
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queued-age", type=int, default=300,
                        help="Maximum oldest QUEUED age in seconds (default: 300)")
    parser.add_argument("--published-age", type=int, default=600,
                        help="Maximum oldest PUBLISHED age in seconds (default: 600)")
    parser.add_argument("--processing-age", type=int, default=600,
                        help="Maximum elapsed time from publish to now for PROCESSING (default: 600)")
    parser.add_argument("--max-lag", type=int, default=0,
                        help="Maximum consumer lag in records (default: 0)")
    parser.add_argument("--fail-on-warning", action="store_true",
                        help="Exit 2 if warnings are present; JSON is still emitted")
    args = parser.parse_args(argv)
    if min(args.queued_age, args.published_age, args.processing_age, args.max_lag) < 0:
        parser.error("Thresholds must be nonnegative")
    try:
        report = create_report(args)
    except ReportError as exc:
        print("Lab operations report unavailable: " + str(exc), file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 2 if args.fail_on_warning and report["warnings"] else 0


if __name__ == "__main__":
    sys.exit(main())
