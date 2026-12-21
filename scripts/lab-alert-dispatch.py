#!/usr/bin/env python3
"""Compare lab operation snapshots and optionally POST aggregate alerts.

Dry-run by default; no state file writes or network calls without --send.
Use one scheduler instance and a persistent state file outside source control.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib import error, parse, request


class AlertError(Exception):
    pass


ALERT_CODE = re.compile(r"^[a-z][a-z0-9_]{0,79}$")


def utc_timestamp(value):
    try:
        timestamp = datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise AlertError("Invalid snapshot/state timestamp") from exc
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise AlertError("Snapshot/state timestamp must include a timezone")
    return timestamp.astimezone(timezone.utc)


def validate_warnings(codes):
    if not isinstance(codes, list) or any(
            not isinstance(code, str) or not ALERT_CODE.fullmatch(code)
            for code in codes):
        raise AlertError("Invalid aggregate warning identifiers")
    if len(codes) != len(set(codes)):
        raise AlertError("Duplicate warning identifiers")
    return sorted(codes)


def validate_offset(offset):
    if offset is not None and (type(offset) is not int or offset < 0):
        raise AlertError("Invalid Kafka dead-letter end offset")
    return offset


def read_snapshot(path, *, max_age_seconds=600, now=None):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        stamp = utc_timestamp(value["generated_at_utc"])
        warnings = validate_warnings(value["warnings"])
        offset = validate_offset(value["kafka"]["dead_letter_end_offset_sum"])
        if value["status"] not in ("ok", "warning"):
            raise AlertError("Invalid operations report status")
        if (value["status"] == "ok") != (not warnings):
            raise AlertError("Inconsistent operations report warning status")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise AlertError("Cannot read a valid aggregate lab snapshot") from exc
    now = now or datetime.now(timezone.utc)
    if stamp > now + timedelta(seconds=60):
        raise AlertError("Operations snapshot timestamp lies in the future")
    if now - stamp > timedelta(seconds=max_age_seconds):
        raise AlertError("Operations snapshot is stale; refusing to send old alerts")
    # Discard all other source fields to keep outbound messages aggregate-only.
    return {"generated_at_utc": stamp.isoformat(),
            "warnings": warnings, "dead_letter_offset": offset}


def read_state(path):
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise AlertError("Cannot read alert state file") from exc
    try:
        value = json.loads(raw)
        if value["schema_version"] != 1:
            raise AlertError("Unsupported alert state schema version")
        recorded_at = utc_timestamp(value["observed_at"])
        warnings = validate_warnings(value["warnings"])
        offset = validate_offset(value["dead_letter_offset"])
    except (ValueError, KeyError, TypeError) as exc:
        raise AlertError("Corrupt alert state file; manual review required") from exc
    return {"observed_at": recorded_at.isoformat(),
            "warnings": warnings, "dead_letter_offset": offset}


def compare(current, previous):
    last_warnings = set(previous["warnings"]) if previous else set()
    now_warnings = set(current["warnings"])
    events = []
    for code in sorted(now_warnings - last_warnings):
        events.append({"code": code, "transition": "firing", "severity": "warning"})
    for code in sorted(last_warnings - now_warnings):
        events.append({"code": code, "transition": "resolved", "severity": "info"})

    old_offset = previous["dead_letter_offset"] if previous else None
    new_offset = current["dead_letter_offset"]
    if old_offset is not None and new_offset is not None:
        if new_offset > old_offset:
            events.append({"code": "new_dead_letter_records",
                           "transition": "firing", "severity": "warning",
                           "observed_increase": new_offset - old_offset})
        elif new_offset < old_offset:
            events.append({"code": "dead_letter_offset_reset",
                           "transition": "firing", "severity": "warning"})
    # The first snapshot establishes a baseline for historical DLT activity.
    return events


def updated_state(current, previous):
    # Keep the most recent known DLT offset through temporary Kafka outages.
    offset = current["dead_letter_offset"]
    if offset is None and previous is not None:
        offset = previous["dead_letter_offset"]
    return {"schema_version": 1,
            "observed_at": current["generated_at_utc"],
            "warnings": current["warnings"],
            "dead_letter_offset": offset}


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def deliver(payload, url, token=None):
    parsed = parse.urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise AlertError("Alert webhook must be a valid HTTPS URL without embedded credentials")
    headers = {"Content-Type": "application/json",
               "User-Agent": "clinic-lab-operations/1"}
    if token:
        if "\n" in token or "\r" in token:
            raise AlertError("Invalid webhook bearer token")
        headers["Authorization"] = "Bearer " + token
    data = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    req = request.Request(url, data=data, headers=headers, method="POST")
    try:
        with request.build_opener(NoRedirect()).open(req, timeout=10) as response:
            if not (200 <= response.status < 300):
                raise AlertError("Webhook returned an unsuccessful HTTP status")
    except error.HTTPError as exc:
        raise AlertError("Webhook delivery rejected with HTTP " + str(exc.code)) from exc
    except (error.URLError, TimeoutError, OSError) as exc:
        raise AlertError("Webhook delivery failed") from exc


@contextmanager
def state_lock(path):
    lock_path = Path(str(path) + ".lock")
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError as exc:
        raise AlertError("Cannot open alert state lock") from exc
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise AlertError("Another alert dispatcher is already using this state file") from exc
        yield
    finally:
        os.close(fd)


def write_state(path, state):
    path = Path(path)
    name = None
    try:
        with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", prefix=".lab-alert-",
                dir=path.parent, delete=False) as handle:
            name = handle.name
            os.chmod(name, 0o600)
            json.dump(state, handle, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
        name = None
    except OSError as exc:
        raise AlertError("Cannot safely persist alert state") from exc
    finally:
        if name is not None:
            try:
                os.unlink(name)
            except OSError:
                pass


def execute(args):
    current = read_snapshot(args.snapshot, max_age_seconds=args.max_snapshot_age)
    if args.send:
        url = os.environ.get("CLINIC_LAB_ALERT_WEBHOOK_URL")
        if not url:
            raise AlertError("Set CLINIC_LAB_ALERT_WEBHOOK_URL to send alerts")
    else:
        url = None

    # Only an explicitly authorized send run may update the persistent state.
    @contextmanager
    def guard():
        if args.send:
            with state_lock(args.state_file):
                yield
        else:
            yield

    with guard():
        previous = read_state(args.state_file)
        if previous is not None and utc_timestamp(current["generated_at_utc"]) < utc_timestamp(previous["observed_at"]):
            raise AlertError("Snapshot is older than stored alert state")
        events = compare(current, previous)
        payload = {"schema_version": 1,
                   "source": "clinic-process-automation/laboratory",
                   "observed_at_utc": current["generated_at_utc"],
                   "events": events}
        if args.send:
            if events:
                deliver(payload, url, os.environ.get("CLINIC_LAB_ALERT_WEBHOOK_TOKEN"))
            # A failed delivery leaves the previous state unchanged so a later
            # invocation can retry; a crash after a successful delivery may
            # legitimately duplicate the same notification (at-least-once).
            write_state(args.state_file, updated_state(current, previous))
        return {"mode": "sent" if args.send else "dry_run",
                "event_count": len(events),
                "events": events,
                "state_written": args.send}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", required=True, help="Output of lab-operations-report.py")
    parser.add_argument("--state-file", required=True, help="Persistent state outside source control")
    parser.add_argument("--max-snapshot-age", type=int, default=600, help="Maximum snapshot age in seconds")
    parser.add_argument("--send", action="store_true", help="Explicitly deliver alert transitions via HTTPS")
    options = parser.parse_args(argv)
    if options.max_snapshot_age < 0:
        parser.error("--max-snapshot-age must be nonnegative")
    try:
        response = execute(options)
    except AlertError as exc:
        print("Lab alert dispatch rejected: " + str(exc), file=sys.stderr)
        return 1
    print(json.dumps(response, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
