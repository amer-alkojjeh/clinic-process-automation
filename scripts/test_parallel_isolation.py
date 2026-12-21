#!/usr/bin/env python3
"""QA-03: verify two live owned Compose sandboxes coexist without collisions.

Both stacks are disposed of through the ownership-checked controller, including
after a failed readiness check. No real records, external API or reset operation.
"""
import argparse
import contextlib
import io
import json
from pathlib import Path
import re
import signal
import sys

import test_env
import test_runner

KINDS = ("container", "network", "volume")
EXPECTED_COUNTS = {"container": 5, "network": 1, "volume": 1}


class FitnessError(ValueError):
    pass


def allocate():
    stream = io.StringIO()
    with contextlib.redirect_stdout(stream):
        test_env.create()
    run_id = stream.getvalue().strip()
    if not re.fullmatch(r"[a-f0-9]{12}", run_id):
        raise FitnessError("Sandbox allocation returned an invalid run ID")
    return test_env.load(run_id)


def snapshot(manifest):
    """Inspect only a verified, running owned environment, never a developer stack."""
    if manifest.get("status") != "running":
        raise FitnessError("Sandbox must be running")
    test_env.check_context(manifest)
    test_env.check_config(manifest)
    objects = test_env.verify_objects(manifest, present=True)
    for kind in KINDS:
        if len(objects[kind]) != EXPECTED_COUNTS[kind]:
            raise FitnessError("Sandbox resource count mismatch: " + kind)
    ports = (test_runner.published_port(manifest, "clinic-client", 8081),
             test_runner.published_port(manifest, "clinic-server", 8080))
    values = test_runner.isolated_values(manifest)
    if any(not values.get(key) for key in test_env.KEYS):
        raise FitnessError("Missing generated credentials")
    observations = test_runner.verify_sandbox(manifest)
    if len(observations) != 5:
        raise FitnessError("Sandbox readiness observations incomplete")
    return {
        "run_id": manifest["run_id"],
        "project": manifest["project"],
        "owner": manifest["owner"],
        "daemon": manifest["daemon"],
        "context": manifest["context"],
        "env_file": str((test_env.run_dir(manifest["run_id"]) / "test.env").resolve()),
        "ports": ports,
        "resources": objects,
        "secrets": {key: values[key] for key in test_env.KEYS},
        "readiness_observations": len(observations),
    }


def validate_isolation(left, right):
    """Pure fail-closed checks; never print or serialize ephemeral secrets."""
    for key in ("run_id", "project", "owner", "env_file"):
        if not left.get(key) or not right.get(key) or left[key] == right[key]:
            raise FitnessError("Sandbox identities are not distinct: " + key)
    if (left["daemon"], left["context"]) != (right["daemon"], right["context"]):
        raise FitnessError("Expected the same verified Docker context and daemon")
    for kind in KINDS:
        a, b = left["resources"][kind], right["resources"][kind]
        if (len(a) != EXPECTED_COUNTS[kind] or len(b) != EXPECTED_COUNTS[kind]
                or len(set(a)) != len(a) or len(set(b)) != len(b)
                or set(a) & set(b)):
            raise FitnessError("Resource collision or incomplete resources: " + kind)
    all_ports = list(left["ports"]) + list(right["ports"])
    if (len(all_ports) != 4 or len(set(all_ports)) != 4
            or any(not re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}", p)
                   for p in all_ports)):
        raise FitnessError("Host port collision or non-loopback binding")
    for key in test_env.KEYS:
        if (not left["secrets"].get(key) or not right["secrets"].get(key)
                or left["secrets"][key] == right["secrets"][key]):
            raise FitnessError("Generated credential collision: " + key)
    if left.get("readiness_observations") != 5 or right.get("readiness_observations") != 5:
        raise FitnessError("HTTP or BPMN readiness was not proven for both stacks")
    return {
        "independent_projects": True,
        "independent_volumes": True,
        "independent_networks": True,
        "independent_kafka_containers": True,
        "independent_generated_credentials": True,
        "four_distinct_loopback_ports": True,
        "both_stacks_ready_while_running_together": True,
    }


def exercise_pair():
    """Always attempt safe cleanup of the exact manifests this process created."""
    manifests = []
    result = {"schema_version": 1, "check_id": "QA-03",
              "status": "FAILED", "run_ids": [], "checks": {},
              "cleanup": [], "failure_type": None}
    try:
        # Start sequentially to reuse Docker image-build cache; both remain
        # running during the verification of resource, port and process isolation.
        for _ in range(2):
            manifest = allocate()
            manifests.append(manifest)
            result["run_ids"].append(manifest["run_id"])
            test_env.start(manifest)
        a, b = [snapshot(test_env.load(item["run_id"])) for item in manifests]
        result["checks"] = validate_isolation(a, b)
    except (test_env.SandboxError, test_runner.RunnerError, FitnessError,
            OSError, ValueError, KeyError, KeyboardInterrupt) as exc:
        # Do not publish exception messages from a future external adapter.
        result["failure_type"] = type(exc).__name__
        print("QA-03 failed: " + type(exc).__name__, file=sys.stderr)
    finally:
        for item in reversed(manifests):
            run_id = item["run_id"]
            try:
                # The controller checks daemon, manifest, config, project labels
                # and actual resource ownership before issuing Compose down.
                test_env.stop(test_env.load(run_id))
                if any(test_env.docker_objects(item).values()):
                    raise FitnessError("Resources remain after owned cleanup")
                result["cleanup"].append({"run_id": run_id, "status": "PASSED"})
            except (test_env.SandboxError, FitnessError, OSError, ValueError,
                    KeyError) as exc:
                result["cleanup"].append({"run_id": run_id, "status": "FAILED",
                                          "failure_type": type(exc).__name__})
                print("QA-03 cleanup refused for owned run " + run_id, file=sys.stderr)
    if (len(manifests) == 2 and result["checks"]
            and len(result["cleanup"]) == 2
            and all(item["status"] == "PASSED" for item in result["cleanup"])
            and result["failure_type"] is None):
        result["status"] = "PASSED"
    return result


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, help="Write sanitized JSON evidence")
    args = cli.parse_args(argv)
    result = exercise_pair()
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                               encoding="utf-8")
    print("QA-03 parallel sandbox isolation: " + result["status"])
    return 0 if result["status"] == "PASSED" else 1


if __name__ == "__main__":
    signal.signal(signal.SIGTERM,
                  lambda _signal, _frame: (_ for _ in ()).throw(KeyboardInterrupt()))
    sys.exit(main())
