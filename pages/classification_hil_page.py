import re
import time

from playwright.sync_api import Page
from pages.base_page import BasePage


class ClassificationHILPage(BasePage):
    USAGE_TAGS = {"de", "los", "rules"}
    DRAWER_PANEL = ".doc-doctype"
    DRAWER_RESIZE_HANDLE = (
        'div[role="separator"][aria-label="Resize the Document Type panel"]'
    )
    DRAWER_COLLAPSE = ".doc-doctype a.lnk-collapse"
    FILTER_BUTTONS = {
        "All": "//button[@type='button' and text()='All']",
        "Used downstream": "//button[@type='button' and text()='Used downstream']",
        "DE": "//button[@type='button' and text()='DE']",
        "LOS": (
            "//button[@type='button' and contains(@class,'usage-pill') "
            "and starts-with(normalize-space(.),'LOS')]"
        ),
        "Rules": "//button[@type='button' and text()='Rules']",
    }
    FILTER_COUNTS = {
        name: f"{button}//span[@class='usage-count']"
        for name, button in FILTER_BUTTONS.items()
    }
    DOCUMENT_TYPES = (
        '//nav[@id="sidebar"]//li//a/i'
        '[contains(concat(" ",normalize-space(@class)," ")," bi-folder2 ")]'
        '/following-sibling::span'
        '[contains(concat(" ",normalize-space(@class)," ")," txtTruncate ")]'
    )
    DOCUMENT_TAGS = (
        'following-sibling::app-usage-tags//span//span'
    )
    DOCUMENT_SEARCH = 'input[placeholder="Search Document or Code"]'
    FILTER_SUMMARY = "//div[contains(@class,'divFilter')]//label"
    CLEAR_FILTERS = (
        "//div[contains(@class,'divFilter')]//span[contains(@class,'clear')]"
    )
    NEW_DOCUMENT = 'button[title="Add a new document type to this loan"]'
    NEW_DOCUMENT_TYPE_INPUT = 'input[placeholder="Select Document"][role="combobox"]'
    DOCUMENT_PICKER_OPTIONS = '[role="listbox"] [role="option"]'
    RECLASSIFY = "a.ng-star-inserted"
    SUBMIT = 'button.btn-primary'

    def open_downstream_use_indicators(self) -> None:
        self.page.locator(self.FILTER_BUTTONS["All"]).wait_for(
            state="visible", timeout=30_000
        )

    def drawer_width(self) -> float:
        """Return the visible document-type drawer width in CSS pixels."""
        box = self.page.locator(self.DRAWER_PANEL).bounding_box()
        if box is None:
            raise AssertionError("Could not measure the document-type drawer")
        return box["width"]

    def open_missing_document_warnings(self) -> None:
        raise NotImplementedError(
            "Missing Document Warnings locators are pending approved test cases/screenshots"
        )

    def _visible_document_types(self) -> list:
        document_locators = self.page.locator(self.DOCUMENT_TYPES).all()
        return [locator for locator in document_locators if locator.is_visible()]

    @staticmethod
    def _normalize_text(value: str) -> str:
        return " ".join(value.split())

    def _filter_count(self, filter_name: str) -> int:
        count_locator = self.page.locator(self.FILTER_COUNTS[filter_name])
        count_locator.wait_for(state="visible", timeout=15_000)
        count_text = self._normalize_text(count_locator.inner_text())
        match = re.search(r"\d+", count_text)
        if not match:
            raise AssertionError(
                f"Downstream filter '{filter_name}' has no numeric usage count: "
                f"{count_text!r}"
            )
        return int(match.group())

    def usage_filter_count(self, filter_name: str) -> int:
        if filter_name not in self.FILTER_COUNTS:
            raise ValueError(f"Unsupported downstream usage filter: {filter_name}")
        return self._filter_count(filter_name)

    def _document_names(self) -> list[str]:
        return [
            self._normalize_text(locator.inner_text())
            for locator in self._visible_document_types()
        ]

    def search_document_types(self, query: str) -> list[str]:
        """Filter document types by the visible name/code search field."""
        if not query.strip():
            raise ValueError("Document search query must not be empty")
        search = self.page.locator(self.DOCUMENT_SEARCH)
        search.wait_for(state="visible", timeout=15_000)
        search.fill(query)
        return self._wait_for_document_types_to_stabilize()

    def clear_document_search(self) -> list[str]:
        search = self.page.locator(self.DOCUMENT_SEARCH)
        if search.count() and search.is_visible():
            search.fill("")
        return self._wait_for_document_types_to_stabilize()

    def filter_summary_text(self) -> str:
        summary = self.page.locator(self.FILTER_SUMMARY)
        summary.wait_for(state="visible", timeout=10_000)
        return self._normalize_text(summary.inner_text())

    def assert_filter_summary_text(self, expected_text: str) -> None:
        actual_text = self.filter_summary_text()
        expected_text = self._normalize_text(expected_text)
        if actual_text != expected_text:
            raise AssertionError(
                f"Filter summary mismatch: expected {expected_text!r}, "
                f"actual {actual_text!r}"
            )

    def clear_usage_filters(self) -> list[str]:
        clear = self.page.locator(self.CLEAR_FILTERS)
        clear.wait_for(state="visible", timeout=10_000)
        clear.click()
        return self._wait_for_document_types_to_stabilize()

    def visible_document_type_badges(self) -> list[tuple[str, set[str]]]:
        """Snapshot each visible document type and the badges attached to its row."""
        return [
            (self._normalize_text(document.inner_text()), self._document_tags(document))
            for document in self._visible_document_types()
        ]

    @classmethod
    def expected_names_from_badges(
        cls,
        document_badges: list[tuple[str, set[str]]],
        filter_names: set[str],
    ) -> list[str]:
        """Derive expected visible types from the static per-row usage badges.

        DE and Rules together use OR semantics. Used downstream includes any row
        carrying one or more downstream tags.
        """
        normalized_filters = {name.casefold() for name in filter_names}
        if "all" in normalized_filters or not normalized_filters:
            return [name for name, _ in document_badges]
        if "used downstream" in normalized_filters:
            return [
                name
                for name, badges in document_badges
                if badges.intersection(cls.USAGE_TAGS)
            ]

        usage_filters = normalized_filters.intersection(cls.USAGE_TAGS)
        if not usage_filters:
            raise ValueError(f"Unsupported filter combination: {filter_names}")
        return [
            name
            for name, badges in document_badges
            if badges.intersection(usage_filters)
        ]

    @staticmethod
    def assert_visible_names_match_badges(
        filter_description: str,
        expected_names: list[str],
        actual_names: list[str],
    ) -> None:
        if sorted(actual_names) != sorted(expected_names):
            raise AssertionError(
                f"Visible document types do not match the badges for "
                f"'{filter_description}'. Expected: {sorted(expected_names)}; "
                f"actual: {sorted(actual_names)}"
            )

    def _wait_for_document_types_to_stabilize(self, timeout_seconds: int = 20) -> list[str]:
        deadline = time.monotonic() + timeout_seconds
        previous_names = None
        stable_samples = 0

        while time.monotonic() < deadline:
            current_names = self._document_names()
            if current_names == previous_names:
                stable_samples += 1
                if stable_samples >= 3:
                    return current_names
            else:
                previous_names = current_names
                stable_samples = 0
            self.page.wait_for_timeout(200)

        raise AssertionError(
            "Document type list did not stabilize after changing the usage filter. "
            f"Last visible types: {self._document_names()}"
        )

    def _document_tags(self, document_locator) -> set[str]:
        tags_locator = document_locator.locator(f"xpath={self.DOCUMENT_TAGS}")
        return {
            self._normalize_text(tag.inner_text()).casefold()
            for tag in tags_locator.all()
            if tag.is_visible() and self._normalize_text(tag.inner_text())
        }

    def _filter_visual_style(self, filter_name: str) -> dict[str, str]:
        button = self.page.locator(self.FILTER_BUTTONS[filter_name])
        button.wait_for(state="visible", timeout=15_000)
        return button.evaluate(
            """element => {
                const style = window.getComputedStyle(element);
                return {
                    color: style.color,
                    backgroundColor: style.backgroundColor,
                    borderColor: style.borderColor,
                    outlineColor: style.outlineColor,
                    boxShadow: style.boxShadow,
                    fontWeight: style.fontWeight,
                    ariaPressed: element.getAttribute('aria-pressed') || ''
                };
            }"""
        )

    @staticmethod
    def _font_weight_value(weight: str) -> float:
        normalized_weight = weight.strip().casefold()
        if normalized_weight == "bold":
            return 700
        if normalized_weight == "normal":
            return 400
        try:
            return float(normalized_weight)
        except ValueError:
            return 400

    def assert_filter_visually_selected(
        self, filter_name: str, neutral_filter: str = "All"
    ) -> None:
        """Verify selected styling by comparing against the neutral All pill."""
        if filter_name not in self.FILTER_BUTTONS:
            raise ValueError(f"Unsupported downstream usage filter: {filter_name}")
        if neutral_filter not in self.FILTER_BUTTONS:
            raise ValueError(f"Unsupported comparison filter: {neutral_filter}")

        selected_style = self._filter_visual_style(filter_name)
        neutral_style = self._filter_visual_style(neutral_filter)
        if selected_style["ariaPressed"] and selected_style["ariaPressed"] != "true":
            raise AssertionError(
                f"'{filter_name}' exposes aria-pressed="
                f"{selected_style['ariaPressed']!r}, not 'true'"
            )

        color_changed = selected_style["color"] != neutral_style["color"]
        highlight_changed = any(
            selected_style[key] != neutral_style[key]
            for key in ("backgroundColor", "borderColor", "outlineColor", "boxShadow")
        )
        font_is_bolder = self._font_weight_value(
            selected_style["fontWeight"]
        ) > self._font_weight_value(neutral_style["fontWeight"])

        if not (color_changed and highlight_changed and font_is_bolder):
            raise AssertionError(
                f"'{filter_name}' does not appear visually selected relative to "
                f"'{neutral_filter}'. Selected style={selected_style}; "
                f"neutral style={neutral_style}"
            )

    def click_usage_filter(
        self,
        filter_name: str,
        expected_document_types: list[str] | None = None,
    ) -> list[str]:
        """Click a filter toggle and return the stabilized document type list."""
        if filter_name not in self.FILTER_BUTTONS:
            raise ValueError(f"Unsupported downstream usage filter: {filter_name}")

        button = self.page.locator(self.FILTER_BUTTONS[filter_name])
        button.wait_for(state="visible", timeout=15_000)
        button.click()

        if expected_document_types is not None:
            expected_names = sorted(expected_document_types)
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                current_names = self._document_names()
                if sorted(current_names) == expected_names:
                    return current_names
                self.page.wait_for_timeout(200)
            raise AssertionError(
                f"Filter '{filter_name}' did not produce the expected document types. "
                f"Expected: {expected_document_types}; last visible: {self._document_names()}"
            )

        return self._wait_for_document_types_to_stabilize()

    def assert_single_filter_results(
        self, filter_name: str, document_names: list[str]
    ) -> int:
        """Validate count and tag badges when exactly one usage filter is active."""
        expected_count = self._filter_count(filter_name)
        if len(document_names) != expected_count:
            raise AssertionError(
                f"Downstream filter '{filter_name}' count mismatch: pill shows "
                f"{expected_count}, but {len(document_names)} document types are visible: "
                f"{document_names}"
            )

        documents_by_name = {
            self._normalize_text(locator.inner_text()): locator
            for locator in self._visible_document_types()
        }
        if filter_name == "Used downstream":
            untagged = [
                name
                for name in document_names
                if not self._document_tags(documents_by_name[name]).intersection(
                    {"de", "los", "rules"}
                )
            ]
            if untagged:
                raise AssertionError(
                    "Used downstream filter displayed document types without a DE, LOS, "
                    f"or Rules tag: {untagged}"
                )
        elif filter_name in {"DE", "LOS", "Rules"}:
            required_tag = filter_name.casefold()
            mismatches = [
                name
                for name in document_names
                if required_tag not in self._document_tags(documents_by_name[name])
            ]
            if mismatches:
                raise AssertionError(
                    f"'{filter_name}' filter displayed document types without the "
                    f"'{filter_name}' tag: {mismatches}"
                )

        return expected_count

    def select_usage_filter(self, filter_name: str) -> tuple[int, list[str]]:
        """Click and validate a single filter, not a multi-filter combination."""
        if filter_name not in self.FILTER_BUTTONS:
            raise ValueError(f"Unsupported downstream usage filter: {filter_name}")

        button = self.page.locator(self.FILTER_BUTTONS[filter_name])
        button.wait_for(state="visible", timeout=15_000)
        button.click()

        # Wait on the displayed count and document tree only; no API-idle wait.
        deadline = time.monotonic() + 30
        expected_count = self._filter_count(filter_name)
        document_names = self._document_names()
        while time.monotonic() < deadline and len(document_names) != expected_count:
            self.page.wait_for_timeout(200)
            expected_count = self._filter_count(filter_name)
            document_names = self._document_names()

        self.assert_single_filter_results(filter_name, document_names)

        return expected_count, document_names
