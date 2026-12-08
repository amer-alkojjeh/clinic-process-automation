"""Narrow page actions for the existing Thymeleaf portal (no mock UI).

Locators correspond to the real form actions, labels and routes. Expected
business outcomes remain in the independently selectable test scenarios.
"""
import secrets

from playwright.sync_api import expect


def synthetic_patient():
    suffix = secrets.token_hex(7)
    return {
        "email": f"browser-{suffix}@example.invalid",
        "name": "Synthetic Browser Patient",
        "password": "Synthetic-browser-" + secrets.token_urlsafe(14),
        "phone": "0000000000",
    }


def patient_login(page, origin, email, password):
    page.goto(origin + "/login")
    form = page.locator("form[action='/loginUser']")
    expect(form).to_be_visible()
    form.locator("input[name='username']").fill(email)
    form.locator("input[name='password']").fill(password)
    form.locator("input[type='submit']").click()
    expect(page).to_have_url(origin + "/dashboard")
    expect(page.get_by_role("heading", name="My treatment requests")).to_be_visible()


def clinic_login(page, origin, username, password):
    page.goto(origin + "/clinic/login")
    form = page.locator("form[action='/clinic/login']")
    expect(form).to_be_visible()
    form.locator("input[name='username']").fill(username)
    form.locator("input[name='password']").fill(password)
    form.get_by_role("button", name="Sign in").click()
    expect(page).to_have_url(origin + "/clinic/dashboard")
    expect(page.get_by_role("heading", name="Clinic treatment queue")).to_be_visible()


def register_patient(page, origin, credentials):
    page.goto(origin + "/register")
    form = page.locator("form[action='/registerUser']")
    expect(form).to_be_visible()
    form.locator("input[name='email']").fill(credentials["email"])
    form.locator("input[name='userName']").fill(credentials["name"])
    form.locator("input[name='password']").fill(credentials["password"])
    form.locator("input[name='pass2']").fill(credentials["password"])
    form.locator("input[name='phoneNumber']").fill(credentials["phone"])
    form.get_by_role("button", name="Register").click()
    expect(page).to_have_url(origin + "/login")
