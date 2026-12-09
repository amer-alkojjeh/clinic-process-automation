import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "lab_alert_dispatch", Path(__file__).with_name("lab-alert-dispatch.py"))
alerts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(alerts)


def snapshot(warnings=(), dlt=4, generated=None):
    stamp = generated or datetime.now(timezone.utc).isoformat()
    return {"generated_at_utc": stamp, "status": "warning" if warnings else "ok",
            "warnings": list(warnings), "kafka": {"dead_letter_end_offset_sum": dlt},
            "patient_name": "must-never-leave-the-host",
            "order_id": "must-never-leave-the-host"}


class AlertDispatchTests(unittest.TestCase):
    def test_initial_snapshot_does_not_alert_on_historical_dead_letters(self):
        current = alerts.read_snapshot_for_test if False else {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "warnings": [], "dead_letter_offset": 40}
        self.assertEqual(alerts.compare(current, None), [])

    def test_warning_transitions_and_dead_letter_growth(self):
        previous = {"observed_at": datetime.now(timezone.utc).isoformat(),
                    "warnings": ["stale_queued", "kafka_consumer_lag"],
                    "dead_letter_offset": 6}
        current = {"generated_at_utc": datetime.now(timezone.utc).isoformat(),
                   "warnings": ["stale_queued", "stale_processing"],
                   "dead_letter_offset": 9}
        self.assertEqual(alerts.compare(current, previous), [
            {"code": "stale_processing", "transition": "firing", "severity": "warning"},
            {"code": "kafka_consumer_lag", "transition": "resolved", "severity": "info"},
            {"code": "new_dead_letter_records", "transition": "firing",
             "severity": "warning", "observed_increase": 3},
        ])
        self.assertEqual(alerts.compare(current, alerts.updated_state(current, previous)), [])

    def test_broker_unavailability_preserves_last_known_dlt_offset(self):
        current = {"generated_at_utc": datetime.now(timezone.utc).isoformat(),
                   "warnings": ["dead_letter_offset_unavailable"],
                   "dead_letter_offset": None}
        previous = {"warnings": [], "dead_letter_offset": 10}
        self.assertEqual(alerts.updated_state(current, previous)["dead_letter_offset"], 10)

    def test_dlt_counter_reset_alert_is_not_misclassified_as_new_messages(self):
        current = {"generated_at_utc": datetime.now(timezone.utc).isoformat(),
                   "warnings": [], "dead_letter_offset": 1}
        previous = {"warnings": [], "dead_letter_offset": 22}
        self.assertEqual(alerts.compare(current, previous), [
            {"code": "dead_letter_offset_reset", "transition": "firing", "severity": "warning"}])

    def test_dry_run_has_no_network_or_state_mutations(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            input_file, state = path / "snapshot.json", path / "state.json"
            input_file.write_text(json.dumps(snapshot(warnings=("stale_queued",))))
            args = SimpleNamespace(snapshot=str(input_file), state_file=str(state),
                                   max_snapshot_age=600, send=False)
            with patch.object(alerts, "deliver") as deliver, redirect_stdout(io.StringIO()):
                result = alerts.execute(args)
            self.assertEqual(result["event_count"], 1)
            self.assertFalse(result["state_written"])
            self.assertFalse(state.exists())
            self.assertFalse(Path(str(state) + ".lock").exists())
            deliver.assert_not_called()

    def test_ci_clean_snapshot_dry_run_emits_no_events_or_side_effects(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            input_file, state = path / "snapshot.json", path / "state.json"
            input_file.write_text(json.dumps(snapshot(warnings=())))
            args = SimpleNamespace(snapshot=str(input_file), state_file=str(state),
                                   max_snapshot_age=600, send=False)
            with patch.object(alerts, "deliver") as deliver, redirect_stdout(io.StringIO()):
                result = alerts.execute(args)
            self.assertEqual(result["mode"], "dry_run")
            self.assertEqual(result["events"], [])
            self.assertFalse(result["state_written"])
            self.assertFalse(state.exists())
            self.assertFalse(Path(str(state) + ".lock").exists())
            deliver.assert_not_called()

    def test_https_is_required_and_network_not_called_for_http(self):
        with patch.object(alerts.request, "build_opener") as opener:
            with self.assertRaisesRegex(alerts.AlertError, "HTTPS"):
                alerts.deliver({"events": []}, "http://example.org/hook")
            opener.assert_not_called()

    def test_send_persists_private_state_after_successful_delivery(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            input_file, state = path / "snapshot.json", path / "state.json"
            data = snapshot(warnings=("stale_queued",), dlt=17)
            input_file.write_text(json.dumps(data))
            args = SimpleNamespace(snapshot=str(input_file), state_file=str(state),
                                   max_snapshot_age=600, send=True)
            with patch.dict(os.environ, {"CLINIC_LAB_ALERT_WEBHOOK_URL": "https://example.org/hook"}), \
                 patch.object(alerts, "deliver") as deliver:
                result = alerts.execute(args)
                second = alerts.execute(args)
            self.assertEqual(result["event_count"], 1)
            self.assertEqual(second["event_count"], 0)
            deliver.assert_called_once()
            self.assertNotIn("must-never-leave-the-host", str(deliver.call_args))
            self.assertEqual(json.loads(state.read_text())["dead_letter_offset"], 17)
            self.assertEqual(stat.S_IMODE(state.stat().st_mode), 0o600)

    def test_failed_delivery_does_not_advance_state(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            input_file, state = path / "snapshot.json", path / "state.json"
            input_file.write_text(json.dumps(snapshot(warnings=("stale_queued",))))
            args = SimpleNamespace(snapshot=str(input_file), state_file=str(state),
                                   max_snapshot_age=600, send=True)
            with patch.dict(os.environ, {"CLINIC_LAB_ALERT_WEBHOOK_URL": "https://example.org/hook"}), \
                 patch.object(alerts, "deliver", side_effect=alerts.AlertError("offline")):
                with self.assertRaisesRegex(alerts.AlertError, "offline"):
                    alerts.execute(args)
            self.assertFalse(state.exists())

    def test_invalid_snapshots_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "snapshot.json"
            wrong = snapshot(generated=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat())
            path.write_text(json.dumps(wrong))
            with self.assertRaisesRegex(alerts.AlertError, "stale"):
                alerts.read_snapshot(path)
            wrong = snapshot(warnings=("patient:john@example.com",))
            path.write_text(json.dumps(wrong))
            with self.assertRaisesRegex(alerts.AlertError, "identifiers"):
                alerts.read_snapshot(path)

    def test_corrupt_state_is_not_silently_discarded(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "state.json"
            path.write_text('{"schema_version":999}')
            with self.assertRaises(alerts.AlertError):
                alerts.read_state(path)

    def test_send_requires_explicit_webhook_configuration(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            snap = path / "snapshot.json"
            snap.write_text(json.dumps(snapshot()))
            args = SimpleNamespace(snapshot=str(snap),
                                   state_file=str(path / "state.json"),
                                   max_snapshot_age=600, send=True)
            with patch.dict(os.environ, {"CLINIC_LAB_ALERT_WEBHOOK_URL": ""}):
                with self.assertRaisesRegex(alerts.AlertError, "WEBHOOK_URL"):
                    alerts.execute(args)


if __name__ == "__main__":
    unittest.main()
