"""Pilot AT-08: real BPMN -> Kafka -> simulated lab completion.

The clinic BPMN uses a one-second demonstration wait on its special-treatment
path; the separately scheduled appointment time governs patient-side feedback.
This test remains separate from CI-restricted Kafka outage/replay tests.
"""
import json
from urllib import error, request

import test_env

from tests.system.framework.kafka import (
    publish_duplicate, publish_malformed_fixture, read_quarantined_fixture,
)
from tests.system.framework.workflow import wait_until


def test_special_treatment_persists_one_completed_lab_order(
        sandbox, api, camunda, database, driver, staff_id):
    case = driver.create_case(kind="Teeth Whitening", minutes=3)

    assert driver.review(case, staff_id)["status"] == "AWAITING_CLINIC_DECISION"
    assert driver.decide(case, staff_id)["status"] == "AWAITING_PATIENT_RESPONSE"

    # No lab order may exist before the patient accepts. After acceptance the
    # clinic model has only a PT1S simulated wait, so avoid a flaky post-accept
    # assertion that would race the asynchronous BPMN job executor.
    assert database.lab_orders(case.treatment_id) == []
    assert driver.respond(case)["status"] == "CONFIRMED"
    assert driver.treatment(case)["status"] == "CONFIRMED"

    rows = wait_until(
        lambda: database.lab_orders(case.treatment_id),
        lambda orders: len(orders) == 1 and
        orders[0].status == "LAB_WORKFLOW_COMPLETED",
        label="persisted Kafka laboratory workflow completion",
        timeout=90, interval=1,
    )
    assert len(rows) == 1
    order = rows[0]
    assert order.order_id
    assert order.treatment_type == "Teeth Whitening"
    assert order.product_id == "<unspecified>"
    assert order.status == "LAB_WORKFLOW_COMPLETED"
    assert order.published is True
    assert order.completed is True

    wait_until(lambda: camunda.lab_order_history_count(order.order_id),
               lambda count: count == 1,
               label="one laboratory BPMN process per order", timeout=30)
    wait_until(lambda: camunda.process_finished(case.clinic_process_id),
               lambda finished: bool(finished),
               label="clinic process terminal state", timeout=30)
    assert camunda.tasks(case.clinic_process_id, "Task_0ted7la") == []
    assert driver.treatment(case)["status"] == "CONFIRMED"

    # QA-07 / P-060..062: replay the same completed synthetic Kafka event.
    # A later malformed event is sent through the same single input partition.
    # Observing that exact fixture in the DLT proves the earlier duplicate has
    # already been handled; a fixed sleep alone could otherwise miss a duplicate.
    publish_duplicate(sandbox, order.order_id, case.treatment_id,
                      order.treatment_type)
    publish_malformed_fixture(sandbox)
    quarantined = read_quarantined_fixture(sandbox)
    assert quarantined == "{not-json", "Malformed event must reach the DLT"

    after_replay = database.lab_orders(case.treatment_id)
    assert len(after_replay) == 1, "Duplicate Kafka event created another lab order"
    assert after_replay[0].order_id == order.order_id
    assert after_replay[0].status == "LAB_WORKFLOW_COMPLETED"
    assert after_replay[0].completed is True
    assert camunda.lab_order_history_count(order.order_id) == 1, (
        "Duplicate Kafka event started another lab process"
    )

    # QA-07 / P-034..P-038: reproduce the original synchronous rollback
    # assertion against this same completed synthetic order. Unlike Kafka
    # replay, this calls the Camunda message correlation endpoint directly.
    # An already-completed order must reject the second attempted lab start.
    test_env.check_context(sandbox)
    test_env.verify_objects(sandbox, present=True)
    before_history = camunda.lab_order_history_count(order.order_id)
    assert before_history == 1, "Expected exactly one completed lab process"
    before_rows = database.lab_orders(case.treatment_id)
    assert len(before_rows) == 1
    assert before_rows[0].status == "LAB_WORKFLOW_COMPLETED"

    payload = {
        "messageName": "LabProcessStartMessage",
        "processVariables": {
            "orderId": {"value": order.order_id, "type": "String"},
            "treatmentId": {"value": case.treatment_id, "type": "Long"},
            "treatmentType": {"value": "Teeth Whitening", "type": "String"},
        },
    }
    correlation = request.Request(
        camunda.base + "/message",
        data=json.dumps(payload).encode("utf-8"),
        headers={**camunda.headers, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with request.urlopen(correlation, timeout=12) as response:
            rejection_status = response.status
    except error.HTTPError as exc:
        rejection_status = exc.code

    assert rejection_status >= 400, (
        "Duplicate synchronous lab-process start was not rejected"
    )
    assert camunda.lab_order_history_count(order.order_id) == before_history, (
        "Rejected lab-process start persisted an additional Camunda process"
    )
    assert database.lab_orders(case.treatment_id) == before_rows, (
        "Rejected lab-process start changed the persisted laboratory order"
    )
