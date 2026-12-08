"""Read-only PostgreSQL assertions via the already owned Compose project."""
from dataclasses import dataclass

import test_env


@dataclass(frozen=True)
class LabOrder:
    order_id: str
    treatment_type: str
    product_id: str
    status: str
    published: bool
    completed: bool


class PostgresInspector:
    def __init__(self, manifest, values):
        self.manifest = manifest
        self.user = values["POSTGRES_USER"]
        self.database = values["POSTGRES_DB"]

    def lab_orders(self, treatment_id):
        # The test runner only allows a positive numeric ID and a static SELECT.
        # This is deliberately not a generic SQL execution interface.
        if (type(treatment_id) is not int or treatment_id <= 0):
            raise ValueError("Treatment ID must be a positive integer")
        test_env.check_context(self.manifest)
        test_env.verify_objects(self.manifest, present=True)
        query = ("SELECT order_id, treatment_type, "
                 "COALESCE(product_id, '<unspecified>'), status, "
                 "published_at IS NOT NULL, completed_at IS NOT NULL "
                 f"FROM lab_orders WHERE treatment_id={treatment_id} ORDER BY order_id")
        text = test_env.compose(self.manifest, "exec", "-T", "postgres", "psql",
                                "-X", "-v", "ON_ERROR_STOP=1", "-U", self.user,
                                "-d", self.database, "-t", "-A", "-F", "|",
                                "-c", query)
        if not text.strip():
            return []
        rows = []
        for line in text.splitlines():
            cols = line.strip().split("|")
            if len(cols) != 6:
                raise AssertionError("Unexpected laboratory order row format")
            rows.append(LabOrder(cols[0], cols[1], cols[2], cols[3],
                                 cols[4] == "t", cols[5] == "t"))
        return rows
