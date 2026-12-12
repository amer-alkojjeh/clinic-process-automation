"""AT-10 — independent real-timer feedback, draft checkout and notification test.

The test waits for the real patient appointment timer; no clock or BPMN
mocking, and no use of patient data created by another test.
"""
from decimal import Decimal

from tests.system.framework.workflow import wait_until


def test_feedback_checkout_and_notification_lifecycle(
        driver, staff_id, camunda, database):
    case = driver.create_case(minutes=3)
    assert driver.review(case, staff_id)["status"] == "AWAITING_CLINIC_DECISION"
    assert driver.decide(case, staff_id)["status"] == "AWAITING_PATIENT_RESPONSE"
    assert driver.respond(case)["status"] == "CONFIRMED"
    assert driver.treatment(case)["status"] == "CONFIRMED"

    # The patient's feedback timer is distinct from the clinic's PT1S
    # demonstration wait. Feedback must not be possible before that timer.
    assert driver.feedback_available(case) is False
    driver.submit_feedback(case, expected=409)

    assert wait_until(lambda: driver.feedback_available(case),
                      lambda available: available is True,
                      label="patient feedback timer", timeout=270, interval=1) is True
    assert True in camunda.variable_values(case.patient_process_id, "feedbackRequested")
    wait_until(lambda: camunda.process_finished(case.clinic_process_id),
               bool, label="routine clinic process finished", timeout=30)
    assert True in camunda.historic_variable_values(case.clinic_process_id, "routine")
    assert False in camunda.historic_variable_values(case.clinic_process_id, "special")

    driver.feedback_available(case, user_id=999999, expected=404)
    driver.submit_feedback(case, user_id=999999, expected=404)
    assert driver.treatment(case)["status"] == "CONFIRMED"

    driver.submit_feedback(case, rating="Excellent",
                           comments="Synthetic quality check")
    assert driver.treatment(case)["status"] == "COMPLETED"
    driver.submit_feedback(case, rating="Excellent", expected=409)
    assert database.feedback_rows(case.treatment_id) == [
        (case.user_id, "Excellent", "Synthetic quality check")
    ]
    wait_until(lambda: camunda.process_finished(case.patient_process_id),
               bool, label="feedback patient process finished", timeout=30)

    invoice = driver.invoice(case)
    assert invoice["treatmentId"] == case.treatment_id
    assert invoice["status"] == "DRAFT"
    assert invoice["currency"] == "USD"
    assert Decimal(str(invoice["subtotal"])) == Decimal("30.00")
    assert Decimal(str(invoice["discountRate"])) == Decimal("0.1000")
    assert Decimal(str(invoice["discountAmount"])) == Decimal("3.00")
    assert Decimal(str(invoice["total"])) == Decimal("27.00")
    assert database.invoice_count(case.treatment_id) == 1
    driver.invoice(case, user_id=999999, expected=404)

    def feedback_notices():
        return [entry for entry in driver.notifications(case)
                if entry.get("kind") == "FEEDBACK_AVAILABLE"
                and entry.get("treatmentId") == case.treatment_id]

    notice = wait_until(feedback_notices, lambda values: len(values) == 1,
                        label="single feedback notification", timeout=30)[0]
    assert notice["readAt"] is None
    assert notice["message"] == "Feedback is now available for your treatment."
    assert database.notification_state(notice["id"], case.user_id).read is False
    driver.mark_notification_read(notice["id"], 999999, expected=404)
    driver.mark_notification_read(notice["id"], case.user_id)
    status = database.notification_state(notice["id"], case.user_id)
    assert status.read is True
    assert status.email_status == "NOT_REQUESTED"
    assert len(feedback_notices()) == 1
