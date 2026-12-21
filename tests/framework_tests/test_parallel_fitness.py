"""QA-03 separation contract tests; never call Docker or start the application."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("clinic_parallel_fitness", SCRIPTS / "test_parallel_isolation.py")
fitness = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fitness)


def fixture(name):
    return {
        "run_id": name, "project": "clinic-test-" + name,
        "owner": name * 2 + name[:8], "daemon": "same-engine",
        "context": "same-context", "env_file": "/tmp/" + name + "/test.env",
        "ports": ("http://127.0.0.1:" + ("31001" if name == "a" else "32001"),
                  "http://127.0.0.1:" + ("31002" if name == "a" else "32002")),
        "resources": {"container": [name + str(n) for n in range(5)],
                      "network": [name + "-net"], "volume": [name + "-postgres"]},
        "secrets": {key: name + "-generated-" + key for key in fitness.test_env.KEYS},
        "readiness_observations": 5,
    }


class IsolationFitnessTests(unittest.TestCase):
    def test_disjoint_owned_running_stacks_accepted(self):
        result = fitness.validate_isolation(fixture("a"), fixture("b"))
        self.assertTrue(all(result.values()))

    def test_duplicate_identity_and_resources_are_rejected(self):
        for key in ("run_id", "project", "owner", "env_file"):
            other = fixture("b")
            other[key] = fixture("a")[key]
            with self.subTest(key=key), self.assertRaises(fitness.FitnessError):
                fitness.validate_isolation(fixture("a"), other)
        for kind in fitness.KINDS:
            other = fixture("b")
            other["resources"][kind][0] = fixture("a")["resources"][kind][0]
            with self.subTest(kind=kind), self.assertRaisesRegex(fitness.FitnessError, "Resource"):
                fitness.validate_isolation(fixture("a"), other)

    def test_port_and_secret_collisions_are_rejected(self):
        other = fixture("b")
        other["ports"] = fixture("a")["ports"]
        with self.assertRaisesRegex(fitness.FitnessError, "port"):
            fitness.validate_isolation(fixture("a"), other)
        other = fixture("b")
        other["secrets"][fitness.test_env.KEYS[0]] = fixture("a")["secrets"][fitness.test_env.KEYS[0]]
        with self.assertRaisesRegex(fitness.FitnessError, "credential"):
            fitness.validate_isolation(fixture("a"), other)
        other = fixture("b")
        other["readiness_observations"] = 4
        with self.assertRaisesRegex(fitness.FitnessError, "readiness"):
            fitness.validate_isolation(fixture("a"), other)

    def test_failed_runtime_attempt_cleans_both_owned_runs_without_false_pass(self):
        one, two = {"run_id": "a1b2c3d4e5f6"}, {"run_id": "b1c2d3e4f5a6"}
        with patch.object(fitness, "allocate", side_effect=[one, two]), patch.object(
                fitness.test_env, "start"), patch.object(
                fitness, "snapshot", side_effect=fitness.FitnessError("broken")), patch.object(
                fitness.test_env, "load", side_effect=lambda run_id: {"run_id": run_id}), patch.object(
                fitness.test_env, "stop") as stop, patch.object(
                fitness.test_env, "docker_objects",
                return_value={"container": [], "network": [], "volume": []}):
            output = fitness.exercise_pair()
        self.assertEqual(output["status"], "FAILED")
        self.assertEqual(stop.call_count, 2)
        self.assertTrue(all(item["status"] == "PASSED" for item in output["cleanup"]))
        self.assertEqual(output["failure_type"], "FitnessError")

    def test_cleanup_refusal_is_a_failure_even_after_successful_check(self):
        one, two = {"run_id": "a1b2c3d4e5f6"}, {"run_id": "b1c2d3e4f5a6"}
        with patch.object(fitness, "allocate", side_effect=[one, two]), patch.object(
                fitness.test_env, "start"), patch.object(
                fitness, "snapshot", side_effect=[fixture("a"), fixture("b")]), patch.object(
                fitness.test_env, "load", side_effect=lambda run_id: {"run_id": run_id}), patch.object(
                fitness.test_env, "stop", side_effect=fitness.test_env.SandboxError("wrong owner")):
            output = fitness.exercise_pair()
        self.assertEqual(output["status"], "FAILED")
        self.assertEqual(len(output["cleanup"]), 2)
        self.assertTrue(all(item["status"] == "FAILED" for item in output["cleanup"]))


if __name__ == "__main__":
    unittest.main()
