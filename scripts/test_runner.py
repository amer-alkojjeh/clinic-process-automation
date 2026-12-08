#!/usr/bin/env python3
"""Unified local/CI test runner for current independent suites and sandbox smoke.

Stage 2 only: full Bash business workflows and destructive recovery tests are
NOT accepted by this runner until safely migrated into independent scenarios.
"""
import argparse
import base64
import contextlib
import datetime
import fnmatch
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import time
from urllib import error as urlerror
from urllib import request as urlrequest

import test_env

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "tests" / "reports"
UNIT_SUITES = ("server", "client", "python", "framework")
SAFE_RUN_ID = re.compile(r"[a-f0-9]{12}\Z")
JAVA_TARGET = re.compile(r"[A-Za-z0-9_.$#*?]+\Z")
PYTHON_TARGET = re.compile(r"test_[a-z0-9_]+\.py\Z")
DEFAULT_TIMEOUT = 180


class RunnerError(Exception):
    pass


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def redact(content, secrets_to_hide=()):
    for item in sorted(set(secrets_to_hide), key=len, reverse=True):
        if item:
            content = content.replace(item, "[REDACTED]")
    return content


def display_path(path):
    """Report a readable relative path; self-tests may use external temp dirs."""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def private_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(data)


def new_report(mode):
    REPORTS.mkdir(parents=True, exist_ok=True, mode=0o700)
    for _ in range(10):
        run_id = secrets.token_hex(8)
        folder = REPORTS / run_id
        try:
            folder.mkdir(mode=0o700)
            break
        except FileExistsError:
            continue
    else:
        raise RunnerError("Cannot create unique local report directory")
    result = {"mode": mode, "run_id": run_id, "started_utc": now(),
              "status": "RUNNING", "steps": []}
    store_result(folder, result)
    print(f"Test report: {display_path(folder)}", flush=True)
    return folder, result


def store_result(folder, result):
    private_write(folder / "summary.json", json.dumps(result, indent=2, sort_keys=True) + "\n")


def unit_command(suite, test=None):
    if suite not in UNIT_SUITES:
        raise RunnerError(f"Unknown unit suite: {suite}")
    if suite in ("server", "client"):
        if test is not None and not JAVA_TARGET.fullmatch(test):
            raise RunnerError("Java --test must be a class or Class#method name")
        cmd = ["mvn", "--batch-mode", "--no-transfer-progress", "-f",
               f"clinic-{suite}/pom.xml", "verify"]
        if test is not None:
            cmd.insert(-1, f"-Dtest={test}")
        return cmd

    folder, glob = ("scripts", "test_lab_*.py") if suite == "python" else (
        "tests/framework_tests", "test_*.py")
    pattern = glob
    if test is not None:
        if (not PYTHON_TARGET.fullmatch(test) or
                not fnmatch.fnmatch(test, glob) or
                not (ROOT / folder / test).is_file()):
            raise RunnerError(f"Unknown or unsafe {suite} test filename")
        pattern = test
    return [sys.executable, "-m", "unittest", "discover", "-s", folder,
            "-p", pattern, "-v"]


def run_command(label, command, report_dir, hidden=()):
    started = time.monotonic()
    log_path = report_dir / (label + ".log")
    print(f"Running {label}: {command[0]} ...", flush=True)
    try:
        completed = subprocess.run(command, cwd=ROOT, capture_output=True,
                                   text=True, errors="replace", check=False)
        returncode = completed.returncode
        combined = completed.stdout + ("\n" if completed.stdout and completed.stderr else "") + completed.stderr
    except OSError as exc:
        returncode = 127
        combined = f"Executable unavailable: {type(exc).__name__}: {exc}\n"

    combined = redact(combined, hidden)
    private_write(log_path, combined)
    # unittest returns success when it discovers zero tests. That is not a valid quality gate.
    if label.startswith("python-") and returncode == 0:
        results = re.findall(r"Ran (\d+) tests? in", combined)
        if not results or int(results[-1]) == 0:
            returncode = 2
            combined += "\nNo tests discovered: refusing a false success.\n"
            private_write(log_path, combined)
    elapsed = round(time.monotonic() - started, 2)
    if returncode:
        print(f"FAILED {label} (exit {returncode}); log: {display_path(log_path)}")
        print("\n".join(combined.splitlines()[-18:]))
    else:
        print(f"PASSED {label} ({elapsed}s)")
    return {"name": label, "status": "FAILED" if returncode else "PASSED",
            "exit_code": returncode, "duration_seconds": elapsed,
            "log": display_path(log_path)}


def run_units(suite="all", test=None):
    if suite == "all" and test is not None:
        raise RunnerError("--test requires an individual suite")
    if suite != "all" and suite not in UNIT_SUITES:
        raise RunnerError("Unknown unit suite")
    selection = UNIT_SUITES if suite == "all" else (suite,)
    folder, result = new_report("unit")
    result["selection"] = list(selection)
    try:
        for name in selection:
            cmd = unit_command(name, test=test)
            label = f"python-{name}" if name in ("python", "framework") else f"java-{name}"
            step = run_command(label, cmd, folder)
            result["steps"].append(step)
            store_result(folder, result)
    finally:
        result["ended_utc"] = now()
        result["status"] = ("PASSED" if result["steps"] and all(
            step["status"] == "PASSED" for step in result["steps"]) else "FAILED")
        store_result(folder, result)
    return 0 if result["status"] == "PASSED" else 1


def isolated_values(manifest):
    env_file = test_env.run_dir(manifest["run_id"]) / "test.env"
    values = {}
    for line in env_file.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    return values


def published_port(manifest, service, internal):
    output = test_env.compose(manifest, "port", service, str(internal)).strip()
    match = re.fullmatch(r"127\.0\.0\.1:(\d{1,5})", output)
    if not match or not 1 <= int(match.group(1)) <= 65535:
        raise RunnerError(f"Unexpected non-loopback or invalid published port: {service}")
    return f"http://127.0.0.1:{match.group(1)}"


def wait_http(url, name, headers=None, expected_key=None, timeout=DEFAULT_TIMEOUT):
    deadline = time.monotonic() + timeout
    last = "no response"
    while time.monotonic() < deadline:
        try:
            req = urlrequest.Request(url, headers=headers or {})
            with urlrequest.urlopen(req, timeout=4) as response:
                if response.status != 200:
                    last = f"HTTP {response.status}"
                elif expected_key is not None:
                    payload = json.load(response)
                    if isinstance(payload, list) and any(
                            item.get("key") == expected_key for item in payload
                            if isinstance(item, dict)):
                        return
                    last = "process definition not yet deployed"
                else:
                    return
        except urlerror.HTTPError as exc:
            last = f"HTTP {exc.code}"
        except (urlerror.URLError, OSError, TimeoutError, ValueError) as exc:
            last = type(exc).__name__
        time.sleep(2)
    raise RunnerError(f"{name} readiness failed ({last}) after {timeout}s")


def verify_sandbox(manifest, which="all"):
    if which not in ("all", "client", "camunda"):
        raise RunnerError("Unknown sandbox check")
    if manifest.get("status") != "running":
        raise RunnerError("Only a running, owned sandbox may be tested")
    test_env.check_context(manifest)
    test_env.check_config(manifest)
    test_env.verify_objects(manifest, present=True)

    values = isolated_values(manifest)
    observations = []
    if which in ("all", "client"):
        base = published_port(manifest, "clinic-client", 8081)
        for path in ("/login", "/clinic/login"):
            wait_http(base + path, "client " + path)
            observations.append(f"client {path}: HTTP 200")
    if which in ("all", "camunda"):
        base = published_port(manifest, "clinic-server", 8080)
        auth = base64.b64encode((values["CAMUNDA_USER"] + ":" +
                                 values["CAMUNDA_PASSWORD"]).encode()).decode()
        headers = {"Authorization": "Basic " + auth}
        for key in ("user_process", "dental_clinic_process", "lab_process"):
            wait_http(base + "/engine-rest/process-definition?key=" + key,
                      "Camunda " + key, headers=headers, expected_key=key)
            observations.append(f"Camunda {key}: deployed")
    return observations


def capture_failure_evidence(manifest, folder):
    try:
        test_env.check_context(manifest)
        test_env.check_config(manifest)
        test_env.verify_objects(manifest)
        raw = test_env.compose(manifest, "logs", "--no-color", "--tail", "100",
                               "clinic-client", "clinic-server", "kafka")
        values = isolated_values(manifest)
        hidden = [values.get(key, "") for key in test_env.KEYS]
        private_write(folder / "sandbox-services.log", redact(raw, hidden))
    except (test_env.SandboxError, OSError, KeyError, ValueError) as exc:
        private_write(folder / "sandbox-diagnostics.txt",
                      f"Could not safely read owned service logs: {type(exc).__name__}\n")


def run_sandbox(which="all", existing_id=None, preserve_on_failure=False):
    if existing_id and preserve_on_failure:
        raise RunnerError("--preserve-on-failure applies only to newly created runs")
    folder, result = new_report("sandbox")
    result["check"] = which
    run_id = existing_id
    owned_by_runner = existing_id is None
    status = 1
    try:
        if owned_by_runner:
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                test_env.create()
            run_id = buffer.getvalue().strip()
            if not SAFE_RUN_ID.fullmatch(run_id):
                raise RunnerError("Sandbox allocation did not return a valid run ID")
        result["sandbox_run_id"] = run_id
        store_result(folder, result)
        manifest = test_env.load(run_id)
        if owned_by_runner:
            with contextlib.redirect_stdout(io.StringIO()):
                test_env.start(manifest)
            manifest = test_env.load(run_id)
        observed = verify_sandbox(manifest, which)
        private_write(folder / "observations.txt", "\n".join(observed) + "\n")
        for item in observed:
            print("PASSED " + item)
        result["steps"].append({"name": "sandbox-readiness", "status": "PASSED",
                                "observations": observed})
        status = 0
    except (RunnerError, test_env.SandboxError, OSError, ValueError, KeyError,
            KeyboardInterrupt) as exc:
        message = "Interrupted" if isinstance(exc, KeyboardInterrupt) else str(exc)
        result["steps"].append({"name": "sandbox-readiness", "status": "FAILED",
                                "reason": message})
        print(f"FAILED sandbox: {message}", file=sys.stderr)
        if run_id and SAFE_RUN_ID.fullmatch(run_id):
            try:
                capture_failure_evidence(test_env.load(run_id), folder)
            except (test_env.SandboxError, OSError, ValueError):
                pass
    finally:
        if owned_by_runner and run_id and SAFE_RUN_ID.fullmatch(run_id):
            if preserve_on_failure and status:
                result["retained_sandbox"] = run_id
                print(f"Sandbox preserved for debugging. Stop with: "
                      f"python3 scripts/test_env.py stop {run_id}")
            else:
                try:
                    with contextlib.redirect_stdout(io.StringIO()):
                        test_env.stop(test_env.load(run_id))
                    result["cleanup"] = "PASSED"
                except (test_env.SandboxError, OSError, ValueError, KeyError) as exc:
                    result["cleanup"] = "FAILED"
                    result["cleanup_failure"] = type(exc).__name__
                    print(f"Cleanup refused or failed for sandbox {run_id}: {exc}",
                          file=sys.stderr)
                    status = 1
        result["ended_utc"] = now()
        result["status"] = "PASSED" if status == 0 else "FAILED"
        store_result(folder, result)
    return status


def doctor(scope="all"):
    if scope not in ("all", "unit", "sandbox"):
        raise RunnerError("Unknown doctor scope")
    if sys.version_info < (3, 9):
        raise RunnerError("Python 3.9+ required")
    print(f"Python {sys.version.split()[0]}: available")
    if scope in ("all", "unit"):
        for tool in ("java", "mvn"):
            executable = shutil.which(tool)
            if executable is None:
                raise RunnerError(f"{tool} missing from PATH")
            print(f"{tool}: {executable}")
    if scope in ("all", "sandbox"):
        context, daemon = test_env.prerequisites()
        print(f"Docker Compose: available (context={context}; daemon={daemon})")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    unit = sub.add_parser("unit", help="Run existing independently runnable suites")
    unit.add_argument("--suite", choices=("all",) + UNIT_SUITES, default="all")
    unit.add_argument("--test", help="Java class[#method] or Python test filename")
    sandbox = sub.add_parser("sandbox", help="Run isolated, non-destructive HTTP/BPMN readiness checks")
    sandbox.add_argument("--check", choices=("all", "client", "camunda"), default="all")
    sandbox.add_argument("--run-id", help="Check an already running sandbox without removing it")
    sandbox.add_argument("--preserve-on-failure", action="store_true")
    check = sub.add_parser("doctor", help="Inspect tools required for a suite")
    check.add_argument("--scope", choices=("all", "unit", "sandbox"), default="all")
    sub.add_parser("all", help="Run unit suites then isolated smoke, no destructive tests")
    args = parser.parse_args(argv)
    try:
        if args.action == "doctor":
            return doctor(args.scope)
        if args.action == "unit":
            return run_units(args.suite, args.test)
        if args.action == "sandbox":
            return run_sandbox(args.check, args.run_id, args.preserve_on_failure)
        if run_units() != 0:
            print("Unit suite failure; sandbox smoke not started", file=sys.stderr)
            return 1
        return run_sandbox()
    except (RunnerError, test_env.SandboxError, OSError, ValueError) as exc:
        print(f"Test runner error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    def terminate(_signal, _frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, terminate)
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("Test execution interrupted", file=sys.stderr)
        sys.exit(130)
