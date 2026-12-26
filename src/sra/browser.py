"""Browser control. One real implementation (Playwright, Chromium) behind a small protocol."""

from __future__ import annotations

import contextlib
import pathlib
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

from sra.tree import Tree

_EXTRACT_JS = (pathlib.Path(__file__).parent / "extract.js").read_text(encoding="utf-8")


# Typing goes to whatever has the focus. A page that takes the focus back would get the text in
# another field, so such a field is given its value directly.
_CAN_HOLD_FOCUS = "el => { el.focus(); return document.activeElement === el; }"
_SET_VALUE = """(el, text) => {
  const own = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value");
  if (!own || !own.set || el.disabled || el.readOnly) return false;
  own.set.call(el, text);
  for (const kind of ["input", "change"]) el.dispatchEvent(new Event(kind, { bubbles: true }));
  return true;
}"""


# Where controls are on a picture of the whole page. What is not shown has no box.
_BOXES = """refs => refs.map(ref => {
  const el = document.querySelector(`[data-sra-ref="${CSS.escape(ref)}"]`);
  const r = el && el.getBoundingClientRect();
  return r && r.width && r.height ? [r.x + scrollX, r.y + scrollY, r.width, r.height] : null;
})"""
_SIZE = """() => [
  Math.max(document.documentElement.scrollWidth, innerWidth),
  Math.max(document.documentElement.scrollHeight, innerHeight)]"""
MAX_PICTURE_HEIGHT = 6000


@dataclass(frozen=True)
class Picture:
    """The page as it looks, and where some of its controls are on it, in pixels."""

    png: bytes
    width: int
    height: int
    boxes: dict[str, tuple[float, float, float, float]]


class BrowserError(RuntimeError):
    """An action the page refused, for example a control covered by a dialog."""


@contextlib.contextmanager
def _acting() -> Iterator[None]:
    from playwright.sync_api import Error

    try:
        yield
    except Error as exc:
        raise BrowserError(_reason(str(exc))) from exc


def _reason(error: str) -> str:
    """Playwright's error in words that help someone who cannot see the page."""
    if "intercepts pointer events" in error:
        return "something else on the page covers it"
    if "net::ERR_" in error:
        return "the page could not be loaded"
    if "element is not visible" in error:
        return "it is not shown on the page"
    if "has been closed" in error or "crashed" in error.lower():
        return "the browser is no longer running"
    if "Timeout" in error:
        return "the page did not respond in time"
    return error.splitlines()[0]


def to_url(target: str) -> str:
    """Turn a path on disk into a file:// URL; leave URLs alone."""
    if "://" in target:
        return target
    return pathlib.Path(target).resolve().as_uri()


class Browser(Protocol):
    def goto(self, url: str) -> None: ...
    def read(self) -> Tree: ...
    def click(self, ref: str) -> None: ...
    def fill(self, ref: str, text: str) -> None: ...
    def check(self, ref: str, checked: bool = True) -> None: ...
    def select(self, ref: str, option: str) -> None: ...
    def press(self, ref: str, key: str) -> None: ...
    def url(self) -> str: ...
    def text(self) -> str: ...
    def close(self) -> None: ...


class PlaywrightBrowser:
    """Headless Chromium through Playwright's sync API.

    ``repair`` turns unmarked clickable elements into buttons and guesses missing names.
    """

    def __init__(self, headless: bool = True, repair: bool = True, width: int = 1280) -> None:
        from playwright.sync_api import sync_playwright

        self.repair = repair

        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=headless)
        self._page = self._browser.new_page(viewport={"width": width, "height": 720})
        self._page.set_default_timeout(5000)

    def _locator(self, ref: str):
        return self._page.locator(f'[data-sra-ref="{ref}"]').first

    def version(self) -> str:
        return self._browser.version

    def goto(self, url: str) -> None:
        from playwright.sync_api import Error

        with _acting():
            try:
                self._page.goto(to_url(url))
            except Error as exc:
                # The browser's own error page for the last address can still be on its way.
                if "interrupted by another navigation" not in str(exc):
                    raise
                self._page.wait_for_load_state()
                self._page.goto(to_url(url))
            self._page.wait_for_load_state()

    def read(self) -> Tree:
        with _acting():
            self._page.wait_for_load_state()
            data = self._page.evaluate(_EXTRACT_JS, self.repair)
        return Tree.from_dict(data)

    def click(self, ref: str) -> None:
        with _acting():
            self._locator(ref).click()
        self._settle()

    def fill(self, ref: str, text: str) -> None:
        with _acting():
            field = self._locator(ref)
            if field.evaluate(_CAN_HOLD_FOCUS):
                field.fill(text)
            elif not field.evaluate(_SET_VALUE, text):
                raise BrowserError("the page does not let this field be typed into")

    def check(self, ref: str, checked: bool = True) -> None:
        with _acting():
            self._locator(ref).set_checked(checked)

    def select(self, ref: str, option: str) -> None:
        with _acting():
            self._locator(ref).select_option(label=option)

    def press(self, ref: str, key: str) -> None:
        with _acting():
            self._locator(ref).press(key)
        self._settle()

    def url(self) -> str:
        return self._page.url

    def text(self) -> str:
        return self._page.inner_text("body")

    def picture(self, refs: list[str]) -> Picture:
        """The whole page as an image. It looks and does not touch: no scroll, focus or click."""
        with _acting():
            width, height = self._page.evaluate(_SIZE)
            height = min(height, MAX_PICTURE_HEIGHT)
            clip = {"x": 0, "y": 0, "width": width, "height": height}
            png = self._page.screenshot(full_page=True, clip=clip)
            found = self._page.evaluate(_BOXES, refs)
        boxes = {r: tuple(b) for r, b in zip(refs, found, strict=True) if b and b[1] < height}
        return Picture(png, width, height, boxes)

    def _settle(self) -> None:
        # A click that opens nothing is fine.
        with contextlib.suppress(Exception):
            self._page.wait_for_load_state("load", timeout=3000)

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self._page.close()
        self._browser.close()
        self._pw.stop()

    def __enter__(self) -> PlaywrightBrowser:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
