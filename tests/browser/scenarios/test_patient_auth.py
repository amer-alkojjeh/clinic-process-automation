"""UI-01 — real patient registration, appointment request, cookies and CSRF."""
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin

from playwright.sync_api import expect

from tests.browser.framework import patient_login, register_patient, synthetic_patient


def test_patient_registration_login_csrf_cookie_and_logout(
        page, portal_url, browser_context, api, values):
    origin = portal_url

    # Anonymous browser sessions must not reach protected patient or staff UI.
    page.goto(origin + "/dashboard")
    expect(page).to_have_url(origin + "/login")
    clinic_redirect = browser_context.request.get(
        origin + "/clinic/dashboard", max_redirects=0)
    assert clinic_redirect.status == 302
    assert urljoin(origin + "/clinic/dashboard",
                   clinic_redirect.headers["location"]) == origin + "/clinic/login"
    page.goto(origin + "/clinic/dashboard")
    expect(page).to_have_url(origin + "/clinic/login")

    credentials = synthetic_patient()

    # Real browser form validation, submission and redirect (not a REST seed).
    register_patient(page, origin, credentials)

    # Real routes with valid form data but *without* the Thymeleaf CSRF field
    # must be rejected even when sent from an existing browser context.
    login_without_csrf = browser_context.request.post(
        origin + "/loginUser", form={"username": credentials["email"],
                                    "password": credentials["password"]},
        max_redirects=0)
    assert login_without_csrf.status == 403
    register_without_csrf = browser_context.request.post(
        origin + "/registerUser", form={"email": "csrf-browser@example.invalid",
                                       "userName": "Synthetic",
                                       "password": "untrusted-password",
                                       "phoneNumber": "1234567890"},
        max_redirects=0)
    assert register_without_csrf.status == 403
    clinic_login_without_csrf = browser_context.request.post(
        origin + "/clinic/login",
        form={"username": values["CLINIC_STAFF_USERNAME"],
              "password": values["CLINIC_STAFF_PASSWORD"]},
        max_redirects=0)
    assert clinic_login_without_csrf.status == 403

    patient_login(page, origin, credentials["email"], credentials["password"])

    cookies = [c for c in browser_context.cookies() if c["name"] == "JSESSIONID"]
    assert len(cookies) == 1
    assert cookies[0]["httpOnly"] is True
    assert cookies[0]["sameSite"] == "Lax"

    # Spring Security keeps the staff role separate from patient sessions.
    forbidden = page.goto(origin + "/clinic/dashboard")
    assert forbidden is not None
    assert forbidden.status == 403 or page.url.startswith(origin + "/clinic/login")
    page.goto(origin + "/dashboard")
    expect(page.get_by_role("button", name="Request treatment")).to_be_visible()

    # Real patient-facing appointment creation, with an explicit future date.
    patient_id = int(page.locator("form[action='/sendRequest'] input[name='userId']")
                     .get_attribute("value"))
    form = page.locator("form[action='/sendRequest']")
    form.locator("select[name='type']").select_option("Routine Check Up / Consultancy")
    appointment_day = (datetime.now(timezone.utc) + timedelta(days=2)).date().isoformat()
    form.locator("input[name='date']").fill(appointment_day)
    form.locator("input[name='time']").fill("09:30")
    form.locator("input[name='note']").fill("Synthetic browser appointment request")
    form.get_by_role("button", name="Request treatment").click()
    expect(page).to_have_url(origin + "/treatmentSent")
    expect(page.get_by_text("Your request has been submitted and is awaiting clinic review.")).to_be_visible()
    created = api.get(f"/client/treatments?userId={patient_id}")
    matches = [item for item in created
               if item.get("notes") == "Synthetic browser appointment request"]
    assert len(matches) == 1
    assert matches[0]["status"] == "ACTIVE"

    page.goto(origin + "/dashboard")
    with page.expect_response(
            lambda response: response.url == origin + "/logout"
            and response.request.method == "POST") as logout_response:
        page.locator("form.patient-logout button[type='submit']").click()
    assert logout_response.value.status == 302
    expect(page).to_have_url(origin + "/login?logout")
    page.goto(origin + "/dashboard")
    expect(page).to_have_url(origin + "/login")
