#!/usr/bin/env python3
"""QA-07 P-039..P-042 live broker outage in a fresh owned disposable stack.

No offset reset, no persistent developer stack and no external topic writes.
The separate legacy test remains authoritative pending equivalence review.
"""
import contextlib
import io
import json
import re
import sys
import time
from pathlib import Path

import test_env
import test_runner
from test_flyway_baseline import seed_synthetic_lab, sql

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.system.framework.kafka import publish_duplicate, publish_malformed_fixture
from tests.system.framework.clients import CamundaApi

KAFKA_BIN = "/opt/bitnami/kafka/bin/"


class RecoveryError(ValueError):
    pass


def require_owned(manifest):
    if manifest.get("status") != "running":
        raise RecoveryError("Recovery requires an owned running sandbox")
    test_env.check_context(manifest)
    test_env.check_config(manifest)
    test_env.verify_objects(manifest, present=True)


def owned(manifest, *args):
    require_owned(manifest)
    return test_env.compose(manifest, *args)


def topic_end(manifest, topic):
    if topic not in ("order-topic", "order-topic.DLT"):
        raise RecoveryError("Only synthetic laboratory topics are allowed")
    result = owned(manifest, "exec", "-T", "kafka",
                   KAFKA_BIN + "kafka-get-offsets.sh",
                   "--bootstrap-server", "kafka:9092", "--topic", topic)
    rows = [line.strip().split(":") for line in result.splitlines() if line.strip()]
    if (len(rows) != 1 or len(rows[0]) != 3 or rows[0][1] != "0"
            or not rows[0][2].isdigit()):
        raise RecoveryError("Expected one partition and a numeric end offset")
    return int(rows[0][2])


def server_container(manifest):
    identity = owned(manifest, "ps", "-q", "clinic-server").strip()
    if not re.fullmatch(r"[a-f0-9]{12,64}", identity):
        raise RecoveryError("Clinic server container identity is missing")
    return identity


def service_ready(manifest, values, timeout=30):
    require_owned(manifest)
    base = test_runner.published_port(manifest, "clinic-server", 8080)
    from base64 import b64encode
    headers = {"Authorization": "Basic " + b64encode(
        (values["CAMUNDA_USER"] + ":" + values["CAMUNDA_PASSWORD"]).encode()
    ).decode()}
    test_runner.wait_http(
        base + "/engine-rest/process-definition?key=lab_process",
        "running clinic server", headers=headers,
        expected_key="lab_process", timeout=timeout)


def broker_ready(manifest):
    for _ in range(60):
        try:
            owned(manifest, "exec", "-T", "kafka",
                  KAFKA_BIN + "kafka-topics.sh",
                  "--bootstrap-server", "kafka:9092", "--list")
            return
        except test_env.SandboxError:
            time.sleep(2)
    raise RecoveryError("Owned broker did not accept connections after restart")


def history_count(manifest, values, order_id):
    require_owned(manifest)
    base = test_runner.published_port(manifest, "clinic-server", 8080)
    camunda = CamundaApi(base, values)
    return camunda.lab_order_history_count(order_id)


def exercise():
    folder = test_runner.REPORTS / ("kafka-live-" + __import__("secrets").token_hex(8))
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    report = {"check_id": "QA-07-P-039-042", "status": "FAILED",
              "cleanup": "NOT_RUN", "passed_checks": []}
    run_id = None
    phase = "sandbox_allocation"
    try:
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
        test_runner.verify_sandbox(manifest)
        phase = "synthetic_seed"
        seed_synthetic_lab(manifest, folder)
        values = test_runner.isolated_values(manifest)
        order_rows = sql(manifest, values, "SELECT order_id FROM lab_orders;").splitlines()
        if len(order_rows) != 1:
            raise RecoveryError("Expected exactly one synthetic completed order")
        order_id = order_rows[0].strip()
        if not re.fullmatch(r"[a-f0-9-]{36}", order_id):
            raise RecoveryError("Invalid synthetic laboratory order UUID")
        treatment = sql(
            manifest, values,
            "SELECT treatment_id FROM lab_orders WHERE order_id='" + order_id + "';"
        )
        if not re.fullmatch(r"[a-f0-9-]{36}", order_id) or not treatment.isdecimal():
            raise RecoveryError("Invalid synthetic laboratory identity")
        treatment_id = int(treatment)
        state = sql(manifest, values,
                    "SELECT status FROM lab_orders WHERE treatment_id=" +
                    str(treatment_id) + ";")
        if state != "LAB_WORKFLOW_COMPLETED":
            raise RecoveryError("Synthetic laboratory order was not completed")
        before_dlt = topic_end(manifest, "order-topic.DLT")
        before_process = server_container(manifest)
        if not before_process:
            raise RecoveryError("Missing clinic server before broker outage")
        service_ready(manifest, values)
        report["passed_checks"].append("P-039")
        if before_dlt < 1:
            raise RecoveryError("No baseline quarantined event before outage")

        phase = "broker_outage"
        owned(manifest, "stop", "kafka")
        # No client/server restart is allowed. Check Camunda while Kafka is down.
        if server_container(manifest) != before_process:
            raise RecoveryError("Clinic server changed during broker outage")
        service_ready(manifest, values)
        if sql(manifest, values, "SELECT status FROM lab_orders WHERE treatment_id=" +
               str(treatment_id) + ";") != "LAB_WORKFLOW_COMPLETED":
            raise RecoveryError("Completed order regressed during broker outage")
        report["passed_checks"].append("P-040")

        phase = "broker_recovery"
        owned(manifest, "start", "kafka")
        broker_ready(manifest)
        if server_container(manifest) != before_process:
            raise RecoveryError("Clinic server was replaced during broker restart")
        service_ready(manifest, values)
        phase = "consumer_reconnection"
        publish_duplicate(manifest, order_id, treatment_id, "Teeth Whitening")
        publish_malformed_fixture(manifest)
        deadline = time.monotonic() + 90
        while topic_end(manifest, "order-topic.DLT") <= before_dlt:
            if time.monotonic() >= deadline:
                raise RecoveryError("Listener did not quarantine post-outage malformed input")
            time.sleep(2)
        report["passed_checks"].append("P-041")
        if history_count(manifest, values, order_id) != 1:
            raise RecoveryError("Broker recovery duplicated the laboratory BPMN process")
        if sql(manifest, values, "SELECT status FROM lab_orders WHERE treatment_id=" +
               str(treatment_id) + ";") != "LAB_WORKFLOW_COMPLETED":
            raise RecoveryError("Laboratory order did not preserve terminal state")
        if server_container(manifest) != before_process:
            raise RecoveryError("Clinic service did not remain running")
        report["passed_checks"].append("P-042")
        report["status"] = "PASSED"
    except (RecoveryError, test_env.SandboxError, test_runner.RunnerError,
            ValueError, OSError, KeyError) as exc:
        report["failure_type"] = type(exc).__name__
        report["failed_phase"] = phase
        report["failure_category"] = ("DEPENDENCY_RATE_LIMIT" if "HTTP 429" in str(exc)
                                      else "OTHER")
        print("QA-07 live outage failed: " + type(exc).__name__, file=sys.stderr)
    finally:
        if run_id is not None:
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    test_env.stop(test_env.load(run_id))
                if any(test_env.docker_objects(
                        {"project": test_env.PREFIX + run_id}).values()):
                    raise RecoveryError("Disposable resources were not removed")
                report["cleanup"] = "PASSED"
            except (RecoveryError, test_env.SandboxError, OSError, KeyError) as exc:
                report["cleanup"] = "FAILED"
                report["cleanup_failure_type"] = type(exc).__name__
        if report["cleanup"] != "PASSED":
            report["status"] = "FAILED"
        test_runner.private_write(
            folder / "summary.json", json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report


if __name__ == "__main__":
    result = exercise()
    print("QA-07 owned live Kafka outage: " + result["status"] +
          "; cleanup=" + result["cleanup"])
    sys.exit(0 if result["status"] == "PASSED" else 1)
