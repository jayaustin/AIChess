from __future__ import annotations

from playwright.sync_api import Page

from .base import SelectorSet, WebModelAdapter


GEMINI_SELECTORS = SelectorSet(
    input_selectors=[
        "rich-textarea div.ql-editor",
        "textarea[aria-label*='Enter a prompt']",
        "div[contenteditable='true'][role='textbox']",
    ],
    send_selectors=[
        "button[aria-label*='Send message']",
        "button[aria-label='Send']",
        "button:has-text('Send')",
    ],
    response_selectors=[
        "message-content",
        ".model-response-text",
        "model-response .markdown",
    ],
)


class GeminiWebAdapter(WebModelAdapter):
    def __init__(self, page: Page) -> None:
        super().__init__(name="gemini", page=page, selectors=GEMINI_SELECTORS)
