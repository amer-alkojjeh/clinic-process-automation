"""Playwright fixtures with an owned, loopback-only browser test environment.

Shares the Stage 3 sandbox/API fixtures, not browser cookies or test state.
Chromium is opened by Playwright in the local test runner process.
"""
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import sync_playwright, Error as PlaywrightError

pytest_plugins = ("tests.system.conftest",)


@pytest.fixture(scope="session")
def portal_url(sandbox):
    # The system conftest verifies the run manifest, Docker daemon, labels and
    # expected services. Derive a browser URL only from the owned published port.
    import test_runner

    return test_runner.published_port(sandbox, "clinic-client", 8081)


@pytest.fixture(scope="session")
def browser_engine():
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=os.environ.get("CLINIC_TEST_HEADED") != "1")
            try:
                yield browser
            finally:
                browser.close()
    except PlaywrightError as exc:
        pytest.fail("Chromium is unavailable. Run: python3 -m playwright install chromium")


@pytest.fixture
def browser_context(browser_engine):
    context = browser_engine.new_context(
        viewport={"width": 1280, "height": 800},
        locale="en-US", timezone_id="UTC",
        accept_downloads=False,
    )
    # The portal loads one legacy script from a public CDN. Browser acceptance
    # should never depend on that third party: all business routes are local.
    def local_only(route):
        if urlsplit(route.request.url).hostname in ("127.0.0.1", "localhost"):
            route.continue_()
        else:
            route.abort()

    context.route("**/*", local_only)
    try:
        yield context
    finally:
        context.close()


@pytest.fixture
def page(browser_context, request):
    current = browser_context.new_page()
    current.set_default_timeout(12000)
    try:
        yield current
    finally:
        # A screenshot is useful for fixing unexpected layout/login failures.
        # Avoid traces/HAR: those may contain generated passwords or tokens.
        report = getattr(request.node, "rep_call", None)
        target = os.environ.get("CLINIC_TEST_REPORT_DIR")
        if report is not None and report.failed and target and not current.is_closed():
            try:
                current.locator("input[type=password]").evaluate_all(
                    "(inputs) => inputs.forEach(input => { input.value = ''; })")
                name = re.sub(r"[^a-zA-Z0-9._-]", "_", request.node.name)[:90]
                current.screenshot(path=str(Path(target) / ("browser-" + name + ".png")),
                                   full_page=True)
            except PlaywrightError:
                pass
        current.close()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    result = yield
    report = result.get_result()
    setattr(item, "rep_" + report.when, report)
