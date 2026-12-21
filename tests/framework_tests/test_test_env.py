"""Fail-closed tests for the disposable Compose test runner.

Unit tests use mocks: they never contact Docker or mutate developer resources.
"""
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "test_env.py"
spec = importlib.util.spec_from_file_location("clinic_test_env", SCRIPT)
sandbox = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sandbox)


class SandboxSafetyTests(unittest.TestCase):
    def setUp(self):
        # Mocked unit fixtures must not inherit CI's production-image requirement.
        # Tests of that requirement opt in explicitly using patch.dict.
        ci = patch.dict(os.environ, {"CLINIC_REQUIRE_PREBUILT": "0"})
        ci.start()
        self.addCleanup(ci.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.runs = Path(self.temp.name) / "runs"
        self.runs.mkdir()
        original = sandbox.RUNS
        sandbox.RUNS = self.runs
        self.addCleanup(setattr, sandbox, "RUNS", original)
        self.run_id = "a1b2c3d4e5f6"
        self.folder = self.runs / self.run_id
        self.folder.mkdir()
        sandbox.generated_environment(self.folder / "test.env")
        self.manifest = {
            "version": 1, "run_id": self.run_id,
            "project": "clinic-test-" + self.run_id,
            "owner": "0123456789abcdef0123456789abcdef",
            "context": "test-context", "daemon": "test-daemon",
            "status": "created",
        }
        sandbox.save(self.manifest)

    def test_command_reports_known_rate_limit_without_leaking_secrets(self):
        outcome = SimpleNamespace(returncode=1, stdout="secret-sample",
                                  stderr="Maven failed status: 429 secret-sample")
        with patch.object(sandbox.subprocess, "run", return_value=outcome):
            with self.assertRaisesRegex(sandbox.SandboxError, "HTTP 429") as caught:
                sandbox.command(["docker", "compose", "config"])
        self.assertNotIn("secret-sample", str(caught.exception))

    def test_manifest_roundtrip_and_private_files(self):
        loaded = sandbox.load(self.run_id)
        self.assertEqual(loaded, self.manifest)
        if os.name == "posix":
            self.assertEqual((self.folder / "test.env").stat().st_mode & 0o777, 0o600)
            self.assertEqual((self.folder / "manifest.json").stat().st_mode & 0o777, 0o600)

    def test_path_traversal_and_bad_manifest_refused(self):
        for item in ("../other", "ABCDEF123456", "", "a" * 13, "../../.env"):
            with self.assertRaises(sandbox.SandboxError):
                sandbox.run_dir(item)
        self.manifest["project"] = "default"
        sandbox.save(self.manifest)
        with self.assertRaisesRegex(sandbox.SandboxError, "identity mismatch"):
            sandbox.load(self.run_id)

    def test_generated_secrets_are_unique_and_not_development_defaults(self):
        again = self.folder / "second.env"
        sandbox.generated_environment(again)
        first = (self.folder / "test.env").read_text()
        second = again.read_text()
        for key in sandbox.KEYS:
            a = [v for v in first.splitlines() if v.startswith(key + "=")]
            b = [v for v in second.splitlines() if v.startswith(key + "=")]
            self.assertEqual(len(a), 1)
            self.assertEqual(len(b), 1)
            self.assertNotEqual(a[0], b[0])
            self.assertNotIn("change-me-local-only", a[0])
        self.assertIn("CLINIC_FLYWAY_BASELINE_ON_MIGRATE=false", first)

    def test_shell_variables_cannot_override_generated_credentials(self):
        with patch.dict(os.environ, {
            "POSTGRES_PASSWORD": "persistent-dev-secret",
            "COMPOSE_PROJECT_NAME": "developer-project",
            "COMPOSE_FILE": "developer-compose.yml",
            "CLINIC_INTERNAL_TOKEN": "developer-token",
        }):
            env = sandbox.environ(self.manifest)
        self.assertNotIn("POSTGRES_PASSWORD", env)
        self.assertNotIn("CLINIC_INTERNAL_TOKEN", env)
        self.assertNotIn("COMPOSE_PROJECT_NAME", env)
        self.assertNotIn("COMPOSE_FILE", env)
        self.assertEqual(env["CLINIC_TEST_RUN_ID"], self.run_id)
        self.assertEqual(env["CLINIC_TEST_OWNER"], self.manifest["owner"])

    def valid_config(self):
        labels = {sandbox.LABEL_OWNER: self.manifest["owner"],
                  sandbox.LABEL_RUN: self.run_id}
        services = {}
        for service in sandbox.EXPECTED:
            item = {"container_name": f"clinic-test-{self.run_id}-{service}",
                    "labels": labels.copy(), "environment": {}}
            if service in ("clinic-client", "clinic-server"):
                item["ports"] = [{"target": 8081 if service == "clinic-client" else 8080,
                                  "host_ip": "127.0.0.1"}]
            services[service] = item
        contents = (self.folder / "test.env").read_text()
        secrets = dict(x.split("=", 1) for x in contents.splitlines()
                       if x and not x.startswith("#") and "=" in x)
        services["postgres"]["environment"]["POSTGRES_PASSWORD"] = secrets["POSTGRES_PASSWORD"]
        services["clinic-client"]["environment"]["CLINIC_INTERNAL_TOKEN"] = secrets["CLINIC_INTERNAL_TOKEN"]
        return {"name": self.manifest["project"], "services": services,
                "volumes": {"postgres_data": {"labels": labels.copy()}},
                "networks": {"clinic-network": {"labels": labels.copy()}}}

    def check(self, config):
        with patch.object(sandbox, "compose", return_value=json.dumps(config)):
            return sandbox.check_config(self.manifest)

    def test_expected_config_is_accepted(self):
        self.assertEqual(self.check(self.valid_config())["name"], self.manifest["project"])

    def test_fixed_or_non_loopback_published_port_is_refused(self):
        for bad in ({"published": "80"}, {"host_ip": "0.0.0.0"}, {"host_ip": "::"}):
            config = self.valid_config()
            config["services"]["clinic-client"]["ports"][0].update(bad)
            with self.subTest(bad=bad), self.assertRaisesRegex(sandbox.SandboxError, "Unsafe test port"):
                self.check(config)

    def test_unexpected_service_or_external_volume_is_refused(self):
        config = self.valid_config()
        config["services"]["unreviewed-app"] = {}
        with self.assertRaisesRegex(sandbox.SandboxError, "Unexpected Compose"):
            self.check(config)
        config = self.valid_config()
        config["volumes"]["postgres_data"]["external"] = True
        with self.assertRaisesRegex(sandbox.SandboxError, "Unowned or external"):
            self.check(config)

    def test_wrong_owner_and_credential_override_are_refused(self):
        config = self.valid_config()
        config["services"]["kafka"]["labels"][sandbox.LABEL_OWNER] = "not-ours"
        with self.assertRaisesRegex(sandbox.SandboxError, "Missing test ownership"):
            self.check(config)
        config = self.valid_config()
        config["services"]["postgres"]["environment"]["POSTGRES_PASSWORD"] = "developer-secret"
        with self.assertRaisesRegex(sandbox.SandboxError, "credentials were overridden"):
            self.check(config)

    def test_cleanup_refuses_unowned_container_before_any_compose_command(self):
        with patch.object(sandbox, "docker_objects",
                          return_value={"container": ["foreign"], "network": [], "volume": []}), patch.object(
                          sandbox, "docker",
                          return_value=json.dumps([{"Name": "/clinic-test-" + self.run_id + "-postgres",
                                                    "Config": {"Labels": {
                                                        "com.docker.compose.project": self.manifest["project"],
                                                        sandbox.LABEL_OWNER: "foreign-owner",
                                                        sandbox.LABEL_RUN: self.run_id,
                                                    }}}])):
            with self.assertRaisesRegex(sandbox.SandboxError, "Unowned container"):
                sandbox.verify_objects(self.manifest)

    def test_cleanup_fails_closed_before_running_down(self):
        with patch.object(sandbox, "check_context"), patch.object(sandbox, "check_config"), patch.object(
                sandbox, "verify_objects", side_effect=sandbox.SandboxError("Unowned network")), patch.object(
                sandbox, "compose") as command:
            with self.assertRaisesRegex(sandbox.SandboxError, "Unowned network"):
                sandbox.stop(self.manifest)
            command.assert_not_called()

    def test_context_change_refused(self):
        with patch.object(sandbox, "prerequisites", return_value=("default", "other-daemon")):
            with self.assertRaisesRegex(sandbox.SandboxError, "context/daemon"):
                sandbox.check_context(self.manifest)

    def test_start_rejects_existing_resources_without_mutation(self):
        with patch.object(sandbox, "check_context"), patch.object(sandbox, "check_config"), patch.object(
                sandbox, "docker_objects",
                return_value={"container": [], "network": ["preexisting"], "volume": []}), patch.object(
                sandbox, "compose") as command:
            with self.assertRaisesRegex(sandbox.SandboxError, "already started or test resources exist"):
                sandbox.start(self.manifest)
            command.assert_not_called()


    def test_ci_requires_verified_prebuilt_identity_before_docker(self):
        with patch.dict(os.environ, {"CLINIC_REQUIRE_PREBUILT": "1"}, clear=True):
            with patch.object(sandbox, "prerequisites") as prereq:
                with self.assertRaisesRegex(sandbox.SandboxError, "prebuilt image identity"):
                    sandbox.create()
                prereq.assert_not_called()
        with patch.dict(os.environ, {
            "CLINIC_REQUIRE_PREBUILT": "1",
            "CLINIC_CI_IMAGE_TAG": "not-a-commit",
        }, clear=True):
            with patch.object(sandbox, "prerequisites") as prereq:
                with self.assertRaisesRegex(sandbox.SandboxError, "prebuilt image identity"):
                    sandbox.create()
                prereq.assert_not_called()
        with patch.dict(os.environ, {
            "CLINIC_REQUIRE_PREBUILT": "1",
            "CLINIC_CI_IMAGE_TAG": "a" * 40,
            "GITHUB_ACTIONS": "true", "GITHUB_SHA": "b" * 40,
        }, clear=True):
            with patch.object(sandbox, "prerequisites") as prereq:
                with self.assertRaisesRegex(sandbox.SandboxError, "prebuilt image identity"):
                    sandbox.create()
                prereq.assert_not_called()

    def test_ci_refuses_legacy_run_id_before_contacting_docker(self):
        env = {
            "CLINIC_REQUIRE_PREBUILT": "1",
            "CLINIC_CI_IMAGE_TAG": "a" * 40,
            "GITHUB_ACTIONS": "true", "GITHUB_SHA": "a" * 40,
        }
        with patch.dict(os.environ, env), patch.object(
                sandbox, "prerequisites") as prereq:
            with self.assertRaisesRegex(
                    sandbox.SandboxError, "Required CI prebuilt image identity mismatch"):
                sandbox.load(self.run_id)
            prereq.assert_not_called()
        with patch.dict(os.environ, env), patch.object(
                sandbox, "check_context") as context:
            with self.assertRaisesRegex(
                    sandbox.SandboxError, "Required CI prebuilt image identity mismatch"):
                sandbox.start(self.manifest)
            context.assert_not_called()

    def test_ci_refuses_mismatched_existing_prebuilt_tag(self):
        self.manifest["prebuilt_tag"] = "b" * 40
        env = {
            "CLINIC_REQUIRE_PREBUILT": "1",
            "CLINIC_CI_IMAGE_TAG": "a" * 40,
            "GITHUB_ACTIONS": "true", "GITHUB_SHA": "a" * 40,
        }
        with patch.dict(os.environ, env):
            with self.assertRaisesRegex(sandbox.SandboxError, "identity mismatch"):
                sandbox.assert_required_prebuilt(self.manifest)

    def test_prebuilt_compose_uses_owned_fixed_overlay(self):
        self.manifest["prebuilt_tag"] = "a" * 40
        with patch.dict(os.environ, {"COMPOSE_FILE": "foreign.yml",
                                     "CLINIC_CI_IMAGE_TAG": "b" * 40}):
            with patch.object(sandbox, "command", return_value="") as runner:
                sandbox.compose(self.manifest, "ps")
        argv = runner.call_args.args[0]
        self.assertIn(str(sandbox.PREBUILT_OVERRIDE), argv)
        self.assertNotIn("foreign.yml", argv)
        self.assertEqual(runner.call_args.kwargs["env"]["CLINIC_CI_IMAGE_TAG"], "a" * 40)

    def test_prebuilt_config_refuses_build_or_remote_pull(self):
        self.manifest["prebuilt_tag"] = "a" * 40
        config = self.valid_config()
        for service in ("clinic-server", "clinic-client"):
            config["services"][service].update({
                "image": f"clinic-ci-{service.removeprefix('clinic-')}:{'a' * 40}",
                "pull_policy": "never"
            })
        self.assertEqual(self.check(config)["name"], self.manifest["project"])
        for bad in (
            {"build": {"context": "."}},
            {"pull_policy": "always"},
            {"image": "untrusted/image:latest"},
        ):
            changed = json.loads(json.dumps(config))
            changed["services"]["clinic-server"].update(bad)
            with self.subTest(bad=bad), self.assertRaisesRegex(
                    sandbox.SandboxError, "prebuilt image config|Prebuilt image config"):
                self.check(changed)

    def test_prebuilt_source_label_required_before_any_stack_start(self):
        self.manifest["prebuilt_tag"] = "a" * 40
        empty = {"container": [], "network": [], "volume": []}
        with patch.object(sandbox, "check_context"), patch.object(
                sandbox, "check_config"), patch.object(
                sandbox, "docker_objects", return_value=empty), patch.object(
                sandbox, "docker", return_value="different-commit"), patch.object(
                sandbox, "compose") as command:
            with self.assertRaisesRegex(sandbox.SandboxError, "Missing or unverified"):
                sandbox.start(self.manifest)
            command.assert_not_called()
        self.assertEqual(self.manifest["status"], "created")

    def test_prebuilt_start_never_builds_or_pulls(self):
        self.manifest["prebuilt_tag"] = "a" * 40
        empty = {"container": [], "network": [], "volume": []}
        with patch.object(sandbox, "check_context"), patch.object(
                sandbox, "check_config"), patch.object(
                sandbox, "docker_objects", return_value=empty), patch.object(
                sandbox, "verify_prebuilt_images"), patch.object(
                sandbox, "verify_objects", return_value=empty), patch.object(
                sandbox, "compose", return_value="") as command:
            sandbox.start(self.manifest)
            self.assertIn(
                (self.manifest, "up", "--no-build", "--detach"),
                [call.args for call in command.call_args_list])
            self.assertFalse(any("--build" in call.args for call in command.call_args_list))


if __name__ == "__main__":
    unittest.main()
