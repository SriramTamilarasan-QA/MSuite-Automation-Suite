import re
import time
from pathlib import Path

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from pages.classification_hil_page import ClassificationHILPage
from utils.scenario_catalog import ScenarioCatalog
from utils.downstream_clarified_actions import (
    long_version_name_layout,
    untagged_type_layout,
    usage_tag_neutral_style,
    usage_field_removed,
    ClarifiedScenarioBlocked,
)


SCENARIO_FILE = (
    Path(__file__).resolve().parents[1]
    / "test_data"
    / "scenarios"
    / "downstream_use_indicators.json"
)
CATALOG = ScenarioCatalog.load(SCENARIO_FILE)
SCENARIOS = CATALOG.scenarios
SCENARIO_CASE_KEYS = {
    scenario["key"]: (scenario["test_id"], scenario["scenario"])
    for scenario in SCENARIOS
}
CASE_SCENARIO_KEYS = CATALOG.case_keys
SCENARIO_DEPENDENCIES = CATALOG.dependencies
FILTER_ACTIONS = {
    "single_filter", "toggle_filter", "combine_or", "replace_filter",
    "reset_all", "search_with_filter", "usage_failure",
}


class ScenarioBlocked(RuntimeError):
    """The live environment does not meet a scenario's documented preconditions."""


def _get_baseline(page: ClassificationHILPage, state: dict) -> list[str]:
    baseline = state.get("baseline_badges")
    if baseline is None:
        raise AssertionError("The All scenario must capture badge baseline first")
    return page.expected_names_from_badges(baseline, {"All"})


def _run_single_filter(page: ClassificationHILPage, scenario: dict, state: dict) -> str:
    filter_name = scenario["params"]["filter"]
    if filter_name != "All":
        expected_names = page.expected_names_from_badges(
            state["baseline_badges"], {filter_name}
        )
        if scenario["params"].get("require_nonempty") and not expected_names:
            raise ScenarioBlocked(f"No baseline document types carry the {filter_name} tag")
        # Consumer pills can combine; each single-filter check starts from All.
        page.select_usage_filter("All")
    count, names = page.select_usage_filter(filter_name)
    if count != len(names):
        raise AssertionError(
            f"Pill count={count}; visible row count={len(names)}; types={names}"
        )

    if filter_name == "All":
        state["baseline_count"] = count
        state["baseline_names"] = names
        state["baseline_badges"] = page.visible_document_type_badges()
        expected_names = _get_baseline(page, state)
    else:
        page.assert_filter_visually_selected(filter_name)

    page.assert_visible_names_match_badges(filter_name, expected_names, names)
    state[f"{filter_name.casefold()}_names"] = names
    return f"Pill count={count}; visible row count={len(names)}; types={names}"


def _run_toggle_filter(page: ClassificationHILPage, scenario: dict, state: dict) -> str:
    params = scenario["params"]
    page.select_usage_filter("All")
    for active_filter in params["active_before"]:
        page.select_usage_filter(active_filter)

    expected_names = page.expected_names_from_badges(
        state["baseline_badges"], set(params["active_after"])
    )
    actual_names = page.click_usage_filter(
        params["toggle"], expected_document_types=expected_names
    )
    description = " + ".join(params["active_after"]) or "All"
    page.assert_visible_names_match_badges(description, expected_names, actual_names)
    for remaining_filter in params["active_after"]:
        page.assert_filter_visually_selected(remaining_filter)
    return f"Visible row count={len(actual_names)}; types={actual_names}"


def _run_combine_or(page: ClassificationHILPage, scenario: dict, state: dict) -> str:
    filters = scenario["params"]["filters"]
    if not filters:
        raise ValueError("combine_or needs at least one filter")

    distinct_tags = scenario["params"].get("require_distinct_tags", [])
    for tag in distinct_tags:
        tag_name = tag.casefold()
        if not any(
            badges.intersection(page.USAGE_TAGS) == {tag_name}
            for _, badges in state["baseline_badges"]
        ):
            raise ScenarioBlocked(f"No {tag}-only baseline document type is available")

    page.select_usage_filter("All")
    _, actual_names = page.select_usage_filter(filters[0])
    active_filters = {filters[0]}
    expected_names = page.expected_names_from_badges(
        state["baseline_badges"], active_filters
    )
    page.assert_visible_names_match_badges(
        " OR ".join(sorted(active_filters)), expected_names, actual_names
    )
    for filter_name in filters[1:]:
        active_filters.add(filter_name)
        expected_names = page.expected_names_from_badges(
            state["baseline_badges"], active_filters
        )
        actual_names = page.click_usage_filter(
            filter_name, expected_document_types=expected_names
        )
        page.assert_visible_names_match_badges(
            " OR ".join(sorted(active_filters)), expected_names, actual_names
        )

    for filter_name in filters:
        page.assert_filter_visually_selected(filter_name)
    return f"Visible types for {' OR '.join(filters)}: {actual_names}"


def _run_replace_filter(page: ClassificationHILPage, scenario: dict, state: dict) -> str:
    source = scenario["params"]["source"]
    target = scenario["params"]["target"]
    page.select_usage_filter("All")
    page.select_usage_filter(source)
    count, names = page.select_usage_filter(target)
    expected_names = page.expected_names_from_badges(
        state["baseline_badges"], {target}
    )
    if count != len(names):
        raise AssertionError(f"{target} count={count}, visible rows={len(names)}")
    page.assert_visible_names_match_badges(target, expected_names, names)
    page.assert_filter_visually_selected(target)
    return f"{target} count={count}; visible types={names}"


def _run_reset_all(page: ClassificationHILPage, scenario: dict, state: dict) -> str:
    page.select_usage_filter("All")
    active_filters = set()
    for active_filter in scenario["params"]["active_before"]:
        active_filters.add(active_filter)
        expected = page.expected_names_from_badges(state["baseline_badges"], active_filters)
        page.click_usage_filter(active_filter, expected_document_types=expected)
    for active_filter in active_filters:
        page.assert_filter_visually_selected(active_filter)
    names = page.clear_usage_filters()
    count = page.usage_filter_count("All")
    expected_names = _get_baseline(page, state)
    if count != state["baseline_count"]:
        raise AssertionError(
            f"All count={count}; expected {state['baseline_count']}"
        )
    page.assert_visible_names_match_badges("All", expected_names, names)
    return f"All count={count}; visible types={names}"


def _run_search_with_filter(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    filter_name = scenario["params"]["filter"]
    page.clear_document_search()
    page.select_usage_filter("All")
    page.select_usage_filter(filter_name)

    tagged_names = page.expected_names_from_badges(
        state["baseline_badges"], {filter_name}
    )
    if not tagged_names:
        raise AssertionError(f"No baseline document types carry the {filter_name} tag")

    source_name = sorted(tagged_names)[0]
    query = source_name[: min(4, len(source_name))]
    expected_names = [
        name for name in tagged_names if query.casefold() in name.casefold()
    ]

    try:
        actual_names = page.search_document_types(query)
        page.assert_visible_names_match_badges(
            f"{filter_name} + search {query!r}", expected_names, actual_names
        )
        page.assert_filter_visually_selected(filter_name)
        return f"Search={query!r}; visible row count={len(actual_names)}; types={actual_names}"
    finally:
        page.clear_document_search()
        page.select_usage_filter("All")


def _run_search_by_code(page: ClassificationHILPage, scenario: dict, state: dict) -> str:
    params = scenario["params"]
    baseline_names = page._document_names()
    appraisal_names = {name for name in baseline_names if "appraisal" in name.casefold()}
    if not appraisal_names:
        raise ScenarioBlocked(
            "DWUI_018 requires a loan containing an appraisal type; none is visible on the configured loan"
        )

    try:
        full_matches = appraisal_names.intersection(
            page.search_document_types(params["full_code"])
        )
        if not full_matches:
            raise AssertionError(
                f"Full code {params['full_code']!r} did not find the appraisal type"
            )
        partial_matches = appraisal_names.intersection(
            page.search_document_types(params["partial_code"])
        )
        if not full_matches.issubset(partial_matches):
            raise AssertionError(
                f"Partial code {params['partial_code']!r} did not retain the full-code result"
            )
        return (
            f"Full code {params['full_code']} and partial code {params['partial_code']} "
            f"both found {len(full_matches)} appraisal type(s)"
        )
    finally:
        page.clear_document_search()


def _run_drawer_default_width(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    stored_width = page.page.evaluate("localStorage.getItem('dchil.drawerWidth')")
    if stored_width is not None:
        raise ScenarioBlocked(
            "DWUI_001 requires an unset drawer-width preference; this browser context has a stored value"
        )

    panel = page.page.locator(page.DRAWER_PANEL)
    handle = page.page.locator(page.DRAWER_RESIZE_HANDLE)
    panel.wait_for(state="visible", timeout=15_000)
    handle.wait_for(state="visible", timeout=15_000)
    panel_box = panel.bounding_box()
    handle_box = handle.bounding_box()
    if panel_box is None or handle_box is None:
        raise AssertionError("Could not measure the document-type drawer or resize handle")

    expected_width = scenario["params"]["expected_width"]
    if abs(panel_box["width"] - expected_width) > 2:
        raise AssertionError(
            f"First-time drawer width was {panel_box['width']} px; expected {expected_width} px"
        )
    panel_right = panel_box["x"] + panel_box["width"]
    handle_right = handle_box["x"] + handle_box["width"]
    if abs(panel_right - handle_right) > 2:
        raise AssertionError(
            f"Resize handle ends at {handle_right} px, drawer ends at {panel_right} px"
        )
    return (
        f"Drawer width={panel_box['width']} px; resize handle is aligned with the drawer edge"
    )


def _run_drawer_resize(page: ClassificationHILPage, scenario: dict, state: dict) -> str:
    panel = page.page.locator(page.DRAWER_PANEL)
    handle = page.page.locator(page.DRAWER_RESIZE_HANDLE)
    panel.wait_for(state="visible", timeout=15_000)
    handle.wait_for(state="visible", timeout=15_000)
    initial_box = panel.bounding_box()
    initial_handle_box = handle.bounding_box()
    if initial_box is None or initial_handle_box is None:
        raise AssertionError("Could not measure the document-type drawer or resize handle")

    initial_width = initial_box["width"]
    target_delta = scenario["params"]["drag_delta"]
    body_box = page.page.locator("body").bounding_box()
    if body_box is None:
        raise AssertionError("Could not measure the browser viewport")
    page_width = body_box["width"]
    max_width = min(scenario["params"]["max_width"], page_width * 0.35)
    if initial_width + target_delta >= max_width:
        raise ScenarioBlocked(
            f"Not enough room to resize right by {target_delta}px from {initial_width}px"
        )

    handle.hover()
    cursor = handle.evaluate("element => window.getComputedStyle(element).cursor")
    if cursor not in {"ew-resize", "col-resize"}:
        raise AssertionError(f"Resize handle cursor is {cursor!r}, not a horizontal resize cursor")

    sibling_metrics_before = panel.evaluate(
        """element => Array.from(element.parentElement.children)
            .filter(child => child !== element)
            .map(child => {
                const rect = child.getBoundingClientRect();
                return {x: rect.x, width: rect.width};
            })"""
    )

    start_x = initial_handle_box["x"] + initial_handle_box["width"] / 2
    y = initial_handle_box["y"] + initial_handle_box["height"] / 2
    previous_width = initial_width
    observed_widths = []
    page.page.mouse.move(start_x, y)
    page.page.mouse.down()
    try:
        steps = scenario["params"]["steps"]
        for step in range(1, steps + 1):
            target_x = start_x + target_delta * step / steps
            page.page.mouse.move(target_x, y, steps=1)
            page.page.wait_for_timeout(100)
            current_box = panel.bounding_box()
            if current_box is None:
                raise AssertionError("Drawer became unavailable while resizing")
            current_width = current_box["width"]
            if current_width + 1 < previous_width:
                raise AssertionError(
                    f"Drawer width moved backwards during right drag: {observed_widths + [current_width]}"
                )
            observed_widths.append(current_width)
            previous_width = current_width
        if observed_widths[-1] <= initial_width:
            raise AssertionError(
                f"Drawer did not widen while dragging right: {observed_widths}"
            )
        if observed_widths[-1] - initial_width < target_delta * 0.7:
            raise AssertionError(
                f"Drawer did not sufficiently follow the pointer: {observed_widths}"
            )
        final_handle_box = handle.bounding_box()
        final_panel_box = panel.bounding_box()
        if final_handle_box is None or final_panel_box is None:
            raise AssertionError("Could not measure drawer/handle after resizing")
        panel_right = final_panel_box["x"] + final_panel_box["width"]
        handle_right = final_handle_box["x"] + final_handle_box["width"]
        if abs(panel_right - handle_right) > 2:
            raise AssertionError("Resize handle did not stay aligned with the drawer edge")
        sibling_metrics_after = panel.evaluate(
            """element => Array.from(element.parentElement.children)
                .filter(child => child !== element)
                .map(child => {
                    const rect = child.getBoundingClientRect();
                    return {x: rect.x, width: rect.width};
                })"""
        )
        right_siblings_before = [
            (index, sibling)
            for index, sibling in enumerate(sibling_metrics_before)
            if sibling["x"] >= initial_box["x"] + initial_width - 2
            and sibling["width"] > 50
        ]
        center_shrank = False
        for index, before in right_siblings_before:
            if index >= len(sibling_metrics_after):
                continue
            after = sibling_metrics_after[index]
            if after["x"] < panel_right - 2:
                raise AssertionError("The adjacent panel overlaps the resized drawer")
            if after["width"] < before["width"] - 10:
                center_shrank = True
        if right_siblings_before and not center_shrank:
            raise AssertionError("The adjacent content panel did not flex with the drawer")
        return (
            f"Cursor={cursor}; width samples={observed_widths}; "
            f"handle stayed aligned and the adjacent panel flexed"
        )
    finally:
        current_box = panel.bounding_box()
        current_handle_box = handle.bounding_box()
        if current_box and current_handle_box and abs(current_box["width"] - initial_width) > 1:
            current_center = current_handle_box["x"] + current_handle_box["width"] / 2
            page.page.mouse.move(current_center, y)
            page.page.mouse.down()
            page.page.mouse.move(
                current_center + initial_width - current_box["width"], y, steps=4
            )
            page.page.mouse.up()
        else:
            page.page.mouse.up()


def _drawer_width(page: ClassificationHILPage) -> float:
    return page.drawer_width()


def _drag_drawer_by(
    page: ClassificationHILPage, delta: float, steps: int = 6
) -> list[float]:
    handle = page.page.locator(page.DRAWER_RESIZE_HANDLE)
    box = handle.bounding_box()
    if box is None:
        raise AssertionError("Could not measure the document drawer resize handle")
    handle.hover()
    box = handle.bounding_box()
    if box is None:
        raise AssertionError("Could not measure the hovered document drawer resize handle")
    start_x = box["x"] + box["width"] / 2
    y = box["y"] + box["height"] / 2
    observed_widths = []
    page.page.mouse.move(start_x, y)
    page.page.mouse.down()
    try:
        step_size = 1 if delta < 0 else 15
        steps = max(steps, int(abs(delta) / step_size) + 1)
        for step in range(1, steps + 1):
            page.page.mouse.move(start_x + delta * step / steps, y, steps=1)
            page.page.wait_for_timeout(30)
            observed_widths.append(_drawer_width(page))
    finally:
        page.page.mouse.up()
    page.page.wait_for_timeout(250)
    return observed_widths


def _restore_drawer_width(page: ClassificationHILPage, width: float) -> None:
    current = _drawer_width(page)
    if abs(current - width) > 2:
        _drag_drawer_by(page, width - current)


def _run_drawer_resize_bound(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    params = scenario["params"]
    panel = page.page.locator(page.DRAWER_PANEL)
    handle = page.page.locator(page.DRAWER_RESIZE_HANDLE)
    panel.wait_for(state="visible", timeout=15_000)
    handle.wait_for(state="visible", timeout=15_000)
    initial_width = _drawer_width(page)
    original_viewport = page.page.evaluate(
        "({width: window.innerWidth, height: window.innerHeight})"
    )
    try:
        if params.get("viewport_width"):
            page.page.set_viewport_size(
                {"width": params["viewport_width"], "height": original_viewport["height"]}
            )
            page.page.wait_for_timeout(250)
        observed_widths = _drag_drawer_by(page, params["drag_delta"])
        actual_width = _drawer_width(page)
        expected_width = params["expected_width"]
        if abs(actual_width - expected_width) > params.get("tolerance", 2):
            raise AssertionError(
                f"Drawer width was {actual_width:.1f}px; expected {expected_width:.1f}px; "
                f"drag samples={observed_widths}"
            )
        return f"Drawer boundary={actual_width:.1f}px at viewport {page.page.viewport_size['width']}px"
    finally:
        page.page.set_viewport_size(original_viewport)
        page.page.wait_for_timeout(250)
        _restore_drawer_width(page, initial_width)


def _run_drawer_viewport_clamp(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    params = scenario["params"]
    initial_width = _drawer_width(page)
    original_viewport = page.page.evaluate(
        "({width: window.innerWidth, height: window.innerHeight})"
    )
    try:
        page.page.set_viewport_size(
            {"width": params["wide_viewport"], "height": original_viewport["height"]}
        )
        page.page.wait_for_timeout(250)
        _drag_drawer_by(page, params["widen_by"])
        wide_width = _drawer_width(page)
        if wide_width < params["minimum_wide_width"]:
            raise AssertionError(
                f"Drawer did not widen sufficiently before viewport shrink: {wide_width}px"
            )

        page.page.set_viewport_size(
            {"width": params["narrow_viewport"], "height": original_viewport["height"]}
        )
        page.page.wait_for_timeout(350)
        actual_width = _drawer_width(page)
        expected_width = min(
            params["max_width"], params["narrow_viewport"] * params["viewport_fraction"]
        )
        if abs(actual_width - expected_width) > params.get("tolerance", 3):
            raise AssertionError(
                f"Drawer width after viewport shrink was {actual_width:.1f}px; "
                f"expected clamp at {expected_width:.1f}px"
            )
        return (
            f"Drawer widened to {wide_width:.1f}px, then clamped to {actual_width:.1f}px "
            f"at {params['narrow_viewport']}px viewport"
        )
    finally:
        page.page.set_viewport_size(original_viewport)
        page.page.wait_for_timeout(250)
        _restore_drawer_width(page, initial_width)


def _run_drawer_fit_longest_name(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    panel = page.page.locator(page.DRAWER_PANEL)
    handle = page.page.locator(page.DRAWER_RESIZE_HANDLE)
    initial_width = _drawer_width(page)
    viewport_width = page.page.evaluate("window.innerWidth")
    maximum_width = min(scenario["params"]["max_width"], viewport_width * 0.35)
    if not page._document_names():
        raise ScenarioBlocked("No document type names are available to fit")
    handle.wait_for(state="visible", timeout=15_000)
    try:
        handle.dblclick()
        page.page.wait_for_timeout(300)
        fitted_width = _drawer_width(page)
        if not scenario["params"]["min_width"] <= fitted_width <= maximum_width + 2:
            raise AssertionError(
                f"Double-click fitted drawer to {fitted_width:.1f}px outside "
                f"the allowed range [{scenario['params']['min_width']}, {maximum_width:.1f}]"
            )
        final_handle_box = handle.bounding_box()
        panel_box = panel.bounding_box()
        if final_handle_box is None or panel_box is None:
            raise AssertionError("Could not measure the fitted drawer or handle")
        if abs(
            panel_box["x"] + panel_box["width"]
            - final_handle_box["x"] - final_handle_box["width"]
        ) > 2:
            raise AssertionError("Resize handle is no longer aligned to the fitted drawer")
        return f"Double-click fitted drawer width={fitted_width:.1f}px (allowed maximum {maximum_width:.1f}px)"
    finally:
        _restore_drawer_width(page, initial_width)


def _run_drawer_keyboard_resize(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    handle = page.page.locator(
        "div[role='separator'][aria-label='Resize the Document Type panel']"
    )
    initial_width = _drawer_width(page)
    handle.wait_for(state="visible", timeout=15_000)
    try:
        handle.focus()
        page.page.keyboard.press("ArrowRight")
        page.page.wait_for_timeout(200)
        resized_width = _drawer_width(page)
        expected_width = initial_width + scenario["params"]["step"]
        if abs(resized_width - expected_width) > 2:
            raise AssertionError(
                f"ArrowRight changed drawer width from {initial_width:.1f}px "
                f"to {resized_width:.1f}px; expected {expected_width:.1f}px"
            )
        focus_visible = handle.evaluate("element => element.matches(':focus-visible')")
        if not focus_visible:
            raise AssertionError("Resize handle has no visible keyboard focus indication")
        return f"ArrowRight resized drawer by {resized_width - initial_width:.1f}px with visible focus"
    finally:
        _restore_drawer_width(page, initial_width)


def _run_drawer_reload_persistence(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    """Check only DWUI_010's reload step; another-loan coverage is separate."""
    browser_page = page.page
    target_width = scenario["params"]["target_width"]
    original_width = page.drawer_width()
    original_preference = browser_page.evaluate(
        "localStorage.getItem('dchil.drawerWidth')"
    )
    try:
        _drag_drawer_by(page, target_width - original_width)
        prepared_width = page.drawer_width()
        if abs(prepared_width - target_width) > 3:
            raise AssertionError(
                f"Could not prepare drawer width {target_width}px; "
                f"observed {prepared_width:.1f}px"
            )
        browser_page.reload(wait_until="domcontentloaded")
        browser_page.locator(page.DRAWER_PANEL).wait_for(
            state="visible", timeout=30_000
        )
        actual_width = page.drawer_width()
        if abs(actual_width - target_width) > 3:
            raise AssertionError(
                f"After reload drawer width was {actual_width:.1f}px; "
                f"expected {target_width}px"
            )
        return (
            f"After reload drawer width={actual_width:.1f}px; "
            "the separate different-loan step was not exercised"
        )
    finally:
        browser_page.evaluate(
            """value => {
                if (value === null) localStorage.removeItem('dchil.drawerWidth');
                else localStorage.setItem('dchil.drawerWidth', value);
            }""",
            original_preference,
        )
        browser_page.reload(wait_until="domcontentloaded")
        browser_page.locator(page.DRAWER_PANEL).wait_for(
            state="visible", timeout=30_000
        )
        _restore_drawer_width(page, original_width)
        # Dragging to restore the UI may persist a new preference; restore the
        # exact original browser-local value after the UI is back in place.
        browser_page.evaluate(
            """value => {
                if (value === null) localStorage.removeItem('dchil.drawerWidth');
                else localStorage.setItem('dchil.drawerWidth', value);
            }""",
            original_preference,
        )


def _run_long_type_name_layout(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    """Check a real long type name at both widths without changing loan data."""
    browser_page = page.page
    panel = browser_page.locator(page.DRAWER_PANEL)
    panel.wait_for(state="visible", timeout=15_000)
    try:
        browser_page.locator(page.DOCUMENT_TYPES).first.wait_for(
            state="visible", timeout=15_000
        )
    except PlaywrightTimeoutError as error:
        raise ScenarioBlocked(
            "Document type rows were not visible within 15 seconds; "
            "a populated loan and verified row locator are required"
        ) from error
    documents = page._visible_document_types()
    if not documents:
        raise ScenarioBlocked(
            "Document type rows were not found by the current locator; "
            "a populated loan and verified row locator are required"
        )
    long_names = [
        document for document in documents
        if len(page._normalize_text(document.inner_text())) > scenario["params"]["min_name_length"]
    ]
    if not long_names:
        raise ScenarioBlocked(
            f"No visible document type name exceeds {scenario['params']['min_name_length']} characters"
        )
    document = long_names[0]
    original_width = page.drawer_width()
    original_viewport = browser_page.evaluate(
        "({width: window.innerWidth, height: window.innerHeight})"
    )
    measurements = []
    try:
        browser_page.set_viewport_size(
            {"width": scenario["params"]["wide_viewport"], "height": original_viewport["height"]}
        )
        for width in scenario["params"]["widths"]:
            _drag_drawer_by(page, width - page.drawer_width())
            actual_width = page.drawer_width()
            if abs(actual_width - width) > 3:
                raise AssertionError(f"Drawer width was {actual_width:.1f}px; expected {width}px")
            metrics = document.evaluate(
                """element => {
                    const style = getComputedStyle(element);
                    const range = document.createRange();
                    range.selectNodeContents(element);
                    const lines = [...range.getClientRects()].filter(r => r.width > 0 && r.height > 0);
                    return {
                        lineHeight: parseFloat(style.lineHeight),
                        height: element.getBoundingClientRect().height,
                        scrollHeight: element.scrollHeight,
                        clientHeight: element.clientHeight,
                        lineCount: new Set(lines.map(r => Math.round(r.top))).size,
                        textWidth: range.getBoundingClientRect().width,
                        availableWidth: element.getBoundingClientRect().width,
                        rowHeight: element.closest('li').getBoundingClientRect().height,
                        overflow: style.overflow,
                        ellipsis: style.textOverflow,
                        lineClamp: style.webkitLineClamp
                    };
                }"""
            )
            if not metrics["lineHeight"]:
                raise ScenarioBlocked("Cannot reliably measure the document name line height")
            if metrics["height"] > metrics["lineHeight"] * 2 + 2:
                raise AssertionError(f"At {width}px the type name exceeds two lines: {metrics}")
            if metrics["rowHeight"] + 2 < metrics["height"]:
                raise AssertionError(f"At {width}px the row does not fit the type name: {metrics}")
            if width == scenario["params"]["widths"][0] and (
                metrics["lineCount"] > 1 or metrics["textWidth"] > metrics["availableWidth"] + 2
            ) and metrics["height"] < metrics["lineHeight"] * 1.5:
                raise AssertionError(f"At {width}px the long name did not wrap to two lines: {metrics}")
            if metrics["scrollHeight"] > metrics["clientHeight"] + 1 and not (
                metrics["overflow"] in {"hidden", "clip"}
                and (metrics["ellipsis"] == "ellipsis" or metrics["lineClamp"] == "2")
            ):
                raise AssertionError(f"At {width}px clipped text has no two-line ellipsis: {metrics}")
            measurements.append(f"{width}px: name height {metrics['height']:.1f}px")
        return "; ".join(measurements)
    finally:
        browser_page.set_viewport_size(original_viewport)
        _restore_drawer_width(page, original_width)


def _wait_for_document_rows(page: ClassificationHILPage) -> list:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        rows = page._visible_document_types()
        if rows:
            return rows
        page.page.wait_for_timeout(250)
    raise ScenarioBlocked("Document type rows did not become visible")


def _run_usage_tags_narrow_layout(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    documents = _wait_for_document_rows(page)
    tagged = [document for document in documents if page._document_tags(document)]
    if not tagged:
        raise ScenarioBlocked("No visible type has a downstream usage tag")
    browser_page = page.page
    original_width = page.drawer_width()
    original_preference = browser_page.evaluate("localStorage.getItem('dchil.drawerWidth')")
    target_width = scenario["params"]["target_width"]
    try:
        _drag_drawer_by(page, target_width - original_width)
        width = page.drawer_width()
        if abs(width - target_width) > 3:
            raise AssertionError(f"Drawer width was {width:.1f}px; expected {target_width}px")
        checked = 0
        for document in tagged:
            try:
                geometry = document.evaluate(
                """name => {
                    const rect = element => {
                        const r = element.getBoundingClientRect();
                        return {left:r.left, right:r.right, top:r.top, bottom:r.bottom};
                    };
                    const visible = element => {
                        const r = element.getBoundingClientRect();
                        return r.width > 0 && r.height > 0 && getComputedStyle(element).visibility !== 'hidden';
                    };
                    const anchor = name.parentElement;
                    const tags = [...anchor.querySelectorAll('app-usage-tags .usage-tag')].filter(visible);
                    const others = [...anchor.children].filter(element =>
                        element !== name && element.tagName.toLowerCase() !== 'app-usage-tags' && visible(element));
                    return {name:rect(name), tags:tags.map(rect), others:others.map(rect)};
                }""", timeout=5_000
                )
            except PlaywrightTimeoutError as error:
                raise ScenarioBlocked(
                    "Document rows were no longer available to the locator after resizing; "
                    "the narrow-layout assertion was not completed"
                ) from error
            for tag in geometry["tags"]:
                checked += 1
                if tag["top"] < geometry["name"]["bottom"] - 2:
                    raise AssertionError(
                        f"A usage tag did not move below its document name at {width:.1f}px: "
                        f"name bounds={geometry['name']}, tag bounds={tag}"
                    )
                for other in geometry["others"]:
                    if (tag["left"] < other["right"] - 1 and tag["right"] > other["left"] + 1
                            and tag["top"] < other["bottom"] - 1 and tag["bottom"] > other["top"] + 1):
                        raise AssertionError("A usage tag overlaps another row control")
        if not checked:
            raise ScenarioBlocked("Tagged rows have no measurable visible usage tags")
        return f"Checked {checked} usage tag(s) under names at {width:.1f}px without control overlap"
    finally:
        _restore_drawer_width(page, original_width)
        browser_page.evaluate(
            """value => {
                if (value === null) localStorage.removeItem('dchil.drawerWidth');
                else localStorage.setItem('dchil.drawerWidth', value);
            }""", original_preference
        )


def _run_type_and_version_tooltips(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    documents = _wait_for_document_rows(page)
    problems = []
    version_count = 0
    for index, document in enumerate(documents, start=1):
        name = page._normalize_text(document.inner_text())
        anchor = document.locator("xpath=..")
        anchor.hover()
        title = page._normalize_text(anchor.get_attribute("title") or "")
        code = re.search(r"\(([^()]+)\)\s*$", title)
        if not code or not name or name.casefold() not in title.casefold():
            problems.append(f"type row {index}: missing name or type code in tooltip")
            continue
        type_code = code.group(1).strip()
        row = document.locator("xpath=ancestor::li[1]")
        arrow = row.locator(":scope > a > span.expand-arrow:not(.expand-arrow-hidden)")
        if not arrow.count() or not arrow.is_visible():
            continue
        already_open = "open" in (arrow.get_attribute("class") or "").split()
        if not already_open:
            arrow.click()
        try:
            versions = row.locator(
                "xpath=.//i[contains(concat(' ',normalize-space(@class),' '),"
                "' bi-file-earmark ')]/following-sibling::span[contains("
                "concat(' ',normalize-space(@class),' '),' txtTruncate ')]"
            )
            for version in versions.all():
                if not version.is_visible():
                    continue
                version_count += 1
                version_name = page._normalize_text(version.inner_text())
                version_anchor = version.locator("xpath=..")
                version_anchor.hover()
                version_title = page._normalize_text(version_anchor.get_attribute("title") or "")
                if (not version_name or version_name.casefold() not in version_title.casefold()
                        or type_code.casefold() not in version_title.casefold()):
                    problems.append(f"type row {index}: version tooltip missing name or type code")
        finally:
            if not already_open:
                arrow.click()
    if problems:
        raise AssertionError("; ".join(problems))
    if not version_count:
        raise ScenarioBlocked("No visible version rows were available for tooltip verification")
    return f"Checked tooltips on {len(documents)} visible type rows and {version_count} version rows"


def _run_long_version_name_layout(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    for document in _wait_for_document_rows(page):
        row = document.locator("xpath=ancestor::li[1]")
        arrow = row.locator(":scope > a > span.expand-arrow:not(.expand-arrow-hidden)")
        if not arrow.count() or not arrow.is_visible():
            continue
        already_open = "open" in (arrow.get_attribute("class") or "").split()
        if not already_open:
            arrow.click()
        try:
            versions = row.locator(
                "xpath=.//i[contains(concat(' ',normalize-space(@class),' '),"
                "' bi-file-earmark ')]/following-sibling::span[contains("
                "concat(' ',normalize-space(@class),' '),' txtTruncate ')]"
            )
            for version in versions.all():
                if not version.is_visible():
                    continue
                metrics = version.evaluate(
                    """element => {
                        const style = getComputedStyle(element);
                        return {scrollWidth: element.scrollWidth, clientWidth: element.clientWidth,
                            height: element.getBoundingClientRect().height,
                            lineHeight: parseFloat(style.lineHeight), whiteSpace: style.whiteSpace,
                            overflow: style.overflow, textOverflow: style.textOverflow};
                    }"""
                )
                if metrics["scrollWidth"] <= metrics["clientWidth"] + 1:
                    continue
                if not metrics["lineHeight"]:
                    raise ScenarioBlocked("Cannot reliably measure the version name line height")
                if (metrics["height"] > metrics["lineHeight"] + 2
                        or metrics["whiteSpace"] not in {"nowrap", "pre"}
                        or metrics["overflow"] not in {"hidden", "clip"}
                        or metrics["textOverflow"] != "ellipsis"):
                    raise AssertionError(f"An overflowing version name is not single-line ellipsized: {metrics}")
                return "A visible overflowing version name stayed on one line with ellipsis"
        finally:
            if not already_open:
                arrow.click()
    raise ScenarioBlocked("No overflowing version filename was found to verify ellipsis")


def _run_de_tags_on_versions(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    documents = _wait_for_document_rows(page)
    for document in documents:
        if "de" not in page._document_tags(document):
            continue
        row = document.locator("xpath=ancestor::li[1]")
        arrow = row.locator(":scope > a > span.expand-arrow:not(.expand-arrow-hidden)")
        if not arrow.count() or not arrow.is_visible():
            continue
        already_open = "open" in (arrow.get_attribute("class") or "").split()
        if not already_open:
            arrow.click()
        try:
            versions = row.locator(
                "xpath=.//i[contains(concat(' ',normalize-space(@class),' '),"
                "' bi-file-earmark ')]/following-sibling::span[contains("
                "concat(' ',normalize-space(@class),' '),' txtTruncate ')]"
            )
            visible = [version for version in versions.all() if version.is_visible()]
            if len(visible) < 2:
                continue
            missing = sum(1 for version in visible if "de" not in page._document_tags(version))
            if missing:
                raise AssertionError(f"DE was missing from {missing} of {len(visible)} version rows")
            return f"All {len(visible)} visible versions of a DE-tagged type showed DE"
        finally:
            if not already_open:
                arrow.click()
    raise ScenarioBlocked("No visible DE-tagged type with at least two versions was found")


def _validate_usage_tooltip(tag_name: str, title: str) -> str:
    patterns = {
        "DE": r"^Data Extraction:\s*(\d+)\s+fields?$",
        "LOS": r"^LOS fields:\s*(\d+)\s+fields?,\s*(\d+)\s+only from this document$",
        "Rules": r"^Rules:\s*(\d+)\s+rules?\s*\((.+)\)$",
    }
    match = re.fullmatch(patterns[tag_name], title.strip(), re.IGNORECASE | re.DOTALL)
    if not match or int(match.group(1)) < 1:
        raise AssertionError(f"{tag_name} tooltip does not match the expected nonzero-count format")
    if tag_name == "LOS" and int(match.group(2)) > int(match.group(1)):
        raise AssertionError("LOS only-source count exceeds total field count")
    if tag_name == "Rules" and not match.group(2).strip():
        raise AssertionError("Rules tooltip contains no rule names")
    return f"{tag_name} tooltip format valid; displayed count={match.group(1)}"


def _run_usage_tooltip_format(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    tag_name = scenario["params"]["tag"]
    for document in _wait_for_document_rows(page):
        if tag_name.casefold() not in page._document_tags(document):
            continue
        tags = document.locator(
            "xpath=following-sibling::app-usage-tags//span[contains("
            "concat(' ',normalize-space(@class),' '),' usage-tag ')]"
        )
        for tag in tags.all():
            if tag.is_visible() and page._normalize_text(tag.inner_text()).casefold() == tag_name.casefold():
                tag.hover()
                result = _validate_usage_tooltip(tag_name, tag.get_attribute("title") or "")
                return result + "; configuration values were not independently verified"
    raise ScenarioBlocked(f"No visible {tag_name} usage tag was found on a document type")


def _los_only_source_count(title: str) -> int:
    match = re.fullmatch(
        r"LOS fields:\s*(\d+)\s+fields?(?:,\s*(\d+)\s+only from this document)?",
        title.strip(), re.IGNORECASE,
    )
    if not match:
        raise AssertionError(f"Unexpected LOS tooltip format: {title!r}")
    total, only_source = int(match.group(1)), int(match.group(2) or 0)
    if only_source > total:
        raise AssertionError("LOS only-source count exceeds total field count")
    return only_source


def _run_los_only_source_marker(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    positive = scenario["params"]["positive"]
    for document in _wait_for_document_rows(page):
        tags = document.locator(
            "xpath=following-sibling::app-usage-tags//span[contains("
            "concat(' ',normalize-space(@class),' '),' usage-tag ')]"
        )
        for tag in tags.all():
            if not tag.is_visible() or page._normalize_text(tag.inner_text()).casefold() != "los":
                continue
            count = _los_only_source_count(tag.get_attribute("title") or "")
            if (count > 0) != positive:
                continue
            tag.hover()
            marked = "only-source" in (tag.get_attribute("class") or "").split()
            if marked != positive:
                raise AssertionError(
                    f"LOS tag only-source class={marked} but displayed only-source count={count}"
                )
            return (
                f"LOS tooltip only-source count={count}; only-source class={marked}; "
                "indicator color and mapping configuration were not independently verified"
            )
    condition = "positive" if positive else "zero or omitted"
    raise ScenarioBlocked(f"No visible LOS tag with {condition} only-source count was found")


def _run_drag_with_los_filter(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    """Exercise the drag behavior with LOS when the requested Rules data is absent.

    This moves a real page on the configured loan, so callers must opt in.
    It is intentionally reported as partial coverage of DUI-037.
    """
    browser = page.page
    baseline = state["baseline_badges"]
    baseline_names = [name for name, _ in baseline]
    los_names = page.expected_names_from_badges(baseline, {"LOS"})
    page.select_usage_filter("All")
    source = target = None
    for document in page._visible_document_types():
        name = page._normalize_text(document.inner_text())
        tags = page._document_tags(document)
        anchor = document.locator("xpath=..")
        counter = anchor.locator(".page-count-badge")
        if not counter.count() or not counter.is_visible():
            continue
        match = re.search(r"\d+", counter.inner_text())
        if not match:
            continue
        count = int(match.group())
        if "los" in tags and count > 0 and source is None:
            source = (name, count, anchor)
        if not tags.intersection(page.USAGE_TAGS) and target is None:
            target = (name, count)
    if source is None or target is None:
        raise ScenarioBlocked("A LOS-tagged source with pages and an untagged target are required")

    source_name, source_count, source_anchor = source
    target_name, target_count = target
    source_anchor.click()
    thumbnail = browser.locator("#tile1-list-grid .cdk-drag").first
    try:
        thumbnail.wait_for(state="visible", timeout=15_000)
    except PlaywrightTimeoutError as error:
        raise ScenarioBlocked("The selected source has no visible draggable page thumbnail") from error
    page.select_usage_filter("All")
    page.select_usage_filter("LOS")
    box = thumbnail.bounding_box()
    if not box:
        raise ScenarioBlocked("The source thumbnail cannot be measured")
    start_x, start_y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    browser.mouse.move(start_x, start_y)
    browser.mouse.down()
    released = False
    try:
        browser.mouse.move(start_x + 25, start_y + 25, steps=8)
        browser.wait_for_timeout(500)
        drag_active = browser.locator(".cdk-drag-preview, .cdk-drag-dragging")
        if not drag_active.count():
            raise ScenarioBlocked("The thumbnail did not enter the draggable state")
        during_drag = page._document_names()
        if sorted(during_drag) != sorted(baseline_names):
            raise AssertionError("Not all document types became visible during the drag")
        candidates = [
            document for document in page._visible_document_types()
            if page._normalize_text(document.inner_text()) == target_name
        ]
        if len(candidates) != 1:
            raise ScenarioBlocked("The untagged drop target could not be identified uniquely")
        target_box = candidates[0].locator("xpath=..").bounding_box()
        if not target_box:
            raise ScenarioBlocked("The untagged drop target cannot be measured")
        browser.mouse.move(
            target_box["x"] + target_box["width"] / 2,
            target_box["y"] + target_box["height"] / 2,
            steps=15,
        )
        browser.wait_for_timeout(300)
        browser.mouse.up()
        released = True
    finally:
        if not released:
            browser.mouse.move(start_x, start_y, steps=5)
            browser.mouse.up()

    actual_names = page._wait_for_document_types_to_stabilize()
    page.assert_visible_names_match_badges("LOS after drop", los_names, actual_names)
    page.select_usage_filter("All")
    target_rows = [
        document for document in page._visible_document_types()
        if page._normalize_text(document.inner_text()) == target_name
    ]
    if len(target_rows) != 1:
        raise AssertionError("The target row was not available after the drop")
    counter = target_rows[0].locator("xpath=..").locator(".page-count-badge")
    match = re.search(r"\d+", counter.inner_text()) if counter.count() else None
    if not match or int(match.group()) <= target_count:
        raise AssertionError("The target page count did not increase after the drop")
    return (
        f"LOS-filter drag from {source_name} ({source_count} pages) to {target_name} "
        f"increased target pages from {target_count} to {match.group()}; "
        "Rules-filter behavior was not exercised"
    )


def _close_open_picker(page: ClassificationHILPage) -> None:
    close_candidates = page.page.locator(
        "button:has-text('Cancel'), button:has-text('Close'), a:has-text('Close'), [aria-label='Close']"
    )
    for index in range(close_candidates.count()):
        candidate = close_candidates.nth(index)
        if candidate.is_visible():
            candidate.click()
            return


def _run_reclassify_picker(page: ClassificationHILPage, scenario: dict, state: dict) -> str:
    reclassify = page.page.locator(page.RECLASSIFY).filter(has_text="Reclassify")
    if reclassify.count() == 0 or not reclassify.is_visible():
        raise ScenarioBlocked("Reclassify picker control is not visible on the configured loan")
    reclassify.first.click()
    page.page.wait_for_timeout(400)
    try:
        usage_tags = page.page.locator(".usage-tag")
        return f"Reclassify picker opened; visible usage-tag elements={usage_tags.count()}"
    finally:
        _close_open_picker(page)


def _run_new_document_picker(page: ClassificationHILPage, scenario: dict, state: dict) -> str:
    new_document = page.page.locator(page.NEW_DOCUMENT)
    if new_document.count() == 0 or not new_document.is_visible():
        raise ScenarioBlocked("New Document control is not visible on the configured loan")
    new_document.click()
    page.page.wait_for_timeout(400)
    try:
        usage_tags = page.page.locator(".usage-tag")
        return f"New Document picker opened; visible usage-tag elements={usage_tags.count()}"
    finally:
        _close_open_picker(page)


def _run_new_document_type_tags(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    """Compare a tagged and an untagged type option, without creating a document."""
    baseline = state["baseline_badges"]
    tagged = next(((name, tags) for name, tags in baseline if tags), None)
    untagged = next(((name, tags) for name, tags in baseline if not tags), None)
    if tagged is None or untagged is None:
        raise ScenarioBlocked("Both tagged and untagged drawer types are required")
    browser = page.page
    button = browser.locator(page.NEW_DOCUMENT)
    if not button.count() or not button.is_visible():
        raise ScenarioBlocked("The New Document button is unavailable")
    button.click()
    try:
        search = browser.locator(page.NEW_DOCUMENT_TYPE_INPUT)
        search.wait_for(state="visible", timeout=10_000)
        for name, expected_tags in (tagged, untagged):
            search.fill(name)
            search.click()
            options = browser.locator(page.DOCUMENT_PICKER_OPTIONS).filter(
                has_text=re.compile(r"^\s*" + re.escape(name) + r"\s*\(", re.IGNORECASE)
            )
            try:
                options.first.wait_for(state="visible", timeout=5_000)
            except PlaywrightTimeoutError as error:
                raise ScenarioBlocked(
                    f"The New Document picker has no matching option for {name!r}"
                ) from error
            if options.count() != 1:
                raise ScenarioBlocked(f"The picker option for {name!r} is not unique")
            tags = {
                page._normalize_text(tag.inner_text()).casefold()
                for tag in options.first.locator(".usage-tag").all()
                if tag.is_visible()
            }
            if tags != expected_tags:
                raise AssertionError(
                    f"Picker tags for {name!r}: {sorted(tags)}; "
                    f"drawer tags: {sorted(expected_tags)}"
                )
        return "Tagged and untagged type options match drawer tags; version options were not checked"
    finally:
        cancel = browser.get_by_role("button", name="Cancel", exact=True)
        if cancel.count() and cancel.first.is_visible():
            try:
                # The autocomplete overlay can intercept the Cancel button.
                browser.keyboard.press("Escape")
                cancel.first.click(timeout=5_000)
            except PlaywrightTimeoutError:
                browser.reload(wait_until="domcontentloaded")
                browser.locator(page.DOCUMENT_TYPES).first.wait_for(state="visible", timeout=30_000)
        else:
            browser.reload(wait_until="domcontentloaded")
            browser.locator(page.DOCUMENT_TYPES).first.wait_for(state="visible", timeout=30_000)


def _run_picker_usage_failure(page: ClassificationHILPage, scenario: dict, state: dict) -> str:
    route_pattern = re.compile(r"document-type-usage|usage", re.IGNORECASE)
    intercepted = []

    def fail_usage(route) -> None:
        intercepted.append(route.request.url)
        route.fulfill(status=503, content_type="application/json", body='{"message":"Automated picker usage failure"}')

    page.page.route(route_pattern, fail_usage)
    try:
        page.page.reload(wait_until="domcontentloaded")
        page.page.locator(page.NEW_DOCUMENT).wait_for(state="visible", timeout=15_000)
        page.page.locator(page.NEW_DOCUMENT).click()
        page.page.wait_for_timeout(400)
        try:
            if page.page.locator(".usage-tag").count():
                raise AssertionError("Usage tags remained visible when usage failed")
            return "New Document picker remained usable with usage failure; no tags visible"
        finally:
            _close_open_picker(page)
    finally:
        page.page.unroute(route_pattern, fail_usage)
        page.page.reload(wait_until="domcontentloaded")


def _run_drawer_collapse_restore(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    params = scenario["params"]
    original_viewport = page.page.evaluate(
        "({width: window.innerWidth, height: window.innerHeight})"
    )
    initial_width = page.drawer_width()
    collapsed = False
    toggle = page.page.locator(page.DRAWER_COLLAPSE)
    try:
        if original_viewport["width"] < 1500:
            page.page.set_viewport_size(
                {"width": params["wide_viewport"], "height": original_viewport["height"]}
            )
            page.page.wait_for_timeout(250)
        _drag_drawer_by(page, params["target_width"] - page.drawer_width())
        if abs(page.drawer_width() - params["target_width"]) > 3:
            raise AssertionError(
                f"Could not prepare {params['target_width']}px drawer for collapse test"
            )

        toggle.wait_for(state="visible", timeout=10_000)
        edge_before = toggle.bounding_box()
        toggle.click()
        collapsed = True
        page.page.wait_for_timeout(250)
        collapsed_width = page.drawer_width()
        edge_after = toggle.bounding_box()
        if edge_before is None or edge_after is None:
            raise AssertionError("Collapse handle disappeared during collapse/expand")
        panel_box = page.page.locator(page.DRAWER_PANEL).bounding_box()
        if panel_box is None or abs(
            edge_after["x"] + edge_after["width"] / 2
            - (panel_box["x"] + panel_box["width"])
        ) > 3:
            raise AssertionError("Collapse handle did not move with the drawer edge")
        if collapsed_width >= params["target_width"]:
            raise AssertionError(
                f"Drawer did not collapse from {params['target_width']}px; "
                f"observed {collapsed_width:.1f}px"
            )

        toggle.click()
        collapsed = False
        page.page.wait_for_timeout(300)
        expanded_width = page.drawer_width()
        if abs(expanded_width - params["target_width"]) > 3:
            raise AssertionError(
                f"Expanded drawer width was {expanded_width:.1f}px; "
                f"expected {params['target_width']}px"
            )
        return (
            f"Drawer width after collapse={collapsed_width:.1f}px; "
            f"expanded width restored to {expanded_width:.1f}px"
        )
    finally:
        if collapsed:
            if toggle.count() and toggle.is_visible():
                toggle.click()
                page.page.wait_for_timeout(250)
        page.page.set_viewport_size(original_viewport)
        page.page.wait_for_timeout(250)
        _restore_drawer_width(page, initial_width)


def _run_drawer_storage_recovery(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    params = scenario["params"]
    original_viewport = page.page.evaluate(
        "({width: window.innerWidth, height: window.innerHeight})"
    )
    if original_viewport["width"] < 1500:
        page.page.set_viewport_size(
            {"width": params["wide_viewport"], "height": original_viewport["height"]}
        )
        page.page.wait_for_timeout(250)

    if params["mode"] == "blocked":
        console_errors = []

        def capture_console_error(message) -> None:
            if message.type == "error":
                console_errors.append(message.text)

        page.page.on("console", capture_console_error)
        page.page.add_init_script(
            """() => {
                if (location.hostname !== 'uat.msuiteai.com') return;
                const originalGet = Storage.prototype.getItem;
                const originalSet = Storage.prototype.setItem;
                const originalRemove = Storage.prototype.removeItem;
                Storage.prototype.getItem = function(key) {
                    if (key === 'dchil.drawerWidth') {
                        throw new DOMException('Storage blocked by test', 'SecurityError');
                    }
                    return originalGet.call(this, key);
                };
                Storage.prototype.setItem = function(key, value) {
                    if (key === 'dchil.drawerWidth') {
                        throw new DOMException('Storage blocked by test', 'SecurityError');
                    }
                    return originalSet.call(this, key, value);
                };
                Storage.prototype.removeItem = function(key) {
                    if (key === 'dchil.drawerWidth') {
                        throw new DOMException('Storage blocked by test', 'SecurityError');
                    }
                    return originalRemove.call(this, key);
                };
            }"""
        )
        try:
            page.page.reload(wait_until="domcontentloaded")
            page.page.locator("app-docs-classification").wait_for(
                state="visible", timeout=30_000
            )
            page.page.locator(page.DRAWER_PANEL).wait_for(
                state="visible", timeout=15_000
            )
            actual_width = page.drawer_width()
            if abs(actual_width - params["default_width"]) > 2:
                raise AssertionError(
                    f"Blocked storage drawer width was {actual_width:.1f}px; "
                    f"expected {params['default_width']}px"
                )
            broken_storage_errors = [
                message for message in console_errors
                if "storage blocked by test" in message.casefold()
                or "securityerror" in message.casefold()
            ]
            if broken_storage_errors:
                raise AssertionError(
                    f"Storage failure produced console errors: {broken_storage_errors}"
                )
            return f"Blocked storage fallback width={actual_width:.1f}px; drawer remained visible"
        finally:
            page.page.remove_listener("console", capture_console_error)
            page.page.set_viewport_size(original_viewport)

    try:
        value = "abc" if params["mode"] == "invalid" else "9999"
        expected_width = (
            params["default_width"]
            if params["mode"] == "invalid"
            else min(params["max_width"], page.page.evaluate("window.innerWidth") * params["viewport_fraction"])
        )
        page.page.evaluate(
            "value => localStorage.setItem('dchil.drawerWidth', value)", value
        )
        page.page.reload(wait_until="domcontentloaded")
        page.page.locator(page.DRAWER_PANEL).wait_for(state="visible", timeout=15_000)
        actual_width = page.drawer_width()
        if abs(actual_width - expected_width) > 3:
            raise AssertionError(
                f"Stored width {value!r} produced {actual_width:.1f}px; "
                f"expected fallback/clamp at {expected_width:.1f}px"
            )
        return f"Stored width {value!r} safely produced drawer width={actual_width:.1f}px"
    finally:
        page.page.evaluate("localStorage.removeItem('dchil.drawerWidth')")
        page.page.reload(wait_until="domcontentloaded")
        page.page.locator(page.DRAWER_PANEL).wait_for(state="visible", timeout=15_000)
        page.page.set_viewport_size(original_viewport)


def _run_usage_failure(
    page: ClassificationHILPage, scenario: dict, state: dict
) -> str:
    browser_page = page.page
    route_pattern = re.compile(
        r"/classificationhil/api/v1/projects/[^/]+/loans/[^/]+/document-types(?:\?.*)?$",
        re.IGNORECASE,
    )
    intercepted = []
    requested = []

    def observe_request(request) -> None:
        if "/document-types" in request.url.casefold():
            requested.append("document-types")

    def fail_usage_request(route) -> None:
        intercepted.append(route.request.url)
        route.fulfill(
            status=503,
            content_type="application/json",
            body='{"message":"Automated test: simulated usage request failure"}',
        )

    browser_page.on("request", observe_request)
    browser_page.route(route_pattern, fail_usage_request)
    try:
        browser_page.reload(wait_until="domcontentloaded")
        browser_page.locator("app-docs-classification").wait_for(
            state="visible", timeout=30_000
        )
        browser_page.locator(page.DOCUMENT_SEARCH).wait_for(
            state="visible", timeout=15_000
        )
        if not intercepted:
            raise AssertionError(
                "The document-types request was not intercepted; "
                f"the failure scenario was not exercised (observed {len(requested)} request(s))"
            )

        visible_pills = browser_page.locator("button.usage-pill")
        visible_labels = [
            " ".join(visible_pills.nth(index).inner_text().split())
            for index in range(visible_pills.count())
            if visible_pills.nth(index).is_visible()
        ]
        if visible_labels:
            raise AssertionError(
                f"Usage pills remained visible after request failure: {visible_labels}"
            )

        visible_types = page._document_names()
        if not visible_types:
            raise AssertionError(
                "Usage pills were hidden, but the document drawer had no visible "
                "types after the request failed"
            )

        return (
            f"Intercepted {len(intercepted)} document-types request(s); "
            f"usage pills hidden; search visible; {len(visible_types)} types remain visible"
        )
    finally:
        browser_page.unroute(route_pattern, fail_usage_request)
        browser_page.remove_listener("request", observe_request)
        browser_page.reload(wait_until="domcontentloaded")
        expected_names = sorted(state["baseline_names"])
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if sorted(page._document_names()) == expected_names:
                break
            browser_page.wait_for_timeout(250)
        else:
            raise AssertionError(
                "Could not restore the normal document list after the local "
                "failure-interception probe"
            )


ACTION_HANDLERS = {
    "drawer_default_width": _run_drawer_default_width,
    "drawer_resize": _run_drawer_resize,
    "drawer_resize_bound": _run_drawer_resize_bound,
    "drawer_viewport_clamp": _run_drawer_viewport_clamp,
    "drawer_fit_longest_name": _run_drawer_fit_longest_name,
    "drawer_keyboard_resize": _run_drawer_keyboard_resize,
    "drawer_reload_persistence": _run_drawer_reload_persistence,
    "long_type_name_layout": _run_long_type_name_layout,
    "usage_tags_narrow_layout": _run_usage_tags_narrow_layout,
    "type_and_version_tooltips": _run_type_and_version_tooltips,
    "long_version_name_layout": _run_long_version_name_layout,
    "de_tags_on_versions": _run_de_tags_on_versions,
    "usage_tooltip_format": _run_usage_tooltip_format,
    "los_only_source_marker": _run_los_only_source_marker,
    "drag_with_los_filter": _run_drag_with_los_filter,
    "drawer_collapse_restore": _run_drawer_collapse_restore,
    "drawer_storage_recovery": _run_drawer_storage_recovery,
    "single_filter": _run_single_filter,
    "toggle_filter": _run_toggle_filter,
    "combine_or": _run_combine_or,
    "replace_filter": _run_replace_filter,
    "reset_all": _run_reset_all,
    "search_with_filter": _run_search_with_filter,
    "search_by_code": _run_search_by_code,
    "usage_failure": _run_usage_failure,
    "long_version_name_layout_clarified": long_version_name_layout,
    "untagged_type_layout": untagged_type_layout,
    "usage_tag_neutral_style": usage_tag_neutral_style,
    "usage_field_removed": usage_field_removed,
    "reclassify_picker": _run_reclassify_picker,
    "new_document_picker": _run_new_document_picker,
    "new_document_type_tags": _run_new_document_type_tags,
    "picker_usage_failure": _run_picker_usage_failure,
}


pytestmark = pytest.mark.downstream_use_indicators


def test_downstream_use_indicator_scenarios(
    request, feature_execution_report, record_property
):
    """Execute the scenario catalog and export individual outcomes to Excel."""
    execution_results = feature_execution_report(CATALOG)
    unknown_actions = {
        scenario["action"] for scenario in SCENARIOS
    } - ACTION_HANDLERS.keys()
    if unknown_actions:
        raise ValueError(f"No handler registered for actions: {sorted(unknown_actions)}")

    execution_results.retain_registered_scenarios(CASE_SCENARIO_KEYS)
    selected_case_keys = execution_results.select_case_keys(
        CASE_SCENARIO_KEYS,
        SCENARIO_DEPENDENCIES,
        rerun_failed=execution_results.rerun_failed,
        only_case_ids=execution_results.only_case_ids,
    )
    selected_scenarios = [
        scenario
        for scenario in SCENARIOS
        if SCENARIO_CASE_KEYS[scenario["key"]] in selected_case_keys
    ]
    if not selected_scenarios:
        pytest.skip("No matching downstream scenarios were selected")

    if (
        request.config.getoption("--discover-hil-locators")
        or request.config.getoption("--discover-hil-interactions")
    ):
        from tests.test_locator_discovery import test_capture_classification_hil_locators

        test_capture_classification_hil_locators(request)
    page = request.getfixturevalue("hil_page")
    record_property("Excel execution report", str(execution_results.output_path))
    record_property(
        "Selected scenarios",
        ", ".join(scenario["key"] for scenario in selected_scenarios),
    )

    state = {}
    scenario_statuses = {}
    failures = []
    for scenario in selected_scenarios:
        case_key = SCENARIO_CASE_KEYS[scenario["key"]]
        action = ACTION_HANDLERS[scenario["action"]]
        print(f"\nRunning {case_key[0]}: {case_key[1]}")
        try:
            if scenario["action"] == "drag_with_los_filter" and not request.config.getoption("--allow-page-moves"):
                raise ScenarioBlocked("Page movement requires --allow-page-moves for the configured loan")
            unsuccessful = [
                key for key in scenario["depends_on"]
                if scenario_statuses.get(key) != "PASS"
            ]
            if unsuccessful:
                raise ScenarioBlocked(
                    "Prerequisite scenario did not pass: " + ", ".join(unsuccessful)
                )
            if scenario["action"] in FILTER_ACTIONS:
                all_filter = page.page.locator(ClassificationHILPage.FILTER_BUTTONS["All"])
                try:
                    all_filter.wait_for(state="visible", timeout=30_000)
                except PlaywrightTimeoutError as error:
                    raise ScenarioBlocked(
                        "Downstream usage filter controls are not visible on the configured loan"
                    ) from error
            actual = action(page, scenario, state)
        except ScenarioBlocked as error:
            actual = str(error)
            scenario_statuses[scenario["key"]] = "BLOCKED"
            execution_results.add_result(
                case_key[0], case_key[1], actual, scenario["expected"], "BLOCKED"
            )
            print(f"BLOCKED: {actual}")
            continue
        except ClarifiedScenarioBlocked as error:
            actual = str(error)
            scenario_statuses[scenario["key"]] = "BLOCKED"
            execution_results.add_result(case_key[0], case_key[1], actual, scenario["expected"], "BLOCKED")
            print(f"BLOCKED: {actual}")
            continue
        except Exception as error:
            actual = str(error)
            scenario_statuses[scenario["key"]] = "FAIL"
            print(f"FAIL: {actual}")
            execution_results.add_result(
                case_key[0], case_key[1], actual, scenario["expected"], "FAIL"
            )
            failures.append(f"{case_key[0]} - {case_key[1]}: {actual}")
            if state.get("baseline_names"):
                try:
                    page.click_usage_filter(
                        "All", expected_document_types=state["baseline_names"]
                    )
                except Exception as recovery_error:
                    print(f"Could not restore All; reloading the loan: {recovery_error}")
                    try:
                        page.page.reload(wait_until="domcontentloaded")
                        page.page.locator(ClassificationHILPage.FILTER_BUTTONS["All"]).wait_for(
                            state="visible", timeout=30_000
                        )
                        page.select_usage_filter("All")
                    except Exception as reload_error:
                        failures.append(f"Could not restore All after reload: {reload_error}")
            continue

        scenario_statuses[scenario["key"]] = "PASS"
        print(f"PASS: {actual}")
        execution_results.add_result(
            case_key[0], case_key[1], actual, scenario["expected"], "PASS"
        )

    if failures:
        pytest.fail("Downstream scenario failures:\n" + "\n".join(failures))
