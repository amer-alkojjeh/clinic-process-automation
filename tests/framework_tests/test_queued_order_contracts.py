"""QA-07 queued-order recovery safety contracts; no Docker calls."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import test_queued_order_recovery as queued
from tests.system.framework.database import LabOrder


class QueuedRecoveryContracts(unittest.TestCase):
    def setUp(self):
        self.order = LabOrder(
            order_id="00000000-0000-0000-0000-000000000001",
            treatment_type="Teeth Whitening",
            product_id="<unspecified>",
            status="QUEUED",
            published=False,
            completed=False,
        )

    def test_exactly_one_persisted_unpublished_queued_order(self):
        self.assertEqual(queued.pending_order([self.order]), self.order)

    def test_rejects_missing_duplicate_or_malformed_queued_order(self):
        invalid = (
            [],
            [self.order, self.order],
            [replace(self.order, status="LAB_WORKFLOW_COMPLETED")],
            [replace(self.order, published=True)],
            [replace(self.order, completed=True)],
            [replace(self.order, order_id="not-uuid")],
            [replace(self.order, treatment_type="Routine Check Up")],
        )
        for rows in invalid:
            with self.subTest(rows=rows), self.assertRaises(
                    queued.QueuedRecoveryError):
                queued.pending_order(rows)

    def test_sanitized_failure_observations_never_expose_order_identity(self):
        observations = queued.sanitized_queue_status([self.order])
        self.assertEqual(observations, {
            "order_count": 1,
            "order_states": [{
                "status": "QUEUED", "published": False, "completed": False,
            }],
        })
        self.assertNotIn(self.order.order_id, str(observations))
        self.assertNotIn(self.order.treatment_type, str(observations))
        other = replace(self.order, status="INVALID-SECRET")
        self.assertEqual(
            queued.sanitized_queue_status([other])["order_states"][0]["status"],
            "OTHER",
        )
        self.assertEqual(
            queued.sanitized_queue_status([self.order] * 4)["order_count"], 4
        )
        self.assertEqual(
            len(queued.sanitized_queue_status([self.order] * 4)["order_states"]), 3
        )

    def test_completed_order_must_be_same_single_record(self):
        complete = replace(
            self.order, status="LAB_WORKFLOW_COMPLETED",
            published=True, completed=True)
        self.assertEqual(
            queued.completed_once([complete], self.order.order_id), complete)
        for rows in ([], [complete, complete], [self.order],
                     [replace(complete, order_id="00000000-0000-0000-0000-000000000002")],
                     [replace(complete, published=False)],
                     [replace(complete, completed=False)]):
            with self.subTest(rows=rows), self.assertRaises(
                    queued.QueuedRecoveryError):
                queued.completed_once(rows, self.order.order_id)


if __name__ == "__main__":
    unittest.main()
