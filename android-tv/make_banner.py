"""Draws the Android TV launcher banner (320x180 dp -> 640x360 px at xhdpi).

Run from the repository root:  python android-tv/make_banner.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 640, 360
OUT = Path(__file__).parent / "app/src/main/res/drawable-xhdpi/banner.png"


def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    for name in (["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"] if bold else ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"]):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def foot(d: ImageDraw.ImageDraw, cx: int, top: int, color: str, lit: str) -> None:
    w, h = 64, 190
    # sole: toe ellipse + heel ellipse joined by the arch
    d.ellipse([cx - w // 2, top, cx + w // 2, top + h * 0.55], fill=color)
    d.ellipse([cx - w * 0.38, top + h * 0.55, cx + w * 0.38, top + h], fill=color)
    d.rectangle([cx - w * 0.36, top + h * 0.35, cx + w * 0.36, top + h * 0.8], fill=color)
    if lit == "toe":
        d.ellipse([cx - w // 2 + 6, top + 6, cx + w // 2 - 6, top + h * 0.33], fill="#ffd250")
    else:
        d.ellipse([cx - w * 0.38 + 6, top + h * 0.7, cx + w * 0.38 - 6, top + h - 6], fill="#ffd250")


img = Image.new("RGB", (W, H))
px = img.load()
for y in range(H):
    t = y / H
    c = tuple(int(a + (b - a) * t) for a, b in zip((0x1c, 0x1a, 0x2e), (0x2e, 0x22, 0x42)))
    for x in range(W):
        px[x, y] = c
glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
ImageDraw.Draw(glow).ellipse([40, 60, 300, 330], fill=(255, 210, 80, 40))
img.paste(glow.filter(ImageFilter.GaussianBlur(40)), (0, 0), glow.filter(ImageFilter.GaussianBlur(40)))
d = ImageDraw.Draw(img)
foot(d, 110, 110, "#40baff", "heel")
foot(d, 200, 60, "#ff8a3d", "toe")
d.text((290, 120), "Tap", font=font(84), fill="#f0f0f5")
d.text((290, 205), "Dance", font=font(84), fill="#ffd250")
d.text((296, 312), "step · shuffle · ball change", font=font(22, bold=False), fill="#9696aa")
OUT.parent.mkdir(parents=True, exist_ok=True)
img.save(OUT, optimize=True)
print(OUT, img.size)
