"""
Render slide_NN.html files to slide_NN.png at 1080x1350 using Playwright + chromium.

Usage:
  python render.py            # all slides found in carousel_output/html
  python render.py --only 1   # render only slide 1
  python render.py --range 2-7
"""
from __future__ import annotations
import argparse
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
from PIL import Image

ROOT = Path(__file__).parent
HTML_DIR = ROOT / "carousel_output" / "html"
OUT_DIR = ROOT / "carousel_output"

W, H = 1080, 1350
SCALE = 2  # deviceScaleFactor for crisp rendering


def render_one(page, n: int) -> Path:
    html_path = HTML_DIR / f"slide_{n:02d}.html"
    if not html_path.exists():
        raise FileNotFoundError(html_path)
    file_url = "file:///" + str(html_path.resolve()).replace("\\", "/")
    page.goto(file_url, wait_until="load")
    # Give web fonts a beat to resolve
    page.evaluate("() => document.fonts && document.fonts.ready")
    page.wait_for_timeout(250)
    raw = OUT_DIR / f"_raw_slide_{n:02d}.png"
    page.screenshot(path=str(raw), full_page=False, omit_background=False, clip={"x": 0, "y": 0, "width": W, "height": H})
    # Downscale 2x → 1x for exact 1080x1350 PNG
    img = Image.open(raw).convert("RGB")
    if img.size != (W, H):
        img = img.resize((W, H), Image.LANCZOS)
    out = OUT_DIR / f"slide_{n:02d}.png"
    img.save(out, "PNG", optimize=True)
    raw.unlink(missing_ok=True)
    return out


def render(nums: list[int]):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(
            viewport={"width": W, "height": H},
            device_scale_factor=SCALE,
        )
        page = ctx.new_page()
        for n in nums:
            out = render_one(page, n)
            print(f"OK slide_{n:02d}.png -> {out}")
        browser.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", type=int)
    ap.add_argument("--range", type=str)
    args = ap.parse_args()
    if args.only:
        nums = [args.only]
    elif args.range:
        a, b = map(int, args.range.split("-"))
        nums = list(range(a, b + 1))
    else:
        nums = sorted(int(p.stem.split("_")[1]) for p in HTML_DIR.glob("slide_*.html"))
    render(nums)


if __name__ == "__main__":
    main()
