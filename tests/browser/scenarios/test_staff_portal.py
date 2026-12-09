"""UI-03 — staff administration, role boundaries and live session revocation."""
import re
import secrets

from playwright.sync_api import expect

from tests.browser.framework import clinic_login


def test_staff_role_admin_and_browser_session_revocation(
        page, browser_engine, browser_context, portal_url, values, api):
    origin = portal_url
    clinic_login(page, origin, values["CLINIC_STAFF_USERNAME"],
                 values["CLINIC_STAFF_PASSWORD"])
    # The clinic role must not enter the patient dashboard (opposite direction
    # to the patient-to-clinic boundary exercised by UI-01).
    patient_dashboard = page.goto(origin + "/dashboard")
    assert patient_dashboard is not None and patient_dashboard.status == 403
    page.goto(origin + "/clinic/dashboard")
    page.get_by_role("link", name="Manage staff accounts").click()
    expect(page).to_have_url(origin + "/clinic/admin/staff")
    expect(page.get_by_role("heading", name="Create a staff account")).to_be_visible()

    username = "browser-staff-" + secrets.token_hex(6)
    password = "Synthetic-" + secrets.token_urlsafe(16)
    form = page.locator("form[action='/clinic/admin/staff']")

    # An authenticated admin POST with no CSRF field must not create staff.
    denied = browser_context.request.post(
        origin + "/clinic/admin/staff",
        form={"username": username, "displayName": "Synthetic Browser Staff",
              "password": password}, max_redirects=0)
    assert denied.status == 403
    assert not any(item.get("username") == username for item
                   in api.get("/client/clinic/staff", actor_id=api.bootstrap_staff_id(values)))

    form.locator("input[name='username']").fill(username)
    form.locator("input[name='displayName']").fill("Synthetic Browser Staff")
    form.locator("input[name='password']").fill(password)
    with page.expect_response(
            lambda response: response.url == origin + "/clinic/admin/staff"
            and response.request.method == "POST") as creation_response:
        form.get_by_role("button", name="Create staff account").click()
    assert creation_response.value.status == 302
    expect(page).to_have_url(origin + "/clinic/admin/staff")
    row = page.locator("tbody tr").filter(has_text=username)
    expect(row).to_have_count(1)
    expect(row.get_by_text("Enabled")).to_be_visible()
    expect(row.get_by_role("button", name="Disable")).to_be_visible()

    staff_context = browser_engine.new_context(
        viewport={"width": 1280, "height": 800}, locale="en-US", timezone_id="UTC")
    staff = staff_context.new_page()
    staff.set_default_timeout(12000)
    try:
        clinic_login(staff, origin, username, password)
        # Ordinary staff may view the clinic queue but not the administrator UI.
        forbidden = staff.goto(origin + "/clinic/admin/staff")
        assert forbidden is not None and forbidden.status == 403
        staff.goto(origin + "/clinic/dashboard")
        expect(staff.get_by_role("heading", name="Clinic treatment queue")).to_be_visible()
        expect(staff.get_by_role("link", name="Manage staff accounts")).to_have_count(0)

        row.get_by_role("button", name="Disable").click()
        expect(page).to_have_url(origin + "/clinic/admin/staff")
        row = page.locator("tbody tr").filter(has_text=username)
        expect(row.get_by_text("Disabled")).to_be_visible()
        expect(row.get_by_role("button", name="Enable")).to_be_visible()

        # The existing staff browser session is invalidated on disable.
        staff.goto(origin + "/clinic/dashboard")
        expect(staff).to_have_url(origin + "/clinic/login?expired")
        staff.goto(origin + "/clinic/login")
        staff.locator("input[name='username']").fill(username)
        staff.locator("input[name='password']").fill(password)
        staff.get_by_role("button", name="Sign in").click()
        expect(staff).to_have_url(origin + "/clinic/login?error")
        expect(staff.get_by_text("Invalid clinic staff credentials.")).to_be_visible()

        row.get_by_role("button", name="Enable").click()
        expect(page).to_have_url(origin + "/clinic/admin/staff")
        clinic_login(staff, origin, username, password)
        expect(staff.get_by_role("heading", name="Clinic treatment queue")).to_be_visible()

        staff.locator("form[action='/clinic/logout'] button[type='submit']").click()
        expect(staff).to_have_url(origin + "/clinic/login?logout")
        staff.goto(origin + "/clinic/dashboard")
        expect(staff).to_have_url(origin + "/clinic/login")
    finally:
        staff_context.close()
