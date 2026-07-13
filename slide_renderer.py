"""
Carousel renderer: 7 slides @ 1080x1350, blurred portrait + Claude palette.
Run with no args to render all; pass --only 1 (etc.) to render a single slide.
"""
from __future__ import annotations
import argparse
import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT_DIR = Path(__file__).parent / "carousel_output"
FONT_DIR = OUT_DIR / "_fonts"
PORTRAIT = OUT_DIR / "_portrait.jpg"

W, H = 1080, 1350
PAD = 60

CREAM = (240, 238, 230)        # #F0EEE6
HIGHLIGHT = (250, 249, 245)    # #FAF9F5
ORANGE = (201, 100, 66)        # #C96442
INK = (20, 20, 19)              # #141413


# ---------- font loading ----------

_FONT_CACHE: dict[tuple[str, int, int | None], ImageFont.FreeTypeFont] = {}

def font(family: str, size: int, weight: int | None = None) -> ImageFont.FreeTypeFont:
    """family in {serif, sans, mono}; weight only used for Inter (variable)."""
    key = (family, size, weight)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    if family == "serif":
        path = FONT_DIR / ("SourceSerif4-Semibold.ttf" if (weight or 400) >= 600 else "SourceSerif4-Regular.ttf")
        if not path.exists():
            path = Path("C:/Windows/Fonts/constan.ttf")  # Constantia fallback
        f = ImageFont.truetype(str(path), size=size)
    elif family == "sans":
        path = FONT_DIR / "Inter-Regular.ttf"
        if path.exists():
            f = ImageFont.truetype(str(path), size=size)
            try:
                f.set_variation_by_axes([weight or 400, 14.0])
            except Exception:
                pass
        else:
            f = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", size=size)
    elif family == "mono":
        path = FONT_DIR / ("JetBrainsMono-Bold.ttf" if (weight or 400) >= 600 else "JetBrainsMono-Regular.ttf")
        if not path.exists():
            path = Path("C:/Windows/Fonts/consola.ttf")
        f = ImageFont.truetype(str(path), size=size)
    else:
        raise ValueError(family)
    _FONT_CACHE[key] = f
    return f


# ---------- background recipe ----------

def build_background() -> Image.Image:
    src = Image.open(PORTRAIT).convert("RGB")
    # cover-fit to 1080x1350
    sw, sh = src.size
    scale = max(W / sw, H / sh)
    nw, nh = int(sw * scale), int(sh * scale)
    src = src.resize((nw, nh), Image.LANCZOS)
    left = (nw - W) // 2
    top = (nh - H) // 2
    src = src.crop((left, top, left + W, top + H))

    # 1) Gaussian blur radius 50
    bg = src.filter(ImageFilter.GaussianBlur(radius=50))

    # 2) Dark overlay #141413 @ 55%
    overlay = Image.new("RGBA", (W, H), INK + (int(255 * 0.55),))
    bg = bg.convert("RGBA")
    bg.alpha_composite(overlay)

    # 3) Warm corner vignette: orange ~10% in corners
    bg.alpha_composite(_corner_vignette(W, H, ORANGE, peak_alpha=int(255 * 0.10)))

    return bg.convert("RGB")


def _corner_vignette(w: int, h: int, color: tuple[int, int, int], peak_alpha: int) -> Image.Image:
    """Four soft radial blobs in corners; pure transparent in the center."""
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    radius = int(min(w, h) * 0.95)
    grad = Image.radial_gradient("L").resize((radius * 2, radius * 2), Image.LANCZOS)
    # invert so center bright, edges dark; we want bright corners → keep as-is and place corners
    # Actually radial_gradient: white at center, black at edges. We want orange at corner → use white-center
    # blob anchored at the corner (so its bright center sits in the corner).
    blob = Image.new("RGBA", grad.size, color + (0,))
    # alpha = grad scaled to peak_alpha
    alpha = grad.point(lambda v: int(v * peak_alpha / 255))
    blob.putalpha(alpha)
    # paste centered on each corner
    r = radius
    for cx, cy in [(0, 0), (w, 0), (0, h), (w, h)]:
        out.alpha_composite(blob, (cx - r, cy - r))
    # soften
    out = out.filter(ImageFilter.GaussianBlur(radius=80))
    return out


# ---------- text helpers ----------

def wrap(text: str, fnt: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        trial = (cur + " " + w).strip()
        if fnt.getlength(trial) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def draw_lines(draw: ImageDraw.ImageDraw, lines: list[str], fnt, fill, x: int, y: int, line_h: float, anchor: str = "la") -> int:
    asc, desc = fnt.getmetrics()
    line_step = int((asc + desc) * line_h)
    for i, line in enumerate(lines):
        draw.text((x, y + i * line_step), line, font=fnt, fill=fill, anchor=anchor)
    return y + len(lines) * line_step


def draw_centered_block(draw, text: str, fnt, fill, cx: int, top: int, max_w: int, line_h: float = 1.12) -> int:
    lines = wrap(text, fnt, max_w)
    asc, desc = fnt.getmetrics()
    line_step = int((asc + desc) * line_h)
    for i, line in enumerate(lines):
        draw.text((cx, top + i * line_step + asc // 2), line, font=fnt, fill=fill, anchor="mm")
    return top + len(lines) * line_step


def measure_block(text: str, fnt, max_w: int, line_h: float = 1.12) -> tuple[int, int]:
    lines = wrap(text, fnt, max_w)
    asc, desc = fnt.getmetrics()
    return len(lines), int((asc + desc) * line_h)


# ---------- numeral & prompt block ----------

def draw_numeral(draw, n: str):
    fnt = font("mono", 140, weight=700)
    draw.text((PAD, PAD - 20), n, font=fnt, fill=ORANGE, anchor="la")


def draw_prompt_block(img: Image.Image, draw, text: str, x: int, y: int, w: int, fnt, line_h: float = 1.35) -> int:
    inner_pad = 24
    lines = wrap(text, fnt, w - 2 * inner_pad)
    asc, desc = fnt.getmetrics()
    line_step = int((asc + desc) * line_h)
    block_h = len(lines) * line_step + 2 * inner_pad
    # 1px Claude-orange border, transparent fill
    draw.rectangle((x, y, x + w, y + block_h), outline=ORANGE, width=1)
    for i, line in enumerate(lines):
        draw.text((x + inner_pad, y + inner_pad + i * line_step), line, font=fnt, fill=CREAM, anchor="la")
    return y + block_h


# ---------- slide layouts ----------

def slide_01() -> Image.Image:
    img = build_background()
    d = ImageDraw.Draw(img, "RGBA")

    # Headline
    headline = "5 ways I use Claude that nobody on Algerian IG is talking about"
    h_fnt = font("serif", 84, weight=600)
    h_lines = wrap(headline, h_fnt, W - 2 * PAD - 20)
    asc, desc = h_fnt.getmetrics()
    h_step = int((asc + desc) * 1.08)
    h_block_h = len(h_lines) * h_step

    # Subline
    sub = "save this before your competitors find out"
    s_fnt = font("sans", 30, weight=400)
    s_asc, s_desc = s_fnt.getmetrics()
    s_h = s_asc + s_desc

    gap = 60
    total_h = h_block_h + gap + s_h
    top = (H - total_h) // 2

    # Headline lines (centered)
    for i, line in enumerate(h_lines):
        d.text((W // 2, top + i * h_step + asc // 2), line, font=h_fnt, fill=HIGHLIGHT, anchor="mm")

    # Subline (centered, slightly muted cream)
    sub_y = top + h_block_h + gap + s_asc // 2
    d.text((W // 2, sub_y), sub, font=s_fnt, fill=CREAM, anchor="mm")

    return img


def slide_numbered(num: str, title: str, body: str, prompt: str | None, footer: str) -> Image.Image:
    img = build_background()
    d = ImageDraw.Draw(img, "RGBA")

    draw_numeral(d, num)

    # Title
    t_fnt = font("serif", 72, weight=600)
    t_lines = wrap(title, t_fnt, W - 2 * PAD)
    t_asc, t_desc = t_fnt.getmetrics()
    t_step = int((t_asc + t_desc) * 1.05)

    # Body
    b_fnt = font("sans", 28, weight=400)
    b_lines = wrap(body, b_fnt, W - 2 * PAD)
    b_asc, b_desc = b_fnt.getmetrics()
    b_step = int((b_asc + b_desc) * 1.45)

    # Prompt
    if prompt:
        p_fnt = font("mono", 22, weight=400)
        p_lines = wrap(prompt, p_fnt, W - 2 * PAD - 48)
        p_asc, p_desc = p_fnt.getmetrics()
        p_step = int((p_asc + p_desc) * 1.35)
        prompt_h = len(p_lines) * p_step + 48
    else:
        prompt_h = 0

    # Footer
    f_fnt = font("sans", 26, weight=500)

    # Layout: numeral occupies ~PAD..PAD+140 at top.
    # Title starts after numeral baseline area, around y = 280
    y = 290
    # Title
    for i, line in enumerate(t_lines):
        d.text((PAD, y + i * t_step), line, font=t_fnt, fill=HIGHLIGHT, anchor="la")
    y += len(t_lines) * t_step + 36

    # Body
    for i, line in enumerate(b_lines):
        d.text((PAD, y + i * b_step), line, font=b_fnt, fill=CREAM, anchor="la")
    y += len(b_lines) * b_step + 32

    # Prompt block
    if prompt:
        y = draw_prompt_block(img, d, prompt, PAD, y, W - 2 * PAD, p_fnt) + 28

    # Footer near bottom safe area
    f_asc, f_desc = f_fnt.getmetrics()
    d.text((PAD, H - PAD - (f_asc + f_desc)), footer, font=f_fnt, fill=ORANGE, anchor="la")

    return img


def slide_07() -> Image.Image:
    img = build_background()
    d = ImageDraw.Draw(img, "RGBA")

    headline = "follow for more AI moves they don't teach you on YouTube"
    body = "save → try one this week → tell me which one cooked"
    handle = "@your_handle"

    h_fnt = font("serif", 78, weight=600)
    b_fnt = font("sans", 30, weight=400)
    f_fnt = font("mono", 22, weight=400)

    h_lines = wrap(headline, h_fnt, W - 2 * PAD - 20)
    h_asc, h_desc = h_fnt.getmetrics()
    h_step = int((h_asc + h_desc) * 1.08)
    h_block_h = len(h_lines) * h_step

    b_asc, b_desc = b_fnt.getmetrics()
    f_asc, f_desc = f_fnt.getmetrics()

    gap1, gap2 = 60, 80
    total_h = h_block_h + gap1 + (b_asc + b_desc) + gap2 + (f_asc + f_desc)
    top = (H - total_h) // 2

    for i, line in enumerate(h_lines):
        d.text((W // 2, top + i * h_step + h_asc // 2), line, font=h_fnt, fill=HIGHLIGHT, anchor="mm")

    by = top + h_block_h + gap1 + b_asc // 2
    d.text((W // 2, by), body, font=b_fnt, fill=CREAM, anchor="mm")

    fy = by + b_desc + gap2 + f_asc // 2
    d.text((W // 2, fy), handle, font=f_fnt, fill=ORANGE, anchor="mm")

    return img


# ---------- registry ----------

SLIDES: dict[int, callable] = {
    1: slide_01,
    2: lambda: slide_numbered(
        "01", "The UX Hitman",
        "Drop your whole Shopify store into Claude and ask it to roast it like a senior CRO consultant.",
        "act as a CRO expert auditing this store for conversion leaks. be brutal. rank issues by revenue impact.",
        "$500 audit. 4 minutes. Free.",
    ),
    3: lambda: slide_numbered(
        "02", "Debug Your Prompts WITH Claude",
        "Your AI agent hallucinating? Paste the prompt + the bad output back into Claude and ask why it failed.",
        "here's a prompt I wrote and the broken output it gave. diagnose what's making the model misbehave and rewrite it.",
        "prompt engineering therapy. works every time.",
    ),
    4: lambda: slide_numbered(
        "03", "YouTube Tutorial → n8n Blueprint",
        "Paste any YouTube transcript of a workflow tutorial. Claude maps it into n8n nodes for you.",
        "convert this tutorial into a node-by-node n8n workflow plan with trigger, modules, and credentials needed.",
        "2-hour video → 5-minute build plan.",
    ),
    5: lambda: slide_numbered(
        "04", "Reverse-Engineer Your Customer From DMs",
        "Upload screenshots of your last 20 client/customer DMs. Ask Claude to extract top objections, repeated phrases, decision triggers, price sensitivity.",
        None,
        "a real persona — not a marketing cosplay one.",
    ),
    6: lambda: slide_numbered(
        "05", "Stress-Test Freelance Contracts",
        "Before signing, paste the contract and tell Claude:",
        "play the role of a shady client trying to exploit loopholes in this contract. show me every clause they could weaponize against me.",
        "catch the trap before it costs you 3 months of unpaid work.",
    ),
    7: slide_07,
}


def render(n: int) -> Path:
    img = SLIDES[n]()
    assert img.size == (W, H), f"slide {n} dims {img.size}"
    out = OUT_DIR / f"slide_{n:02d}.png"
    img.save(out, "PNG", optimize=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", type=int, help="render single slide number 1-7")
    ap.add_argument("--range", type=str, help="e.g. 2-7")
    args = ap.parse_args()
    if args.only:
        nums = [args.only]
    elif args.range:
        a, b = map(int, args.range.split("-"))
        nums = list(range(a, b + 1))
    else:
        nums = list(range(1, 8))
    for n in nums:
        path = render(n)
        print(f"OK slide_{n:02d}.png -> {path}")


if __name__ == "__main__":
    main()
