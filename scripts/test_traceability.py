#!/usr/bin/env python3
"""Conservative requirement-to-pytest JUnit evidence mapping (system/browser)."""
import argparse
import ast
from collections import Counter
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SUITES = ("system", "browser")
VALID_NODE = re.compile(r"tests/(system|browser)/scenarios/(test_[a-z0-9_]+\.py)::(test_[a-z0-9_]+)\Z")
STATUSES = ("PASSED", "FAILED", "ERROR", "SKIPPED", "NOT_RUN")


class TraceabilityError(ValueError):
    pass


def load_contract(root=ROOT):
    source = root / "tests/contracts/acceptance.json"
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise TraceabilityError("Cannot load acceptance contract") from exc
    cases = data.get("cases")
    if data.get("schema_version") != 1 or not isinstance(cases, list):
        raise TraceabilityError("Unsupported contract schema")
    discovered = set()
    for suite in SUITES:
        for path in sorted((root / "tests" / suite / "scenarios").glob("test_*.py")):
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            except (OSError, SyntaxError) as exc:
                raise TraceabilityError("Cannot parse a scenario source") from exc
            for item in tree.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test_"):
                    discovered.add(path.relative_to(root).as_posix() + "::" + item.name)
    ids, nodes = set(), set()
    for case in cases:
        if not isinstance(case, dict):
            raise TraceabilityError("Invalid case")
        ident, suite, node = case.get("id"), case.get("suite"), case.get("nodeid")
        match = VALID_NODE.fullmatch(node) if isinstance(node, str) else None
        if (not isinstance(ident, str) or not re.fullmatch(r"(AT|UI)-\d{2}", ident)
                or suite not in SUITES or not match or match.group(1) != suite
                or not isinstance(case.get("criterion"), str) or not case["criterion"].strip()):
            raise TraceabilityError("Unsafe or malformed case")
        if ident in ids or node in nodes:
            raise TraceabilityError("Duplicate contract case")
        ids.add(ident)
        nodes.add(node)
    if not nodes or discovered != nodes:
        raise TraceabilityError("Contract mismatch: unmapped=" + repr(sorted(discovered-nodes)) +
                                " stale=" + repr(sorted(nodes-discovered)))
    return cases


def parse_junit(path):
    if not path.is_file():
        return None
    try:
        document = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as exc:
        raise TraceabilityError("Cannot parse JUnit XML") from exc
    if document.tag not in ("testsuite", "testsuites"):
        raise TraceabilityError("Unexpected JUnit document root")
    records = {}
    for test in document.iter("testcase"):
        key = (test.get("classname", "").replace("/", "."), test.get("name", ""))
        if not all(key) or key in records:
            raise TraceabilityError("Missing or repeated JUnit identity")
        outcome = ("ERROR" if test.find("error") is not None
                   else "FAILED" if test.find("failure") is not None
                   else "SKIPPED" if test.find("skipped") is not None
                   else "PASSED")
        records[key] = outcome
    return records


def report(suite, junit_path, root=ROOT):
    if suite not in SUITES:
        raise TraceabilityError("Unknown suite")
    cases = [case for case in load_contract(root) if case["suite"] == suite]
    evidence = parse_junit(junit_path)
    remaining = dict(evidence or {})
    results = []
    for case in cases:
        file, method = case["nodeid"].split("::")
        key = (file[:-3].replace("/", "."), method)
        result = {**case, "status": remaining.pop(key, "NOT_RUN")}
        results.append(result)
    counts = Counter(item["status"] for item in results)
    unexpected = [dict(classname=key[0], name=key[1], status=status)
                  for key, status in sorted(remaining.items())]
    overall = ("FAILED" if unexpected or counts["FAILED"] or counts["ERROR"]
               else "INCOMPLETE" if counts["SKIPPED"] or counts["NOT_RUN"]
               else "PASSED")
    return {"schema_version": 1, "suite": suite, "status": overall,
            "evidence_present": evidence is not None,
            "counts": {name: counts[name] for name in STATUSES},
            "cases": results, "unexpected_test_cases": unexpected,
            "scope_note": "Only mapped system/browser pytest tests. Other requirements and test layers excluded."}


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--suite", choices=SUITES, required=True)
    cli.add_argument("--junit", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--require-pass", action="store_true")
    args = cli.parse_args(argv)
    try:
        result = report(args.suite, args.junit)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except (TraceabilityError, OSError) as exc:
        print("Traceability failure: " + str(exc), file=sys.stderr)
        return 2
    print(args.suite + " traceability " + result["status"] + ": " + str(result["counts"]))
    return int(args.require_pass and result["status"] != "PASSED")


if __name__ == "__main__":
    sys.exit(main())
