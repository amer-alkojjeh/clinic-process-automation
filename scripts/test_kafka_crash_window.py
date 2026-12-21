#!/usr/bin/env python3
"""QA-07 P-026..P-029: isolated crash-window/offset-acknowledgement rehearsal.

A Kafka offset reset is destructive. This runner refuses operation unless
executed in an authorized GitHub Actions context and explicitly enabled
for this step.

It always creates a new owned sandbox and never accepts a preexisting run ID.
Do not reuse against developer, shared, production, or external Kafka systems.
The original legacy CI regression remains authoritative.
"""

import contextlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import sys
import time

import test_env
import test_runner

from test_flyway_baseline import seed_synthetic_lab, sql
from test_live_kafka_outage import (
    KAFKA_BIN,
    owned,
    require_owned,
    service_ready,
    topic_end,
)
from test_kafka_broker_restart import (
    synthetic_completed_order,
    check_one_process_and_order,
)


class CrashWindowError(ValueError):
    pass


def authorized_ci_event(env, event):
    """Validate CI authorization and consistent repository/event metadata."""

    if (
        env.get("GITHUB_ACTIONS") != "true"
        or env.get("CLINIC_ALLOW_OFFSET_RESET_IN_CI") != "1"
        or env.get("CLINIC_REQUIRE_PREBUILT") != "1"
    ):
        return False

    repo = env.get("GITHUB_REPOSITORY")
    ref = env.get("GITHUB_REF", "")
    event_name = env.get("GITHUB_EVENT_NAME")

    if not repo or not isinstance(event, dict):
        return False

    try:
        if event_name == "push":
            return (
                ref.startswith("refs/heads/")
                and bool(ref[len("refs/heads/"):])
                and event["ref"] == ref
                and event["repository"]["full_name"] == repo
            )

        if event_name == "workflow_dispatch":
            return (
                ref.startswith("refs/heads/")
                and bool(ref[len("refs/heads/"):])
                and event["ref"] in (
                    ref,
                    ref[len("refs/heads/"):],
                )
                and event["repository"]["full_name"] == repo
            )

        if event_name != "pull_request":
            return False

        head = env.get("GITHUB_HEAD_REF")
        base = env.get("GITHUB_BASE_REF")

        if not head or not base:
            return False

        match = re.fullmatch(
            r"refs/pull/([1-9][0-9]*)/merge",
            ref,
        )

        if not match:
            return False

        pr = event["pull_request"]

        return (
            type(pr["number"]) is int
            and pr["number"] == int(match.group(1))
            and pr["head"]["ref"] == head
            and pr["base"]["ref"] == base
            and pr["head"]["repo"]["full_name"] == repo
            and pr["base"]["repo"]["full_name"] == repo
        )

    except (KeyError, TypeError, ValueError):
        return False


def require_reset_authorized(manifest):
    """Fail closed before ANY offset modification, then verify resource owner."""

    require_reset_authorized_for_allocation()
    require_owned(manifest)

    if manifest.get("project") != (
        test_env.PREFIX + manifest.get("run_id", "")
    ):
        raise CrashWindowError(
            "Offset reset requires a generated test-only project"
        )


def parse_lab_offset(output):
    """Require one exact group/topic/partition committed-offset record."""

    rows = [
        line.split()
        for line in output.splitlines()
        if line.strip()
    ]

    offsets = [
        row[3]
        for row in rows
        if len(row) > 4
        and row[:3] == ["lab", "order-topic", "0"]
        and row[3].isdigit()
    ]

    if len(offsets) != 1:
        raise CrashWindowError(
            "Missing or ambiguous synthetic lab group offset"
        )

    return int(offsets[0])


def committed_offset(manifest):
    require_owned(manifest)

    data = owned(
        manifest,
        "exec",
        "-T",
        "kafka",
        KAFKA_BIN + "kafka-consumer-groups.sh",
        "--bootstrap-server",
        "kafka:9092",
        "--describe",
        "--group",
        "lab",
    )

    return parse_lab_offset(data)


def caught_up(manifest, end_offset, seconds=100):
    deadline = time.monotonic() + seconds

    while time.monotonic() < deadline:
        try:
            last = committed_offset(manifest)

            if last >= end_offset:
                return last

        except CrashWindowError:
            pass  # The consumer group can still be joining after test seed.

        except test_env.SandboxError as exc:
            if not str(exc).startswith("docker command failed"):
                raise  # Never hide failed ownership or daemon checks.

        time.sleep(2)

    raise CrashWindowError(
        "Lab group did not commit the input topic end offset"
    )


def reset_once(manifest):
    """Return False on transient Kafka refusal; never ignore ownership errors."""

    require_reset_authorized(manifest)

    running = owned(
        manifest,
        "ps",
        "--status",
        "running",
        "-q",
        "clinic-server",
    )

    if running.strip():
        raise CrashWindowError(
            "Offset reset refused while the clinic consumer runs"
        )

    require_reset_authorized(manifest)

    try:
        # Restrict the operation to the synthetic lab group and topic
        # on the owned, private single-broker Compose network.
        owned(
            manifest,
            "exec",
            "-T",
            "kafka",
            KAFKA_BIN + "kafka-consumer-groups.sh",
            "--bootstrap-server",
            "kafka:9092",
            "--group",
            "lab",
            "--topic",
            "order-topic",
            "--reset-offsets",
            "--to-earliest",
            "--execute",
        )

    except test_env.SandboxError as exc:
        # Kafka can refuse reset while an inactive group is settling.
        # Fail closed on ANY ownership, context, daemon or config mismatch.
        if not str(exc).startswith("docker command failed"):
            raise

        return False

    return True


def rewind_inactive_group(
    manifest,
    previously_committed,
    seconds=110,
):
    deadline = time.monotonic() + seconds

    while time.monotonic() < deadline:
        if reset_once(manifest):
            try:
                rewound = committed_offset(manifest)

                if rewound < previously_committed:
                    return rewound

            except CrashWindowError:
                pass  # Consumer group metadata may be briefly unavailable.

        time.sleep(2)

    raise CrashWindowError(
        "Inactive synthetic group offset rewind was not verified"
    )


def check_completed_database(
    manifest,
    values,
    order_id,
    treatment_id,
):
    """Database remains readable while the Camunda server is force-killed."""

    require_owned(manifest)

    data = sql(
        manifest,
        values,
        "SELECT order_id, status FROM lab_orders WHERE treatment_id="
        + str(treatment_id)
        + " ORDER BY order_id;",
    )

    if data != order_id + "|LAB_WORKFLOW_COMPLETED":
        raise CrashWindowError(
            "Committed laboratory row changed after SIGKILL"
        )


def replay_reached_end(
    manifest,
    original_end,
    dlt_before,
    seconds=130,
):
    deadline = time.monotonic() + seconds

    while time.monotonic() < deadline:
        try:
            offset = committed_offset(manifest)
            dlt = topic_end(manifest, "order-topic.DLT")

            if offset >= original_end and dlt > dlt_before:
                return

        except CrashWindowError:
            pass

        except test_env.SandboxError as exc:
            if not str(exc).startswith("docker command failed"):
                raise

        time.sleep(2)

    raise CrashWindowError(
        "Replayed group did not catch up and re-quarantine input"
    )


def exercise():
    folder = test_runner.REPORTS / (
        "kafka-crash-" + secrets.token_hex(8)
    )

    folder.mkdir(
        mode=0o700,
        parents=True,
        exist_ok=False,
    )

    report = {
        "check_id": "QA-07-P-026-029",
        "status": "FAILED",
        "cleanup": "NOT_RUN",
        "passed_checks": [],
    }

    run_id = None
    phase = "authorization"

    try:
        # Reject unauthorized execution BEFORE allocating Docker resources.
        require_reset_authorized_for_allocation()

        phase = "sandbox_allocation"

        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            test_env.create()

        run_id = output.getvalue().strip()
        manifest = test_env.load(run_id)

        phase = "sandbox_start"

        with contextlib.redirect_stdout(io.StringIO()):
            test_env.start(manifest)

        manifest = test_env.load(run_id)

        require_reset_authorized(manifest)
        test_runner.verify_sandbox(manifest)

        phase = "synthetic_completed_transaction"

        seed_synthetic_lab(manifest, folder)
        values = test_runner.isolated_values(manifest)

        order_id, treatment_id = synthetic_completed_order(
            manifest,
            values,
        )

        check_one_process_and_order(
            manifest,
            values,
            order_id,
            treatment_id,
        )

        before_dlt = topic_end(
            manifest,
            "order-topic.DLT",
        )

        end_offset = topic_end(
            manifest,
            "order-topic",
        )

        if before_dlt < 1 or end_offset <= 0:
            raise CrashWindowError(
                "Synthetic input and dead-letter offsets not positive"
            )

        previous_offset = caught_up(
            manifest,
            end_offset,
        )

        report["passed_checks"].extend([
            "P-026",
            "P-027",
        ])

        phase = "force_kill_after_committed_transaction"

        owned(
            manifest,
            "kill",
            "-s",
            "SIGKILL",
            "clinic-server",
        )

        check_completed_database(
            manifest,
            values,
            order_id,
            treatment_id,
        )

        phase = "explicit_inactive_group_offset_rewind"

        rewind_inactive_group(
            manifest,
            previous_offset,
        )

        report["passed_checks"].append("P-028")

        phase = "restart_and_verify_replayed_messages"

        owned(
            manifest,
            "start",
            "clinic-server",
        )

        service_ready(
            manifest,
            values,
            timeout=180,
        )

        replay_reached_end(
            manifest,
            end_offset,
            before_dlt,
        )

        check_one_process_and_order(
            manifest,
            values,
            order_id,
            treatment_id,
        )

        report["passed_checks"].append("P-029")
        report["status"] = "PASSED"

    except (
        CrashWindowError,
        test_env.SandboxError,
        test_runner.RunnerError,
        ValueError,
        OSError,
        KeyError,
    ) as exc:

        report["failure_type"] = type(exc).__name__
        report["failed_phase"] = phase

        report["failure_category"] = (
            "DEPENDENCY_RATE_LIMIT"
            if "HTTP 429" in str(exc)
            else "OTHER"
        )

        print(
            "QA-07 crash window failed: "
            + type(exc).__name__,
            file=sys.stderr,
        )

    finally:
        if run_id is not None:
            try:
                # The sandbox cleanup validates daemon, project and labels.
                with contextlib.redirect_stdout(io.StringIO()):
                    test_env.stop(test_env.load(run_id))

                if any(
                    test_env.docker_objects({
                        "project": test_env.PREFIX + run_id,
                    }).values()
                ):
                    raise CrashWindowError(
                        "Owned resources remain after cleanup"
                    )

                report["cleanup"] = "PASSED"

            except (
                CrashWindowError,
                test_env.SandboxError,
                OSError,
                ValueError,
                KeyError,
            ) as exc:

                report["cleanup"] = "FAILED"
                report["cleanup_failure_type"] = type(exc).__name__

        if report["cleanup"] != "PASSED":
            report["status"] = "FAILED"

        test_runner.private_write(
            folder / "summary.json",
            json.dumps(
                report,
                indent=2,
                sort_keys=True,
            ) + "\n",
        )

    return report


def require_reset_authorized_for_allocation():
    """Fail closed before allocating resources outside authorized CI."""

    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("CLINIC_ALLOW_OFFSET_RESET_IN_CI") != "1"
    ):
        raise CrashWindowError(
            "CI-only offset rewind opt-in required before allocation"
        )

    path = os.environ.get("GITHUB_EVENT_PATH")

    try:
        if not path:
            raise ValueError("Missing CI event payload")

        event = json.loads(
            Path(path).read_text(encoding="utf-8")
        )

    except (OSError, ValueError, TypeError) as exc:
        raise CrashWindowError(
            "Invalid CI event context before allocation"
        ) from exc

    if not authorized_ci_event(os.environ, event):
        raise CrashWindowError(
            "Unauthorized CI event context before allocation"
        )


if __name__ == "__main__":
    result = exercise()

    print(
        "QA-07 owned crash-window rehearsal: "
        + result["status"]
        + "; cleanup="
        + result["cleanup"]
    )

    sys.exit(
        0 if result["status"] == "PASSED" else 1
    )
