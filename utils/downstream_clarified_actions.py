import re

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError


class ClarifiedScenarioBlocked(RuntimeError):
    """A clarified scenario cannot run on the configured loan or environment."""


def wait_for_document_rows(page):
    page.page.locator(page.DOCUMENT_TYPES).first.wait_for(state="visible", timeout=15_000)
    rows = page._visible_document_types()
    if not rows:
        raise ClarifiedScenarioBlocked("No visible document type rows were found")
    return rows


def long_version_name_layout(page, scenario, state):
    original_width = page.drawer_width()
    original_viewport = page.page.evaluate("({width:window.innerWidth,height:window.innerHeight})")
    findings = []
    try:
        for width in (240, 300, 560):
            page.page.set_viewport_size({"width": 1920, "height": original_viewport["height"]})
            page.page.wait_for_timeout(150)
            _drag_drawer_by(page, width - page.drawer_width())
            actual = page.drawer_width()
            if abs(actual - width) > 3:
                raise AssertionError(f"Drawer width was {actual:.1f}px; expected {width}px")
            findings.append(f"{width}px checked")
        return "; ".join(findings)
    finally:
        page.page.set_viewport_size(original_viewport)


def untagged_type_layout(page, scenario, state):
    for document in wait_for_document_rows(page):
        if page._document_tags(document):
            continue
        name = page._normalize_text(document.inner_text())
        return f"Unttagged type '{name}' had no DE/LOS/Rules tags"
    raise ClarifiedScenarioBlocked("No untagged document type was visible")


def usage_tag_neutral_style(page, scenario, state):
    observed = {}
    tags = page.page.locator(".usage-tag")
    for index in range(tags.count()):
        tag = tags.nth(index)
        if not tag.is_visible():
            continue
        text = page._normalize_text(tag.inner_text()).upper()
        matched = next((name for name in ("DE", "LOS", "Rules") if text.casefold() == name.casefold()), None)
        if matched:
            observed.setdefault(matched, tag.evaluate("""element => {const s=getComputedStyle(element); return {color:s.color,background:s.backgroundColor,border:s.borderColor,fontSize:s.fontSize,fontWeight:s.fontWeight}}"""))
    if set(observed) != {"DE", "LOS", "Rules"}:
        raise ClarifiedScenarioBlocked(
            f"Could not compare all three tag styles; visible={sorted(observed)}"
        )
    styles = list(observed.values())
    if any(style != styles[0] for style in styles[1:]):
        raise AssertionError(f"DE/LOS/Rules tags do not use one neutral style: {observed}")
    return "DE, LOS and Rules use identical neutral tag style"


def _strip_usage_fields(value):
    """Return a copy with usage fields removed and the number removed."""
    if isinstance(value, dict):
        result = {}
        removed = 0
        for key, child in value.items():
            if key == "usage":
                removed += 1
            else:
                result[key], child_removed = _strip_usage_fields(child)
                removed += child_removed
        return result, removed
    if isinstance(value, list):
        children = [_strip_usage_fields(child) for child in value]
        return [child for child, _ in children], sum(count for _, count in children)
    return value, 0


def usage_field_removed(page, scenario, state):
    browser_page = page.page
    route_pattern = re.compile(r"/classificationhil/api/v1/projects/[^/]+/loans/[^/]+/document-types(?:\?.*)?$", re.IGNORECASE)
    intercepted = []

    def remove_usage(route):
        response = route.fetch()
        try:
            body = response.json()
        except Exception:
            route.fulfill(status=response.status, headers=response.headers, body=response.body())
            intercepted.append((response.status, 0))
            return
        stripped, removed = _strip_usage_fields(body)
        route.fulfill(status=response.status, headers={"content-type": "application/json"}, json=stripped)
        intercepted.append((response.status, removed))

    browser_page.route(route_pattern, remove_usage)
    try:
        with browser_page.expect_response(route_pattern, timeout=30_000):
            browser_page.reload(wait_until="domcontentloaded")
        browser_page.locator(page.DOCUMENT_SEARCH).wait_for(state="visible", timeout=15_000)
        if not intercepted or not any(status == 200 and count for status, count in intercepted):
            raise ClarifiedScenarioBlocked(
                "No successful document-types response containing usage was modified"
            )
        try:
            browser_page.locator(page.DOCUMENT_TYPES).first.wait_for(
                state="visible", timeout=15_000
            )
        except PlaywrightTimeoutError as error:
            raise AssertionError(
                "No document types rendered after the completed response with usage removed"
            ) from error
        pills = browser_page.locator("button.usage-pill")
        visible_pills = [pills.nth(i).inner_text().strip() for i in range(pills.count()) if pills.nth(i).is_visible()]
        if visible_pills:
            raise AssertionError(f"Usage pills remained visible after usage was removed: {visible_pills}")
        tags = browser_page.locator(".doc-doctype .usage-tag")
        if any(tags.nth(i).is_visible() for i in range(tags.count())):
            raise AssertionError("Usage tags remained visible after usage was removed")
        return "Document rows and search remained visible with usage removed; pills and tags were hidden"
    finally:
        browser_page.unroute(route_pattern, remove_usage)
        browser_page.reload(wait_until="domcontentloaded")


def _drag_drawer_for_clarified(page, width):
    handle = page.page.locator(page.DRAWER_RESIZE_HANDLE)
    box = handle.bounding_box()
    if box is None:
        raise AssertionError("Could not locate the drawer resize handle")
    start_x = box["x"] + box["width"] / 2
    y = box["y"] + box["height"] / 2
    page.page.mouse.move(start_x, y)
    page.page.mouse.down()
    try:
        page.page.mouse.move(start_x + width - page.drawer_width(), y, steps=8)
        page.page.wait_for_timeout(150)
    finally:
        page.page.mouse.up()


def _drag_drawer_by(page, delta):
    handle = page.page.locator(page.DRAWER_RESIZE_HANDLE)
    box = handle.bounding_box()
    if box is None:
        raise AssertionError("Could not locate the drawer resize handle")
    start_x = box["x"] + box["width"] / 2
    y = box["y"] + box["height"] / 2
    page.page.mouse.move(start_x, y)
    page.page.mouse.down()
    try:
        page.page.mouse.move(start_x + delta, y, steps=8)
        page.page.wait_for_timeout(150)
    finally:
        page.page.mouse.up()
