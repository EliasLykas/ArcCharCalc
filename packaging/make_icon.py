"""Draw the app icon: one lightning bolt in the centre of a dark blue rounded square. Simple shapes, so it stays
readable down to 16 px. Called by build.ps1.  Usage: uv run python packaging/make_icon.py <out.ico>   (Pillow comes with matplotlib)"""
import sys

from PIL import Image, ImageDraw

S = 1024  # drawn large, then scaled down by Pillow for each icon size: smooth edges
BOLT = [(0.46, 0.08), (0.70, 0.08), (0.56, 0.40), (0.74, 0.40), (0.36, 0.92), (0.46, 0.52), (0.28, 0.52)]  # x, y as parts of S

img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
draw = ImageDraw.Draw(img)
draw.rounded_rectangle((0, 0, S - 1, S - 1), radius=int(0.2 * S), fill=(12, 42, 74))
k = 0.82  # bolt size: some free space around it
draw.polygon([((0.5 + k * (x - 0.51)) * S, (0.5 + k * (y - 0.5)) * S) for x, y in BOLT], fill=(92, 225, 255))  # 0.51, 0.5 = bolt centre
img.save(sys.argv[1], sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
