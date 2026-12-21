#!/usr/bin/env python3
"""QA-07 P-048..P-052: independently verify queued laboratory outbox recovery.

Only a newly created, ownership-checked disposable Compose stack is modified.
Never run outage injection against an existing developer/production stack.
The original legacy Bash regression remains active and authoritative.
"""
import contextlib
import io
import json
from pathlib import Path
import secrets
import sys
import time
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import test_env
import test_runner
from test_live_kafka_outage import broker_ready, owned, require_owned, service_ready, topic_end
from tests.system.framework.clients import ApiFailure, CamundaApi, ClinicApi
from tests.system.framework.database import PostgresInspector
from tests.system.framework.workflow import WorkflowDriver, wait_until


class QueuedRecoveryError(ValueError):
    pass


def pending_order(rows):
    """Require one genuinely persisted, unpublished QUEUED laboratory order."""
    if len(rows) != 1:
        raise QueuedRecoveryError("Expected one persisted queued order")
    order = rows[0]
    try:
        if str(UUID(order.order_id)) != order.order_id:
            raise ValueError("Noncanonical synthetic order ID")
    except (ValueError, AttributeError) as exc:
        raise QueuedRecoveryError("Invalid synthetic queued-order identity") from exc
    if order.treatment_type != "Teeth Whitening":
        raise QueuedRecoveryError("Unexpected treatment type")
    if order.status != "QUEUED" or order.published or order.completed:
        raise QueuedRecoveryError("Order is not an unpublished QUEUED record")
    return order


def completed_once(rows, order_id):
    """Require preservation of the same single completed synthetic order."""
    if (len(rows) != 1 or rows[0].order_id != order_id
            or rows[0].status != "LAB_WORKFLOW_COMPLETED"
            or not rows[0].published or not rows[0].completed):
        raise QueuedRecoveryError("Queued order not completed exactly once")
    return rows[0]



def sanitized_queue_status(rows):
    """Expose only allowlisted state/flags, never patient, order or treatment IDs."""
    allowed = {"QUEUED", "PUBLISHED", "PROCESSING", "LAB_WORKFLOW_COMPLETED"}
    output = []
    for order in rows[:3]:
        status = order.status if order.status in allowed else "OTHER"
        output.append({
            "status": status,
            "published": order.published is True,
            "completed": order.completed is True,
        })
    return {"order_count": len(rows), "order_states": output}


def failure_observations(manifest, database, treatment_id):
    """Best-effort sanitized evidence from the owned stack before cleanup."""
    result = {}
    try:
        result.update(sanitized_queue_status(database.lab_orders(treatment_id)))
    except (AssertionError, test_env.SandboxError, ValueError, OSError):
        result["database_diagnostic"] = "UNAVAILABLE"

    for topic, label in (("order-topic", "input_end_offset"),
                         ("order-topic.DLT", "dead_letter_end_offset")):
        try:
            result[label] = topic_end(manifest, topic)
        except (test_env.SandboxError, ValueError, OSError):
            result[label] = "UNAVAILABLE"

    try:
        logs = owned(manifest, "logs", "--no-color", "--tail", "300", "clinic-server")
        result["service_log_markers"] = {
            "publisher_delivery_deferred": logs.count("Lab request delivery deferred"),
            "lab_event_consumed": logs.count("Consumed lab workflow event"),
            "kafka_timeout": logs.count("TimeoutException"),
            "publisher_interrupted": logs.count("Lab request publisher interrupted"),
        }
    except (test_env.SandboxError, ValueError, OSError):
        result["service_log_markers"] = "UNAVAILABLE"
    return result


def history_api_failure_code(exc):
    """Classify only sanitized adapter diagnostics, never raw HTTP payloads."""
    message = str(exc)
    if not message.startswith("GET /engine-rest/history/variable-instance: "):
        return "UNEXPECTED_ENDPOINT"
    if "transport failure:" in message:
        return "TRANSPORT"
    for status in (500, 502, 503, 504):
        if message.endswith("received HTTP " + str(status)):
            return "HTTP_" + str(status)
    if "response was not JSON" in message:
        return "MALFORMED_RESPONSE"
    for status in (400, 401, 403, 404, 429):
        if message.endswith("received HTTP " + str(status)):
            return "HTTP_" + str(status)
    return "OTHER"


def transport_exception_category(exc):
    """Report only an adapter's exception-class name, never its raw contents."""
    message = str(exc)
    if "transport failure: " not in message:
        return "NON_TRANSPORT"
    kind = message.rsplit("transport failure: ", 1)[-1]
    if kind in {"URLError", "TimeoutError", "ConnectionRefusedError",
                "ConnectionResetError", "RemoteDisconnected", "BrokenPipeError"}:
        return kind
    return "OTHER"


def history_backend_observations(manifest, camunda):
    """Distinguish a stopped owned backend from a failed history endpoint.

    These are diagnostic probes, not substitutes for the P-052 assertion.
    Never serialize the raw Docker inspect response or any HTTP body.
    """
    result = {}
    try:
        require_owned(manifest)
        raw = test_env.docker(
            "inspect", "--format", "{{json .State}}",
            manifest["project"] + "-clinic-server")
        state = json.loads(raw)
        if not isinstance(state, dict):
            raise ValueError("Invalid container state")
        code = state.get("ExitCode")
        result["server_container"] = {
            "running": state.get("Running") is True,
            "oom_killed": state.get("OOMKilled") is True,
            "exit_code": code if type(code) is int else "UNKNOWN",
        }
    except (test_env.SandboxError, ValueError, OSError, KeyError, TypeError):
        result["server_container"] = "UNAVAILABLE"

    try:
        definitions = camunda.query("/process-definition", key="lab_process")
        result["camunda_definition_api"] = (
            "AVAILABLE" if isinstance(definitions, list)
            and any(isinstance(item, dict) and item.get("key") == "lab_process"
                    for item in definitions)
            else "UNEXPECTED_RESPONSE"
        )
    except ApiFailure as exc:
        result["camunda_definition_api"] = "UNAVAILABLE"
        result["camunda_definition_failure_kind"] = transport_exception_category(exc)
    return result


def camunda_after_restart(manifest, values):
    """Refresh the dynamic published port after restarting the owned server.

    Docker Compose can allocate a different ephemeral host port after a
    SIGKILL/start; a CamundaApi constructed before the outage becomes stale.
    """
    require_owned(manifest)
    return CamundaApi(test_runner.published_port(manifest, "clinic-server", 8080), values)


def observe_history_count(camunda, order_id, report):
    """Retry only transient post-restart HTTP/transport failures in wait_until."""
    try:
        count = camunda.lab_order_history_count(order_id)
    except ApiFailure as exc:
        code = history_api_failure_code(exc)
        if code not in {"TRANSPORT", "HTTP_500", "HTTP_502", "HTTP_503",
                        "HTTP_504"}:
            raise
        report["transient_history_api_retries"] = (
            report.get("transient_history_api_retries", 0) + 1
        )
        report["last_transient_history_api_error"] = code
        if code == "TRANSPORT":
            report["last_history_transport_exception"] = transport_exception_category(exc)
        return None
    if type(count) is not int or count < 0:
        raise QueuedRecoveryError("Invalid historic process count")
    if count > 1:
        raise QueuedRecoveryError("Duplicate historical laboratory process")
    return count

def exercise():
    folder = test_runner.REPORTS / ("kafka-queued-" + secrets.token_hex(8))
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    report = {"check_id": "QA-07-P-048-052", "status": "FAILED",
              "cleanup": "NOT_RUN", "passed_checks": []}
    run_id = None
    phase = "sandbox_allocation"
    try:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            test_env.create()
        run_id = buffer.getvalue().strip()
        manifest = test_env.load(run_id)
        phase = "sandbox_start"
        with contextlib.redirect_stdout(io.StringIO()):
            test_env.start(manifest)
        manifest = test_env.load(run_id)
        require_owned(manifest)
        test_runner.verify_sandbox(manifest)
        values = test_runner.isolated_values(manifest)
        base = test_runner.published_port(manifest, "clinic-server", 8080)
        api = ClinicApi(base, values)
        driver = WorkflowDriver(api)
        database = PostgresInspector(manifest, values)
        camunda = CamundaApi(base, values)

        phase = "synthetic_patient_and_clinic_confirmation"
        staff_id = api.bootstrap_staff_id(values)
        case = driver.create_case(kind="Teeth Whitening", minutes=3)
        if driver.review(case, staff_id)["status"] != "AWAITING_CLINIC_DECISION":
            raise QueuedRecoveryError("Clinic review did not advance")
        if driver.decide(case, staff_id)["status"] != "AWAITING_PATIENT_RESPONSE":
            raise QueuedRecoveryError("Clinic decision did not advance")
        if driver.respond(case)["status"] != "CONFIRMED":
            raise QueuedRecoveryError("Patient confirmation failed")
        if database.lab_orders(case.treatment_id) != []:
            raise QueuedRecoveryError("Laboratory order created before outage")
        report["passed_checks"].append("P-048")

        # Keep the original legacy precondition: interrupt Kafka only after
        # patient acceptance and while no laboratory order exists. A PT1S
        # BPMN timer creates a narrow race; fail if it has already published.
        phase = "kafka_outage_before_lab_timer"
        owned(manifest, "stop", "kafka")
        phase = "wait_for_queued_outbox"
        deadline = time.monotonic() + 390
        rows = []
        while time.monotonic() < deadline:
            rows = database.lab_orders(case.treatment_id)
            if rows:
                break
            time.sleep(2)
        order = pending_order(rows)
        report["passed_checks"].append("P-049")

        phase = "unclean_publisher_shutdown"
        owned(manifest, "kill", "-s", "SIGKILL", "clinic-server")
        persisted = pending_order(database.lab_orders(case.treatment_id))
        if persisted != order:
            raise QueuedRecoveryError("Queued order changed after SIGKILL")
        report["passed_checks"].append("P-050")

        phase = "broker_and_publisher_recovery"
        owned(manifest, "start", "kafka")
        broker_ready(manifest)
        owned(manifest, "start", "clinic-server")
        service_ready(manifest, values, timeout=180)
        camunda = camunda_after_restart(manifest, values)
        phase = "await_queued_order_completion"
        wait_until(
            lambda: database.lab_orders(case.treatment_id),
            lambda rows: len(rows) == 1
            and rows[0].order_id == order.order_id
            and rows[0].status == "LAB_WORKFLOW_COMPLETED"
            and rows[0].published and rows[0].completed,
            label="queued laboratory order eventually completed", timeout=210, interval=2,
        )
        completed_once(database.lab_orders(case.treatment_id), order.order_id)
        report["passed_checks"].append("P-051")

        phase = "verify_single_bpmn_process"
        wait_until(
            lambda: observe_history_count(camunda, order.order_id, report),
            lambda count: count == 1,
            label="exactly one lab BPMN process after Kafka outage", timeout=90, interval=2,
        )
        # Re-read both stores after the process-history barrier.
        wait_until(
            lambda: observe_history_count(camunda, order.order_id, report),
            lambda count: count == 1,
            label="one stable lab BPMN process after Kafka outage", timeout=30, interval=2,
        )
        completed_once(database.lab_orders(case.treatment_id), order.order_id)
        report["passed_checks"].append("P-052")
        report["status"] = "PASSED"
    except (QueuedRecoveryError, test_env.SandboxError, test_runner.RunnerError,
            AssertionError, OSError, ValueError, KeyError) as exc:
        report["failure_type"] = type(exc).__name__
        report["failed_phase"] = phase
        if isinstance(exc, ApiFailure):
            report["history_api_failure_code"] = history_api_failure_code(exc)
        if phase in ("await_queued_order_completion", "verify_single_bpmn_process"):
            if run_id is not None and "database" in locals() and "case" in locals():
                report["sanitized_failure_observations"] = failure_observations(
                    manifest, database, case.treatment_id)
                if "camunda" in locals():
                    report["sanitized_failure_observations"].update(
                        history_backend_observations(manifest, camunda))
        report["failure_category"] = (
            "DEPENDENCY_RATE_LIMIT" if "HTTP 429" in str(exc) else "OTHER"
        )
        print("QA-07 queued recovery failed: " + type(exc).__name__, file=sys.stderr)
    finally:
        if run_id is not None:
            try:
                # The sandbox stop API refuses cleanup if context/labels differ.
                with contextlib.redirect_stdout(io.StringIO()):
                    test_env.stop(test_env.load(run_id))
                if any(test_env.docker_objects(
                        {"project": test_env.PREFIX + run_id}).values()):
                    raise QueuedRecoveryError("Owned resources remain after cleanup")
                report["cleanup"] = "PASSED"
            except (QueuedRecoveryError, test_env.SandboxError, OSError,
                    ValueError, KeyError) as exc:
                report["cleanup"] = "FAILED"
                report["cleanup_failure_type"] = type(exc).__name__
        if report["cleanup"] != "PASSED":
            report["status"] = "FAILED"
        test_runner.private_write(
            folder / "summary.json", json.dumps(report, indent=2, sort_keys=True) + "\n"
        )
    return report


if __name__ == "__main__":
    result = exercise()
    print("QA-07 owned queued-order recovery: " + result["status"] +
          "; cleanup=" + result["cleanup"])
    sys.exit(0 if result["status"] == "PASSED" else 1)
