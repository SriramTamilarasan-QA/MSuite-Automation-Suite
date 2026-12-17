import json
import re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from pages.classification_hil_page import ClassificationHILPage


ARTIFACT_PATH = (
    Path(__file__).resolve().parents[1]
    / "artifacts"
    / "locator_discovery"
    / "classification_hil_controls.json"
)
INTERACTION_ARTIFACT_PATH = ARTIFACT_PATH.with_name("classification_hil_interactions.json")


def _clean_text(value: str | None) -> str:
    return " ".join((value or "").split())[:300]


def _safe_url(value: str) -> str:
    parts = urlsplit(value)
    safe_path = re.sub(
        r"/[0-9a-f]{8}-[0-9a-f-]{27,}/?",
        "/{uuid}/",
        parts.path,
        flags=re.IGNORECASE,
    )
    safe_path = re.sub(r"(?<=/)\d+(?=/|$)", "{id}", safe_path)
    return urlunsplit((parts.scheme, parts.netloc, safe_path, "", ""))


def _control_details(page, selector: str) -> list[dict[str, str]]:
    controls = page.locator(selector)
    details = []
    for index in range(controls.count()):
        control = controls.nth(index)
        if not control.is_visible():
            continue

        details.append(
            control.evaluate(
                """element => ({
                    tag: element.tagName.toLowerCase(),
                    text: (element.innerText || element.textContent || '').trim(),
                    role: element.getAttribute('role') || '',
                    ariaLabel: element.getAttribute('aria-label') || '',
                    title: element.getAttribute('title') || '',
                    id: element.id || '',
                    name: element.getAttribute('name') || '',
                    testId: element.getAttribute('data-testid') || '',
                    type: element.getAttribute('type') || '',
                    placeholder: element.getAttribute('placeholder') || '',
                    className: typeof element.className === 'string'
                        ? element.className : '',
                    parentTag: element.parentElement
                        ? element.parentElement.tagName.toLowerCase() : '',
                    parentClass: element.parentElement &&
                        typeof element.parentElement.className === 'string'
                        ? element.parentElement.className : '',
                    disabled: Boolean(element.disabled),
                    draggable: element.getAttribute('draggable') || ''
                })"""
            )
        )

    for detail in details:
        for key in ("text", "ariaLabel", "title", "placeholder", "className"):
            detail[key] = _clean_text(detail.get(key))
    return details


def _json_shape(value, depth: int = 0):
    if isinstance(value, dict):
        if depth >= 4:
            return {"type": "object", "keys": sorted(value.keys())}
        return {
            key: _json_shape(child, depth + 1)
            for key, child in sorted(value.items())
        }
    if isinstance(value, list):
        return {
            "type": "array",
            "sample": _json_shape(value[0], depth + 1) if value else None,
            "length": len(value),
        }
    return type(value).__name__


def _probe_usage_filters(hil_page: ClassificationHILPage) -> None:
    """Check filter counts and row badges, not external configuration values."""
    all_filter = hil_page.page.locator(hil_page.FILTER_BUTTONS["All"])
    if not all_filter.count() or not all_filter.is_visible():
        pytest.skip("Downstream usage filters are not visible on the configured loan")

    count, names = hil_page.select_usage_filter("All")
    baseline = hil_page.visible_document_type_badges()
    if count != len(names) or len(baseline) != len(names):
        raise AssertionError("All pill count or badge baseline does not match visible rows")
    print(f"PASS: All count matches {count} visible rows")

    failures = []
    try:
        for filter_name in ("Used downstream", "DE", "LOS", "Rules"):
            try:
                # Consumer pills may combine with OR; test each in isolation.
                hil_page.select_usage_filter("All")
                count, names = hil_page.select_usage_filter(filter_name)
                expected = hil_page.expected_names_from_badges(baseline, {filter_name})
                if count != len(names):
                    raise AssertionError(f"count={count}, visible rows={len(names)}")
                hil_page.assert_visible_names_match_badges(filter_name, expected, names)
                hil_page.assert_filter_visually_selected(filter_name)
                print(f"PASS: {filter_name} count and row badges match ({count} rows)")
            except Exception as error:
                failures.append(f"{filter_name}: {error}")
                print(f"FAIL: {filter_name}: {error}")
    finally:
        hil_page.select_usage_filter("All")
    if failures:
        raise AssertionError("Usage filter probe failures: " + "; ".join(failures))


def _capture_hil_interactions(hil_page: ClassificationHILPage) -> None:
    """Inspect an existing thumbnail and the New picker without creating data."""
    page = hil_page.page
    result = {"pageUrl": _safe_url(page.url), "thumbnailControls": {}, "newPicker": {}}
    for selector in (".cdk-drag", "#tile1-list-grid", "#tile1-list-grid input", "#tile1-list-grid button"):
        result["thumbnailControls"][selector] = _control_details(page, selector)[:30]

    new_button = page.locator(hil_page.NEW_DOCUMENT)
    opened = False
    try:
        if not new_button.count() or not new_button.is_visible():
            result["newPicker"]["status"] = "New Document button is unavailable"
            return
        new_button.click(timeout=10_000)
        opened = True
        page.wait_for_timeout(1_000)
        picker_input = page.locator('input[placeholder="Select Document"][role="combobox"]')
        if picker_input.count() and picker_input.is_visible():
            picker_input.click(timeout=5_000)
            page.wait_for_timeout(500)
        for selector in (
            "[role='dialog']", ".modal", "mat-dialog-container", "[role='listbox']",
            "[role='option']", ".ng-dropdown-panel", "[class*='dropdown' i]",
            "input", "select", "button", ".usage-tag",
        ):
            result["newPicker"][selector] = _control_details(page, selector)[:60]
        result["newPicker"]["status"] = "New button clicked; candidate controls captured"
    except Exception as error:
        result["newPicker"]["status"] = f"Discovery failed: {type(error).__name__}"
    finally:
        INTERACTION_ARTIFACT_PATH.parent.mkdir(parents=True, exist_ok=True)
        INTERACTION_ARTIFACT_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"HIL interaction discovery artifact: {INTERACTION_ARTIFACT_PATH}")
        if opened:
            # Do not click Create, Save, or Submit; reload discards this inspection.
            page.reload(wait_until="domcontentloaded")
            page.locator(hil_page.DOCUMENT_TYPES).first.wait_for(state="visible", timeout=30_000)


def test_capture_classification_hil_locators(request) -> None:
    """Capture candidate controls after the user completes Microsoft MFA.

    This test records attributes and sanitized request paths only. It deliberately
    does not capture input values, credentials, cookies, or full page HTML.
    """
    page = request.getfixturevalue("page")
    api_responses = []

    def capture_api_response(response) -> None:
        if "/api/" not in urlsplit(response.url).path:
            return
        summary = {
            "method": response.request.method,
            "url": _safe_url(response.url),
            "status": response.status,
        }
        try:
            summary["jsonShape"] = _json_shape(response.json())
        except Exception:
            summary["jsonShape"] = "non-json-or-unreadable"
        api_responses.append(summary)

    page.on("response", capture_api_response)
    hil_page: ClassificationHILPage = request.getfixturevalue("hil_page")
    page = hil_page.page
    # Navigation may return before document types and usage pills are rendered.
    # Usage is optional, so keep discovery useful when the feature is absent.
    try:
        page.locator(ClassificationHILPage.DOCUMENT_TYPES).first.wait_for(
            state="visible", timeout=30_000
        )
        page.locator(ClassificationHILPage.FILTER_BUTTONS["All"]).wait_for(
            state="visible", timeout=10_000
        )
    except PlaywrightTimeoutError:
        pass

    keywords = re.compile(
        r"all|used downstream|de|rules|los|review|borrower|search|filter|clear|drag|drop|expected",
        re.IGNORECASE,
    )
    all_controls = []
    for selector in (
        "button",
        "input",
        "select",
        "textarea",
        "a",
        "[role='button']",
        "[role='option']",
        "[draggable='true']",
        "[title]",
        "[aria-label]",
        "label",
        "[class*='filter' i]",
        "[class*='drag' i]",
        "[class*='drop' i]",
    ):
        for detail in _control_details(page, selector):
            searchable = " ".join(
                detail.get(key, "")
                for key in (
                    "text",
                    "ariaLabel",
                    "title",
                    "placeholder",
                    "id",
                    "name",
                    "testId",
                    "className",
                    "parentClass",
                )
            )
            if keywords.search(searchable):
                detail["sourceSelector"] = selector
                all_controls.append(detail)

    document_row_candidates = {}
    for selector in (
        "#sidebar li",
        "#sidebar ul li",
        "#sidebar a",
        "#sidebar span",
        "#sidebar .txtTruncate",
        "#sidebar .node-icon",
        ".doc-doctype li",
        ".doc-doctype a",
        ".doc-doctype .txtTruncate",
        ".doc-doctype *",
        ".mat-expansion-panel-body *",
        ".mat-expansion-panel-body nav ul",
        ".mat-expansion-panel-body nav ul li",
        ".mat-expansion-panel-body nav ul li a",
        ".mat-expansion-panel-body nav ul li a span",
        ".mat-expansion-panel-body nav .txtTruncate",
        ".mat-accordion *",
        "[class*='expected' i]",
    ):
        matches = page.locator(selector)
        sample = []
        sample_limit = 30 if selector == ".doc-doctype *" else 5
        for index in range(min(matches.count(), sample_limit)):
            element = matches.nth(index)
            if not element.is_visible():
                continue
            sample.append(
                element.evaluate(
                    """node => {
                        const rect = node.getBoundingClientRect();
                        return {
                            tag: node.tagName.toLowerCase(),
                            id: node.id || '',
                            className: typeof node.className === 'string'
                                ? node.className : '',
                            role: node.getAttribute('role') || '',
                            title: node.getAttribute('title') || '',
                            ariaLabel: node.getAttribute('aria-label') || '',
                            textLength: (node.innerText || node.textContent || '').trim().length,
                            x: Math.round(rect.x),
                            y: Math.round(rect.y),
                            width: Math.round(rect.width),
                            height: Math.round(rect.height),
                            children: Array.from(node.children).map(child => ({
                                tag: child.tagName.toLowerCase(),
                                className: typeof child.className === 'string'
                                    ? child.className : '',
                                title: child.getAttribute('title') || '',
                                ariaLabel: child.getAttribute('aria-label') || ''
                            }))
                        };
                    }"""
                )
            )
        document_row_candidates[selector] = {
            "matchCount": matches.count(),
            "visibleSample": sample,
        }

    # Filter selection is reversible and does not change loan data. Capture it
    # only when the current build exposes both filters; never assume a feature is
    # enabled on every test loan.
    all_filter = page.locator(ClassificationHILPage.FILTER_BUTTONS["All"])
    los_filter = page.locator(ClassificationHILPage.FILTER_BUTTONS["LOS"])
    all_filter_visible = all_filter.count() > 0 and all_filter.is_visible()
    los_filter_visible = los_filter.count() > 0 and los_filter.is_visible()
    if all_filter_visible and los_filter_visible:
        los_filter.click()
        try:
            page.wait_for_timeout(300)
            filter_bar = page.evaluate(
                """() => {
                    const bar = document.querySelector('div.divFilter');
                    if (!bar) return null;
                    return {
                        tag: bar.tagName.toLowerCase(),
                        className: bar.className || '',
                        children: Array.from(bar.children).map(element => ({
                            tag: element.tagName.toLowerCase(),
                            id: element.id || '',
                            className: typeof element.className === 'string'
                                ? element.className : '',
                            role: element.getAttribute('role') || '',
                            title: element.getAttribute('title') || '',
                            text: (element.innerText || element.textContent || '')
                                .trim().slice(0, 100)
                        }))
                    };
                }"""
            )
        finally:
            all_filter.click()
    else:
        filter_bar = {
            "status": "Downstream usage filters are not visible on the configured loan",
            "allVisible": all_filter_visible,
            "losVisible": los_filter_visible,
        }

    # Inspect one collapsed type's version-row structure without saving loan
    # changes. The same arrow is clicked again to restore the initial state.
    collapsed_arrow = page.locator(
        "#sidebar li.submenu > a span.expand-arrow:has(i.bi-chevron-right)"
    ).first
    version_row_candidates = []
    if collapsed_arrow.count() and collapsed_arrow.is_visible():
        row = collapsed_arrow.locator("xpath=ancestor::li[1]")
        toggle = row.locator("a > span.expand-arrow").first
        toggle.click()
        try:
            page.wait_for_timeout(300)
            version_row_candidates = row.evaluate(
                """row => Array.from(row.querySelectorAll('*'))
                    .filter(element => {
                        const rect = element.getBoundingClientRect();
                        return rect.width && rect.height && getComputedStyle(element).visibility !== 'hidden';
                    })
                    .map(element => ({
                        tag: element.tagName.toLowerCase(),
                        className: typeof element.className === 'string' ? element.className : '',
                        titleLength: (element.getAttribute('title') || '').length,
                        textLength: (element.innerText || '').trim().length
                    }))"""
            )
        finally:
            toggle.click()

    api_paths = sorted(
        {
            _safe_url(resource)
            for resource in page.evaluate(
                "performance.getEntriesByType('resource').map(e => e.name)"
            )
            if resource and "/api/" in urlsplit(resource).path
        }
    )
    drawer_geometry = page.evaluate(
        """() => {
            const inspect = element => {
                if (!element) return null;
                const chain = [];
                let current = element;
                for (let depth = 0; current && depth < 5; depth += 1) {
                    const rect = current.getBoundingClientRect();
                    chain.push({
                        tag: current.tagName.toLowerCase(),
                        id: current.id || '',
                        className: typeof current.className === 'string'
                            ? current.className : '',
                        role: current.getAttribute('role') || '',
                        ariaLabel: current.getAttribute('aria-label') || '',
                        x: Math.round(rect.x),
                        width: Math.round(rect.width)
                    });
                    current = current.parentElement;
                }
                return chain;
            };
            return {
                sidebar: inspect(document.querySelector('#sidebar')),
                resizeHandle: inspect(document.querySelector(
                    '[aria-label="Resize the Document Type panel"]'
                ))
            };
        }"""
    )

    picker_candidates = {}
    for selector in (
        "button",
        "a",
        "[role='dialog']",
        "[role='menu']",
        "[role='option']",
        "mat-dialog-container",
    ):
        matches = page.locator(selector)
        sample = []
        for index in range(matches.count()):
            element = matches.nth(index)
            if not element.is_visible():
                continue
            detail = element.evaluate(
                """node => ({tag:node.tagName.toLowerCase(),text:(node.innerText||node.textContent||'').trim().slice(0,200),title:node.getAttribute('title')||'',ariaLabel:node.getAttribute('aria-label')||'',className:typeof node.className==='string'?node.className:'',role:node.getAttribute('role')||''})"""
            )
            if re.search(
                r"reclassify|new document|expected|los container|submit|move",
                " ".join(detail.values()),
                re.IGNORECASE,
            ):
                sample.append(detail)
        picker_candidates[selector] = sample[:30]

    ARTIFACT_PATH.parent.mkdir(parents=True, exist_ok=True)
    ARTIFACT_PATH.write_text(
        json.dumps(
            {
                "pageUrl": _safe_url(page.url),
                "controls": all_controls,
                "documentRowCandidates": document_row_candidates,
                "expandedTypeCandidates": version_row_candidates,
                "downstreamFilterAvailability": {
                    "allVisible": all_filter_visible,
                    "losVisible": los_filter_visible,
                },
                "drawerGeometry": drawer_geometry,
                "apiPaths": api_paths,
                "apiResponses": api_responses,
                "activeFilterBarAfterLOS": filter_bar,
                "pickerCandidates": picker_candidates,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Locator discovery artifact: {ARTIFACT_PATH}")
    if request.config.getoption("--discover-hil-interactions"):
        _capture_hil_interactions(hil_page)
    if request.config.getoption("--probe-usage-filters"):
        _probe_usage_filters(hil_page)