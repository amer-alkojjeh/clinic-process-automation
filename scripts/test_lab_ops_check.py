import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "lab_ops_check", Path(__file__).with_name("lab-ops-check.py"))
ops = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ops)


def aggregate(status="ok", warnings=()):
    return {
        "generated_at_utc": "2026-12-08T03:00:00+00:00",
        "status": status, "warnings": list(warnings),
        "states": {"QUEUED": 0, "PUBLISHED": 0, "PROCESSING": 0,
                   "LAB_WORKFLOW_COMPLETED": 3},
        "oldest_age_seconds": {"QUEUED": 0, "PUBLISHED": 0, "PROCESSING": 0},
        "kafka": {"lab_consumer_lag": 0, "dead_letter_end_offset_sum": 7},
        "patient_email": "must-never-be-forwarded@example.invalid",
    }


def options(state, send=False):
    return SimpleNamespace(
        state_file=str(state), send=send,
        queued_age=300, published_age=600, processing_age=600, max_lag=0)


class LabOpsCheckTests(unittest.TestCase):
    def test_preview_uses_temporary_private_aggregate_snapshot(self):
        with tempfile.TemporaryDirectory() as root:
            saved_path = Path(root) / "state.json"
            calls = []
            seen_snapshot = {}

            def fake_run(command):
                calls.append(command)
                if "lab-operations-report.py" in command[1]:
                    return subprocess.CompletedProcess(command, 0, json.dumps(aggregate()), "")
                if "lab-alert-dispatch.py" in command[1]:
                    self.assertNotIn("--send", command)
                    snapshot_path = Path(command[command.index("--snapshot") + 1])
                    seen_snapshot.update(json.loads(snapshot_path.read_text()))
                    self.assertEqual(snapshot_path.stat().st_mode & 0o777, 0o600)
                    return subprocess.CompletedProcess(command, 0,
                                                       '{"mode":"dry_run","events":[]}', "")
                self.fail("Unexpected command")

            with patch.object(ops, "invoke", side_effect=fake_run):
                result = ops.run_check(options(saved_path))
            self.assertEqual(result["alerts"]["mode"], "dry_run")
            self.assertEqual(len(calls), 2)
            self.assertNotIn("patient_email", seen_snapshot)
            self.assertFalse(Path(calls[1][calls[1].index("--snapshot") + 1]).exists())
            self.assertFalse(saved_path.exists())

    def test_ci_clean_preview_preserves_report_and_has_no_delivery_state(self):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root) / "alert-state.json"

            def fake_run(command):
                if "lab-operations-report.py" in command[1]:
                    return subprocess.CompletedProcess(command, 0, json.dumps(aggregate()), "")
                return subprocess.CompletedProcess(
                    command, 0,
                    '{"mode":"dry_run","events":[],"state_written":false}', "")

            with patch.object(ops, "invoke", side_effect=fake_run):
                result = ops.run_check(options(state))
            self.assertEqual(result["report"]["status"], "ok")
            self.assertEqual(result["alerts"]["mode"], "dry_run")
            self.assertFalse(result["alerts"]["state_written"])
            self.assertEqual(result["alerts"]["events"], [])
            self.assertEqual(result["report"]["kafka"]["lab_consumer_lag"], 0)
            self.assertFalse(state.exists())
            self.assertFalse(Path(str(state) + ".lock").exists())

    def test_explicit_send_flag_is_forwarded_to_dispatcher(self):
        with tempfile.TemporaryDirectory() as root:
            calls = []

            def fake_run(command):
                calls.append(command)
                if "lab-operations-report.py" in command[1]:
                    return subprocess.CompletedProcess(command, 0, json.dumps(aggregate()), "")
                return subprocess.CompletedProcess(command, 0,
                                                   '{"mode":"sent","events":[]}', "")

            with patch.object(ops, "invoke", side_effect=fake_run):
                outcome = ops.run_check(options(Path(root) / "state.json", send=True))
            self.assertEqual(outcome["alerts"]["mode"], "sent")
            self.assertIn("--send", calls[1])

    def test_report_failure_never_invokes_alert_delivery(self):
        with tempfile.TemporaryDirectory() as root:
            with patch.object(ops, "invoke", return_value=subprocess.CompletedProcess(
                    [], 1, "", "PostgreSQL unavailable")) as runner:
                with self.assertRaisesRegex(ops.CheckError, "fresh"):
                    ops.run_check(options(Path(root) / "state.json", send=True))
            runner.assert_called_once()

    def test_invalid_or_unexpected_report_never_dispatches(self):
        bad = aggregate()
        del bad["kafka"]["dead_letter_end_offset_sum"]
        with tempfile.TemporaryDirectory() as root:
            with patch.object(ops, "invoke", return_value=subprocess.CompletedProcess(
                    [], 0, json.dumps(bad), "")) as runner:
                with self.assertRaisesRegex(ops.CheckError, "unexpected aggregate"):
                    ops.run_check(options(Path(root) / "state.json"))
            runner.assert_called_once()

    def test_all_thresholds_passed_to_report(self):
        with tempfile.TemporaryDirectory() as root:
            args = options(Path(root) / "state.json")
            args.queued_age, args.published_age = 120, 400
            args.processing_age, args.max_lag = 500, 7
            commands = []

            def fake_run(command):
                commands.append(command)
                if "lab-operations-report.py" in command[1]:
                    return subprocess.CompletedProcess(command, 0, json.dumps(aggregate(
                        status="warning", warnings=("stale_queued",))), "")
                return subprocess.CompletedProcess(command, 0,
                                                   '{"mode":"dry_run","events":[{"code":"stale_queued"}]}', "")

            with patch.object(ops, "invoke", side_effect=fake_run):
                result = ops.run_check(args)
            self.assertEqual(result["report"]["warnings"], ["stale_queued"])
            self.assertEqual(commands[0][-8:], [
                "--queued-age", "120", "--published-age", "400",
                "--processing-age", "500", "--max-lag", "7",
            ])

    def test_dispatch_error_produces_failure(self):
        with tempfile.TemporaryDirectory() as root:
            outputs = [subprocess.CompletedProcess([], 0, json.dumps(aggregate()), ""),
                       subprocess.CompletedProcess([], 1, "", "webhook offline")]
            with patch.object(ops, "invoke", side_effect=outputs):
                with self.assertRaisesRegex(ops.CheckError, "delivery failed"):
                    ops.run_check(options(Path(root) / "state.json", send=True))

    def test_cli_prints_single_json_document(self):
        value = {"report": aggregate(), "alerts": {"mode": "dry_run", "events": []}}
        with patch.object(ops, "run_check", return_value=value):
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(ops.main(["--state-file", "/tmp/example.json"]), 0)
            self.assertEqual(json.loads(output.getvalue())["alerts"]["mode"], "dry_run")


if __name__ == "__main__":
    unittest.main()
