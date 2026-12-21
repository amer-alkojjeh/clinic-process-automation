"""QA-07 P-053..P-059: independently reproduce CI readiness assertions.

Normal development Compose is tested read-only from committed source copies.
Live service checks use only the separately owned disposable test stack.
This is candidate parity evidence, not certified replacement of CI steps.
"""
from urllib import request

import pytest

import test_env
import test_runner
from tests.system.framework.readiness_parity import (
    owned_compose, published_ports, render_development_compose, require_owned,
)

BPMN_KEYS = ("user_process", "dental_clinic_process", "lab_process")


@pytest.fixture(scope="module")
def development_compose_config():
    return render_development_compose()


def test_ci_053_development_compose_exposes_local_ports(development_compose_config):
    # The original CI requires at least one published port.
    published = published_ports(development_compose_config)
    assert published, "Expected local development ports"


def test_ci_054_development_compose_ports_bind_only_to_loopback(development_compose_config):
    published = published_ports(development_compose_config)
    assert published, "Refuse a vacuously passing port-isolation assertion"
    assert all(port.get("host_ip") == "127.0.0.1" for _, port in published), (
        "Development Compose published a port outside IPv4 loopback"
    )


def test_ci_055_owned_postgres_accepts_connections(sandbox, values):
    status = owned_compose(
        sandbox, "exec", "-T", "postgres", "pg_isready",
        "-U", values["POSTGRES_USER"], "-d", values["POSTGRES_DB"],
    )
    assert "accepting connections" in status, "PostgreSQL is not ready"


def test_ci_056_owned_kafka_accepts_client_connections(sandbox):
    # In the original CI, kafka-topics --list succeeds only when the broker
    # accepts a client connection. owned_compose raises on nonzero exit.
    topics = owned_compose(
        sandbox, "exec", "-T", "kafka",
        "/opt/bitnami/kafka/bin/kafka-topics.sh",
        "--bootstrap-server", "kafka:9092", "--list",
    )
    assert isinstance(topics, str), "Kafka did not produce a command result"


def test_ci_057_owned_patient_login_page_responds(sandbox):
    require_owned(sandbox)
    base = test_runner.published_port(sandbox, "clinic-client", 8081)
    with request.urlopen(base + "/login", timeout=10) as response:
        assert response.status == 200, "Patient login page returned a non-success status"


def _verify_bpmn_definition(sandbox, camunda, process_key):
    require_owned(sandbox)
    definitions = camunda.query("/process-definition", key=process_key)
    assert isinstance(definitions, list), "Camunda process list must be JSON array"
    assert any(item.get("key") == process_key for item in definitions
               if isinstance(item, dict)), (
        "BPMN process was not available after waiting: " + process_key
    )


def test_ci_058_059_user_process_is_deployed(sandbox, camunda):
    _verify_bpmn_definition(sandbox, camunda, BPMN_KEYS[0])


def test_ci_058_059_dental_clinic_process_is_deployed(sandbox, camunda):
    _verify_bpmn_definition(sandbox, camunda, BPMN_KEYS[1])


def test_ci_058_059_lab_process_is_deployed(sandbox, camunda):
    _verify_bpmn_definition(sandbox, camunda, BPMN_KEYS[2])
