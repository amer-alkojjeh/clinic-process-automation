"""Read-only, bounded PostgreSQL assertions in an owned disposable stack.

Only fixed SQL templates with validated IDs and enum-like values are exposed.
Never point this inspector at a developer's persistent database.
"""
from dataclasses import dataclass
import re

import test_env


@dataclass(frozen=True)
class LabOrder:
    order_id: str
    treatment_type: str
    product_id: str
    status: str
    published: bool
    completed: bool


@dataclass(frozen=True)
class NotificationState:
    read: bool
    email_status: str


class PostgresInspector:
    def __init__(self, manifest, values):
        self.manifest = manifest
        self.user = values["POSTGRES_USER"]
        self.database = values["POSTGRES_DB"]

    @staticmethod
    def _id(value):
        if type(value) is not int or value <= 0:
            raise ValueError("Database identity must be a positive integer")
        return value

    @staticmethod
    def _enum(value):
        if not isinstance(value, str) or not re.fullmatch(r"[A-Z_]{1,64}", value):
            raise ValueError("Invalid database enum-like value")
        return value

    def _select(self, query):
        # Private implementation: never supply arbitrary SQL from a scenario.
        test_env.check_context(self.manifest)
        test_env.verify_objects(self.manifest, present=True)
        return test_env.compose(self.manifest, "exec", "-T", "postgres", "psql",
                                "-X", "-v", "ON_ERROR_STOP=1", "-U", self.user,
                                "-d", self.database, "-t", "-A", "-F", "|",
                                "-c", query).strip()

    def _count(self, query):
        value = self._select(query)
        if not value.isdecimal():
            raise AssertionError("Unexpected count output from PostgreSQL")
        return int(value)

    def lab_orders(self, treatment_id):
        treatment_id = self._id(treatment_id)
        query = ("SELECT order_id, treatment_type, "
                 "COALESCE(product_id, '<unspecified>'), status, "
                 "published_at IS NOT NULL, completed_at IS NOT NULL "
                 f"FROM lab_orders WHERE treatment_id={treatment_id} ORDER BY order_id")
        text = self._select(query)
        if not text:
            return []
        rows = []
        for line in text.splitlines():
            cols = line.strip().split("|")
            if len(cols) != 6:
                raise AssertionError("Unexpected laboratory order row format")
            rows.append(LabOrder(cols[0], cols[1], cols[2], cols[3],
                                 cols[4] == "t", cols[5] == "t"))
        return rows

    def invoice_count(self, treatment_id):
        treatment_id = self._id(treatment_id)
        return self._count("SELECT COUNT(*) FROM clinic_invoices "
                           f"WHERE treatment_id={treatment_id}")

    def feedback_rows(self, treatment_id):
        treatment_id = self._id(treatment_id)
        result = self._select("SELECT user_id, rating, COALESCE(comments, '') "
                              "FROM patient_feedback "
                              f"WHERE treatment_id={treatment_id} ORDER BY id")
        if not result:
            return []
        rows = [line.split("|") for line in result.splitlines()]
        if any(len(row) != 3 for row in rows):
            raise AssertionError("Unexpected feedback row format")
        return [(int(row[0]), row[1], row[2]) for row in rows]

    def notification_state(self, notification_id, user_id):
        notification_id, user_id = self._id(notification_id), self._id(user_id)
        result = self._select(
            "SELECT read_at IS NOT NULL, email_status FROM patient_notifications "
            f"WHERE id={notification_id} AND patient_id={user_id}")
        if not result:
            return None
        parts = result.split("|")
        if len(parts) != 2 or parts[0] not in ("t", "f"):
            raise AssertionError("Unexpected notification state row")
        return NotificationState(parts[0] == "t", parts[1])

    def audit_event_id(self, action, target_type, target_id, staff_id):
        """Find exactly one owned, successfully attributed synthetic audit event."""
        action, target_type = self._enum(action), self._enum(target_type)
        target_id, staff_id = self._id(target_id), self._id(staff_id)
        rows = self._select(
            "SELECT id FROM clinic_audit_events "
            f"WHERE action='{action}' AND target_type='{target_type}' "
            f"AND target_id={target_id} AND actor_staff_id={staff_id} "
            "AND outcome='SUCCESS' ORDER BY id").splitlines()
        if len(rows) != 1 or not rows[0].isdecimal() or int(rows[0]) <= 0:
            raise AssertionError("Expected one uniquely attributed audit event")
        return int(rows[0])

    def audit_count(self, action, target_type, target_id, staff_id):
        action, target_type = self._enum(action), self._enum(target_type)
        target_id, staff_id = self._id(target_id), self._id(staff_id)
        return self._count(
            "SELECT COUNT(*) FROM clinic_audit_events "
            f"WHERE action='{action}' AND target_type='{target_type}' "
            f"AND target_id={target_id} AND actor_staff_id={staff_id} "
            "AND outcome='SUCCESS'")
