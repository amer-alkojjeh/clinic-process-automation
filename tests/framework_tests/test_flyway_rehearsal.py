"""QA-07 Flyway safety contracts: no Docker daemon or database required."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

spec = importlib.util.spec_from_file_location(
    "clinic_test_flyway_baseline", SCRIPTS / "test_flyway_baseline.py")
flyway = importlib.util.module_from_spec(spec)
spec.loader.exec_module(flyway)


class FlywayRehearsalSafetyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manifest = {"run_id": "abcdef123456", "status": "running"}
        self.env = self.root / "test.env"

    def test_baseline_changes_only_generated_test_environment(self):
        self.env.write_text(
            "POSTGRES_DB=clinicdb\n"
            "CLINIC_FLYWAY_BASELINE_ON_MIGRATE=false\n")
        with patch.object(flyway.test_env, "run_dir", return_value=self.root), \
                patch.object(flyway, "require_owned") as owned:
            flyway.enable_baseline(self.manifest)
        self.assertEqual(owned.call_count, 2)
        self.assertIn("CLINIC_FLYWAY_BASELINE_ON_MIGRATE=true",
                      self.env.read_text())
        self.assertNotIn("CLINIC_FLYWAY_BASELINE_ON_MIGRATE=false",
                         self.env.read_text())

    def test_missing_or_ambiguous_flag_refuses_mutation(self):
        for contents in ("OTHER=true\n",
                         "CLINIC_FLYWAY_BASELINE_ON_MIGRATE=false\n" * 2):
            with self.subTest(contents=contents):
                self.env.write_text(contents)
                with patch.object(flyway.test_env, "run_dir",
                                  return_value=self.root), \
                        patch.object(flyway, "require_owned"), \
                        self.assertRaises(flyway.RehearsalError):
                    flyway.enable_baseline(self.manifest)
                self.assertEqual(self.env.read_text(), contents)

    def test_sql_checks_ownership_before_any_database_command(self):
        with patch.object(flyway, "require_owned",
                          side_effect=flyway.RehearsalError("unowned")), \
                patch.object(flyway.test_env, "compose") as command:
            with self.assertRaisesRegex(flyway.RehearsalError, "unowned"):
                flyway.sql(self.manifest,
                           {"POSTGRES_USER": "x", "POSTGRES_DB": "x"},
                           "DROP TABLE public.flyway_schema_history;")
            command.assert_not_called()

    def test_snapshot_preserves_all_original_application_tables(self):
        with patch.object(flyway, "sql", return_value="3") as query:
            counts = flyway.snapshot(self.manifest,
                                     {"POSTGRES_USER": "x",
                                      "POSTGRES_DB": "x"})
        self.assertEqual(set(counts), set(flyway.TABLES))
        self.assertEqual(set(counts.values()), {3})
        self.assertEqual(query.call_count, 8)


if __name__ == "__main__":
    unittest.main()
