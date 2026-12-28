"""Builds the program's icon from assets/logo/saturn.png.

The logo is white on black, so its brightness is the mark's transparency: the
mark is laid in white on a rounded black tile. Up to 24 pixels the fine gaps of
the drawing close up, and the heavier mark from the icon palette is used.

Inside the window there is no tile: logo_dark.png is the mark alone in white on
transparency for the dark theme, logo_light.png the same in dark ink.

    python tools/make_app_icon.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

from make_icons import LIGHT_INK, render

ROOT = Path(__file__).resolve().parents[1]
LOGO = ROOT / "assets" / "logo" / "saturn.png"
OUT = ROOT / "src" / "mas" / "ui" / "icons" / "app"
SIZES = (256, 128, 64, 48, 40, 32, 24, 20, 16)   # the largest first: Pillow takes it for the base
SMALL = 24
TILE = (11, 12, 14, 255)


def tile(size: int, radius: float) -> Image.Image:
    """The rounded square, drawn large and reduced so its corners are smooth."""
    big = Image.new("L", (size * 8, size * 8), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, size * 8 - 1, size * 8 - 1),
                                          radius=size * 8 * radius, fill=255)
    out = Image.new("RGBA", (size, size), TILE)
    out.putalpha(big.resize((size, size), Image.LANCZOS))
    return out


def large(size: int) -> Image.Image:
    with Image.open(LOGO) as src:
        ink = src.convert("L").resize((size, size), Image.LANCZOS)
    mark = Image.new("RGBA", (size, size), (255, 255, 255, 255))
    mark.putalpha(ink)
    out = tile(size, .225)
    out.alpha_composite(mark)
    return out


def small(size: int) -> Image.Image:
    out = tile(size, .2)
    side = size - 2
    glyph = render(["mark-saturn"], 64)["mark-saturn"].resize((side, side), Image.LANCZOS)
    out.alpha_composite(glyph, (1, 1))
    return out


def bare(ink: tuple) -> Image.Image:
    """The mark alone, cut close to its edges. Only the transparency is scaled,
    the colour is flat: no grey fringe of the old background is left."""
    with Image.open(LOGO) as src:
        alpha = src.convert("L")
    left, top, right, bottom = alpha.getbbox()
    side = max(right - left, bottom - top) + 16
    x, y = (left + right - side) // 2, (top + bottom - side) // 2
    out = Image.new("RGBA", (512, 512), (*ink[:3], 255))
    out.putalpha(alpha.crop((x, y, x + side, y + side)).resize((512, 512), Image.LANCZOS))
    return out


def main() -> None:
    frames = [small(s) if s <= SMALL else large(s) for s in SIZES]
    frames[0].save(OUT / "icon.ico", format="ICO", sizes=[f.size for f in frames],
                   append_images=frames[1:])
    large(512).save(OUT / "icon_512.png", optimize=True)
    bare((255, 255, 255)).save(OUT / "logo_dark.png", optimize=True)
    bare(LIGHT_INK).save(OUT / "logo_light.png", optimize=True)
    print(f"icon.ico: {len(frames)} sizes, icon_512.png, logo_dark.png, logo_light.png")


if __name__ == "__main__":
    main()
