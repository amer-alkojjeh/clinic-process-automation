"""Stage 4 framework contracts: no Docker, HTTP server or DB is contacted."""
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from tests.system.framework.clients import ApiFailure, _send, CamundaApi
from tests.system.framework.database import PostgresInspector, NotificationState
from tests.system.framework.workflow import Case, WorkflowDriver


class Stage4FrameworkContracts(unittest.TestCase):
    def setUp(self):
        self.inspector = PostgresInspector(
            {"run_id": "unreachable"}, {"POSTGRES_USER": "sandbox", "POSTGRES_DB": "sandbox"})

    def test_error_status_contract_does_not_require_json_body(self):
        error = HTTPError("http://127.0.0.1:8000/client/clinic/staff",
                          401, "Unauthorized", {}, io.BytesIO(b"<html>Access denied</html>"))
        with patch("tests.system.framework.clients.request.urlopen", side_effect=error):
            self.assertIsNone(_send("http://127.0.0.1:8000/client/clinic/staff",
                                    expected=401))
        error2 = HTTPError("http://127.0.0.1:8000/client/clinic/staff",
                           401, "Unauthorized", {}, io.BytesIO(b"no access"))
        with patch("tests.system.framework.clients.request.urlopen", side_effect=error2):
            with self.assertRaisesRegex(ApiFailure, "expected HTTP 200"):
                _send("http://127.0.0.1:8000/client/clinic/staff")

    def test_count_inspector_uses_read_only_fixed_queries(self):
        for method in (self.inspector.invoice_count, self.inspector.feedback_rows):
            with self.subTest(method=method.__name__):
                for invalid in ("1; DROP TABLE users", 0, True, None):
                    with self.assertRaises(ValueError):
                        method(invalid)
        with patch.object(self.inspector, "_select", return_value="1") as selected:
            self.assertEqual(self.inspector.invoice_count(42), 1)
            sql = selected.call_args.args[0]
            self.assertEqual(sql, "SELECT COUNT(*) FROM clinic_invoices WHERE treatment_id=42")

    def test_feedback_rows_and_notification_snapshot(self):
        with patch.object(self.inspector, "_select",
                          return_value="9|Excellent|Synthetic quality check"):
            self.assertEqual(self.inspector.feedback_rows(18),
                             [(9, "Excellent", "Synthetic quality check")])
        with patch.object(self.inspector, "_select",
                          return_value="t|NOT_REQUESTED"):
            self.assertEqual(self.inspector.notification_state(15, 9),
                             NotificationState(True, "NOT_REQUESTED"))
        with patch.object(self.inspector, "_select", return_value=""):
            self.assertIsNone(self.inspector.notification_state(15, 9))

    def test_audit_query_rejects_non_enum_values_and_invalid_owners(self):
        with self.assertRaises(ValueError):
            self.inspector.audit_count("CREATED';DROP", "TREATMENT", 1, 2)
        with self.assertRaises(ValueError):
            self.inspector.audit_count("CLINIC_REQUEST_REVIEWED", "TREATMENT", 1, True)
        with patch.object(self.inspector, "_select", return_value="1") as selected:
            self.assertEqual(self.inspector.audit_count(
                "CLINIC_ALTERNATIVE_PROPOSED", "TREATMENT", 12, 4), 1)
            self.assertIn("actor_staff_id=4", selected.call_args.args[0])
            self.assertIn("outcome='SUCCESS'", selected.call_args.args[0])

    def test_driver_preserves_optional_proposal_fields(self):
        api = Mock()
        driver = WorkflowDriver(api)
        case = Case(1, 2, "patient", "clinic", "synthetic@example.invalid")
        driver.decide(case, 7, proposed_date="2030-01-02", proposed_time="10:30:00")
        self.assertEqual(api.post.call_args.args[1]["proposedDate"], "2030-01-02")
        self.assertEqual(api.post.call_args.args[1]["proposedTime"], "10:30:00")
        self.assertEqual(api.post.call_args.kwargs["actor_id"], 7)
        api.post.reset_mock()
        driver.decide(case, 7)
        self.assertNotIn("proposedDate", api.post.call_args.args[1])
        self.assertNotIn("proposedTime", api.post.call_args.args[1])

    def test_camunda_history_query_is_scoped_to_one_process(self):
        values = {"CAMUNDA_USER": "staff", "CAMUNDA_PASSWORD": "fake-secret"}
        client = CamundaApi("http://127.0.0.1:8000", values)
        with patch.object(client, "query", return_value=[{"value": True}]) as query:
            self.assertEqual(client.historic_variable_values("abc", "decline"), [True])
            query.assert_called_once_with("/history/variable-instance",
                                          processInstanceId="abc", variableName="decline")


if __name__ == "__main__":
    unittest.main()
