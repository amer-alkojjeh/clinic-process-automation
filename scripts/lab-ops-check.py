#!/usr/bin/env python3
"""One-shot lab operations check. No alerts are sent without --send.

This command generates a fresh read-only aggregate report and passes a
privacy-filtered temporary snapshot to the optional webhook alert dispatcher.
A scheduler may invoke it repeatedly, but scheduling is never installed or
activated by the application itself.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


SCRIPTS = Path(__file__).resolve().parent
PROJECT = SCRIPTS.parent
STATE_NAMES = ("QUEUED", "PUBLISHED", "PROCESSING", "LAB_WORKFLOW_COMPLETED")
AGE_NAMES = ("QUEUED", "PUBLISHED", "PROCESSING")


class CheckError(Exception):
    pass


def invoke(command):
    try:
        return subprocess.run(command, cwd=PROJECT, capture_output=True,
                              text=True, timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CheckError("Required operations command failed to execute") from exc


def aggregate_report(output):
    """Allowlist the aggregate fields; never pass arbitrary data to alerts."""
    try:
        data = json.loads(output)
        filtered = {
            "generated_at_utc": data["generated_at_utc"],
            "status": data["status"],
            "warnings": data["warnings"],
            "states": {name: data["states"][name] for name in STATE_NAMES},
            "oldest_age_seconds": {
                name: data["oldest_age_seconds"][name] for name in AGE_NAMES
            },
            "kafka": {
                "dead_letter_end_offset_sum": data["kafka"]["dead_letter_end_offset_sum"],
                "lab_consumer_lag": data["kafka"]["lab_consumer_lag"],
            },
        }
        if filtered["status"] not in ("ok", "warning"):
            raise ValueError("Invalid report status")
        if not isinstance(filtered["warnings"], list):
            raise ValueError("Invalid report warning list")
    except (ValueError, TypeError, KeyError) as exc:
        raise CheckError("Operations report returned unexpected aggregate JSON") from exc
    return filtered


def run_check(args):
    command = [sys.executable, str(SCRIPTS / "lab-operations-report.py"),
               "--queued-age", str(args.queued_age),
               "--published-age", str(args.published_age),
               "--processing-age", str(args.processing_age),
               "--max-lag", str(args.max_lag)]
    report_run = invoke(command)
    if report_run.returncode != 0:
        raise CheckError("Could not collect a fresh laboratory operations report")
    report = aggregate_report(report_run.stdout)

    with tempfile.TemporaryDirectory(prefix="clinic-lab-ops-") as temp_dir:
        snapshot_path = Path(temp_dir) / "snapshot.json"
        fd = os.open(snapshot_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(report, handle, sort_keys=True)
            handle.write("\n")

        dispatch_command = [
            sys.executable, str(SCRIPTS / "lab-alert-dispatch.py"),
            "--snapshot", str(snapshot_path),
            "--state-file", str(args.state_file),
        ]
        if args.send:
            dispatch_command.append("--send")
        dispatch_run = invoke(dispatch_command)
        if dispatch_run.returncode != 0:
            raise CheckError("Alert evaluation or explicitly requested delivery failed")
        try:
            dispatch = json.loads(dispatch_run.stdout)
            if (dispatch["mode"] != ("sent" if args.send else "dry_run")
                    or not isinstance(dispatch["events"], list)):
                raise ValueError("Unexpected alert dispatcher response")
        except (ValueError, KeyError, TypeError) as exc:
            raise CheckError("Alert dispatcher returned invalid JSON") from exc

    return {"report": report, "alerts": dispatch}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-file", required=True,
                        help="Persistent alert state path outside the repository")
    parser.add_argument("--queued-age", type=int, default=300)
    parser.add_argument("--published-age", type=int, default=600)
    parser.add_argument("--processing-age", type=int, default=600)
    parser.add_argument("--max-lag", type=int, default=0)
    parser.add_argument("--send", action="store_true",
                        help="Explicitly opt in to HTTPS webhook delivery and persistent alert state")
    args = parser.parse_args(argv)
    if min(args.queued_age, args.published_age, args.processing_age, args.max_lag) < 0:
        parser.error("Thresholds must be nonnegative")
    try:
        result = run_check(args)
    except (CheckError, OSError) as exc:
        print("Laboratory operations check failed: " + str(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
