"""QA-07 Kafka duplicate/quarantine probes: pure safety contracts, no Docker."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from tests.system.framework import kafka
import test_env

LAB_UUID = "12345678-1234-4234-9234-123456789abc"
MANIFEST = {"run_id": "a1b2c3d4e5f6", "status": "running"}


class KafkaProbeContracts(unittest.TestCase):
    def context(self, output="Topic: order-topic PartitionCount: 1 ReplicationFactor: 1"):
        return (
            patch.object(test_env, "check_context"),
            patch.object(test_env, "check_config"),
            patch.object(test_env, "verify_objects"),
            patch.object(test_env, "compose", return_value=output),
        )

    def test_completed_order_replay_uses_only_owned_single_partition_and_fixed_shell(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            context, config, owned, compose = [stack.enter_context(x) for x in self.context()]
            kafka.publish_duplicate(MANIFEST, LAB_UUID, 37, "Teeth Whitening")
            self.assertEqual(context.call_count, 2)
            self.assertEqual(config.call_count, 2)
            self.assertEqual(owned.call_count, 2)
            self.assertEqual(compose.call_count, 2)
            describe, producer = (call.args for call in compose.call_args_list)
            self.assertEqual(describe[-5:], ("--bootstrap-server", "kafka:9092",
                                              "--describe", "--topic", "order-topic"))
            self.assertEqual(describe[-1], "order-topic")
            self.assertEqual(producer[1:4], ("exec", "-T", "kafka"))
            self.assertEqual(producer[-3], kafka.PRODUCER)
            self.assertNotIn(LAB_UUID, kafka.PRODUCER)
            event = json.loads(producer[-1])
            self.assertEqual(event, {
                "orderId": LAB_UUID,
                "treatmentId": 37,
                "treatmentType": "Teeth Whitening",
            })

    def test_refuses_unowned_stack_and_multipartition_topic_before_publication(self):
        with patch.object(test_env, "compose") as command:
            with self.assertRaises(test_env.SandboxError):
                kafka.publish_malformed_fixture({**MANIFEST, "status": "created"})
            command.assert_not_called()
        from contextlib import ExitStack
        with ExitStack() as stack:
            *_, command = [stack.enter_context(x) for x in self.context("Topic: order-topic PartitionCount: 3")]
            with self.assertRaisesRegex(test_env.SandboxError, "Single-partition"):
                kafka.publish_duplicate(MANIFEST, LAB_UUID, 37, "Teeth Whitening")
            self.assertEqual(command.call_count, 1)

    def test_rejects_bad_uuid_id_and_treatment_type_without_invoking_docker(self):
        invalid = [
            ("../.env", 37, "Teeth Whitening"),
            (LAB_UUID, 0, "Teeth Whitening"),
            (LAB_UUID, True, "Teeth Whitening"),
            (LAB_UUID, 37, "Routine Check Up / Consultancy"),
        ]
        with patch.object(test_env, "compose") as command:
            for uid, treatment, kind in invalid:
                with self.subTest(uid=uid, treatment=treatment, kind=kind):
                    with self.assertRaises(ValueError):
                        kafka.publish_duplicate(MANIFEST, uid, treatment, kind)
            command.assert_not_called()

    def test_quarantine_fixture_is_fixed_and_consumer_reads_one_record(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            *_, command = [stack.enter_context(x) for x in self.context("{not-json")]
            kafka.publish_malformed_fixture(MANIFEST)
            self.assertEqual(command.call_args.args[-1], "{not-json")
            value = kafka.read_quarantined_fixture(MANIFEST)
            self.assertEqual(value, "{not-json")
            cli = command.call_args.args
            self.assertIn("order-topic.DLT", cli)
            self.assertIn("--max-messages", cli)
            self.assertIn("20000", cli)


if __name__ == "__main__":
    unittest.main()
