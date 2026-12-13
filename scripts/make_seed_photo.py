"""Generate frontend/seed/sample-gps.jpg: a 4000x3000 photo-like image carrying GPS + camera EXIF.

    python scripts/make_seed_photo.py

The picture is synthetic (a dusk skyline); the metadata is what the demo is about: a real phone photo
embeds the exact location, camera model and capture time, and PixelPipe strips all of it.
The GPS point is a public landmark (Marina Bay, Singapore), not a private place.
"""

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

W, H = 4000, 3000
OUT = Path(__file__).resolve().parent.parent / "frontend" / "seed" / "sample-gps.jpg"

random.seed(11)
img = Image.new("RGB", (W, H))
d = ImageDraw.Draw(img)
for y in range(H):  # dusk gradient
    t = y / H
    d.line([(0, y), (W, y)], fill=(int(30 + 200 * t ** 1.6), int(40 + 110 * t ** 1.3), int(90 + 80 * (1 - t))))
sea_top = int(H * 0.68)
for y in range(sea_top, H):  # water
    t = (y - sea_top) / (H - sea_top)
    d.line([(0, y), (W, y)], fill=(int(20 + 30 * t), int(40 + 40 * t), int(80 + 50 * t)))
x = 0
while x < W:  # skyline silhouettes
    w = random.randrange(90, 260)
    h = random.randrange(250, 1100)
    d.rectangle((x, sea_top - h, x + w, sea_top), fill=(12 + random.randrange(14), 16, 34 + random.randrange(20)))
    for wy in range(sea_top - h + 30, sea_top - 20, 46):  # lit windows
        for wx in range(x + 14, x + w - 14, 34):
            if random.random() < 0.45:
                d.rectangle((wx, wy, wx + 14, wy + 22), fill=(255, 214 + random.randrange(30), 120))
    x += w + random.randrange(4, 30)
for _ in range(260):  # reflections on the water
    rx, ry = random.randrange(W), random.randrange(sea_top + 20, H)
    d.line([(rx, ry), (rx + random.randrange(40, 220), ry)], fill=(255, 220, 140), width=2)

img = img.filter(ImageFilter.GaussianBlur(2.2))
noise = Image.effect_noise((W, H), 30).convert("RGB")  # sensor-like grain keeps the file realistically large
img = Image.blend(img, noise, 0.16)

exif = Image.Exif()
exif[0x010F] = "Apple"
exif[0x0110] = "iPhone 15 Pro"
exif[0x0112] = 1
exif[0x0132] = "2026:12:13 18:41:07"
exif[0x8769] = {0x9003: "2026:12:13 18:41:07", 0x9004: "2026:12:13 18:41:07"}
exif[0x8825] = {1: "N", 2: (1.0, 17.0, 6.0), 3: "E", 4: (103.0, 51.0, 36.0)}  # Marina Bay
OUT.parent.mkdir(parents=True, exist_ok=True)
img.save(OUT, format="JPEG", quality=90, exif=exif)

check = Image.open(OUT)
print(f"wrote {OUT} {check.size} {OUT.stat().st_size / 1e6:.2f} MB; "
      f"camera={check.getexif().get(0x0110)!r} gps={dict(check.getexif().get_ifd(0x8825))}")
