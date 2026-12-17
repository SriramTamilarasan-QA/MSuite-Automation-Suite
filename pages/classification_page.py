import time

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError
from pages.base_page import BasePage


class ClassificationPage(BasePage):
    CHECKLIST_DROPDOWN = '//a[contains(text(),"Checklists")]'
    CLASSIFICATION_OPTION = '//span[text()="Classification"]'
    LOAN_FILTER = '//input[@placeholder="Search loan numbers..."]'
    SELECTED_LOAN_OPTION = '//div[@class="filter-search-container"]//div[@class="filter-dropdown show"]//div[@class="filter-options"]//div[1]//span'
    APPLY_BUTTON = '//div[@class="filter-search-container"]//div[@class="filter-dropdown show"]//div[@class="filter-actions"]//button[1]'
    CREATED_DATE_HEADER = "//div[@class='header-title-row'][.//span[text()='Created Date']]"
    CREATED_DATE_SORT = "//div[@class='header-title-row'][.//span[text()='Created Date']]//span[@class='p-element sort-icon-wrapper']"
    FIRST_FILTERED_LOAN = '(//tbody//tr//td//a[@class="ng-star-inserted"])[1]'
    CUSTOMER_BADGE = '//span[contains(@class, "badge bg-primary-subtle text-dark border border-primary small")]'

    def open_checklist_classification(self, expected_customer: str = "") -> None:
        checklist = self.page.locator(self.CHECKLIST_DROPDOWN)
        checklist.wait_for(state="visible", timeout=30_000)
        checklist.hover()

        classification = self.page.locator(self.CLASSIFICATION_OPTION)
        classification.wait_for(state="visible", timeout=30_000)
        classification.click()
        self.page.wait_for_url(
            lambda url: "#/checklist?d=classification" in url,
            timeout=30_000,
        )

        self.validate_customer(expected_customer)

    def search_loan(self, loan_number: str) -> None:
        self.wait_for_loans_loaded()
        search = self.page.locator(self.LOAN_FILTER)
        search.wait_for(state="visible", timeout=30_000)
        search.scroll_into_view_if_needed()

        search.click()
        search.fill("")
        search.fill(loan_number)

        entered_value = search.input_value().strip()
        if entered_value != loan_number:
            raise AssertionError(
                f"Loan filter failed: could not enter loan '{loan_number}'. "
                f"Current filter value is '{entered_value}'"
            )

        dropdown = self.page.locator('//div[@class="filter-search-container"]//div[@class="filter-dropdown show"]')
        first_match = self.page.locator(self.SELECTED_LOAN_OPTION)

        deadline = 60
        match_text = ""
        for _ in range(deadline * 4):
            if dropdown.is_visible() and first_match.count() > 0:
                candidate = first_match.first
                if candidate.is_visible():
                    match_text = " ".join(candidate.inner_text().split())
                    if loan_number in match_text:
                        break
            self.page.wait_for_timeout(250)
        else:
            raise AssertionError(
                f"Loan filter failed: no dropdown result containing loan '{loan_number}' "
                f"appeared within 60 seconds. Last result: '{match_text}'"
            )

        first_match.first.scroll_into_view_if_needed()
        if not first_match.first.is_enabled():
            raise AssertionError("Loan filter failed: first filtered loan is not enabled")

        print(f"Selecting the first result for loan {loan_number}: {match_text}")
        first_match.first.click()

        apply = self.page.locator(self.APPLY_BUTTON)
        apply.wait_for(state="visible", timeout=30_000)
        print("Applying loan filter...")
        apply.click()

        # Use the actual filtered row as the signal that Apply completed;
        # do not wait for generic network-idle on this page.
        filtered_loan = self.page.locator(self.FIRST_FILTERED_LOAN)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if filtered_loan.is_visible():
                row_text = " ".join(filtered_loan.inner_text().split())
                if loan_number in row_text:
                    print(f"Filtered loan is visible in the table: {row_text}")
                    return
            self.page.wait_for_timeout(250)

        raise AssertionError(
            f"Apply did not display loan '{loan_number}' in the first table row "
            "within 30 seconds; refusing to sort/open a stale row."
        )

    def sort_created_date_descending(self) -> None:
        header = self.page.locator(self.CREATED_DATE_HEADER)
        header.wait_for(state="visible", timeout=60_000)
        header.scroll_into_view_if_needed()
        header.hover()

        sort = self.page.locator(self.CREATED_DATE_SORT)
        sort.wait_for(state="attached", timeout=60_000)
        print("Sorting filtered loans by Created Date descending...")
        sort.click(force=True)

        self.wait_for_filtered_table_stable(timeout=60_000)

    def open_latest_filtered_loan(self) -> None:
        loan = self.page.locator(self.FIRST_FILTERED_LOAN)
        loan.wait_for(state="visible", timeout=60_000)
        loan.scroll_into_view_if_needed()
        loan.wait_for(state="attached", timeout=10_000)
        loan.click(trial=True, timeout=15_000)

        starting_url = self.page.url
        target = (loan.get_attribute("target") or "").lower()
        href = loan.get_attribute("href") or ""

        if target == "_blank":
            with self.page.expect_popup(timeout=15_000) as popup_info:
                loan.click(timeout=15_000)
            self.page = popup_info.value
            self.page.bring_to_front()
        else:
            try:
                loan.click(timeout=15_000)
            except PlaywrightTimeoutError:
                # Retry only after Playwright's standard actionability wait failed.
                loan.click(force=True, timeout=10_000)

        try:
            self.page.wait_for_url(
                lambda url: "#/DocClassification" in url,
                timeout=30_000,
            )
        except PlaywrightTimeoutError as error:
            raise AssertionError(
                "Clicking the first filtered loan did not open the Classification HIL page. "
                f"Starting URL: {starting_url}; current URL: {self.page.url}; "
                f"loan text: {' '.join(loan.inner_text().split())}; "
                f"link target: {target or '(same tab)'}; href: {href or '(empty)'}"
            ) from error

    def open_loan(self, loan_number: str) -> None:
        self.search_loan(loan_number)
        # Temporarily skip Created Date sorting.
        # self.sort_created_date_descending()
        self.open_latest_filtered_loan()

    def validate_customer(self, expected_customer: str) -> None:
        if not expected_customer:
            raise AssertionError("Customer validation failed: CUSTOMER_NAME is not configured")

        badge = self.page.locator(self.CUSTOMER_BADGE)
        badge.wait_for(state="visible", timeout=60_000)
        actual_customer = " ".join((badge.inner_text() or "").split())
        expected_customer = " ".join(expected_customer.split())

        if actual_customer.casefold() != expected_customer.casefold():
            raise AssertionError(
                f"Customer validation failed: configured customer '{expected_customer}' "
                f"does not match the selected customer '{actual_customer}'"
            )

    def wait_for_loans_loaded(self, timeout: int = 120_000) -> None:
        search = self.page.locator(self.LOAN_FILTER)
        search.wait_for(state="visible", timeout=timeout)

        blocking_indicators = self.page.locator(
            '[aria-busy="true"], .spinner, .spinner-border, [role="progressbar"], '
            '.loading, .loader, .overlay, .backdrop, .modal-backdrop, '
            '[class*="spinner" i], [class*="loading" i], [class*="overlay" i], '
            '.mat-progress-spinner, .mat-mdc-progress-spinner, ngb-progressbar'
        )

        stable_hidden_checks = 0
        previous_url = self.page.url

        for _ in range(int(timeout / 500)):
            visible_blockers = sum(
                1 for index in range(blocking_indicators.count())
                if blocking_indicators.nth(index).is_visible()
            )

            if not search.is_visible() or not search.is_enabled():
                visible_blockers += 1

            if visible_blockers == 0 and self.page.url == previous_url:
                stable_hidden_checks += 1
            else:
                stable_hidden_checks = 0

            previous_url = self.page.url

            if stable_hidden_checks >= 3:
                break

            self.page.wait_for_timeout(500)

        visible_blockers = sum(
            1 for index in range(blocking_indicators.count())
            if blocking_indicators.nth(index).is_visible()
        )
        if visible_blockers:
            raise AssertionError(
                "Loan validation failed: Microsoft/loan loading spinner or blocking overlay did not disappear"
            )

        if not search.is_visible() or not search.is_enabled():
            raise AssertionError("Loan validation failed: loan filter is not enabled after loading")

    def wait_for_filtered_table_stable(self, timeout: int = 60_000) -> None:
        end = time.monotonic() + timeout / 1000
        stable_checks = 0
        previous_text = None

        while time.monotonic() < end:
            rows = self.page.locator("//tbody//tr")
            if rows.count() == 0:
                stable_checks = 0
                self.page.wait_for_timeout(250)
                continue

            current_text = " | ".join(
                " ".join(rows.nth(index).inner_text().split())
                for index in range(rows.count())
            )
            if current_text and current_text == previous_text:
                stable_checks += 1
            else:
                previous_text = current_text
                stable_checks = 1

            if stable_checks >= 4:
                return

            self.page.wait_for_timeout(250)

        raise AssertionError("Filtered loan table did not stabilize after the UI update")
