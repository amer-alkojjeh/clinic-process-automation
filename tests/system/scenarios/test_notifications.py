"""AT-07 — independent patient-notification ownership/read tracking."""
from tests.system.framework.workflow import wait_until


def test_clinic_decision_notification_is_unique_and_owned(
        driver, staff_id, database):
    case = driver.create_case()
    assert driver.review(case, staff_id)["status"] == "AWAITING_CLINIC_DECISION"
    assert driver.decide(case, staff_id)["status"] == "AWAITING_PATIENT_RESPONSE"

    def matching():
        return [item for item in driver.notifications(case)
                if item.get("kind") == "CLINIC_DECISION_AVAILABLE"
                and item.get("treatmentId") == case.treatment_id]

    matches = wait_until(matching, lambda entries: len(entries) == 1,
                         label="one patient decision notification", timeout=30)
    notice = matches[0]
    assert type(notice["id"]) is int and notice["id"] > 0
    assert notice["readAt"] is None
    assert notice["message"] == "A clinic decision is ready to review."
    state = database.notification_state(notice["id"], case.user_id)
    assert state is not None
    assert state.read is False
    assert state.email_status == "NOT_REQUESTED"

    # Ownership is enforced on the REST action, not just in the web template.
    driver.mark_notification_read(notice["id"], user_id=0, expected=404)
    assert database.notification_state(notice["id"], case.user_id).read is False
    driver.mark_notification_read(notice["id"], user_id=case.user_id)
    state = database.notification_state(notice["id"], case.user_id)
    assert state.read is True
    assert state.email_status == "NOT_REQUESTED"

    # Reading an already read notification must not create another record.
    driver.mark_notification_read(notice["id"], user_id=case.user_id)
    refreshed = matching()
    assert len(refreshed) == 1
    assert refreshed[0]["readAt"] is not None
