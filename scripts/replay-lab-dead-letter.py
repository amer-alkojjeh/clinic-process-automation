#!/usr/bin/env python3
"""Explicitly review and optionally replay one quarantined lab event from Docker Compose."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid


class ReplayError(Exception):
    pass


def parse_event(raw):
    try:
        event = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ReplayError("Corrected event is not valid JSON") from exc
    if not isinstance(event, dict) or set(event) != {"orderId", "treatmentId", "treatmentType"}:
        raise ReplayError("Corrected event must contain exactly orderId, treatmentId and treatmentType")
    order_id = event["orderId"]
    if not isinstance(order_id, str):
        raise ReplayError("orderId must be a UUID string")
    try:
        if str(uuid.UUID(order_id)) != order_id:
            raise ValueError("Noncanonical UUID")
    except (ValueError, AttributeError) as exc:
        raise ReplayError("orderId must be a canonical UUID") from exc
    if type(event["treatmentId"]) is not int or event["treatmentId"] <= 0:
        raise ReplayError("treatmentId must be a positive integer")
    if not isinstance(event["treatmentType"], str) or not event["treatmentType"].strip():
        raise ReplayError("treatmentType must be nonblank")
    return event


def command(args, *, input_text=None, timeout=50):
    try:
        return subprocess.run(args, input=input_text, text=True, capture_output=True,
                              timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ReplayError("Required Docker/Kafka command did not complete") from exc


def read_source(partition, offset):
    result = command([
        "docker", "compose", "exec", "-T", "kafka",
        "/opt/bitnami/kafka/bin/kafka-console-consumer.sh",
        "--bootstrap-server", "kafka:9092", "--topic", "order-topic.DLT",
        "--partition", str(partition), "--offset", str(offset),
        "--max-messages", "1", "--timeout-ms", "20000",
    ], timeout=45)
    records = result.stdout.splitlines()
    if not records or not records[0]:
        raise ReplayError("No dead-letter record found at the requested partition and offset")
    return records[0]


def validate_source(source, corrected, allow_uncorrelated):
    try:
        original = json.loads(source)
    except json.JSONDecodeError:
        original = None
    if not isinstance(original, dict):
        if not allow_uncorrelated:
            raise ReplayError("Source DLT record is unparseable; manual correlation override required")
        return
    for field in ("orderId", "treatmentId"):
        if field in original and original[field] != corrected[field]:
            raise ReplayError("Source DLT " + field + " contradicts corrected event")
    if not {"orderId", "treatmentId"}.issubset(original) and not allow_uncorrelated:
        raise ReplayError("Source DLT record lacks correlation fields; manual override required")


def read_persisted_order(order_id):
    user, database = os.environ.get("POSTGRES_USER"), os.environ.get("POSTGRES_DB")
    if not user or not database:
        raise ReplayError("Export POSTGRES_USER and POSTGRES_DB from .env")
    # parse_event guarantees a canonical UUID before this SQL interpolation.
    sql = ("SELECT row_to_json(matched) FROM "
           "(SELECT treatment_id, treatment_type, status FROM lab_orders "
           "WHERE order_id = '" + order_id + "') AS matched;")
    result = command([
        "docker", "compose", "exec", "-T", "postgres", "psql",
        "-v", "ON_ERROR_STOP=1", "-U", user, "-d", database,
        "-tA", "-c", sql
    ])
    if result.returncode != 0:
        raise ReplayError("Could not read the persisted laboratory order")
    if not result.stdout.strip():
        raise ReplayError("No persisted laboratory order matches this event")
    try:
        return json.loads(result.stdout.strip())
    except json.JSONDecodeError as exc:
        raise ReplayError("Unexpected database response for laboratory order") from exc


def validate_order(order, event):
    if (order["treatment_id"] != event["treatmentId"]
            or order["treatment_type"] != event["treatmentType"]):
        raise ReplayError("Corrected event does not match persisted treatment ID and type")
    if order["status"] not in ("QUEUED", "PUBLISHED"):
        raise ReplayError("Cannot replay lab order in state " + str(order["status"]))


def publish_event(event):
    payload = json.dumps(event, separators=(",", ":"), ensure_ascii=False)
    result = command([
        "docker", "compose", "exec", "-T", "kafka",
        "/opt/bitnami/kafka/bin/kafka-console-producer.sh",
        "--bootstrap-server", "kafka:9092", "--topic", "order-topic",
        "--property", "parse.key=true", "--property", "key.separator=:",
        "--producer-property", "acks=all",
    ], input_text=event["orderId"] + ":" + payload + "\n")
    if result.returncode != 0:
        raise ReplayError("Kafka replay producer failed; inspect broker and order state")


def append_audit(path, entry):
    entry = dict(entry, time=datetime.now(timezone.utc).isoformat(),
                 operator=os.environ.get("USER", "unknown"))
    try:
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            output.write(json.dumps(entry, sort_keys=True) + "\n")
            output.flush()
            os.fsync(output.fileno())
    except OSError as exc:
        raise ReplayError("Unable to append the operator replay audit log") from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", required=True, help="Reviewed/corrected JSON event file")
    parser.add_argument("--source-partition", required=True, type=int)
    parser.add_argument("--source-offset", required=True, type=int)
    parser.add_argument("--accept-unparseable-source", action="store_true")
    parser.add_argument("--publish", action="store_true", help="Send reviewed event; default is dry-run")
    parser.add_argument("--confirm-reviewed", action="store_true")
    parser.add_argument("--audit-log", help="External JSONL operator log for manual publication")
    args = parser.parse_args(argv)
    if args.source_partition < 0 or args.source_offset < 0:
        raise ReplayError("Source partition and offset must be nonnegative")
    if args.publish and (not args.confirm_reviewed or not args.audit_log):
        raise ReplayError("Publishing requires both --confirm-reviewed and --audit-log")
    try:
        event = parse_event(Path(args.event).read_text(encoding="utf-8"))
    except OSError as exc:
        raise ReplayError("Cannot read corrected event file") from exc
    source = read_source(args.source_partition, args.source_offset)
    validate_source(source, event, args.accept_unparseable_source)
    validate_order(read_persisted_order(event["orderId"]), event)
    canonical = json.dumps(event, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    audit = {
        "source_topic": "order-topic.DLT",
        "source_partition": args.source_partition,
        "source_offset": args.source_offset,
        "source_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "event_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        "order_id": event["orderId"],
    }
    if not args.publish:
        print("DRY RUN: source and persisted QUEUED/PUBLISHED order validated. Nothing published.")
        print("Order ID:", event["orderId"], "Source SHA-256:", audit["source_sha256"])
        return 0
    append_audit(args.audit_log, dict(audit, result="REQUESTED"))
    try:
        publish_event(event)
    except ReplayError:
        append_audit(args.audit_log, dict(audit, result="FAILED"))
        raise
    append_audit(args.audit_log, dict(audit, result="SUBMITTED"))
    print("Replay submitted for order", event["orderId"], "; verify consumer and database state.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ReplayError as exc:
        print("Replay rejected:", exc, file=sys.stderr)
        sys.exit(1)
