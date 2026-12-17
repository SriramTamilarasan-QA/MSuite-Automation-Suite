from pathlib import Path

import pytest

from pages.classification_page import ClassificationPage
from pages.login_page import MicrosoftLoginPage
from utils.coverage_report import load_coverage


def test_environment_configuration(settings):
    assert settings.base_url.startswith("https://")
    assert settings.environment == "uat"


def test_attached_test_cases_are_loadable():
    inventories, _ = load_coverage(Path(__file__).resolve().parents[1] / "test_data")
    assert inventories
    assert all(inventory.cases for inventory in inventories)


@pytest.mark.smoke
def test_open_latest_classification_loan(settings, page):
    assert settings.loan_number, "LOAN_NUMBER is not configured in the environment"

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
    assert "#/DocClassification" in classification.page.url
