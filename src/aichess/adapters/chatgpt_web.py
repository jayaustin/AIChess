from __future__ import annotations

from playwright.sync_api import Page

from .base import SelectorSet, WebModelAdapter


CHATGPT_SELECTORS = SelectorSet(
    input_selectors=[
        "textarea#prompt-textarea",
        "div#prompt-textarea",
        "div#prompt-textarea[contenteditable='true']",
        "[id='prompt-textarea'][contenteditable='true']",
        "textarea[placeholder*='Message']",
        "div[contenteditable='true'][data-testid='composer-rich-text-input']",
    ],
    send_selectors=[
        "button[data-testid='send-button']",
        "button[data-testid='fruitjuice-send-button']",
        "button[aria-label*='Send']",
        "button:has-text('Send')",
    ],
    response_selectors=[
        "[data-message-author-role='assistant']",
        "article .markdown",
        "div.markdown.prose",
    ],
)


class ChatGPTWebAdapter(WebModelAdapter):
    def __init__(self, page: Page) -> None:
        super().__init__(name="chatgpt", page=page, selectors=CHATGPT_SELECTORS)
