from playwright.sync_api import Page, Locator
import time
from typing import Set


class BasePage:
    def __init__(self, page: Page):
        self.page = page

    def goto(self, url: str) -> None:
        self.page.goto(url, wait_until="domcontentloaded")

    def click(self, locator: Locator) -> None:
        locator.wait_for(state="visible")
        locator.click()

    def fill(self, locator: Locator, value: str) -> None:
        locator.wait_for(state="visible")
        locator.fill(value)

    def wait_for_url_contains(self, text: str, timeout: int = 30_000) -> None:
        self.page.wait_for_url(lambda url: text in url, timeout=timeout)

    def wait_for_response(
        self, 
        url: str = "*", 
        method: str = "*", 
        timeout: int = 30_000
    ) -> None:
        """Wait for a response to a request."""
        self.page.wait_for_response(
            lambda response: response.url.endswith(url) and response.request.method == method,
            timeout=timeout,
        )

    def wait_for_requests_to_settle(self, timeout: int = 30_000, quiet_period: int = 3000) -> None:
        """Wait until no API/XHR/fetch requests remain pending for a quiet period."""
        try:
            self.page.wait_for_load_state("networkidle", timeout=min(timeout, 60000))
        except Exception:
            pass

        pending_requests = set()
        last_activity = time.monotonic()

        def on_request(request):
            nonlocal last_activity
            if request.resource_type in {"xhr", "fetch"}:
                pending_requests.add(request)
                last_activity = time.monotonic()

        def on_finished(request):
            nonlocal last_activity
            pending_requests.discard(request)
            last_activity = time.monotonic()

        def on_failed(request):
            nonlocal last_activity
            pending_requests.discard(request)
            last_activity = time.monotonic()

        self.page.on("request", on_request)
        self.page.on("requestfinished", on_finished)
        self.page.on("requestfailed", on_failed)

        deadline = time.monotonic() + timeout / 1000
        try:
            while time.monotonic() < deadline:
                idle_ms = (time.monotonic() - last_activity) * 1000
                if not pending_requests and idle_ms >= quiet_period:
                    break
                self.page.wait_for_timeout(250)
        finally:
            self.page.remove_listener("request", on_request)
            self.page.remove_listener("requestfinished", on_finished)
            self.page.remove_listener("requestfailed", on_failed)
