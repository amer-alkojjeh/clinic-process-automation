#!/usr/bin/env python3
"""Create, inspect and remove owned disposable Compose test stacks.

This is NOT a general Docker cleanup utility. Recovery tests and Kafka offset
resets are not enabled by this tool.
"""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / ".clinic-test-runs"
COMPOSE = ROOT / "docker-compose.yml"
OVERRIDE = ROOT / "tests" / "infra" / "compose.test.yml"
PREBUILT_OVERRIDE = ROOT / "tests" / "infra" / "compose.prebuilt.yml"
EXPECTED = {"postgres", "clinic-server", "clinic-client", "zookeeper", "kafka"}
LABEL_OWNER = "org.clinic.test.owner"
LABEL_RUN = "org.clinic.test.run"
KEYS = ("POSTGRES_PASSWORD", "CAMUNDA_PASSWORD", "CLINIC_STAFF_PASSWORD",
        "CLINIC_INTERNAL_TOKEN", "CLINIC_STAFF_ASSERTION_SECRET")
RUN_RE = re.compile(r"[a-f0-9]{12}\Z")
IMAGE_TAG_RE = re.compile(r"[a-f0-9]{40}\Z")
PREFIX = "clinic-test-"


class SandboxError(Exception):
    pass


def command(args, env=None):
    completed = subprocess.run(args, cwd=ROOT, env=env, text=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               check=False)
    if completed.returncode:
        # Classify only fixed known diagnostics; never echo raw output, which
        # can include secrets from rendered Compose configurations.
        combined = completed.stdout + "\n" + completed.stderr
        if re.search(r"\b(?:status:\s*429|http(?:/\S+)?\s+429|too many requests)\b",
                     combined, flags=re.IGNORECASE):
            reason = "dependency endpoint rate limited (HTTP 429)"
        else:
            reason = "inspect Docker status and local diagnostic output"
        raise SandboxError(
            f"{args[0]} command failed (exit {completed.returncode}): {reason}"
        )
    return completed.stdout.strip()


def docker(*args, env=None):
    return command(["docker", *args], env=env)


def prerequisites():
    output = docker("compose", "version", "--short")
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", output)
    if not match or tuple(map(int, match.groups())) < (2, 24, 4):
        raise SandboxError("Docker Compose 2.24.4+ is required for !override")
    context = docker("context", "show")
    daemon = docker("info", "--format", "{{.ID}}")
    if not context or not daemon or daemon == "<no value>":
        raise SandboxError("Cannot establish Docker daemon identity")
    return context, daemon


def safe_id(run_id):
    if not RUN_RE.fullmatch(run_id):
        raise SandboxError("Invalid run ID")
    return run_id


def run_dir(run_id):
    safe_id(run_id)
    if RUNS.is_symlink():
        raise SandboxError("Refusing symlinked test run directory")
    folder = RUNS / run_id
    if folder.is_symlink():
        raise SandboxError("Refusing symlinked run")
    return folder


def save(manifest):
    target = run_dir(manifest["run_id"]) / "manifest.json"
    temp = target.with_suffix(".tmp")
    with temp.open("x", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2, sort_keys=True)
        handle.write("\n")
    os.chmod(temp, 0o600)
    temp.replace(target)


def assert_required_prebuilt(manifest):
    """The CI prebuilt requirement cannot be bypassed with an older run ID."""
    if os.environ.get("CLINIC_REQUIRE_PREBUILT") != "1":
        return
    tag = os.environ.get("CLINIC_CI_IMAGE_TAG")
    if (not isinstance(tag, str) or not IMAGE_TAG_RE.fullmatch(tag)
            or manifest.get("prebuilt_tag") != tag
            or (os.environ.get("GITHUB_ACTIONS") == "true"
                and tag != os.environ.get("GITHUB_SHA"))):
        raise SandboxError("Required CI prebuilt image identity mismatch")


def load(run_id):
    folder = run_dir(run_id)
    try:
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise SandboxError("Missing or invalid run manifest") from exc
    if (manifest.get("version") != 1 or manifest.get("run_id") != run_id or
            manifest.get("project") != PREFIX + run_id or
            not re.fullmatch(r"[a-f0-9]{32}", manifest.get("owner", ""))):
        raise SandboxError("Run manifest identity mismatch")
    if not (folder / "test.env").is_file() or (folder / "test.env").is_symlink():
        raise SandboxError("Missing or unsafe generated test environment")
    tag = manifest.get("prebuilt_tag")
    if tag is not None and (not isinstance(tag, str) or not IMAGE_TAG_RE.fullmatch(tag)):
        raise SandboxError("Invalid prebuilt image identity")
    assert_required_prebuilt(manifest)
    return manifest


def environ(manifest):
    env_file = run_dir(manifest["run_id"]) / "test.env"
    env = os.environ.copy()
    # Shell variables must never override the generated isolated configuration.
    for key in ("COMPOSE_FILE", "COMPOSE_PROJECT_NAME", "COMPOSE_PROFILES",
                "COMPOSE_ENV_FILES", "CLINIC_TEST_ENV_FILE", "CLINIC_TEST_OWNER",
                "CLINIC_TEST_RUN_ID", "CLINIC_CI_IMAGE_TAG"):
        env.pop(key, None)
    for line in env_file.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#") and "=" in line:
            env.pop(line.split("=", 1)[0], None)
    env.update({"CLINIC_TEST_ENV_FILE": str(env_file.resolve()),
                "CLINIC_TEST_OWNER": manifest["owner"],
                "CLINIC_TEST_RUN_ID": manifest["run_id"]})
    if manifest.get("prebuilt_tag"):
        env["CLINIC_CI_IMAGE_TAG"] = manifest["prebuilt_tag"]
    return env


def compose(manifest, *args):
    env = environ(manifest)
    files = ["-f", str(COMPOSE), "-f", str(OVERRIDE)]
    if manifest.get("prebuilt_tag"):
        files.extend(("-f", str(PREBUILT_OVERRIDE)))
    return command(["docker", "compose", *files,
                    "--env-file", str((run_dir(manifest["run_id"]) / "test.env").resolve()),
                    "--project-name", manifest["project"], *args], env=env)


def check_context(manifest):
    context, daemon = prerequisites()
    if context != manifest["context"] or daemon != manifest["daemon"]:
        raise SandboxError("Docker context/daemon differs from the run owner")


def check_config(manifest):
    config = json.loads(compose(manifest, "config", "--format", "json"))
    if config.get("name") != manifest["project"] or set(config["services"]) != EXPECTED:
        raise SandboxError("Unexpected Compose project or services")
    for service, data in config["services"].items():
        labels = data.get("labels") or {}
        if labels.get(LABEL_OWNER) != manifest["owner"] or labels.get(LABEL_RUN) != manifest["run_id"]:
            raise SandboxError(f"Missing test ownership labels: {service}")
        if data.get("container_name") != f"{PREFIX}{manifest['run_id']}-{service}":
            raise SandboxError(f"Unexpected container name: {service}")
        ports = data.get("ports") or []
        if service in {"clinic-client", "clinic-server"}:
            expected_port = 8081 if service == "clinic-client" else 8080
            if (len(ports) != 1 or int(ports[0].get("target", -1)) != expected_port or
                    ports[0].get("host_ip") != "127.0.0.1" or
                    ports[0].get("published") not in (None, "", 0, "0")):
                raise SandboxError(f"Unsafe test port mapping: {service}")
        elif ports:
            raise SandboxError(f"Unexpected external test ports: {service}")
    if manifest.get("prebuilt_tag"):
        tag = manifest["prebuilt_tag"]
        for service in ("clinic-server", "clinic-client"):
            settings = config["services"][service]
            if (settings.get("image") != f"clinic-ci-{'server' if service == 'clinic-server' else 'client'}:{tag}"
                    or settings.get("build")
                    or settings.get("pull_policy") != "never"):
                raise SandboxError("Prebuilt image config was replaced or permits rebuild/pull")
    for kind, allowed in (("volumes", {"postgres_data"}), ("networks", {"clinic-network"})):
        if set(config.get(kind, {})) != allowed:
            raise SandboxError(f"Unexpected Compose {kind}")
        for obj in config[kind].values():
            labels = obj.get("labels") or {}
            if (obj.get("external") or labels.get(LABEL_OWNER) != manifest["owner"] or
                    labels.get(LABEL_RUN) != manifest["run_id"]):
                raise SandboxError(f"Unowned or external Compose {kind}")
    env = config["services"]["postgres"]["environment"]
    secrets_now = dict(line.split("=", 1) for line in
                       (run_dir(manifest["run_id"]) / "test.env").read_text().splitlines()
                       if line and not line.startswith("#") and "=" in line)
    if env.get("POSTGRES_PASSWORD") != secrets_now["POSTGRES_PASSWORD"]:
        raise SandboxError("Generated database credentials were overridden")
    if config["services"]["clinic-client"]["environment"].get("CLINIC_INTERNAL_TOKEN") != secrets_now["CLINIC_INTERNAL_TOKEN"]:
        raise SandboxError("Generated service token was overridden")
    return config


def docker_objects(manifest):
    project = manifest["project"]
    return {
        "container": docker("ps", "--all", "--quiet", "--filter",
                            f"label=com.docker.compose.project={project}").splitlines(),
        "network": docker("network", "ls", "--quiet", "--filter",
                          f"label=com.docker.compose.project={project}").splitlines(),
        "volume": docker("volume", "ls", "--quiet", "--filter",
                         f"label=com.docker.compose.project={project}").splitlines(),
    }


def verify_objects(manifest, present=False):
    found = docker_objects(manifest)
    allowed_names = {
        "network": {manifest["project"] + "_clinic-network"},
        "volume": {manifest["project"] + "_postgres_data"},
        "container": {f"{PREFIX}{manifest['run_id']}-{s}" for s in EXPECTED},
    }
    for kind, ids in found.items():
        for item in ids:
            record = json.loads(docker(kind, "inspect", item))[0]
            labels = ((record.get("Config") or {}).get("Labels") if kind == "container"
                      else record.get("Labels")) or {}
            if (labels.get("com.docker.compose.project") != manifest["project"] or
                    labels.get(LABEL_OWNER) != manifest["owner"] or
                    labels.get(LABEL_RUN) != manifest["run_id"]):
                raise SandboxError(f"Unowned {kind} in test project; refusing mutation")
            name = record["Name"].lstrip("/") if kind != "volume" else record["Name"]
            if name not in allowed_names[kind]:
                raise SandboxError(f"Unexpected {kind} in test project; refusing mutation")
            if kind == "container" and labels.get("com.docker.compose.service") not in EXPECTED:
                raise SandboxError("Unexpected service in test project")
    if present and (len(found["container"]) != len(EXPECTED) or
                    len(found["network"]) != 1 or len(found["volume"]) != 1):
        raise SandboxError("Incomplete disposable stack; inspect before proceeding")
    return found


def generated_environment(path):
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    observed = set()
    for i, line in enumerate(lines):
        if line.startswith("#") or "=" not in line:
            continue
        key = line.split("=", 1)[0]
        if key in KEYS:
            observed.add(key)
            lines[i] = f"{key}={secrets.token_urlsafe(36)}"
    if observed != set(KEYS):
        raise SandboxError("Development environment template changed; review secrets")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)


def create():
    prebuilt_tag = os.environ.get("CLINIC_CI_IMAGE_TAG")
    if os.environ.get("CLINIC_REQUIRE_PREBUILT") == "1" and not prebuilt_tag:
        raise SandboxError("Required CI prebuilt image identity is missing")
    if prebuilt_tag is not None:
        if (not IMAGE_TAG_RE.fullmatch(prebuilt_tag)
                or (os.environ.get("GITHUB_ACTIONS") == "true"
                    and prebuilt_tag != os.environ.get("GITHUB_SHA"))):
            raise SandboxError("Invalid CI prebuilt image identity")
    context, daemon = prerequisites()
    RUNS.mkdir(mode=0o700, exist_ok=True)
    for _ in range(10):
        run_id = secrets.token_hex(6)
        folder = run_dir(run_id)
        try:
            folder.mkdir(mode=0o700)
            break
        except FileExistsError:
            continue
    else:
        raise SandboxError("Could not allocate unique test run")
    generated_environment(folder / "test.env")
    manifest = {"version": 1, "run_id": run_id, "project": PREFIX + run_id,
                "owner": secrets.token_hex(16), "context": context,
                "daemon": daemon, "status": "created",
                "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    if prebuilt_tag:
        manifest["prebuilt_tag"] = prebuilt_tag
    save(manifest)
    try:
        check_config(manifest)
        if any(docker_objects(manifest).values()):
            raise SandboxError("Test project resource collision")
    except Exception:
        # A failed preflight has not started Docker resources.
        shutil.rmtree(folder)
        raise
    print(run_id)


def verify_prebuilt_images(manifest):
    tag = manifest.get("prebuilt_tag")
    if not tag:
        return
    if not IMAGE_TAG_RE.fullmatch(tag):
        raise SandboxError("Invalid prebuilt image identity")
    for name in ("server", "client"):
        image = f"clinic-ci-{name}:{tag}"
        commit = docker("image", "inspect", "--format",
                        '{{ index .Config.Labels "org.clinic.build.commit" }}', image)
        if commit != tag:
            raise SandboxError("Missing or unverified prebuilt image; refusing network or rebuild")


def start(manifest):
    assert_required_prebuilt(manifest)
    check_context(manifest)
    check_config(manifest)
    if manifest["status"] != "created" or any(docker_objects(manifest).values()):
        raise SandboxError("Run already started or test resources exist")
    verify_prebuilt_images(manifest)
    manifest["status"] = "starting"
    save(manifest)
    try:
        if manifest.get("prebuilt_tag"):
            compose(manifest, "up", "--no-build", "--detach")
        else:
            compose(manifest, "up", "--build", "--detach")
        verify_objects(manifest, present=True)
    except SandboxError as exc:
        # SandboxError diagnostics are already fixed/sanitized by the adapters.
        raise SandboxError("Start failed: " + str(exc) +
                           "; use 'stop RUN_ID' for safe cleanup") from exc
    except Exception:
        raise SandboxError("Start failed; inspect Docker and use 'stop RUN_ID' for safe cleanup")
    manifest["status"] = "running"
    save(manifest)
    print(f"RUN_ID={manifest['run_id']}")
    for service, port in (("clinic-client", "8081"), ("clinic-server", "8080")):
        print(f"{service}: {compose(manifest, 'port', service, port)}")


def status(manifest):
    check_context(manifest)
    check_config(manifest)
    found = verify_objects(manifest)
    print(json.dumps({"run_id": manifest["run_id"], "state": manifest["status"],
                      "resource_counts": {k: len(v) for k, v in found.items()}},
                     sort_keys=True))
    print(compose(manifest, "ps"))


def stop(manifest):
    check_context(manifest)
    check_config(manifest)
    verify_objects(manifest)
    # Down may remove only the fully verified named services, network and volume.
    compose(manifest, "down", "--volumes")
    if any(docker_objects(manifest).values()):
        raise SandboxError("Project resources remain; refusing to remove run manifest")
    shutil.rmtree(run_dir(manifest["run_id"]))
    print(f"Removed disposable test run {manifest['run_id']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("doctor", "create", "start", "status", "stop"))
    parser.add_argument("run_id", nargs="?")
    args = parser.parse_args(argv)
    try:
        if args.action == "doctor":
            context, daemon = prerequisites()
            print(f"Docker Compose ready (context={context}, daemon={daemon})")
            return 0
        if args.action == "create":
            if args.run_id:
                raise SandboxError("create generates its own unique run ID")
            create()
        else:
            if not args.run_id:
                raise SandboxError("Run ID required")
            manifest = load(args.run_id)
            {"start": start, "status": status, "stop": stop}[args.action](manifest)
        return 0
    except (SandboxError, OSError, ValueError, KeyError) as exc:
        print(f"Test sandbox error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
