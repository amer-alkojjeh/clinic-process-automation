"""Contracts for build-once CI artifacts; no Docker, Maven, network or YAML imports."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/verify-clinic.yml"
COMPOSE = ROOT / "tests/infra/compose.prebuilt.yml"
CONSUMERS = ("compose-runtime", "sandbox-isolation", "system-functional",
             "browser-acceptance", "repeatability")
RECOVERY_CHAIN = (
    ("qa07-flyway", "qa07-flyway-rehearsal.yml",
     "[repeatability, build-runtime-images]"),
    ("qa07-live-kafka", "qa07-live-kafka.yml", "[qa07-flyway, build-runtime-images]"),
    ("qa07-broker-restart", "qa07-kafka-broker-restart.yml", "[qa07-live-kafka, build-runtime-images]"),
    ("qa07-queued-order", "qa07-queued-order-recovery.yml", "[qa07-broker-restart, build-runtime-images]"),
    ("qa07-crash-window", "qa07-kafka-crash-window.yml", "[qa07-queued-order, build-runtime-images]"),
)


class ArtifactFlowError(ValueError):
    pass


def job_blocks(text):
    if text.count("jobs:\n") != 1:
        raise ArtifactFlowError("Missing or ambiguous job graph")
    body = text.split("jobs:\n", 1)[1]
    matches = list(re.finditer(r"(?m)^  ([a-z][a-z0-9_-]*):\s*$", body))
    if not matches:
        raise ArtifactFlowError("Missing or ambiguous job graph")
    result = {}
    for i, match in enumerate(matches):
        name = match.group(1)
        if name in result:
            raise ArtifactFlowError("Duplicate CI job")
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        result[name] = body[match.end():end]
    return result


def assert_workflow(text):
    jobs = job_blocks(text)
    for name in ("server-tests", "client-tests", "build-runtime-images", *CONSUMERS):
        if name not in jobs:
            raise ArtifactFlowError("Missing mandatory job: " + name)
    preflight = jobs.get("verify-contracts")
    if (preflight is None
            or "python3 scripts/test_runner.py unit --suite framework" not in preflight
            or "docker compose -f docker-compose.yml -f tests/infra/compose.prebuilt.yml config --quiet" not in preflight
            or "-f tests/infra/compose.test.yml -f tests/infra/compose.prebuilt.yml config --quiet" not in preflight
            or "needs: verify-contracts" not in jobs["server-tests"]):
        raise ArtifactFlowError("Preflight contract gate is missing or bypassed")
    server, client, build = (jobs[n] for n in
                             ("server-tests", "client-tests", "build-runtime-images"))
    if ("name: clinic-server-jar" not in server
            or "name: clinic-client-jar" not in client
            or "needs: server-tests" not in client
            or "needs: [server-tests, client-tests]" not in build):
        raise ArtifactFlowError("Tested source artifact dependency broken")
    for marker in ("name: clinic-server-jar", "name: clinic-client-jar",
                   "docker build --file clinic-server/Dockerfile.ci",
                   "docker build --file clinic-client/Dockerfile.ci",
                   "docker save", "sha256sum images.tar.gz",
                   "name: clinic-ci-images"):
        if marker not in build:
            raise ArtifactFlowError("Missing reproducible runtime build: " + marker)
    if "mvn " in build or "mvnw" in build:
        raise ArtifactFlowError("Runtime image builder attempted to recompile")
    for name in CONSUMERS:
        job = jobs[name]
        if "build-runtime-images" not in re.search(
                r"(?m)^    needs: ([^\n]+)", job).group(1) if re.search(
                r"(?m)^    needs: ([^\n]+)", job) else True:
            raise ArtifactFlowError("Consumer lacks build dependency: " + name)
        for marker in ("CLINIC_CI_IMAGE_TAG:", "CLINIC_REQUIRE_PREBUILT:",
                       "name: clinic-ci-images", "sha256sum --check",
                       "docker load --input", "org.clinic.build.commit"):
            if marker not in job:
                raise ArtifactFlowError("Consumer is missing image verification: "
                                        + name + " / " + marker)
        if ("docker build " in job or "docker compose up --build" in job
                or " build clinic-server" in job or " build clinic-client" in job
                or " up --build" in job or "mvn " in job or "mvnw" in job):
            raise ArtifactFlowError("Consumer rebuilds tested code: " + name)
    if ("COMPOSE_FILE: docker-compose.yml:tests/infra/compose.prebuilt.yml:tests/infra/compose.ci-runtime.yml"
            not in jobs["compose-runtime"]):
        raise ArtifactFlowError("Compose runtime is not pinned to images or loopback Camunda")
    runtime_overlay = (ROOT / "tests/infra/compose.ci-runtime.yml").read_text()
    if '"127.0.0.1:8080:8080"' not in runtime_overlay:
        raise ArtifactFlowError("Camunda CI port must bind loopback only")
    if "Camunda REST must be reachable only on CI loopback:8080" not in jobs["compose-runtime"]:
        raise ArtifactFlowError("Missing Camunda loopback preflight assertion")
    for job, filename, dependency in RECOVERY_CHAIN:
        if job not in jobs:
            raise ArtifactFlowError("QA-07 stage is missing: " + job)
        if (f"needs: {dependency}" not in jobs[job]
                or f"uses: ./.github/workflows/{filename}" not in jobs[job]
                or "if: ${{ always() && !cancelled() && needs.build-runtime-images.result == 'success' }}" not in jobs[job]):
            raise ArtifactFlowError("QA-07 stage dependency was changed: " + job)
    # The defect-fix branch may be a PR target for isolated review; only
    # pushing to it as well would create a duplicate verification run.
    event_header = text.split("\njobs:\n", 1)[0]
    push = re.search(r"(?ms)^  push:\n(.*?)(?=^  [a-z_]+:|\Z)", event_header)
    if push and re.search(r"(?m)^      - fix/verified-defects-2026-12-07\s*$",
                          push.group(1)):
        raise ArtifactFlowError("Duplicate push and PR verification enabled")
    for name in ("server", "client"):
        dockerfile = (ROOT / f"clinic-{name}/Dockerfile.ci").read_text()
        if ("COPY target/" not in dockerfile or "mvn " in dockerfile
                or "RUN " in dockerfile
                or not re.search(r"FROM eclipse-temurin:17-jre-jammy@sha256:[a-f0-9]{64}", dockerfile)):
            raise ArtifactFlowError("CI runtime Dockerfile is not immutable")
    for name, jar in (
            ("server", "clinic-process-automation-0.0.1-SNAPSHOT.jar"),
            ("client", "clinic-client-0.0.1-SNAPSHOT.jar")):
        ignore = (ROOT / f"clinic-{name}/Dockerfile.ci.dockerignore").read_text()
        active = [line.strip() for line in ignore.splitlines()
                  if line.strip() and not line.startswith("#")]
        if active != ["**", "!target/", f"!target/{jar}"]:
            raise ArtifactFlowError("CI runtime build context is not restricted")
    overlay = COMPOSE.read_text()
    if (overlay.count("build: !reset null") != 2
            or overlay.count("pull_policy: never") != 2):
        raise ArtifactFlowError("CI runtime permits rebuild or registry pull")
    return jobs


def assert_recovery_source(filename, source):
    if ("on:\n  workflow_call:" not in source
            or "  push:" in source or "  workflow_dispatch:" in source
            or "gh api" in source or "sleep 15" in source):
        raise ArtifactFlowError("QA-07 uses cross-workflow polling: " + filename)
    for marker in ("CLINIC_CI_IMAGE_TAG:", "CLINIC_REQUIRE_PREBUILT:",
                   "actions/download-artifact@v4", "name: clinic-ci-images",
                   "sha256sum --check", "docker load --input",
                   "org.clinic.build.commit"):
        if marker not in source:
            raise ArtifactFlowError("QA-07 bypasses artifact verification: "
                                    + filename + " / " + marker)
    if "python3 scripts/test_runner.py unit --suite framework" not in source:
        raise ArtifactFlowError("QA-07 framework safety check removed")
    return True


class ArtifactFlowContracts(unittest.TestCase):
    def test_primary_workflow_builds_once_and_reuses_exact_images(self):
        self.assertEqual(len(assert_workflow(WORKFLOW.read_text())), 14)

    def test_review_pr_target_is_allowed_but_duplicate_push_is_rejected(self):
        source = WORKFLOW.read_text()
        self.assertIn("  pull_request:\n    branches:\n      - main\n      - fix/verified-defects-2026-12-07", source)
        self.assertEqual(len(assert_workflow(source)), 14)
        push_header = "  push:\n    branches:\n      - main\n"
        self.assertIn(push_header, source)
        unsafe = source.replace(push_header,
                                push_header + "      - fix/verified-defects-2026-12-07\n", 1)
        with self.assertRaisesRegex(ArtifactFlowError, "Duplicate push"):
            assert_workflow(unsafe)

    def test_preflight_cannot_be_bypassed_before_maven_downloads(self):
        source = WORKFLOW.read_text()
        changed = source.replace("needs: verify-contracts", "needs: []", 1)
        self.assertNotEqual(source, changed)
        with self.assertRaisesRegex(ArtifactFlowError, "Preflight contract"):
            assert_workflow(changed)
        changed = source.replace(
            "-f tests/infra/compose.prebuilt.yml config --quiet",
            "-f docker-compose.yml config --quiet", 1)
        with self.assertRaisesRegex(ArtifactFlowError, "Preflight contract"):
            assert_workflow(changed)

    def test_missing_ci_camunda_loopback_contract_fails_closed(self):
        source = WORKFLOW.read_text()
        altered = source.replace(
            ":tests/infra/compose.ci-runtime.yml", "", 1)
        self.assertNotEqual(altered, source)
        with self.assertRaisesRegex(ArtifactFlowError, "Camunda"):
            assert_workflow(altered)
        altered = source.replace(
            "Camunda REST must be reachable only on CI loopback:8080",
            "Unchecked Camunda REST endpoint", 1)
        with self.assertRaisesRegex(ArtifactFlowError, "Camunda"):
            assert_workflow(altered)

    def test_missing_build_dependency_is_rejected(self):
        source = WORKFLOW.read_text()
        modified = source.replace("needs: [system-functional, build-runtime-images]",
                                  "needs: system-functional", 1)
        self.assertNotEqual(source, modified)
        with self.assertRaisesRegex(ArtifactFlowError, "build dependency"):
            assert_workflow(modified)

    def test_missing_image_checksum_verification_is_rejected(self):
        source = WORKFLOW.read_text()
        modified = source.replace("sha256sum --check images.tar.gz.sha256",
                                  "echo skipping-check", 1)
        with self.assertRaisesRegex(ArtifactFlowError, "image verification"):
            assert_workflow(modified)

    def test_untested_jar_or_second_compile_is_rejected(self):
        source = WORKFLOW.read_text()
        source = source.replace("name: clinic-client-jar", "name: omitted-jar", 1)
        with self.assertRaisesRegex(ArtifactFlowError, "source artifact"):
            assert_workflow(source)
        source = WORKFLOW.read_text()
        source = source.replace("docker save", "mvn clean package\n          docker save", 1)
        with self.assertRaisesRegex(ArtifactFlowError, "recompile"):
            assert_workflow(source)

    def test_repeated_compose_builds_are_rejected(self):
        original = WORKFLOW.read_text()
        modified = original.replace(
            "run: docker compose --parallel 1 up --no-build --detach",
            "run: docker compose --parallel 1 build clinic-server", 1)
        self.assertNotEqual(original, modified)
        with self.assertRaisesRegex(ArtifactFlowError, "rebuilds"):
            assert_workflow(modified)

    def test_missing_image_identity_or_rebuild_in_consumer_is_rejected(self):
        source = WORKFLOW.read_text()
        modified = source.replace(
            '{{ index .Config.Labels "org.clinic.build.commit" }}',
            '{{ index .Config.Labels "unverified" }}', 1)
        with self.assertRaisesRegex(ArtifactFlowError, "image verification"):
            assert_workflow(modified)
        modified = source.replace("docker load --input", "docker build .\n          docker load --input", 1)
        with self.assertRaisesRegex(ArtifactFlowError, "rebuilds"):
            assert_workflow(modified)


    def test_qa07_is_one_dependency_chain_without_cross_workflow_polling(self):
        for _, filename, _ in RECOVERY_CHAIN:
            source = (ROOT / ".github/workflows" / filename).read_text()
            with self.subTest(filename=filename):
                self.assertTrue(assert_recovery_source(filename, source))

    def test_qa07_polling_and_artifact_bypass_fail_closed(self):
        _, filename, _ = RECOVERY_CHAIN[0]
        source = (ROOT / ".github/workflows" / filename).read_text()
        with self.assertRaisesRegex(ArtifactFlowError, "cross-workflow polling"):
            assert_recovery_source(filename, source + "\n# gh api must not be used")
        altered = source.replace("sha256sum --check", "echo bypassed", 1)
        with self.assertRaisesRegex(ArtifactFlowError, "artifact verification"):
            assert_recovery_source(filename, altered)

    def test_recovery_continues_after_independent_failure_with_build_gate(self):
        source = WORKFLOW.read_text()
        for job, _, dependency in RECOVERY_CHAIN:
            section = job_blocks(source)[job]
            self.assertIn(f"needs: {dependency}", section)
            self.assertIn("always() && !cancelled()", section)
            self.assertIn("needs.build-runtime-images.result == 'success'", section)
        modified = source.replace(
            "always() && !cancelled() && needs.build-runtime-images.result == 'success'",
            "always()", 1)
        self.assertNotEqual(source, modified)
        with self.assertRaisesRegex(ArtifactFlowError, "stage dependency"):
            assert_workflow(modified)

    def test_qa07_missing_dependency_is_blocked(self):
        source = WORKFLOW.read_text()
        changed = source.replace("needs: [qa07-broker-restart, build-runtime-images]",
                                 "needs: [qa07-flyway, build-runtime-images]", 1)
        self.assertNotEqual(source, changed)
        with self.assertRaisesRegex(ArtifactFlowError, "stage dependency"):
            assert_workflow(changed)



if __name__ == "__main__":
    unittest.main()
