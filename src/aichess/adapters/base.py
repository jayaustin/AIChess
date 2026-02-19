from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Sequence

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError


class AdapterError(RuntimeError):
    """Raised when browser automation for a model adapter fails."""


@dataclass(frozen=True)
class SelectorSet:
    input_selectors: Sequence[str]
    send_selectors: Sequence[str]
    response_selectors: Sequence[str]


class WebModelAdapter:
    def __init__(self, *, name: str, page: Page, selectors: SelectorSet) -> None:
        self.name = name
        self.page = page
        self.selectors = selectors

    def check_ready(self, timeout_ms: int) -> None:
        self._find_first_visible(self.selectors.input_selectors, timeout_ms)
        self._response_locator()

    def send_prompt_and_get_response(
        self,
        prompt: str,
        input_timeout_ms: int,
        response_timeout_ms: int,
    ) -> str:
        input_locator = self._find_first_visible(
            self.selectors.input_selectors, input_timeout_ms
        )
        previous_count = self._response_count()
        self._set_composer_text(input_locator, prompt)
        self._submit_prompt()
        return self._wait_for_new_response(previous_count, response_timeout_ms)

    def _find_first_visible(self, selectors: Sequence[str], timeout_ms: int) -> Locator:
        if not selectors:
            raise AdapterError(f"{self.name}: no selectors configured")

        per_selector_timeout = max(500, timeout_ms // len(selectors))
        for selector in selectors:
            locator = self.page.locator(selector).first
            try:
                locator.wait_for(state="visible", timeout=per_selector_timeout)
                return locator
            except PlaywrightTimeoutError:
                continue
            except PlaywrightError:
                continue
        raise AdapterError(
            f"{self.name}: unable to find visible element for selectors {selectors}"
        )

    def _set_composer_text(self, input_locator: Locator, prompt: str) -> None:
        try:
            input_locator.click()
            # Do not type the prompt key-by-key: newline characters can emit Enter
            # and trigger premature sends in web chat composers.
            try:
                input_locator.fill(prompt)
            except PlaywrightError:
                # Fallback for complex editors: set content/value via DOM APIs and
                # dispatch input/change events without keyboard Enter events.
                input_locator.evaluate(
                    """
                    (el, value) => {
                      const text = String(value ?? "");
                      if (typeof el.value === "string") {
                        el.value = text;
                        el.dispatchEvent(new Event("input", { bubbles: true }));
                        el.dispatchEvent(new Event("change", { bubbles: true }));
                        return;
                      }

                      if (el.isContentEditable) {
                        const escaped = text
                          .replace(/&/g, "&amp;")
                          .replace(/</g, "&lt;")
                          .replace(/>/g, "&gt;");
                        el.innerHTML = escaped.replace(/\\n/g, "<br>");
                        el.dispatchEvent(new InputEvent("input", { bubbles: true }));
                        return;
                      }

                      throw new Error("Unsupported composer element");
                    }
                    """,
                    prompt,
                )
        except PlaywrightError as exc:
            raise AdapterError(f"{self.name}: failed to write prompt: {exc}") from exc

    def _submit_prompt(self) -> None:
        for selector in self.selectors.send_selectors:
            locator = self.page.locator(selector).first
            try:
                if locator.count() and locator.is_enabled():
                    locator.click(timeout=2000)
                    return
            except PlaywrightError:
                continue

        # Avoid plain Enter fallback to prevent accidental partial sends.
        for key in ("Control+Enter",):
            try:
                self.page.keyboard.press(key)
                return
            except PlaywrightError:
                continue

        raise AdapterError(f"{self.name}: failed to submit prompt")

    def _response_locator(self) -> Locator:
        for selector in self.selectors.response_selectors:
            locator = self.page.locator(selector)
            try:
                if locator.count() > 0:
                    return locator
            except PlaywrightError:
                continue

        if not self.selectors.response_selectors:
            raise AdapterError(f"{self.name}: no response selectors configured")
        return self.page.locator(self.selectors.response_selectors[0])

    def _response_count(self) -> int:
        locator = self._response_locator()
        try:
            return locator.count()
        except PlaywrightError:
            return 0

    def _latest_response_text(self) -> str:
        locator = self._response_locator()
        try:
            count = locator.count()
            if count <= 0:
                return ""
            return locator.nth(count - 1).inner_text().strip()
        except PlaywrightError:
            return ""

    def _wait_for_new_response(self, previous_count: int, timeout_ms: int) -> str:
        deadline = time.monotonic() + (timeout_ms / 1000.0)
        last_text = ""
        stable_rounds = 0

        while time.monotonic() < deadline:
            count = self._response_count()
            if count <= previous_count:
                self.page.wait_for_timeout(400)
                continue

            latest_text = self._latest_response_text()
            if latest_text and latest_text == last_text:
                stable_rounds += 1
            else:
                last_text = latest_text
                stable_rounds = 0

            if latest_text and stable_rounds >= 2:
                return latest_text
            self.page.wait_for_timeout(600)

        raise AdapterError(f"{self.name}: timed out waiting for assistant response")
