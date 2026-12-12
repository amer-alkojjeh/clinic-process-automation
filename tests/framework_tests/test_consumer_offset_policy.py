"""Prevent cold-start Kafka consumers from skipping retained lab orders.

Source-configuration fitness only; the owned runtime recovery rehearsal proves
actual delivery and DB/BPMN idempotence. No Docker or external resources.
"""
import re
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


def yaml_scalar(document, keys):
    """Read an unquoted YAML scalar at an exact indentation-based key path."""
    stack = []
    matches = []
    for line in document.splitlines():
        # This source contract intentionally supports simple key/scalar lines.
        match = re.fullmatch(r"( *)([A-Za-z][A-Za-z0-9_-]*):(?:[ \t]*(.*))?", line)
        if not match:
            continue
        indent, key, value = len(match.group(1)), match.group(2), match.group(3)
        while stack and stack[-1][0] >= indent:
            stack.pop()
        stack.append((indent, key))
        if tuple(item[1] for item in stack) == tuple(keys):
            matches.append((value or "").split("#", 1)[0].strip())
    if len(matches) != 1:
        raise AssertionError("Expected exactly one Kafka offset configuration")
    return matches[0]


class KafkaColdStartOffsetPolicy(unittest.TestCase):
    def test_new_consumer_group_replays_retained_orders(self):
        config = (ROOT / "clinic-server/src/main/resources/application.yaml").read_text(
            encoding="utf-8"
        )
        self.assertEqual(
            yaml_scalar(config, ("spring", "kafka", "consumer", "auto-offset-reset")),
            "earliest",
        )

    def test_earliest_policy_keeps_existing_idempotence_contract(self):
        listener = (ROOT / "clinic-server/src/main/java/io/camunda/server/clinic/service/"
                    "LabOrderListener.java").read_text(encoding="utf-8")
        order_service = (ROOT / "clinic-server/src/main/java/io/camunda/server/clinic/"
                         "service/LabOrderService.java").read_text(encoding="utf-8")
        self.assertIn('@KafkaListener(topics = "order-topic", groupId = "lab")', listener)
        self.assertIn(
            "if (order.getStatus() == LabOrder.Status.LAB_WORKFLOW_COMPLETED) return;",
            order_service,
        )


if __name__ == "__main__":
    unittest.main()
