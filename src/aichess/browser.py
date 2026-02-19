from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse

from playwright.sync_api import (
    Browser,
    BrowserContext,
    Error as PlaywrightError,
    Page,
    Playwright,
    sync_playwright,
)

from .config import AppConfig, BrowserMode


class BrowserStartError(RuntimeError):
    """Raised when browser startup or CDP attach fails."""


@dataclass
class BrowserBundle:
    playwright: Playwright
    chatgpt_context: BrowserContext
    gemini_context: BrowserContext
    chatgpt_page: Page
    gemini_page: Page
    mode: BrowserMode


class BrowserManager:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.bundle: BrowserBundle | None = None
        self._cdp_browser: Browser | None = None

    def start(self) -> BrowserBundle:
        playwright = sync_playwright().start()
        mode = self.config.browser.mode

        if mode == "cdp_attach":
            try:
                cdp_browser = playwright.chromium.connect_over_cdp(
                    endpoint_url=self.config.browser.cdp_url,
                    timeout=60000,
                )
            except PlaywrightError as exc:
                playwright.stop()
                raise BrowserStartError(
                    "Unable to connect to Chrome DevTools endpoint. "
                    f"Expected a running browser at {self.config.browser.cdp_url}. "
                    "Start Chrome with --remote-debugging-port and keep it open."
                ) from exc
            self._cdp_browser = cdp_browser
            shared_context = (
                cdp_browser.contexts[0]
                if cdp_browser.contexts
                else cdp_browser.new_context()
            )
            chatgpt_context = shared_context
            gemini_context = shared_context
            chatgpt_page = self._get_or_open_page(chatgpt_context, self.config.chatgpt_url)
            gemini_page = self._get_or_open_page(
                gemini_context,
                self.config.gemini_url,
                avoid_page=chatgpt_page,
            )
        else:
            self.config.chatgpt_profile_dir.mkdir(parents=True, exist_ok=True)
            self.config.gemini_profile_dir.mkdir(parents=True, exist_ok=True)
            chromium = playwright.chromium
            try:
                chatgpt_context = chromium.launch_persistent_context(
                    user_data_dir=str(self.config.chatgpt_profile_dir),
                    headless=self.config.headless,
                    viewport={"width": 1400, "height": 900},
                )
                gemini_context = chromium.launch_persistent_context(
                    user_data_dir=str(self.config.gemini_profile_dir),
                    headless=self.config.headless,
                    viewport={"width": 1400, "height": 900},
                )
            except PlaywrightError as exc:
                playwright.stop()
                raise BrowserStartError("Unable to launch persistent Chromium contexts.") from exc
            chatgpt_page = self._get_or_open_page(chatgpt_context, self.config.chatgpt_url)
            gemini_page = self._get_or_open_page(gemini_context, self.config.gemini_url)

        self.bundle = BrowserBundle(
            playwright=playwright,
            chatgpt_context=chatgpt_context,
            gemini_context=gemini_context,
            chatgpt_page=chatgpt_page,
            gemini_page=gemini_page,
            mode=mode,
        )
        return self.bundle

    def stop(self) -> None:
        if not self.bundle:
            return
        if self.bundle.mode == "persistent":
            try:
                self.bundle.chatgpt_context.close()
            finally:
                if self.bundle.gemini_context is not self.bundle.chatgpt_context:
                    try:
                        self.bundle.gemini_context.close()
                    except Exception:
                        pass
                self.bundle.playwright.stop()
                self.bundle = None
                self._cdp_browser = None
        else:
            try:
                self.bundle.playwright.stop()
            finally:
                self.bundle = None
                self._cdp_browser = None

    @staticmethod
    def _get_or_open_page(
        context: BrowserContext,
        url: str,
        avoid_page: Page | None = None,
    ) -> Page:
        target_host = BrowserManager._host(url)
        page = BrowserManager._find_page_for_host(
            context=context,
            host=target_host,
            avoid_page=avoid_page,
        )
        if page is None:
            reusable = BrowserManager._find_blank_page(context, avoid_page=avoid_page)
            page = reusable if reusable is not None else context.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        return page

    @staticmethod
    def _host(url: str) -> str:
        return (urlparse(url).netloc or "").lower()

    @staticmethod
    def _find_blank_page(
        context: BrowserContext, avoid_page: Page | None = None
    ) -> Page | None:
        for page in context.pages:
            if avoid_page is not None and page is avoid_page:
                continue
            if page.url in {"about:blank", ""}:
                return page
        return None

    @staticmethod
    def _find_page_for_host(
        *,
        context: BrowserContext,
        host: str,
        avoid_page: Page | None = None,
    ) -> Page | None:
        for page in context.pages:
            if avoid_page is not None and page is avoid_page:
                continue
            page_host = BrowserManager._host(page.url)
            if not page_host or not host:
                continue
            if (
                page_host == host
                or page_host.endswith(f".{host}")
                or host.endswith(f".{page_host}")
            ):
                return page
        return None
