"""UI-04 — real post-appointment feedback, notifications and demo checkout.

Only the feedback timer is slow. The clinic decision is seeded through the
already verified API driver; all patient interactions use a real browser.
"""
from playwright.sync_api import expect

from tests.browser.framework import patient_login
from tests.system.framework.workflow import wait_until


def test_feedback_checkout_ui_and_invoice_owner_boundary(
        page, browser_engine, portal_url, driver, staff_id, database):
    origin = portal_url
    case = driver.create_case(minutes=3)
    assert driver.review(case, staff_id)["status"] == "AWAITING_CLINIC_DECISION"
    assert driver.decide(case, staff_id)["status"] == "AWAITING_PATIENT_RESPONSE"
    assert driver.respond(case)["status"] == "CONFIRMED"

    patient_login(page, origin, case.patient_email, case.patient_password)
    page.goto(origin + f"/treatments/{case.treatment_id}")
    expect(page).to_have_url(origin + "/treatmentStatus")
    page.goto(origin + "/feedback")
    expect(page.get_by_text(
        "Feedback becomes available after your appointment.")).to_be_visible()

    # Real patient BPMN timer; do not mock browser clock or set a fixed sleep.
    assert wait_until(lambda: driver.feedback_available(case),
                      lambda available: available is True,
                      label="browser feedback timer",
                      timeout=270, interval=1) is True

    page.goto(origin + "/feedback")
    expect(page.get_by_text("Please rate our service")).to_be_visible()
    page.locator("select[name='rating']").select_option("Excellent")
    page.locator("textarea[name='comments']").fill("Synthetic browser feedback")
    page.get_by_role("button", name="Submit feedback").click()
    expect(page).to_have_url(origin + "/feedbackSubmitted")
    assert driver.treatment(case)["status"] == "COMPLETED"
    assert database.feedback_rows(case.treatment_id) == [
        (case.user_id, "Excellent", "Synthetic browser feedback")]

    wait_until(lambda: database.invoice_count(case.treatment_id),
               lambda count: count == 1, label="one demo checkout draft",
               timeout=45, interval=1)
    page.goto(origin + "/dashboard")
    link = page.locator(
        f'a[href="/treatments/{case.treatment_id}/invoice"]')
    expect(link).to_have_count(1)
    link.click()
    expect(page).to_have_url(
        origin + f"/treatments/{case.treatment_id}/invoice")
    expect(page.get_by_role("heading", name="Checkout draft")).to_be_visible()
    expect(page.get_by_text("Demonstration only.")).to_be_visible()
    expect(page.get_by_text("No payment has been processed.", exact=False)).to_be_visible()
    expect(page.get_by_text("27.00 USD")).to_be_visible()
    expect(page.get_by_text("DRAFT", exact=True)).to_be_visible()

    page.goto(origin + "/notifications")
    notice = page.locator("article").filter(
        has_text="Feedback is now available for your treatment.")
    expect(notice).to_have_count(1)
    notice.get_by_role("button", name="Mark as read").click()
    expect(notice.get_by_role("button", name="Mark as read")).to_have_count(0)

    # A distinct authenticated patient is still not entitled to view this draft.
    outsider = driver.create_case()
    other_context = browser_engine.new_context(
        viewport={"width": 1280, "height": 800}, locale="en-US", timezone_id="UTC")
    other_page = other_context.new_page()
    other_page.set_default_timeout(12000)
    try:
        patient_login(other_page, origin, outsider.patient_email,
                      outsider.patient_password)
        other_page.goto(origin + f"/treatments/{case.treatment_id}/invoice")
        expect(other_page).to_have_url(origin + "/dashboard")
        expect(other_page.get_by_role("heading", name="Checkout draft")).to_have_count(0)
    finally:
        other_context.close()
