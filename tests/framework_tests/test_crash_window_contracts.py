"""Independent safety contract for controlled CI-only Kafka offset rewind.

This unit suite uses mocks and does NOT run Docker or modify Kafka.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import test_kafka_crash_window as crash


class KafkaCrashWindowSafetyContracts(unittest.TestCase):
    def setUp(self):
        self.manifest = {
            "run_id": "abcdef123456",
            "status": "running",
            "project": "clinic-test-abcdef123456",
        }
        self.repo = "test-owner/test-repository"
        self.event = {
            "pull_request": {
                "number": 12,
                "head": {
                    "ref": "source-branch",
                    "repo": {"full_name": self.repo},
                },
                "base": {
                    "ref": "target-branch",
                    "repo": {"full_name": self.repo},
                },
            },
        }
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        event_path = Path(temporary.name) / "event.json"
        event_path.write_text(json.dumps(self.event), encoding="utf-8")
        self.ci = {
            "GITHUB_ACTIONS": "true",
            "CLINIC_ALLOW_OFFSET_RESET_IN_CI": "1",
            "CLINIC_REQUIRE_PREBUILT": "1",
            "GITHUB_REPOSITORY": self.repo,
            "GITHUB_EVENT_NAME": "pull_request",
            "GITHUB_REF": "refs/pull/12/merge",
            "GITHUB_HEAD_REF": "source-branch",
            "GITHUB_BASE_REF": "target-branch",
            "GITHUB_EVENT_PATH": str(event_path),
        }

    def test_denies_allocation_without_explicit_ci_opt_in(self):
        for env in ({}, {"GITHUB_ACTIONS": "true"},
                    {"CLINIC_ALLOW_OFFSET_RESET_IN_CI": "1"}):
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True):
                with self.assertRaises(crash.CrashWindowError):
                    crash.require_reset_authorized_for_allocation()

    def test_rejects_inconsistent_or_disabled_ci_context_before_allocation(self):
        for key, wrong in (
            ("GITHUB_REF", "refs/pull/999/merge"),
            ("GITHUB_REPOSITORY", "other/test-repository"),
            ("GITHUB_HEAD_REF", "other-source"),
            ("GITHUB_BASE_REF", "other-target"),
            ("CLINIC_REQUIRE_PREBUILT", "0"),
            ("CLINIC_ALLOW_OFFSET_RESET_IN_CI", "0"),
        ):
            env = dict(self.ci)
            env[key] = wrong
            with self.subTest(key=key), patch.dict(os.environ, env, clear=True):
                with self.assertRaises(crash.CrashWindowError):
                    crash.require_reset_authorized_for_allocation()

    def test_owned_generated_project_is_required(self):
        with patch.dict(os.environ, self.ci, clear=True):
            with patch.object(crash, "require_owned") as owner:
                crash.require_reset_authorized(self.manifest)
                owner.assert_called_once_with(self.manifest)
            wrong = dict(self.manifest, project="developer-stack")
            with patch.object(crash, "require_owned"):
                with self.assertRaises(crash.CrashWindowError):
                    crash.require_reset_authorized(wrong)

    def test_group_offset_parser_requires_unique_partition_zero(self):
        raw = ("GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\n"
               "lab order-topic 0 7 7 0 - - -\n")
        self.assertEqual(crash.parse_lab_offset(raw), 7)
        invalid = (
            "",
            "lab other-topic 0 7 7 0 - - -",
            "lab order-topic 1 7 7 0 - - -",
            "lab order-topic 0 - 7 0 - - -",
            raw + "lab order-topic 0 9 9 0 - - -\n",
        )
        for line in invalid:
            with self.subTest(line=line), self.assertRaises(
                    crash.CrashWindowError):
                crash.parse_lab_offset(line)

    def test_active_consumer_prevents_any_reset_command(self):
        with patch.dict(os.environ, self.ci, clear=True), patch.object(
                crash, "require_owned"), patch.object(
                crash, "owned", return_value="running-container") as docker:
            with self.assertRaisesRegex(crash.CrashWindowError, "consumer runs"):
                crash.reset_once(self.manifest)
            self.assertEqual(docker.call_count, 1)
            self.assertEqual(docker.call_args.args[1:],
                             ("ps", "--status", "running", "-q", "clinic-server"))

    def test_reset_command_is_fixed_to_owned_lab_group_and_order_topic(self):
        with patch.dict(os.environ, self.ci, clear=True), patch.object(
                crash, "require_owned"), patch.object(
                crash, "owned", side_effect=["", ""]) as docker:
            self.assertTrue(crash.reset_once(self.manifest))
        self.assertEqual(docker.call_count, 2)
        argv = docker.call_args.args
        self.assertIn("--execute", argv)
        self.assertIn("--to-earliest", argv)
        self.assertEqual(argv[argv.index("--group") + 1], "lab")
        self.assertEqual(argv[argv.index("--topic") + 1], "order-topic")

    def test_rejects_unowned_resources_before_reset(self):
        with patch.dict(os.environ, self.ci, clear=True), patch.object(
                crash, "require_owned",
                side_effect=crash.test_env.SandboxError("Unowned network")
        ), patch.object(crash, "owned") as docker:
            with self.assertRaises(crash.test_env.SandboxError):
                crash.reset_once(self.manifest)
            docker.assert_not_called()


if __name__ == "__main__":
    unittest.main()
