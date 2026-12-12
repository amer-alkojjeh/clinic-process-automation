"""Independent QA-07 readiness probes for source and owned running stacks.

No developer Compose services are started or changed. The development
configuration is rendered from a disposable copy of the committed files.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import test_env


class ReadinessParityError(ValueError):
    pass


def render_development_compose():
    """Render *normal* development Compose ports without touching a user's .env.

    This is distinct from the test override, which uses ephemeral dynamic ports.
    The read-only Compose config operation does not start Docker containers.
    """
    with tempfile.TemporaryDirectory(prefix="clinic-compose-parity-") as folder:
        root = Path(folder)
        shutil.copyfile(test_env.ROOT / "docker-compose.yml", root / "docker-compose.yml")
        shutil.copyfile(test_env.ROOT / ".env.example", root / ".env")
        env = os.environ.copy()
        for key in list(env):
            if key.startswith(("COMPOSE_", "CLINIC_TEST_")):
                env.pop(key, None)
        for line in (root / ".env").read_text(encoding="utf-8").splitlines():
            if line and not line.startswith("#") and "=" in line:
                env.pop(line.split("=", 1)[0], None)
        try:
            completed = subprocess.run(
                ["docker", "compose", "--project-name", "clinic-source-parity",
                 "-f", str(root / "docker-compose.yml"),
                 "--env-file", str(root / ".env"), "config", "--format", "json"],
                cwd=root, env=env, text=True, capture_output=True,
                timeout=30, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ReadinessParityError(
                "Cannot render the committed development Compose configuration"
            ) from exc
        if completed.returncode != 0:
            # stderr may contain credentials from Compose interpolation.
            raise ReadinessParityError(
                f"Development Compose config failed (exit {completed.returncode})"
            )
        try:
            output = json.loads(completed.stdout)
        except (ValueError, TypeError) as exc:
            raise ReadinessParityError("Development Compose config was not valid JSON") from exc
        if not isinstance(output, dict) or not isinstance(output.get("services"), dict):
            raise ReadinessParityError("Development Compose config has no services")
        return output


def published_ports(config):
    """Return all published mappings; malformed data fails rather than disappearing."""
    if not isinstance(config, dict) or not isinstance(config.get("services"), dict):
        raise ReadinessParityError("Malformed Compose services")
    ports = []
    for service, data in config["services"].items():
        if not isinstance(data, dict):
            raise ReadinessParityError("Malformed Compose service: " + str(service))
        mappings = data.get("ports") or []
        if not isinstance(mappings, list):
            raise ReadinessParityError("Malformed Compose port collection")
        for mapping in mappings:
            if not isinstance(mapping, dict):
                raise ReadinessParityError("Malformed Compose port mapping")
            ports.append((service, mapping))
    return ports


def require_owned(manifest):
    """Validate ownership before issuing any container or loopback operation."""
    if manifest.get("status") != "running":
        raise test_env.SandboxError("Readiness probes require an owned running sandbox")
    test_env.check_context(manifest)
    test_env.check_config(manifest)
    test_env.verify_objects(manifest, present=True)


def owned_compose(manifest, *args):
    """Execute only in an already running sandbox whose labels/config match."""
    require_owned(manifest)
    return test_env.compose(manifest, *args)
