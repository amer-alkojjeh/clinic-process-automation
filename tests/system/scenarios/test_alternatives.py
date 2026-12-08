"""AT-05/AT-06 — independent acceptance and rejection of clinic alternatives.

Each pytest test starts with its own synthetic patient and treatment. No
prerequisite smoke script or cross-test IDs are needed.
"""
from datetime import datetime, timedelta, timezone

from tests.system.framework.workflow import wait_until


def _task_present(tasks, key):
    return any(item.get("taskDefinitionKey") == key for item in tasks)


def _propose_alternative(driver, staff_id, camunda, database):
    case = driver.create_case()
    wait_until(lambda: camunda.tasks(case.clinic_process_id),
               lambda tasks: _task_present(tasks, "Task_0ted7la"),
               label="new clinic review task", timeout=30)

    reviewed = driver.review(case, staff_id, approved=False)
    assert reviewed["status"] == "AWAITING_CLINIC_DECISION"
    wait_until(lambda: camunda.tasks(case.clinic_process_id),
               lambda tasks: _task_present(tasks, "Task_161mlly"),
               label="clinic alteration task", timeout=30)

    proposal_date = (datetime.now(timezone.utc) + timedelta(days=3)).date().isoformat()
    proposed = driver.decide(case, staff_id,
                            proposed_date=proposal_date, proposed_time="10:30:00",
                            comments="Synthetic alternative appointment")
    assert proposed["status"] == "AWAITING_PATIENT_RESPONSE"
    assert proposed["clinicConfirmed"] is False
    wait_until(lambda: camunda.tasks(case.patient_process_id),
               lambda tasks: _task_present(tasks, "Task_PatientAlterationResponse"),
               label="patient alteration response task", timeout=30)

    assert database.audit_count("CLINIC_REQUEST_REVIEWED", "TREATMENT",
                                case.treatment_id, staff_id) == 1
    assert database.audit_count("CLINIC_ALTERNATIVE_PROPOSED", "TREATMENT",
                                case.treatment_id, staff_id) == 1
    return case, proposal_date


def test_patient_accepts_alternative_appointment(driver, staff_id, camunda, database):
    case, proposal_date = _propose_alternative(driver, staff_id, camunda, database)

    # A non-owner cannot read or respond to the alternative.
    driver.treatment(case, user_id=0, expected=404)
    driver.respond(case, accepted=True, user_id=0, expected=404)
    assert driver.treatment(case)["status"] == "AWAITING_PATIENT_RESPONSE"

    accepted = driver.respond(case, accepted=True)
    assert accepted["status"] == "CONFIRMED"
    assert driver.treatment(case)["status"] == "CONFIRMED"
    assert str(accepted["date"]).startswith(proposal_date)
    assert accepted["proposedDate"] is None
    assert accepted["proposedTime"] is None
    wait_until(lambda: camunda.variable_values(case.patient_process_id, "accept"),
               lambda values: True in values,
               label="alternative acceptance flag", timeout=30)
    wait_until(lambda: camunda.variable_values(case.clinic_process_id, "decline"),
               lambda values: False in values,
               label="clinic not-declined flag", timeout=30)
    # A confirmed alternative can legitimately proceed to the simulated
    # clinic checkout before the future patient feedback timer; invoice
    # absence is not an invariant of the accepted path.


def test_patient_declines_alternative_and_cannot_reopen(
        driver, staff_id, camunda, database):
    case, _ = _propose_alternative(driver, staff_id, camunda, database)
    declined = driver.respond(case, accepted=False)
    assert declined["status"] == "CANCELED"
    wait_until(lambda: camunda.process_finished(case.clinic_process_id),
               bool, label="declined clinic process completion", timeout=30)
    wait_until(lambda: camunda.process_finished(case.patient_process_id),
               bool, label="declined patient process completion", timeout=30)
    assert True in camunda.historic_variable_values(case.clinic_process_id, "decline")
    assert database.invoice_count(case.treatment_id) == 0

    driver.respond(case, accepted=True, expected=409)
    assert driver.treatment(case)["status"] == "CANCELED"
