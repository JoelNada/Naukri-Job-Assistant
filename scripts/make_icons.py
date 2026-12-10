"""Recreates app_icon.png and app_icon.ico from assets/logo.svg. Needs Pillow: pip install pillow"""

import io
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.browser import find_local_browser_executable  # noqa: E402

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def main() -> None:
    svg = (ROOT / "assets" / "logo.svg").read_text(encoding="utf-8")
    images = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=find_local_browser_executable(), headless=True)
        page = browser.new_page()
        # Draw every size from the vector, so small icons stay sharp.
        for size in (*SIZES, 512):
            page.set_viewport_size({"width": size, "height": size})
            page.set_content(f"<style>body{{margin:0}}svg{{display:block;width:{size}px}}</style>{svg}")
            images[size] = Image.open(io.BytesIO(page.screenshot(omit_background=True))).convert("RGBA")
        browser.close()
    images[512].save(ROOT / "assets" / "app_icon.png")
    images[256].save(
        ROOT / "assets" / "app_icon.ico", sizes=[(s, s) for s in SIZES], append_images=[images[s] for s in SIZES if s != 256]
    )


if __name__ == "__main__":
    main()
