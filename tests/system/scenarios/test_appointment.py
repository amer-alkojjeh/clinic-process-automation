"""Pilot AT-04: independent clinic confirmation and patient acceptance.

This test uses only generated synthetic identities and a test-owned stack.
"""
import time

from tests.system.framework.workflow import wait_until


def _task_present(tasks, key):
    return any(t.get("taskDefinitionKey") == key for t in tasks)


def test_confirmed_appointment_is_correlated_and_owned(
        api, camunda, driver, staff_id):
    case = driver.create_case()
    assert driver.treatment(case)["status"] == "ACTIVE"
    wait_until(lambda: camunda.tasks(case.clinic_process_id),
               lambda tasks: _task_present(tasks, "Task_0ted7la"),
               label="clinic review task", timeout=30)

    reviewed = driver.review(case, staff_id)
    assert reviewed["status"] == "AWAITING_CLINIC_DECISION"
    wait_until(lambda: camunda.tasks(case.clinic_process_id),
               lambda tasks: _task_present(tasks, "Task_0lz8l9v"),
               label="clinic confirmation task", timeout=30)

    decision = driver.decide(case, staff_id)
    assert decision["status"] == "AWAITING_PATIENT_RESPONSE"
    wait_until(lambda: camunda.variable_values(case.patient_process_id, "confirmation"),
               lambda values: True in values,
               label="patient confirmation message correlation", timeout=30)

    # A different (non-owner) user must not read or respond to the appointment.
    driver.treatment(case, user_id=0, expected=404)
    driver.respond(case, user_id=0, expected=404)
    assert driver.treatment(case)["status"] == "AWAITING_PATIENT_RESPONSE"

    # Preserve the legacy invariant: acceptance must update the BPMN duration.
    prior_duration = camunda.variable_values(case.patient_process_id, "duration")
    assert prior_duration and all(isinstance(value, str) and value.startswith("P")
                                  for value in prior_duration), "Expected BPMN durations"
    time.sleep(2)  # Match the existing Bash temporal precondition.
    accepted = driver.respond(case)
    assert accepted["status"] == "CONFIRMED"
    assert driver.treatment(case)["status"] == "CONFIRMED"
    wait_until(lambda: camunda.variable_values(case.patient_process_id, "accept"),
               lambda values: True in values,
               label="patient acceptance variable", timeout=30)
    wait_until(lambda: camunda.variable_values(case.clinic_process_id, "decline"),
               lambda values: False in values,
               label="clinic decline flag", timeout=30)
    wait_until(lambda: camunda.variable_values(case.patient_process_id, "duration"),
               lambda values: any(isinstance(value, str) and value.startswith("P")
                                  and value not in prior_duration for value in values),
               label="BPMN duration updated after appointment acceptance", timeout=20)
