"""UI-02 — real clinic approval, patient acceptance, and notification review."""
from playwright.sync_api import expect

from tests.browser.framework import clinic_login, patient_login
from tests.system.framework.workflow import wait_until


def test_clinic_confirmation_patient_acceptance_and_notification(
        page, browser_engine, portal_url, driver, values, staff_id, database):
    case = driver.create_case()
    origin = portal_url

    # Patient and staff use different real browser sessions, never shared cookies.
    clinic_context = browser_engine.new_context(
        viewport={"width": 1280, "height": 800}, locale="en-US", timezone_id="UTC")
    clinic_page = clinic_context.new_page()
    clinic_page.set_default_timeout(12000)
    try:
        clinic_login(clinic_page, origin, values["CLINIC_STAFF_USERNAME"],
                     values["CLINIC_STAFF_PASSWORD"])

        queue_row = clinic_page.locator("tbody tr").filter(
            has_text=case.patient_email)
        expect(queue_row).to_have_count(1)
        queue_row.get_by_role("link", name="Review").click()
        expect(clinic_page).to_have_url(
            origin + f"/clinic/treatments/{case.treatment_id}")
        expect(clinic_page.get_by_role("heading", name="Initial review")).to_be_visible()

        # Browser cookies alone do not authorize a POST without CSRF proof.
        unprotected = clinic_context.request.post(
            origin + f"/clinic/treatments/{case.treatment_id}/review",
            form={"approved": "true"}, max_redirects=0)
        assert unprotected.status == 403
        assert driver.treatment(case)["status"] == "ACTIVE"

        clinic_page.get_by_role(
            "button", name="Proceed with requested appointment").click()
        expect(clinic_page.get_by_role(
            "heading", name="Confirm requested appointment")).to_be_visible()
        clinic_page.locator("textarea[name='comments']").fill(
            "Synthetic browser clinic confirmation")
        clinic_page.get_by_role("button", name="Confirm appointment").click()
        expect(clinic_page).to_have_url(origin + "/clinic/dashboard")
        assert driver.treatment(case)["status"] == "AWAITING_PATIENT_RESPONSE"
        assert database.audit_count("CLINIC_APPOINTMENT_CONFIRMED", "TREATMENT",
                                    case.treatment_id, staff_id) == 1
    finally:
        clinic_context.close()

    patient_login(page, origin, case.patient_email, case.patient_password)
    link = page.locator(f'a[href="/treatments/{case.treatment_id}"]')
    expect(link).to_have_count(1)
    link.click()
    expect(page).to_have_url(origin + "/treatmentStatus")
    expect(page.get_by_role("button", name="Accept appointment")).to_be_visible()

    page.get_by_role("button", name="Accept appointment").click()
    expect(page.get_by_text("You accepted the appointment. It is confirmed.")).to_be_visible()
    assert driver.treatment(case)["status"] == "CONFIRMED"

    page.goto(origin + "/dashboard")
    page.get_by_role("link", name="View my notifications").click()
    expect(page).to_have_url(origin + "/notifications")
    notice = page.locator("article").filter(
        has_text="A clinic decision is ready to review.")
    expect(notice).to_have_count(1)
    expect(notice.get_by_role("button", name="Mark as read")).to_be_visible()

    notifications = driver.notifications(case)
    matches = [item for item in notifications
               if item.get("kind") == "CLINIC_DECISION_AVAILABLE"
               and item.get("treatmentId") == case.treatment_id]
    assert len(matches) == 1
    notice_id = matches[0]["id"]
    assert database.notification_state(notice_id, case.user_id).read is False

    notice.get_by_role("button", name="Mark as read").click()
    expect(page).to_have_url(origin + "/notifications")
    expect(page.locator("article").filter(
        has_text="A clinic decision is ready to review.")
        .get_by_role("button", name="Mark as read")).to_have_count(0)
    assert database.notification_state(notice_id, case.user_id).read is True
