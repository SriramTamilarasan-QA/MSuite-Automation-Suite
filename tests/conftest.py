from datetime import datetime
from pathlib import Path
import time

import pytest
from playwright.sync_api import sync_playwright

from config.settings import get_settings
from pages.classification_hil_page import ClassificationHILPage
from pages.classification_page import ClassificationPage
from pages.login_page import MicrosoftLoginPage
from utils.execution_report import ExcelExecutionReport
from utils.coverage_report import write_coverage_report


ARTIFACT_ROOT = Path("artifacts")


def pytest_addoption(parser):
    parser.addoption("--environment", action="store", default="uat")
    parser.addoption("--headed", action="store_true", default=False)
    parser.addoption(
        "--keep-browser-open",
        action="store_true",
        default=False,
        help="Keep headed Chromium open after the test until its window is closed",
    )
    parser.addoption(
        "--rerun-failed",
        action="store_true",
        default=False,
        help="Rerun failed scenarios and their declared prerequisites in each selected feature",
    )
    parser.addoption(
        "--only-cases",
        action="store",
        default="",
        help="Run selected comma-separated case IDs and their prerequisites in the selected feature",
    )
    parser.addoption(
        "--discover-hil-locators",
        action="store_true",
        default=False,
        help="Capture HIL locators before downstream scenarios in the same browser session",
    )
    parser.addoption(
        "--probe-usage-filters",
        action="store_true",
        default=False,
        help="After locator discovery, check usage filters against visible row badges",
    )
    parser.addoption(
        "--discover-hil-interactions",
        action="store_true",
        default=False,
        help="Inspect the New Document picker and page thumbnails without creating a document",
    )
    parser.addoption(
        "--allow-page-moves",
        action="store_true",
        default=False,
        help="Permit explicitly registered page-move scenarios to modify the configured test loan",
    )


@pytest.fixture(scope="session")
def settings(request):
    return get_settings(request.config.getoption("--environment"))


@pytest.fixture(scope="session")
def feature_execution_report(request):
    """Validate inventories once and keep results isolated by feature/worker."""
    root = Path(__file__).resolve().parents[1]
    worker = getattr(request.config, "workerinput", {}).get("workerid", "")
    suffix = f"_{worker}" if worker else ""
    reports = {}
    write_coverage_report(
        root / "test_data", root / "artifacts/reports" / f"test_case_coverage{suffix}.xlsx"
    )

    def get_report(catalog):
        feature = catalog.path.stem
        if feature not in reports:
            path = root / "artifacts/reports" / f"{feature}_execution_results{suffix}.xlsx"
            report = ExcelExecutionReport(path)
            report.rerun_failed = request.config.getoption("--rerun-failed")
            report.only_case_ids = {
                case_id.strip().upper()
                for case_id in request.config.getoption("--only-cases").split(",")
                if case_id.strip()
            }
            reports[feature] = report
        return reports[feature]

    yield get_report
    for report in reports.values():
        print(f"\nExcel execution results: {report.write()}")


@pytest.fixture(scope="session")
def playwright_context_manager():
    with sync_playwright() as playwright:
        yield playwright


@pytest.fixture
def browser(playwright_context_manager, request, settings):
    headless = not request.config.getoption("--headed")
    launch_args = []
    if settings.disable_webauthn:
        launch_args.append("--disable-features=WebAuthentication,WebAuthenticationRemoteDesktopSupport")

    browser = playwright_context_manager.chromium.launch(headless=headless, args=launch_args)
    yield browser

    keep_browser_open = request.config.getoption("--keep-browser-open")
    if not headless and keep_browser_open:
        print("Browser remains open for debugging. Close the Chromium window to finish pytest.")
        try:
            while browser.is_connected():
                time.sleep(1)
        finally:
            browser.close()
    else:
        browser.close()


@pytest.fixture
def context(browser, request):
    context = browser.new_context(viewport={"width": 1280, "height": 720})
    context.tracing.start(screenshots=True, snapshots=True, sources=True)
    yield context


@pytest.fixture
def page(context, request):
    page = context.new_page()
    yield page

    if getattr(request.node, "rep_call", None) and request.node.rep_call.failed:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        test_name = request.node.name

        screenshot_dir = ARTIFACT_ROOT / "screenshots"
        trace_dir = ARTIFACT_ROOT / "traces"
        screenshot_dir.mkdir(parents=True, exist_ok=True)
        trace_dir.mkdir(parents=True, exist_ok=True)

        page.screenshot(path=str(screenshot_dir / f"{test_name}_{timestamp}.png"), full_page=True)
        context = page.context
        context.tracing.stop(path=str(trace_dir / f"{test_name}_{timestamp}.zip"))
    else:
        page.context.tracing.stop()


@pytest.fixture
def hil_page(page, settings):
    """Open the configured loan in an isolated Classification HIL session."""
    if not settings.loan_number:
        raise ValueError("LOAN_NUMBER is not configured in the environment")

    login = MicrosoftLoginPage(
        page,
        username=settings.username,
        password=settings.password,
        manual_mfa_timeout_seconds=settings.manual_mfa_timeout_seconds,
    )
    login.sign_in(settings.base_url)
    classification = ClassificationPage(page)
    classification.open_checklist_classification(settings.customer_name)
    classification.open_loan(settings.loan_number)
    return ClassificationHILPage(classification.page)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    setattr(item, f"rep_{report.when}", report)
