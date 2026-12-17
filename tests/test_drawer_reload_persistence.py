"""Offline checks for the same-loan portion of drawer persistence."""

from unittest.mock import MagicMock

import pytest

from tests import test_downstream_use_indicators as downstream


@pytest.mark.parametrize("after_reload, should_pass", [(420, True), (300, False)])
def test_reload_persistence_restores_state(monkeypatch, after_reload, should_pass):
    page = MagicMock()
    page.DRAWER_PANEL = ".doc-doctype"
    page.drawer_width.side_effect = [300, 420, after_reload]
    page.page.evaluate.return_value = "315"
    drag = MagicMock()
    restore = MagicMock()
    monkeypatch.setattr(downstream, "_drag_drawer_by", drag)
    monkeypatch.setattr(downstream, "_restore_drawer_width", restore)

    scenario = {"params": {"target_width": 420}}
    if should_pass:
        result = downstream._run_drawer_reload_persistence(page, scenario, {})
        assert "different-loan step was not exercised" in result
    else:
        with pytest.raises(AssertionError, match="After reload drawer width"):
            downstream._run_drawer_reload_persistence(page, scenario, {})

    drag.assert_called_once_with(page, 120)
    restore.assert_called_once_with(page, 300)
    assert page.page.reload.call_count == 2
    assert page.page.evaluate.call_args.args[1] == "315"


def test_long_type_layout_blocks_without_suitable_name():
    page = MagicMock()
    document = MagicMock()
    document.inner_text.return_value = "Short name"
    page._normalize_text.side_effect = lambda value: value
    page._visible_document_types.return_value = [document]
    with pytest.raises(downstream.ScenarioBlocked, match="exceeds 60"):
        downstream._run_long_type_name_layout(
            page, {"params": {"min_name_length": 60}}, {}
        )


def test_long_type_layout_checks_both_widths_and_restores(monkeypatch):
    page = MagicMock()
    document = MagicMock()
    document.inner_text.return_value = "x" * 61
    document.evaluate.return_value = {
        "lineHeight": 20, "height": 40, "scrollHeight": 60, "clientHeight": 40,
        "lineCount": 3, "textWidth": 200, "availableWidth": 200, "rowHeight": 45,
        "overflow": "hidden", "ellipsis": "clip", "lineClamp": "2",
    }
    page._normalize_text.side_effect = lambda value: value
    page._visible_document_types.return_value = [document]
    page.drawer_width.side_effect = [300, 300, 300, 300, 560]
    page.page.evaluate.return_value = {"width": 1280, "height": 720}
    drag, restore = MagicMock(), MagicMock()
    monkeypatch.setattr(downstream, "_drag_drawer_by", drag)
    monkeypatch.setattr(downstream, "_restore_drawer_width", restore)

    result = downstream._run_long_type_name_layout(page, {"params": {
        "min_name_length": 60, "wide_viewport": 1920, "widths": [300, 560]
    }}, {})
    assert "300px" in result and "560px" in result
    assert document.evaluate.call_count == 2
    restore.assert_called_once_with(page, 300)
    page.page.set_viewport_size.assert_any_call({"width": 1280, "height": 720})


@pytest.mark.parametrize("tag_top, expected_pass", [(35, True), (10, False)])
def test_narrow_usage_tag_layout_restores_width(monkeypatch, tag_top, expected_pass):
    page, document = MagicMock(), MagicMock()
    page._document_tags.return_value = {"de"}
    page.drawer_width.side_effect = [300, 260]
    page.page.evaluate.return_value = "300"
    document.evaluate.return_value = {
        "name": {"left": 20, "right": 150, "top": 0, "bottom": 30},
        "tags": [{"left": 20, "right": 50, "top": tag_top, "bottom": tag_top + 10}],
        "others": [],
    }
    monkeypatch.setattr(downstream, "_wait_for_document_rows", lambda page: [document])
    monkeypatch.setattr(downstream, "_drag_drawer_by", MagicMock())
    restore = MagicMock()
    monkeypatch.setattr(downstream, "_restore_drawer_width", restore)
    scenario = {"params": {"target_width": 260}}
    if expected_pass:
        assert "1 usage tag" in downstream._run_usage_tags_narrow_layout(page, scenario, {})
    else:
        with pytest.raises(AssertionError, match="did not move below"):
            downstream._run_usage_tags_narrow_layout(page, scenario, {})
    restore.assert_called_once_with(page, 300)
    assert page.page.evaluate.call_args.args[1] == "300"


@pytest.mark.parametrize("missing_de", [False, True])
def test_de_version_check_restores_collapsed_row(monkeypatch, missing_de):
    page, document, row, arrow, versions = (MagicMock() for _ in range(5))
    first, second = MagicMock(), MagicMock()
    arrow.get_attribute.return_value = "expand-arrow"
    arrow.count.return_value = 1
    arrow.is_visible.return_value = True
    first.is_visible.return_value = second.is_visible.return_value = True
    versions.all.return_value = [first, second]
    document.locator.return_value = row
    row.locator.side_effect = [arrow, versions]
    page._document_tags.side_effect = lambda value: set() if missing_de and value is second else {"de"}
    monkeypatch.setattr(downstream, "_wait_for_document_rows", lambda page: [document])
    if missing_de:
        with pytest.raises(AssertionError, match="DE was missing"):
            downstream._run_de_tags_on_versions(page, {}, {})
    else:
        assert "All 2" in downstream._run_de_tags_on_versions(page, {}, {})
    assert arrow.click.call_count == 2


@pytest.mark.parametrize("tag,title", [
    ("DE", "Data Extraction: 5 fields"),
    ("LOS", "LOS fields: 18 fields, 12 only from this document"),
    ("Rules", "Rules: 20 rules (First rule, Second rule and 18 more)"),
])
def test_usage_tooltip_accepts_expected_format(tag, title):
    assert "format valid" in downstream._validate_usage_tooltip(tag, title)


@pytest.mark.parametrize("tag,title", [
    ("DE", "Data Extraction: 0 fields"),
    ("LOS", "LOS fields: 1 fields, 2 only from this document"),
    ("Rules", "Rules: 3 rules ()"),
])
def test_usage_tooltip_rejects_invalid_format(tag, title):
    with pytest.raises(AssertionError):
        downstream._validate_usage_tooltip(tag, title)


@pytest.mark.parametrize("overflow, nowrap", [(False, True), (True, False), (True, True)])
def test_long_version_check_requires_overflow_and_restores(monkeypatch, overflow, nowrap):
    page, document, row, arrow, versions, version = (MagicMock() for _ in range(6))
    document.locator.return_value = row
    row.locator.side_effect = [arrow, versions]
    arrow.get_attribute.return_value = "expand-arrow"
    arrow.count.return_value = 1
    arrow.is_visible.return_value = version.is_visible.return_value = True
    versions.all.return_value = [version]
    version.evaluate.return_value = {
        "scrollWidth": 200 if overflow else 100, "clientWidth": 100,
        "height": 18, "lineHeight": 18, "whiteSpace": "nowrap" if nowrap else "normal",
        "overflow": "hidden", "textOverflow": "ellipsis",
    }
    monkeypatch.setattr(downstream, "_wait_for_document_rows", lambda page: [document])
    if not overflow:
        with pytest.raises(downstream.ScenarioBlocked, match="No overflowing"):
            downstream._run_long_version_name_layout(page, {}, {})
    elif not nowrap:
        with pytest.raises(AssertionError, match="not single-line"):
            downstream._run_long_version_name_layout(page, {}, {})
    else:
        assert "one line" in downstream._run_long_version_name_layout(page, {}, {})
    assert arrow.click.call_count == 2