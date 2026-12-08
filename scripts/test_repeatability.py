#!/usr/bin/env python3
"""QA-02: five fresh, owned, independently verified appointment executions.

Only the existing non-destructive test_runner.py system entrypoint is invoked.
Every repetition creates and removes its own disposable Docker application.
"""
import argparse
import json
from pathlib import Path
import re
import secrets
import sys
import xml.etree.ElementTree as ET

import test_env
import test_runner

REQUIRED_REPETITIONS = 5
TARGET = "test_appointment.py::test_confirmed_appointment_is_correlated_and_owned"
TEST_CLASS = "tests.system.scenarios.test_appointment"
TEST_NAME = "test_confirmed_appointment_is_correlated_and_owned"


class FitnessError(ValueError):
    pass


def junit_outcome(path):
    """Require one exact successful business test, not just pytest exit code zero."""
    if not path.is_file():
        raise FitnessError("Missing selected-case JUnit evidence")
    try:
        tree = ET.parse(path)
    except (OSError, ET.ParseError) as exc:
        raise FitnessError("Invalid JUnit evidence") from exc
    if tree.getroot().tag not in ("testsuite", "testsuites"):
        raise FitnessError("Unexpected JUnit root")
    cases = list(tree.getroot().iter("testcase"))
    if (len(cases) != 1 or cases[0].get("classname") != TEST_CLASS
            or cases[0].get("name") != TEST_NAME
            or any(cases[0].find(tag) is not None
                   for tag in ("error", "failure", "skipped"))):
        raise FitnessError("Business scenario was missing, skipped, failed or unexpected")
    return "PASSED"


def inspect_run(folder, exit_code, expected_daemon):
    """Check independent functional evidence AND absence of test-owned Docker state."""
    summary_file = folder / "summary.json"
    try:
        summary = json.loads(summary_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise FitnessError("Missing or invalid execution summary") from exc
    if (exit_code != 0 or summary.get("mode") != "system"
            or summary.get("system_test") != TARGET
            or summary.get("status") != "PASSED"
            or summary.get("cleanup") != "PASSED"):
        raise FitnessError("System scenario or owned cleanup did not succeed")
    steps = summary.get("steps", [])
    if not isinstance(steps, list) or not any(
            x.get("name") == "system-pytest" and x.get("status") == "PASSED"
            and x.get("exit_code") == 0 for x in steps if isinstance(x, dict)):
        raise FitnessError("Pytest step did not pass")
    junit_outcome(folder / "system-junit.xml")
    run_id = summary.get("sandbox_run_id", "")
    report_id = summary.get("run_id", "")
    if (not isinstance(run_id, str) or not re.fullmatch(r"[a-f0-9]{12}", run_id)
            or not isinstance(report_id, str)
            or not re.fullmatch(r"[a-f0-9]{16}", report_id)):
        raise FitnessError("Invalid sandbox or report identity")
    if test_env.run_dir(run_id).exists():
        raise FitnessError("Owned sandbox manifest persists after cleanup")
    if test_env.prerequisites() != expected_daemon:
        raise FitnessError("Docker context or daemon changed during the repetition")
    found = test_env.docker_objects({"project": test_env.PREFIX + run_id})
    if any(found.values()):
        raise FitnessError("Test-owned Docker resources remain after cleanup")
    return {"sandbox_run_id": run_id, "report_run_id": report_id,
            "result": "PASSED", "case": "AT-04",
            "junit": str((folder / "system-junit.xml").relative_to(test_runner.ROOT))}


def exercise(repetitions=REQUIRED_REPETITIONS, report_root=None):
    if not 1 <= repetitions <= REQUIRED_REPETITIONS:
        raise FitnessError("Repeatability accepts one to five runs; five are required for acceptance")
    report_root = report_root or (
        test_runner.ROOT / "tests" / "reports" / ("qa02-" + secrets.token_hex(8)))
    report_root.parent.mkdir(parents=True, exist_ok=True)
    report_root.mkdir(parents=False, exist_ok=False)
    outcome = {"schema_version": 1, "check_id": "QA-02", "required": REQUIRED_REPETITIONS,
               "requested": repetitions, "status": "FAILED", "iterations": [],
               "failure_type": None}
    previous_root = test_runner.REPORTS
    try:
        test_runner.REPORTS = report_root
        baseline = test_env.prerequisites()
        identities = set()
        for attempt in range(1, repetitions + 1):
            before = {p.name for p in report_root.iterdir() if p.is_dir()}
            code = test_runner.run_sandbox(system_test=TARGET)
            new = [p for p in report_root.iterdir()
                   if p.is_dir() and p.name not in before]
            if len(new) != 1:
                raise FitnessError("A repetition did not produce one isolated report")
            record = inspect_run(new[0], code, baseline)
            if (record["sandbox_run_id"] in identities
                    or record["report_run_id"] in identities):
                raise FitnessError("Sandbox or evidence identity reused")
            identities.add(record["sandbox_run_id"])
            identities.add(record["report_run_id"])
            record["iteration"] = attempt
            outcome["iterations"].append(record)
            print(f"QA-02 iteration {attempt}/{REQUIRED_REPETITIONS}: PASSED", flush=True)
        if repetitions == REQUIRED_REPETITIONS:
            outcome["status"] = "PASSED"
        else:
            outcome["status"] = "INCOMPLETE"
    except (test_env.SandboxError, test_runner.RunnerError,
            FitnessError, OSError, ValueError, KeyError) as exc:
        outcome["failure_type"] = type(exc).__name__
        print("QA-02 blocked: " + type(exc).__name__, file=sys.stderr)
    finally:
        test_runner.REPORTS = previous_root
        test_runner.private_write(
            report_root / "qa02-summary.json",
            json.dumps(outcome, indent=2, sort_keys=True) + "\n")
    return outcome


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, default=REQUIRED_REPETITIONS,
                        help="Five are mandatory for a passing QA-02 verdict")
    args = parser.parse_args(argv)
    try:
        outcome = exercise(repetitions=args.repetitions)
    except (FitnessError, OSError) as exc:
        print("QA-02 setup failed: " + type(exc).__name__, file=sys.stderr)
        return 2
    print(f"QA-02 repeatability: {outcome['status']} "
          f"({len(outcome['iterations'])}/{REQUIRED_REPETITIONS} clean passes)")
    return 0 if outcome["status"] == "PASSED" else 1


if __name__ == "__main__":
    sys.exit(main())
