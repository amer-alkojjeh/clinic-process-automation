#!/usr/bin/env python3
"""QA-07 incremental parity ledger: preserve all seven legacy regression scripts.

A source/target text match documents a review candidate, NOT semantic parity.
This tool deliberately does not authorize removal of legacy assertions.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "tests" / "contracts" / "legacy-assertion-parity.json"
LEGACY_PATHS = {
    "scripts/runtime-workflow-smoke.sh",
    "scripts/verify-kafka-crash-window.sh",
    "scripts/verify-kafka-recovery.sh",
    "scripts/verify-lab-error-rollback.sh",
    "scripts/verify-live-kafka-recovery.sh",
    "scripts/verify-populated-schema-baseline.sh",
    "scripts/verify-queued-order-recovery.sh",
}
CI_PATHS = {
    ".github/workflows/verify-clinic.yml",
    ".github/workflows/qa07-flyway-rehearsal.yml",
    ".github/workflows/qa07-live-kafka.yml",
    ".github/workflows/qa07-kafka-broker-restart.yml",
    ".github/workflows/qa07-queued-order-recovery.yml",
    ".github/workflows/qa07-kafka-crash-window.yml",
}
PROTECTED_PATHS = LEGACY_PATHS | CI_PATHS
STATUS = {"REVIEW_PENDING", "RELATED_ONLY", "LEGACY_ONLY"}
SAFE_TARGET = re.compile(r"(?:tests/(?:system|browser)/scenarios/test_[a-z0-9_]+|scripts/test_[a-z0-9_]+)\.py\Z")


class ParityError(ValueError):
    pass


def git_blob_id(data):
    """Match the GitHub blob SHA on the LF-normalized source checkout."""
    data = data.replace(b"\r\n", b"\n")
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\x00" + data).hexdigest()


def ci_semantic_digest(text):
    """Fingerprint active workflow text, not comments, blank lines or line offsets.

    Preserve YAML indentation and every non-comment token. Changes to job
    structure, executable commands, permissions or guards require explicit
    parity review; reflowing comments does not.
    """
    normalized = "\n".join(
        line.rstrip() for line in text.replace("\r\n", "\n").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    )
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def ci_step_blocks(text):
    """Find fixed-layout named GitHub Actions steps; never evaluate YAML or expressions."""
    start = re.compile(r"(?m)^      - name: ([^\n]+)$")
    job = re.compile(r"(?m)^  [a-z][a-z0-9_-]*:\s*$")
    matches = list(start.finditer(text))
    jobs = list(job.finditer(text))
    steps = {}
    for i, match in enumerate(matches):
        name = match.group(1).strip()
        if not name:
            raise ParityError("Unnamed CI step")
        boundary = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        job_boundaries = [j.start() for j in jobs
                          if match.end() <= j.start() < boundary]
        if job_boundaries:
            boundary = min(job_boundaries)
        steps.setdefault(name, []).append("\n".join(
            line for line in text[match.start():boundary].splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ))
    return steps


def inspect(root=ROOT, contract=CONTRACT):
    try:
        ledger = json.loads(contract.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ParityError("Cannot load legacy assertion ledger") from exc
    if ledger.get("schema_version") != 1 or not isinstance(ledger.get("entries"), list):
        raise ParityError("Unsupported legacy ledger schema")
    sources = ledger.get("legacy_sources")
    if (not isinstance(sources, list)
            or set(x.get("path") for x in sources if isinstance(x, dict)) != LEGACY_PATHS
            or len(sources) != len(LEGACY_PATHS)):
        raise ParityError("All seven legacy scripts must remain under protection")
    ci_sources = ledger.get("ci_sources")
    if (not isinstance(ci_sources, list)
            or set(x.get("path") for x in ci_sources if isinstance(x, dict)) != CI_PATHS
            or len(ci_sources) != len(CI_PATHS)):
        raise ParityError("The CI verification workflow must remain protected")
    source_text = {}
    ci_steps = {}
    candidate_lines = {}
    for entry in sources + ci_sources:
        name = entry["path"]
        try:
            raw = (root / name).read_bytes()
            text = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ParityError("Legacy source missing or not UTF-8: " + name) from exc
        if name in CI_PATHS:
            expected = entry.get("ci_semantic_sha256")
            if (not isinstance(expected, str)
                    or not re.fullmatch(r"[a-f0-9]{64}", expected)
                    or "git_blob_sha" in entry):
                raise ParityError("Invalid CI structural baseline")
            if ci_semantic_digest(text) != expected:
                raise ParityError("CI workflow changed without structural review: " + name)
            ci_steps[name] = ci_step_blocks(text)
        else:
            expected = entry.get("git_blob_sha")
            if not isinstance(expected, str) or not re.fullmatch(r"[a-f0-9]{40}", expected):
                raise ParityError("Invalid source baseline")
            if git_blob_id(raw) != expected:
                raise ParityError("Legacy source changed without parity review: " + name)
        source_text[name] = text
        # A lower-bound heuristic, not a complete Bash parser or coverage ratio.
        candidate_lines[name] = sum(
            bool(re.search(r"\b(?:test|grep|assert)\b|^\s*\[\[", line))
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#"))
    ids = set()
    counts = Counter()
    for entry in ledger["entries"]:
        if not isinstance(entry, dict):
            raise ParityError("Malformed parity entry")
        identifier, source, needle, status = (
            entry.get("id"), entry.get("source"), entry.get("needle"), entry.get("status"))
        if (not isinstance(identifier, str) or not re.fullmatch(r"P-\d{3}", identifier)
                or identifier in ids or source not in PROTECTED_PATHS
                or not isinstance(needle, str) or not needle.strip() or status not in STATUS):
            raise ParityError("Invalid or duplicate assertion anchor")
        ids.add(identifier)
        if source in CI_PATHS:
            step_name = entry.get("ci_step")
            if (not isinstance(step_name, str) or not step_name
                    or "source_line" in entry
                    or len(ci_steps[source].get(step_name, [])) != 1):
                raise ParityError("Missing or invalid reviewed CI step: " + identifier)
            if sum(needle in line for line in
                   ci_steps[source][step_name][0].splitlines()) != 1:
                raise ParityError("CI step assertion missing or ambiguous: " + identifier)
        else:
            if "ci_step" in entry:
                raise ParityError("Invalid legacy assertion identity: " + identifier)
            line_number = entry.get("source_line")
            if line_number is None:
                if source_text[source].count(needle) != 1:
                    raise ParityError("Legacy assertion anchor is missing or ambiguous: " + identifier)
            else:
                lines = source_text[source].splitlines()
                if (type(line_number) is not int or line_number < 1
                        or line_number > len(lines)
                        or needle not in lines[line_number - 1].strip()):
                    raise ParityError("Reviewed source line no longer matches: " + identifier)
        target, excerpt = entry.get("target"), entry.get("target_excerpt")
        evidence = entry.get("target_excerpts")
        if evidence is None:
            evidence = [excerpt] if excerpt is not None else []
        if status == "LEGACY_ONLY":
            if target is not None or excerpt is not None or evidence:
                raise ParityError("Legacy-only assertion cannot claim target coverage")
        else:
            if (not isinstance(target, str) or not SAFE_TARGET.fullmatch(target)
                    or not isinstance(evidence, list) or not evidence
                    or any(not isinstance(item, str) or not item.strip()
                           for item in evidence)):
                raise ParityError("Invalid candidate test evidence")
            try:
                current = (root / target).read_text(encoding="utf-8")
            except OSError as exc:
                raise ParityError("Candidate test source missing") from exc
            if any(item not in current for item in evidence):
                raise ParityError("Candidate test evidence was removed: " + identifier)
        counts[status] += 1
    if not ids:
        raise ParityError("Empty assertion review ledger")
    return {
        "schema_version": 1,
        "check_id": "QA-07",
        "legacy_sources_preserved": len(sources),
        "protected_source_files": sorted(PROTECTED_PATHS),
        "protected_ci_workflows": len(ci_sources),
        "anchored_assertions_reviewed": len(ids),
        "anchor_status_counts": {status: counts[status] for status in sorted(STATUS)},
        "syntactic_candidate_lines": candidate_lines,
        "baseline_verdict": "PRESERVED",
        "qa07_completion": "INCOMPLETE",
        "replacement_authorized": False,
        "scope_note": "Selected assertion anchors only; targets are candidates or related checks, not proven exact semantic equivalents. All legacy scripts and the CI workflow remain authoritative.",
    }


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path,
                     default=ROOT / "tests/reports/legacy-parity.json")
    args = cli.parse_args(argv)
    try:
        result = inspect()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                               encoding="utf-8")
    except (ParityError, OSError) as exc:
        print("QA-07 source protection failed: " + str(exc), file=sys.stderr)
        return 2
    print("QA-07 baseline preserved: " + str(result["legacy_sources_preserved"]) +
          " scripts; " + str(result["anchored_assertions_reviewed"]) +
          " assertion anchors reviewed; complete parity remains open")
    return 0


if __name__ == "__main__":
    sys.exit(main())
