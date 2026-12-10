#!/usr/bin/env python3
"""QA-07 P-030..P-033: independent broker/consumer restart rehearsal.

This creates a NEW randomly named, explicitly owned, disposable Compose stack.
It does not reset Kafka offsets, touch a developer stack, or replace the
original verify-kafka-recovery.sh regression. This is a review candidate.
"""
import contextlib
import io
import json
from pathlib import Path
import re
import secrets
import sys
import time
from uuid import UUID

import test_env
import test_runner
from test_flyway_baseline import seed_synthetic_lab, sql
from test_live_kafka_outage import (
    broker_ready, history_count, owned, require_owned, service_ready, topic_end,
)
from tests.system.framework.kafka import publish_duplicate, publish_malformed_fixture


class BrokerRestartError(ValueError):
    pass


def synthetic_completed_order(manifest, values):
    """Read only the unique synthetic order created by this invocation."""
    require_owned(manifest)
    rows = sql(manifest, values, "SELECT order_id, treatment_id, status FROM lab_orders;")
    parts = [line.split("|") for line in rows.splitlines() if line.strip()]
    if len(parts) != 1 or len(parts[0]) != 3:
        raise BrokerRestartError("Expected one seeded laboratory order")
    order_id, raw_treatment, state = parts[0]
    try:
        if str(UUID(order_id)) != order_id:
            raise ValueError("Noncanonical order ID")
    except (ValueError, AttributeError) as exc:
        raise BrokerRestartError("Invalid synthetic order identity") from exc
    if not raw_treatment.isdecimal() or int(raw_treatment) <= 0:
        raise BrokerRestartError("Invalid synthetic treatment identity")
    if state != "LAB_WORKFLOW_COMPLETED":
        raise BrokerRestartError("Synthetic laboratory order is not completed")
    return order_id, int(raw_treatment)


def check_one_process_and_order(manifest, values, order_id, treatment_id):
    """The replay must not create another process or laboratory row."""
    require_owned(manifest)
    if history_count(manifest, values, order_id) != 1:
        raise BrokerRestartError("Replayed order created a second BPMN process")
    rows = sql(
        manifest, values,
        "SELECT order_id, status FROM lab_orders WHERE treatment_id=" +
        str(treatment_id) + " ORDER BY order_id;",
    )
    if rows.strip() != order_id + "|LAB_WORKFLOW_COMPLETED":
        raise BrokerRestartError("Completed order was duplicated or changed")


def exercise():
    folder = test_runner.REPORTS / ("kafka-restart-" + secrets.token_hex(8))
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    report = {
        "check_id": "QA-07-P-030-033",
        "status": "FAILED",
        "cleanup": "NOT_RUN",
        "passed_checks": [],
    }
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
        order_id, treatment_id = synthetic_completed_order(manifest, values)
        before_dlt = topic_end(manifest, "order-topic.DLT")
        if before_dlt < 1:
            raise BrokerRestartError("No quarantined event before broker restart")
        check_one_process_and_order(manifest, values, order_id, treatment_id)
        report["passed_checks"].append("P-030")

        # Unlike P-039..042, the clinic consumer is intentionally stopped
        # while Kafka goes down. It is restarted only after the broker is ready.
        phase = "broker_and_consumer_outage"
        owned(manifest, "stop", "clinic-server")
        owned(manifest, "stop", "kafka")
        phase = "broker_restart"
        owned(manifest, "start", "kafka")
        broker_ready(manifest)
        after_restart = topic_end(manifest, "order-topic.DLT")
        if after_restart != before_dlt:
            raise BrokerRestartError("Quarantine topic offset changed across restart")
        report["passed_checks"].append("P-031")

        phase = "consumer_restart"
        owned(manifest, "start", "clinic-server")
        service_ready(manifest, values)

        # The completed-order duplicate precedes the malformed fixture on one
        # partition. A higher DLT end offset proves the new malformed event
        # was consumed and quarantined after listener recovery.
        phase = "replay_and_quarantine"
        publish_duplicate(manifest, order_id, treatment_id, "Teeth Whitening")
        publish_malformed_fixture(manifest)
        deadline = time.monotonic() + 100
        while topic_end(manifest, "order-topic.DLT") <= before_dlt:
            if time.monotonic() >= deadline:
                raise BrokerRestartError("Restarted listener did not resume quarantine")
            time.sleep(2)
        report["passed_checks"].append("P-032")

        phase = "idempotence_verification"
        check_one_process_and_order(manifest, values, order_id, treatment_id)
        report["passed_checks"].append("P-033")
        report["status"] = "PASSED"
    except (BrokerRestartError, test_env.SandboxError, test_runner.RunnerError,
            ValueError, OSError, KeyError) as exc:
        report["failure_type"] = type(exc).__name__
        report["failed_phase"] = phase
        report["failure_category"] = (
            "DEPENDENCY_RATE_LIMIT" if "HTTP 429" in str(exc) else "OTHER"
        )
        print("QA-07 broker restart failed: " + type(exc).__name__, file=sys.stderr)
    finally:
        if run_id is not None:
            try:
                # The sandbox cleanup validates daemon, project and labels.
                with contextlib.redirect_stdout(io.StringIO()):
                    test_env.stop(test_env.load(run_id))
                if any(test_env.docker_objects(
                        {"project": test_env.PREFIX + run_id}).values()):
                    raise BrokerRestartError("Disposable resources remain")
                report["cleanup"] = "PASSED"
            except (BrokerRestartError, test_env.SandboxError,
                    OSError, ValueError, KeyError) as exc:
                report["cleanup"] = "FAILED"
                report["cleanup_failure_type"] = type(exc).__name__
        if report["cleanup"] != "PASSED":
            report["status"] = "FAILED"
        test_runner.private_write(
            folder / "summary.json",
            json.dumps(report, indent=2, sort_keys=True) + "\n",
        )
    return report


if __name__ == "__main__":
    result = exercise()
    print("QA-07 owned broker/consumer restart: " + result["status"] +
          "; cleanup=" + result["cleanup"])
    sys.exit(0 if result["status"] == "PASSED" else 1)
