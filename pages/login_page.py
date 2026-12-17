import time
from urllib.parse import urlparse

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError
from pages.base_page import BasePage


class MicrosoftLoginPage(BasePage):
    EMAIL = '//input[@type="email"]'
    SUBMIT = '//input[@type="submit"]'
    PASSWORD = '//input[@type="password"]'
    EMAIL_HEADING = '//div[@role="heading" and text()="Sign in"]'
    PASSWORD_HEADING = '//div[@role="heading" and text()="Enter password"]'
    STAY_SIGNED_IN_HEADING = '//div[@role="heading" and text()="Stay signed in?"]'

    def __init__(self, page: Page, username: str, password: str, manual_mfa_timeout_seconds: int):
        super().__init__(page)
        self.username = username
        self.password = password
        self.manual_mfa_timeout_seconds = manual_mfa_timeout_seconds

    def _wait_for_element(self, selector: str, timeout: int = 30_000) -> bool:
        try:
            self.page.locator(selector).wait_for(state="visible", timeout=timeout)
            return True
        except PlaywrightTimeoutError:
            return False

    def _is_application_page(self, application_url: str) -> bool:
        application_host = urlparse(application_url).hostname
        current_host = urlparse(self.page.url).hostname
        return bool(application_host and current_host == application_host)

    def _ensure_microsoft_login_page(self, application_url: str) -> bool:
        """Load the application, then retry it if Microsoft login opens slowly."""
        if self._wait_for_element(self.EMAIL, timeout=15_000):
            return True

        for attempt in range(1, 4):
            print(f"Microsoft login not detected; retrying application URL ({attempt}/3)...")
            try:
                self.page.goto(application_url, wait_until="domcontentloaded", timeout=60_000)
            except PlaywrightTimeoutError:
                print("Application navigation timed out; forcing a reload...")
                try:
                    self.page.reload(wait_until="domcontentloaded", timeout=60_000)
                except PlaywrightTimeoutError:
                    print("Reload timed out; continuing to wait for Microsoft login...")

            if self._wait_for_element(self.EMAIL, timeout=20_000):
                return True

        return False

    def _wait_for_manual_mfa(self, application_url: str) -> None:
        print("Microsoft MFA: complete Face, fingerprint, PIN, or password challenge manually.")
        print("The browser is intentionally kept open until the Msuite application appears.")

        deadline = time.monotonic() + self.manual_mfa_timeout_seconds
        while time.monotonic() < deadline:
            if self._is_application_page(application_url):
                print("Microsoft authentication completed; Msuite application detected.")
                print("Waiting for landing-page APIs to finish before continuing...")
                self.wait_for_requests_to_settle(timeout=120_000, quiet_period=3000)
                print("Landing-page API activity has settled.")
                return
            self.page.wait_for_timeout(1_000)

        raise TimeoutError(
            f"Manual Microsoft authentication was not completed within "
            f"{self.manual_mfa_timeout_seconds} seconds"
        )

    def _handle_post_email_page(self) -> None:
        """Handle password, verification-code, and Stay Signed In branches."""
        deadline = time.monotonic() + 60

        while time.monotonic() < deadline:
            if self._wait_for_element(self.PASSWORD_HEADING, timeout=500):
                if not self.password:
                    raise RuntimeError("MS_PASSWORD must be configured")

                password = self.page.locator(self.PASSWORD)
                password.fill(self.password)
                self.page.locator(self.SUBMIT).first.click()

                if self._wait_for_element(self.STAY_SIGNED_IN_HEADING, timeout=60_000):
                    print("Stay signed in page detected; selecting Yes.")
                    self.page.locator(self.SUBMIT).first.click()
                return

            if self._wait_for_element(self.STAY_SIGNED_IN_HEADING, timeout=500):
                print("Stay signed in page detected; selecting Yes.")
                self.page.locator(self.SUBMIT).first.click()
                return

            self.page.wait_for_timeout(500)

        print("Password page was not shown; assuming Microsoft code or alternate verification is in use.")

    def sign_in(self, application_url: str) -> None:
        if not self.username:
            raise RuntimeError("MS_USERNAME must be configured")

        # A new browser session may land on a blank/loading page or return to
        # the application too slowly. Reload rather than assuming the page is authenticated.
        if not self._ensure_microsoft_login_page(application_url):
            raise RuntimeError(
                "Microsoft login page did not appear after application URL retries. "
                "Reload it manually or verify network/session state."
            )

        if not self._wait_for_element(self.EMAIL_HEADING, timeout=30_000):
            raise RuntimeError("Microsoft Sign in heading was not detected")

        email = self.page.locator(self.EMAIL)
        email.fill(self.username)
        self.page.locator(self.SUBMIT).first.click()

        self._handle_post_email_page()
        self._wait_for_manual_mfa(application_url)
