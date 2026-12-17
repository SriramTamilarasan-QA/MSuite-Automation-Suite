from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import tests.conftest as framework


@pytest.fixture
def page():
    return object()


@pytest.fixture
def settings():
    return SimpleNamespace(
        loan_number="example-loan",
        username="example-user",
        password="example-password",
        manual_mfa_timeout_seconds=180,
        base_url="https://example.test/",
        customer_name="example-customer",
    )


@pytest.fixture(autouse=True)
def fake_navigation(monkeypatch, page):
    login = Mock()
    classification = Mock()
    classification.page = object()
    hil = object()
    login_class = Mock(return_value=login)
    classification_class = Mock(return_value=classification)
    hil_class = Mock(return_value=hil)
    monkeypatch.setattr(framework, "MicrosoftLoginPage", login_class)
    monkeypatch.setattr(framework, "ClassificationPage", classification_class)
    monkeypatch.setattr(framework, "ClassificationHILPage", hil_class)
    return SimpleNamespace(
        login=login,
        login_class=login_class,
        classification=classification,
        classification_class=classification_class,
        hil=hil,
        hil_class=hil_class,
    )


def test_hil_fixture_opens_configured_loan(hil_page, page, settings, fake_navigation):
    fake_navigation.login_class.assert_called_once_with(
        page,
        username=settings.username,
        password=settings.password,
        manual_mfa_timeout_seconds=settings.manual_mfa_timeout_seconds,
    )
    fake_navigation.login.sign_in.assert_called_once_with(settings.base_url)
    fake_navigation.classification_class.assert_called_once_with(page)
    fake_navigation.classification.open_checklist_classification.assert_called_once_with(
        settings.customer_name
    )
    fake_navigation.classification.open_loan.assert_called_once_with(settings.loan_number)
    fake_navigation.hil_class.assert_called_once_with(fake_navigation.classification.page)
    assert hil_page is fake_navigation.hil