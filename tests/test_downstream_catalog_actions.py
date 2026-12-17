from unittest.mock import MagicMock, call

import pytest

from pages.classification_hil_page import ClassificationHILPage
from tests.test_downstream_use_indicators import (
    ScenarioBlocked,
    _los_only_source_count,
    _run_combine_or,
    _run_drag_with_los_filter,
    _run_new_document_type_tags,
    _run_reset_all,
    _run_single_filter,
    _wait_for_document_rows,
)
from utils.downstream_clarified_actions import _strip_usage_fields, usage_field_removed


def test_document_rows_wait_accepts_visible_rows_after_hidden_first_row():
    page = MagicMock(spec=ClassificationHILPage)
    page.page = MagicMock()
    visible_row = MagicMock()
    page._visible_document_types.return_value = [visible_row]
    assert _wait_for_document_rows(page) == [visible_row]
    page.page.locator.assert_not_called()


def test_single_filter_starts_from_all():
    page = MagicMock(spec=ClassificationHILPage)
    page.expected_names_from_badges.return_value = ["document"]
    page.select_usage_filter.return_value = (1, ["document"])
    _run_single_filter(page, {"params": {"filter": "DE"}}, {"baseline_badges": []})
    assert page.select_usage_filter.call_args_list == [call("All"), call("DE")]


@pytest.mark.parametrize("title,expected", [
    ("LOS fields: 32 fields, 18 only from this document", 18),
    ("LOS fields: 17 fields", 0),
    ("LOS fields: 1 field, 0 only from this document", 0),
])
def test_los_only_source_count(title, expected):
    assert _los_only_source_count(title) == expected


def test_los_only_source_count_rejects_impossible_values():
    with pytest.raises(AssertionError, match="exceeds"):
        _los_only_source_count("LOS fields: 1 field, 2 only from this document")


def test_single_filter_blocks_when_required_tag_is_absent():
    page = MagicMock(spec=ClassificationHILPage)
    page.expected_names_from_badges.return_value = []
    with pytest.raises(ScenarioBlocked, match="No baseline"):
        _run_single_filter(
            page,
            {"params": {"filter": "Rules", "require_nonempty": True}},
            {"baseline_badges": []},
        )
    page.select_usage_filter.assert_not_called()


def test_or_filter_requires_distinct_test_data():
    page = MagicMock(spec=ClassificationHILPage)
    page.USAGE_TAGS = {"de", "los", "rules"}
    with pytest.raises(ScenarioBlocked, match="Rules-only"):
        _run_combine_or(
            page,
            {"params": {"filters": ["DE", "Rules"], "require_distinct_tags": ["DE", "Rules", "LOS"]}},
            {"baseline_badges": [("doc", {"de"})]},
        )
    page.select_usage_filter.assert_not_called()


def test_page_drag_blocks_without_verified_source_and_target():
    page = MagicMock(spec=ClassificationHILPage)
    page.page = MagicMock()
    page._visible_document_types.return_value = []
    page.expected_names_from_badges.return_value = []
    with pytest.raises(ScenarioBlocked, match="source with pages"):
        _run_drag_with_los_filter(page, {}, {"baseline_badges": []})
    page.page.mouse.down.assert_not_called()


def test_new_document_check_compares_type_tags_and_cancels():
    page = MagicMock(spec=ClassificationHILPage)
    page.page = MagicMock()
    page.NEW_DOCUMENT = "new"
    page.NEW_DOCUMENT_TYPE_INPUT = "search"
    page.DOCUMENT_PICKER_OPTIONS = "options"
    page._normalize_text.side_effect = lambda value: value.strip()
    button, search, options_locator = MagicMock(), MagicMock(), MagicMock()
    option = options_locator.filter.return_value.first
    options_locator.filter.return_value.count.return_value = 1
    de, los = MagicMock(), MagicMock()
    de.inner_text.return_value = "DE"
    los.inner_text.return_value = "LOS"
    option.locator.return_value.all.side_effect = [[de, los], []]
    page.page.locator.side_effect = lambda selector: {
        "new": button, "search": search, "options": options_locator,
    }[selector]
    result = _run_new_document_type_tags(
        page, {}, {"baseline_badges": [("tagged", {"de", "los"}), ("untagged", set())]},
    )
    assert "version options were not checked" in result
    button.click.assert_called_once()
    page.page.keyboard.press.assert_called_once_with("Escape")
    page.page.get_by_role.return_value.first.click.assert_called_once_with(timeout=5_000)


def test_clear_scenario_combines_filters_before_clearing():
    page = MagicMock(spec=ClassificationHILPage)
    page.expected_names_from_badges.return_value = ["document"]
    page.clear_usage_filters.return_value = ["document"]
    page.usage_filter_count.return_value = 1
    _run_reset_all(
        page,
        {"params": {"active_before": ["LOS", "Rules"]}},
        {"baseline_badges": [], "baseline_count": 1},
    )
    assert page.click_usage_filter.call_args_list == [
        call("LOS", expected_document_types=["document"]),
        call("Rules", expected_document_types=["document"]),
    ]
    page.clear_usage_filters.assert_called_once()


def test_strip_usage_fields_removes_nested_values_without_mutating_input():
    original = {"usage": {"de": 1}, "types": [{"usage": {"los": 2}, "name": "A"}]}
    stripped, count = _strip_usage_fields(original)
    assert stripped == {"types": [{"name": "A"}]}
    assert count == 2
    assert "usage" in original and "usage" in original["types"][0]


def test_usage_removal_waits_for_modified_response_and_rows():
    page = MagicMock()
    page.DOCUMENT_SEARCH = "search"
    page.DOCUMENT_TYPES = "rows"
    browser = page.page
    route = MagicMock()
    route.fetch.return_value.status = 200
    route.fetch.return_value.json.return_value = {"data": [{"usage": {"known": True}}]}
    browser.locator.return_value.count.return_value = 0

    def first_reload(**kwargs):
        browser.route.call_args.args[1](route)
        browser.reload.side_effect = None

    browser.reload.side_effect = first_reload
    assert "rows and search remained visible" in usage_field_removed(page, {}, {})
    browser.expect_response.assert_called_once()
    route.fulfill.assert_called_once_with(
        status=200, headers={"content-type": "application/json"}, json={"data": [{}]}
    )
    browser.locator("rows").first.wait_for.assert_called_once()