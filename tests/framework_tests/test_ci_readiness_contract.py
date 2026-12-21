"""QA-07 readiness contracts; fully mocked, no Docker daemon or network required."""
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from types import SimpleNamespace

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import test_env
from tests.system.framework import readiness_parity as readiness


CONFIG = {
    "services": {
        "clinic-client": {"ports": [{"host_ip": "127.0.0.1", "published": "80"}]},
        "kafka": {"ports": [{"host_ip": "127.0.0.1", "published": "9092"}]},
        "postgres": {},
    }
}
OWNED = {"status": "running", "run_id": "abcdef123456"}


class SourceReadinessContracts(unittest.TestCase):
    def test_renders_committed_development_config_without_changing_user_env(self):
        def fake_run(args, **kwargs):
            self.assertEqual(args[:4],
                             ["docker", "compose", "--project-name", "clinic-source-parity"])
            self.assertEqual(args[-3:], ["config", "--format", "json"])
            root = Path(kwargs["cwd"])
            self.assertTrue((root / "docker-compose.yml").is_file())
            self.assertTrue((root / ".env").is_file())
            self.assertEqual((root / ".env").read_bytes(),
                             (test_env.ROOT / ".env.example").read_bytes())
            self.assertNotIn("POSTGRES_USER", kwargs["env"])
            self.assertNotIn("COMPOSE_FILE", kwargs["env"])
            self.assertNotIn("CLINIC_TEST_RUN_ID", kwargs["env"])
            self.assertFalse(kwargs["check"])
            return SimpleNamespace(returncode=0, stdout=json.dumps(CONFIG), stderr="")

        with patch.dict(os.environ, {
            "POSTGRES_USER": "override-not-allowed",
            "COMPOSE_FILE": "/other/project.yml",
            "CLINIC_TEST_RUN_ID": "external",
        }), patch.object(readiness.subprocess, "run", side_effect=fake_run) as called:
            self.assertEqual(readiness.render_development_compose(), CONFIG)
            self.assertEqual(called.call_count, 1)
        self.assertEqual(
            len(readiness.published_ports(CONFIG)), 2
        )

    def test_refuses_failed_compose_without_leaking_interpolated_diagnostics(self):
        with patch.object(readiness.subprocess, "run",
                          return_value=SimpleNamespace(
                              returncode=14, stdout="", stderr="SECRET=not-for-logs")):
            with self.assertRaises(readiness.ReadinessParityError) as failure:
                readiness.render_development_compose()
            self.assertNotIn("SECRET", str(failure.exception))

    def test_refuses_malformed_json_and_missing_services(self):
        for output in ("not json", "[]", '{"other": 1}'):
            with self.subTest(output=output), patch.object(
                    readiness.subprocess, "run",
                    return_value=SimpleNamespace(
                        returncode=0, stdout=output, stderr="")):
                with self.assertRaises(readiness.ReadinessParityError):
                    readiness.render_development_compose()

    def test_port_source_parser_rejects_bad_structures(self):
        for config in (None, {}, {"services": []},
                       {"services": {"kafka": "unknown"}},
                       {"services": {"kafka": {"ports": "9092"}}},
                       {"services": {"kafka": {"ports": ["0.0.0.0:9092"]}}}):
            with self.subTest(config=config), self.assertRaises(
                    readiness.ReadinessParityError):
                readiness.published_ports(config)

    def test_owned_execution_checks_context_labels_before_any_docker_command(self):
        with patch.object(test_env, "check_context") as context, patch.object(
                test_env, "check_config") as config, patch.object(
                test_env, "verify_objects") as objects, patch.object(
                test_env, "compose", return_value="ready") as compose:
            self.assertEqual(readiness.owned_compose(
                OWNED, "exec", "-T", "postgres", "pg_isready"), "ready")
            context.assert_called_once_with(OWNED)
            config.assert_called_once_with(OWNED)
            objects.assert_called_once_with(OWNED, present=True)
            compose.assert_called_once_with(OWNED, "exec", "-T", "postgres",
                                            "pg_isready")

    def test_owned_execution_fails_closed(self):
        with patch.object(test_env, "compose") as command:
            with self.assertRaises(test_env.SandboxError):
                readiness.owned_compose({"status": "created"}, "ps")
            command.assert_not_called()
        with patch.object(test_env, "check_context",
                          side_effect=test_env.SandboxError("wrong daemon")), patch.object(
                test_env, "compose") as command:
            with self.assertRaises(test_env.SandboxError):
                readiness.owned_compose(OWNED, "ps")
            command.assert_not_called()
        with patch.object(test_env, "check_context"), patch.object(
                test_env, "check_config"), patch.object(
                test_env, "verify_objects",
                side_effect=test_env.SandboxError("unowned resource")), patch.object(
                test_env, "compose") as command:
            with self.assertRaises(test_env.SandboxError):
                readiness.owned_compose(OWNED, "ps")
            command.assert_not_called()


if __name__ == "__main__":
    unittest.main()
