#!/usr/bin/env python3
"""Unified local/CI test runner for current independent suites and sandbox smoke.

Stage 5: independent browser acceptance in real Chromium in addition to
existing unit, system and sandbox suites. Destructive recovery remains CI-only.
"""
import argparse
import base64
import contextlib
import datetime
import fnmatch
import importlib.util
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
SYSTEM_TARGET = re.compile(r"(test_[a-z0-9_]+\.py)(?:::test_[a-z0-9_]+)?\Z")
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


def redact_synthetic_credentials(content):
    """Scrub ephemeral browser-test passwords from Python/Playwright diagnostics.

    Pytest's Aria snapshots may include input values on failed URL assertions.
    These generated fixture credentials must never be published in JUnit XML.
    """
    return re.sub(
        r"(?<![A-Za-z0-9_-])(?:synthetic-only-|Synthetic-browser-|Synthetic-)"
        r"[A-Za-z0-9_-]{8,}",
        "[REDACTED-TEST-CREDENTIAL]",
        content,
    )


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


def system_command(test="all", report_dir=None):
    """Build a bounded pytest command; reject arbitrary paths and node arguments."""
    root = ROOT / "tests" / "system" / "scenarios"
    if test == "all":
        target = str(root.relative_to(ROOT))
    else:
        match = SYSTEM_TARGET.fullmatch(test)
        if not match or not (root / match.group(1)).is_file():
            raise RunnerError("Unknown or unsafe system test selector")
        target = f"tests/system/scenarios/{test}"
    command = [sys.executable, "-m", "pytest", "-q", "-ra", target]
    if report_dir is not None:
        command.append("--junitxml=" + str(report_dir / "system-junit.xml"))
    return command


def browser_command(test="all", report_dir=None):
    """Select only committed browser scenario files/functions, never raw pytest flags."""
    root = ROOT / "tests" / "browser" / "scenarios"
    if test == "all":
        target = str(root.relative_to(ROOT))
    else:
        match = SYSTEM_TARGET.fullmatch(test)
        if not match or not (root / match.group(1)).is_file():
            raise RunnerError("Unknown or unsafe browser test selector")
        target = f"tests/browser/scenarios/{test}"
    cmd = [sys.executable, "-m", "pytest", "-q", "-ra", target]
    if report_dir is not None:
        cmd.append("--junitxml=" + str(report_dir / "browser-junit.xml"))
    return cmd


def run_command(label, command, report_dir, hidden=(), env=None):
    started = time.monotonic()
    log_path = report_dir / (label + ".log")
    print(f"Running {label}: {command[0]} ...", flush=True)
    try:
        completed = subprocess.run(command, cwd=ROOT, env=env, capture_output=True,
                                   text=True, errors="replace", check=False)
        returncode = completed.returncode
        combined = completed.stdout + ("\n" if completed.stdout and completed.stderr else "") + completed.stderr
    except OSError as exc:
        returncode = 127
        combined = f"Executable unavailable: {type(exc).__name__}: {exc}\n"

    combined = redact(combined, hidden)
    if label == "browser-pytest":
        combined = redact_synthetic_credentials(combined)
        xml = report_dir / "browser-junit.xml"
        if xml.is_file():
            private_write(xml, redact_synthetic_credentials(
                redact(xml.read_text(encoding="utf-8"), hidden)))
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
        print("\n".join(combined.splitlines()[-160:] if label == "python-framework" else combined.splitlines()[-18:]))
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


def run_sandbox(which="all", existing_id=None, preserve_on_failure=False,
                system_test=None, browser_test=None):
    if existing_id and preserve_on_failure:
        raise RunnerError("--preserve-on-failure applies only to newly created runs")
    if system_test is not None and browser_test is not None:
        raise RunnerError("System and browser selections must run separately")
    selected = browser_test if browser_test is not None else system_test
    command_for = browser_command if browser_test is not None else system_command
    if selected is not None:
        command_for(selected)  # Reject bad selectors before allocating Docker.
        if sys.version_info < (3, 10):
            raise RunnerError("Python 3.10+ is required for pytest acceptance suites")
        if importlib.util.find_spec("pytest") is None:
            raise RunnerError("pytest is missing; install the test requirements")
        if browser_test is not None and importlib.util.find_spec("playwright") is None:
            raise RunnerError("Playwright is missing; install tests/requirements-browser.txt")
    mode = "browser" if browser_test is not None else (
        "system" if system_test is not None else "sandbox")
    folder, result = new_report(mode)
    result["check"] = which
    if selected is not None:
        result[mode + "_test"] = selected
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
        if selected is not None:
            secrets_to_hide = [isolated_values(manifest).get(k, "")
                               for k in test_env.KEYS]
            env = test_env.environ(manifest)
            env["CLINIC_TEST_RUN_ID"] = manifest["run_id"]
            if browser_test is not None:
                # The browser fixture stores sanitized failure screenshots here.
                # This directory is owned by this invocation, not the Compose stack.
                env["CLINIC_TEST_REPORT_DIR"] = str(folder.resolve())
            label = "browser-pytest" if browser_test is not None else "system-pytest"
            tested = run_command(label, command_for(selected, folder),
                                 folder, hidden=secrets_to_hide, env=env)
            result["steps"].append(tested)
            if tested["exit_code"] != 0:
                raise RunnerError(f"{mode.title()} pytest scenario failed; "
                                  f"review {label}.log")
        status = 0
    except (RunnerError, test_env.SandboxError, OSError, ValueError, KeyError,
            KeyboardInterrupt) as exc:
        message = "Interrupted" if isinstance(exc, KeyboardInterrupt) else str(exc)
        if not any(step["status"] == "FAILED" for step in result["steps"]):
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
    if scope not in ("all", "unit", "sandbox", "system", "browser"):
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
    if scope in ("all", "sandbox", "system", "browser"):
        context, daemon = test_env.prerequisites()
        print(f"Docker Compose: available (context={context}; daemon={daemon})")
    if scope in ("all", "system", "browser"):
        if sys.version_info < (3, 10):
            raise RunnerError("Python 3.10+ is required for pytest test suites")
        if importlib.util.find_spec("pytest") is None:
            raise RunnerError("pytest is missing; install the test requirements")
        print("pytest: available")
    if scope == "browser":
        if importlib.util.find_spec("playwright") is None:
            raise RunnerError("Playwright is missing; install tests/requirements-browser.txt")
        print("Playwright Python: available (Chromium must be installed separately)")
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
    system = sub.add_parser("system", help="Run independent pytest system cases in owned stack")
    system.add_argument("--test", default="all",
                        help="test_appointment.py, test_lab_order.py or a test function selector")
    system.add_argument("--run-id", help="Reuse an already owned running sandbox")
    system.add_argument("--preserve-on-failure", action="store_true")
    browser = sub.add_parser("browser", help="Run real Chromium web-portal acceptance cases")
    browser.add_argument("--test", default="all",
                         help="test_patient_auth.py or test_file.py::test_function")
    browser.add_argument("--run-id", help="Reuse an already owned running sandbox")
    browser.add_argument("--preserve-on-failure", action="store_true")
    check = sub.add_parser("doctor", help="Inspect tools required for a suite")
    check.add_argument("--scope", choices=("all", "unit", "sandbox", "system", "browser"),
                       default="all")
    sub.add_parser("all", help="Run unit suites then isolated smoke, no destructive tests")
    args = parser.parse_args(argv)
    try:
        if args.action == "doctor":
            return doctor(args.scope)
        if args.action == "unit":
            return run_units(args.suite, args.test)
        if args.action == "sandbox":
            return run_sandbox(args.check, args.run_id, args.preserve_on_failure)
        if args.action == "system":
            return run_sandbox("all", args.run_id, args.preserve_on_failure,
                               system_test=args.test)
        if args.action == "browser":
            return run_sandbox("all", args.run_id, args.preserve_on_failure,
                               browser_test=args.test)
        if run_units() != 0:
            print("Unit suite failure; system scenarios not started", file=sys.stderr)
            return 1
        return run_sandbox(system_test="all")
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
