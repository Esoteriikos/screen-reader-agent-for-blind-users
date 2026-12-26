"""Record the README's animation: one task on the page, from its goal to the second yes.

    uv run --with pillow python scripts/record_ui.py

The task runs for real, with answers by rules. The task's script plays the user, and
this file presses its button from the keyboard. Writes the animation, which plays once,
and a still of the moment before the second yes for readers who prefer no motion.
"""

from __future__ import annotations

import io
import pathlib
import threading

from PIL import Image

from sra.browser import PlaywrightBrowser
from sra.summarise import RuleSummariser
from sra.ui.server import Server
from sra.ui.session import FIRST_TASK, Session

ROOT = pathlib.Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
# Captions on the page after each press, and how long to hold the picture, in milliseconds.
STEPS = [(1, 3000), (3, 4000), (5, 3500), (7, 4500), (10, 6000)]
STILL = 7


def main() -> None:
    session = Session(ROOT / "fixtures", RuleSummariser(), "rules")
    server = Server(session)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    frames: list[Image.Image] = []
    with PlaywrightBrowser() as viewer:
        page = viewer._page
        page.emulate_media(reduced_motion="reduce", color_scheme="light")
        page.goto(f"{server.address}#task={FIRST_TASK}")
        for count, _ in STEPS:
            if count > 1:
                page.locator("#step").press("Enter")
            page.locator("#captions li").nth(count - 1).wait_for()
            page.wait_for_timeout(300)
            shot = page.screenshot()
            if count == STILL:
                (DOCS / "ui-second-yes.png").write_bytes(shot)
            frames.append(Image.open(io.BytesIO(shot)).convert("RGB"))
    server.shutdown()
    server.server_close()
    small = [f.quantize(128, dither=Image.Dither.NONE) for f in frames]
    out = DOCS / "ui-delete-one-message.gif"
    small[0].save(out, save_all=True, append_images=small[1:], duration=[ms for _, ms in STEPS])
    print(f"{out.name}: {len(small)} pictures, {out.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
