#!/usr/bin/env python3
"""QA-07 P-043..047: destructive Flyway rehearsal on a NEW OWNED stack only.

Never run against a persisted developer stack. This command creates a random
test_env sandbox, populates it using independent AT-08, then discards it.
The legacy Flyway regression remains authoritative pending equivalence review.
"""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import test_env
import test_runner

TABLES = (
    "users", "treatment", "clinic_staff_accounts", "patient_feedback",
    "clinic_audit_events", "clinic_invoices", "lab_orders",
    "patient_notifications",
)
EXPECTED_VERSIONS = "0,1,2,3,4,5,6"
SEED = "test_lab_order.py::test_special_treatment_persists_one_completed_lab_order"


class RehearsalError(ValueError):
    pass


def require_owned(manifest):
    if manifest.get("status") != "running":
        raise RehearsalError("Flyway rehearsal requires an owned running sandbox")
    test_env.check_context(manifest)
    test_env.check_config(manifest)
    test_env.verify_objects(manifest, present=True)


def sql(manifest, values, statement):
    require_owned(manifest)
    return test_env.compose(
        manifest, "exec", "-T", "postgres", "psql",
        "-X", "-v", "ON_ERROR_STOP=1",
        "-U", values["POSTGRES_USER"], "-d", values["POSTGRES_DB"],
        "-t", "-A", "-c", statement,
    ).strip()


def snapshot(manifest, values):
    result = {}
    for table in TABLES:
        count = sql(manifest, values, "SELECT COUNT(*) FROM " + table + ";")
        if not count.isdecimal():
            raise RehearsalError("Invalid PostgreSQL count for " + table)
        result[table] = int(count)
    return result


def enable_baseline(manifest):
    """Edit ONLY the generated .clinic-test-runs/<id>/test.env."""
    require_owned(manifest)
    path = test_env.run_dir(manifest["run_id"]) / "test.env"
    if path.is_symlink() or not path.is_file():
        raise RehearsalError("Refusing unsafe generated environment")
    original = path.read_text(encoding="utf-8")
    old = "CLINIC_FLYWAY_BASELINE_ON_MIGRATE=false"
    if original.splitlines().count(old) != 1:
        raise RehearsalError("Generated baseline flag is absent or ambiguous")
    revised = original.replace(old, "CLINIC_FLYWAY_BASELINE_ON_MIGRATE=true")
    path.write_text(revised, encoding="utf-8")
    os.chmod(path, 0o600)
    if revised.splitlines().count("CLINIC_FLYWAY_BASELINE_ON_MIGRATE=true") != 1:
        raise RehearsalError("Baseline flag was not enabled exactly once")
    require_owned(manifest)


def seed_synthetic_lab(manifest, report_dir):
    """Run the actual existing AT-08 scenario in this one owned stack."""
    require_owned(manifest)
    env = test_env.environ(manifest)
    env["CLINIC_TEST_RUN_ID"] = manifest["run_id"]
    target = report_dir / "seed-junit.xml"
    cmd = test_runner.system_command(SEED, report_dir=None) + [
        "--junitxml=" + str(target)
    ]
    completed = subprocess.run(cmd, cwd=test_env.ROOT, env=env,
                               capture_output=True, text=True,
                               timeout=210, check=False)
    if completed.returncode != 0:
        # Never publish pytest fixture passwords or raw application responses.
        raise RehearsalError("Synthetic laboratory seed scenario failed")
    from xml.etree import ElementTree as ET
    try:
        root = ET.parse(target).getroot()
        cases = list(root.iter("testcase"))
    finally:
        # JUnit can contain raw fixture credentials in failed assertions.
        # Keep a sanitized pass/fail summary instead of the raw XML artifact.
        target.unlink(missing_ok=True)
    if (len(cases) != 1
            or cases[0].get("name") !=
            "test_special_treatment_persists_one_completed_lab_order"
            or any(cases[0].find(x) is not None
                   for x in ("error", "failure", "skipped"))):
        raise RehearsalError("Synthetic seed JUnit evidence is not one clean pass")


def exercise():
    report_dir = test_runner.REPORTS / ("flyway-" + os.urandom(8).hex())
    report_dir.mkdir(parents=True, mode=0o700, exist_ok=False)
    record = {"check_id": "QA-07-P-043-047", "status": "FAILED",
              "source": "isolated-live-rehearsal",
              "steps": [], "cleanup": "NOT_RUN"}
    run_id = None
    phase = "sandbox_allocation"
    try:
        # test_env.create refuses collisions, unowned resources and unsafe config.
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            test_env.create()
        run_id = output.getvalue().strip()
        manifest = test_env.load(run_id)
        phase = "sandbox_start"
        with contextlib.redirect_stdout(io.StringIO()):
            test_env.start(manifest)
        manifest = test_env.load(run_id)
        require_owned(manifest)
        record["steps"].append("owned_stack_started")
        test_runner.verify_sandbox(manifest)
        phase = "synthetic_seed"
        seed_synthetic_lab(manifest, report_dir)
        record["steps"].append("synthetic_lab_completed")
        values = test_runner.isolated_values(manifest)
        phase = "pre_migration_snapshot"
        before = snapshot(manifest, values)
        if before["users"] < 1 or before["treatment"] < 1 or before["lab_orders"] < 1:
            raise RehearsalError("Synthetic seed did not populate critical tables")
        record["steps"].append("populated_schema_snapshotted")

        # No developer stack can be targeted: all commands include the manifest
        # project name, generated env, daemon identity and ownership checks.
        require_owned(manifest)
        phase = "isolated_baseline_mutation"
        test_env.compose(manifest, "stop", "clinic-server")
        sql(manifest, values, "DROP TABLE public.flyway_schema_history;")
        enable_baseline(manifest)
        record["steps"].append("owned_flyway_history_removed_and_baseline_enabled")
        require_owned(manifest)
        phase = "isolated_server_recreation"
        test_env.compose(manifest, "up", "--detach", "--force-recreate",
                         "--no-deps", "clinic-server")

        port = test_runner.published_port(manifest, "clinic-server", 8080)
        from base64 import b64encode
        auth = b64encode((values["CAMUNDA_USER"] + ":" +
                          values["CAMUNDA_PASSWORD"]).encode()).decode()
        test_runner.wait_http(
            port + "/engine-rest/process-definition?key=user_process",
            "rebaselined Camunda",
            headers={"Authorization": "Basic " + auth},
            expected_key="user_process",
            timeout=180,
        )
        phase = "post_migration_verification"
        versions = sql(
            manifest, values,
            "SELECT string_agg(COALESCE(version,'NULL'), ',' ORDER BY installed_rank) "
            "FROM public.flyway_schema_history WHERE success=true;",
        )
        if versions != EXPECTED_VERSIONS:
            raise RehearsalError("Flyway migration history differs from legacy contract")
        after = snapshot(manifest, values)
        if after != before:
            raise RehearsalError("Flyway changed populated application row counts")
        record["steps"].append("all_eight_tables_and_versions_preserved")
        # No raw patient data, passwords or environment settings in the report.
        record["preserved_tables"] = list(TABLES)
        record["flyway_versions"] = EXPECTED_VERSIONS
        record["status"] = "PASSED"
    except (test_env.SandboxError, test_runner.RunnerError,
            RehearsalError, OSError, ValueError, KeyError,
            subprocess.TimeoutExpired) as exc:
        record["failure_type"] = type(exc).__name__
        record["failed_phase"] = phase
        record["failure_category"] = ("DEPENDENCY_RATE_LIMIT" if "HTTP 429" in str(exc)
                                      else "OTHER")
        print("Flyway rehearsal failed: " + type(exc).__name__, file=sys.stderr)
    finally:
        if run_id is not None:
            try:
                # The stop API refuses cleanup when Docker ownership differs.
                with contextlib.redirect_stdout(io.StringIO()):
                    test_env.stop(test_env.load(run_id))
                if any(test_env.docker_objects(
                        {"project": test_env.PREFIX + run_id}).values()):
                    raise RehearsalError("Owned resources remain after cleanup")
                record["cleanup"] = "PASSED"
            except (test_env.SandboxError, RehearsalError,
                    OSError, KeyError, ValueError) as exc:
                record["cleanup"] = "FAILED"
                record["cleanup_failure_type"] = type(exc).__name__
        if record["cleanup"] != "PASSED":
            record["status"] = "FAILED"
        test_runner.private_write(
            report_dir / "summary.json",
            json.dumps(record, indent=2, sort_keys=True) + "\n",
        )
    return record


def main():
    report = exercise()
    print("QA-07 isolated Flyway baseline: " + report["status"] +
          "; cleanup=" + report["cleanup"])
    return 0 if report["status"] == "PASSED" else 1


if __name__ == "__main__":
    sys.exit(main())
