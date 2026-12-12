"""Safe Kafka probes for an owned, disposable system-test stack.

Only a synthetic completed-order replay and a fixed malformed sample are
permitted. Never change offsets, stop brokers, or touch a developer stack.
"""
import json
import re
from uuid import UUID

import test_env

KAFKA_BIN = "/opt/bitnami/kafka/bin/"
PRODUCER = (
    'printf "%s\n" "$1" | '
    + KAFKA_BIN
    + "kafka-console-producer.sh --bootstrap-server kafka:9092 --topic order-topic"
)


def _owned(manifest):
    if manifest.get("status") != "running":
        raise test_env.SandboxError("Kafka probes require a running disposable stack")
    test_env.check_context(manifest)
    test_env.check_config(manifest)
    test_env.verify_objects(manifest, present=True)


def _publish(manifest, text):
    _owned(manifest)
    if not isinstance(text, str) or "\n" in text or "\r" in text:
        raise ValueError("Kafka fixture must be a single line")
    # The shell program is fixed. Dynamic JSON is passed as positional data,
    # never concatenated into executable shell source.
    test_env.compose(manifest, "exec", "-T", "kafka", "sh", "-c",
                     PRODUCER, "clinic-synthetic-fixture", text)


def publish_duplicate(manifest, order_id, treatment_id, treatment_type):
    """Replay only the completed synthetic order created by this test."""
    if (not isinstance(order_id, str)
            or not re.fullmatch(r"[a-f0-9-]{36}", order_id)):
        raise ValueError("Invalid synthetic lab order ID")
    try:
        if str(UUID(order_id)) != order_id:
            raise ValueError("Noncanonical lab order ID")
    except (ValueError, AttributeError) as exc:
        raise ValueError("Invalid lab order UUID") from exc
    if type(treatment_id) is not int or treatment_id <= 0:
        raise ValueError("Invalid synthetic treatment ID")
    if treatment_type != "Teeth Whitening":
        raise ValueError("Only the known synthetic lab fixture may be replayed")
    _owned(manifest)
    # The order and malformed fixture must be read in sequence by one Kafka
    # input partition before quarantine can establish a processing barrier.
    topic = test_env.compose(
        manifest, "exec", "-T", "kafka", KAFKA_BIN + "kafka-topics.sh",
        "--bootstrap-server", "kafka:9092", "--describe", "--topic", "order-topic")
    if not re.search(r"\bPartitionCount:\s*1\b", topic):
        raise test_env.SandboxError("Single-partition Kafka ordering not established")
    event = json.dumps({
        "orderId": order_id, "treatmentId": treatment_id,
        "treatmentType": treatment_type,
    }, separators=(",", ":"), sort_keys=True)
    _publish(manifest, event)


def publish_malformed_fixture(manifest):
    _publish(manifest, "{not-json")


def read_quarantined_fixture(manifest):
    _owned(manifest)
    return test_env.compose(
        manifest, "exec", "-T", "kafka",
        KAFKA_BIN + "kafka-console-consumer.sh",
        "--bootstrap-server", "kafka:9092", "--topic", "order-topic.DLT",
        "--from-beginning", "--max-messages", "1",
        "--timeout-ms", "20000",
    ).strip()
