"""Offline regression contracts for QA-07 restart port refresh
and offset-reset permission."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import test_queued_order_recovery as queued
import test_kafka_crash_window as crash


class RecoveryPortTests(unittest.TestCase):

    def test_camunda_client_uses_current_port_after_restart(self):
        values = {
            "CAMUNDA_USER": "test",
            "CAMUNDA_PASSWORD": "mock",
        }

        with mock.patch.object(
            queued, "require_owned"
        ) as ownership, mock.patch.object(
            queued.test_runner,
            "published_port",
            side_effect=[
                "http://127.0.0.1:31001",
                "http://127.0.0.1:32002",
            ],
        ) as current:

            first = queued.camunda_after_restart(
                {"run_id": "mock"}, values
            )
            second = queued.camunda_after_restart(
                {"run_id": "mock"}, values
            )

        self.assertNotEqual(first.base, second.base)
        self.assertEqual(
            second.base,
            "http://127.0.0.1:32002/engine-rest",
        )
        self.assertEqual(ownership.call_count, 2)
        self.assertEqual(current.call_count, 2)

    def test_port_lookup_and_ownership_failure_do_not_fall_back(self):
        with mock.patch.object(
            queued,
            "require_owned",
            side_effect=ValueError("not owned"),
        ):
            with self.assertRaises(ValueError):
                queued.camunda_after_restart({}, {})

        with mock.patch.object(
            queued, "require_owned"
        ), mock.patch.object(
            queued.test_runner,
            "published_port",
            side_effect=ValueError("port missing"),
        ):
            with self.assertRaisesRegex(ValueError, "port missing"):
                queued.camunda_after_restart({}, {})


class CrashAuthorizationTests(unittest.TestCase):

    def setUp(self):
        self.repo = "test-owner/test-repository"
        self.base = "target-branch"
        self.review = "source-branch"

        self.env = {
            "GITHUB_ACTIONS": "true",
            "CLINIC_ALLOW_OFFSET_RESET_IN_CI": "1",
            "CLINIC_REQUIRE_PREBUILT": "1",
            "GITHUB_REPOSITORY": self.repo,
            "GITHUB_EVENT_NAME": "pull_request",
            "GITHUB_HEAD_REF": self.review,
            "GITHUB_BASE_REF": self.base,
            "GITHUB_REF": "refs/pull/12/merge",
        }

        self.event = {
            "pull_request": {
                "number": 12,
                "head": {
                    "ref": self.review,
                    "repo": {"full_name": self.repo},
                },
                "base": {
                    "ref": self.base,
                    "repo": {"full_name": self.repo},
                },
            }
        }

    def test_valid_authorized_context_is_allowed(self):
        self.assertTrue(
            crash.authorized_ci_event(self.env, self.event)
        )

    def test_authorization_is_independent_of_branch_names(self):
        for source, target in (
            ("feature/example", "integration"),
            ("bugfix/example", "release"),
            ("review/example", "development"),
        ):
            with self.subTest(source=source, target=target):
                env = {
                    **self.env,
                    "GITHUB_HEAD_REF": source,
                    "GITHUB_BASE_REF": target,
                }

                event = json.loads(json.dumps(self.event))
                event["pull_request"]["head"]["ref"] = source
                event["pull_request"]["base"]["ref"] = target

                self.assertTrue(
                    crash.authorized_ci_event(env, event)
                )

    def test_forged_and_untrusted_contexts_are_rejected(self):
        for key, wrong in (
            ("GITHUB_ACTIONS", "false"),
            ("CLINIC_ALLOW_OFFSET_RESET_IN_CI", "0"),
            ("CLINIC_REQUIRE_PREBUILT", "0"),
            ("GITHUB_REPOSITORY", "untrusted/fork"),
            ("GITHUB_HEAD_REF", "different-source"),
            ("GITHUB_BASE_REF", "different-target"),
            ("GITHUB_REF", "refs/pull/999/merge"),
            ("GITHUB_EVENT_NAME", "workflow_dispatch"),
        ):
            with self.subTest(key=key):
                self.assertFalse(
                    crash.authorized_ci_event(
                        {**self.env, key: wrong},
                        self.event,
                    )
                )

        for change in (
            {"number": 99},
            {
                "head": {
                    "ref": self.review,
                    "repo": {"full_name": "fork/untrusted"},
                }
            },
            {
                "base": {
                    "ref": "different-target",
                    "repo": {"full_name": self.repo},
                }
            },
        ):
            with self.subTest(change=change):
                event = json.loads(json.dumps(self.event))
                event["pull_request"].update(change)

                self.assertFalse(
                    crash.authorized_ci_event(self.env, event)
                )

        self.assertFalse(
            crash.authorized_ci_event(self.env, {})
        )

    def test_allocation_refuses_missing_or_invalid_event(self):
        with mock.patch.dict(os.environ, self.env, clear=True):
            with self.assertRaises(crash.CrashWindowError):
                crash.require_reset_authorized_for_allocation()

        with tempfile.TemporaryDirectory() as folder:
            filename = Path(folder) / "event.json"
            filename.write_text("{", encoding="utf-8")

            env = {
                **self.env,
                "GITHUB_EVENT_PATH": str(filename),
            }

            with mock.patch.dict(os.environ, env, clear=True):
                with self.assertRaises(crash.CrashWindowError):
                    crash.require_reset_authorized_for_allocation()

            filename.write_text(
                json.dumps(self.event),
                encoding="utf-8",
            )

            with mock.patch.dict(os.environ, env, clear=True):
                crash.require_reset_authorized_for_allocation()

    def test_reset_requires_ownership_even_with_trusted_context(self):
        with mock.patch.object(
            crash, "require_reset_authorized_for_allocation"
        ), mock.patch.object(
            crash,
            "require_owned",
            side_effect=ValueError("not owned"),
        ):
            with self.assertRaises(ValueError):
                crash.require_reset_authorized({
                    "project": "clinic-test-not-owned",
                    "run_id": "not-owned",
                })


if __name__ == "__main__":
    unittest.main()
