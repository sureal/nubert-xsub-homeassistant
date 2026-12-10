"""Draw the original subwoofer icon in brand/ (no third-party artwork).

Usage: python scripts/make_icon.py custom_components/nubert_xsub/brand
"""
import math
import sys
from PIL import Image, ImageDraw

S = 2048  # supersampling canvas
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

# Cabinet: rounded square, dark slate
pad = 96
d.rounded_rectangle([pad, pad, S - pad, S - pad], radius=360, fill=(38, 50, 64, 255))

# Driver: concentric rings
cx, cy = S // 2, S // 2 + 40
for r, col in [
    (720, (24, 31, 40, 255)),     # surround shadow
    (680, (72, 89, 108, 255)),    # surround
    (590, (30, 39, 50, 255)),     # cone edge
    (560, (52, 66, 82, 255)),     # cone
    (230, (30, 39, 50, 255)),     # dust cap edge
    (205, (3, 169, 244, 255)),    # dust cap accent (HA-like blue)
]:
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)
# cone highlight ring
for r in (330, 430, 510):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(66, 82, 100, 255), width=16)
# Mounting screws on the surround
for a in (45, 135, 225, 315):
    sx = cx + 640 * math.cos(math.radians(a))
    sy = cy + 640 * math.sin(math.radians(a))
    d.ellipse([sx - 34, sy - 34, sx + 34, sy + 34], fill=(150, 165, 180, 255))

# Wireless arcs at top right (signal), accent blue
ax, ay = S - pad - 250, pad + 330
for rr in (80, 150, 220):
    d.arc([ax - rr, ay - rr, ax + rr, ay + rr], start=200, end=340, fill=(3, 169, 244, 255), width=40)
d.ellipse([ax - 36, ay - 36, ax + 36, ay + 36], fill=(3, 169, 244, 255))

out = sys.argv[1]
img.resize((512, 512), Image.LANCZOS).save(f"{out}/icon@2x.png", optimize=True)
img.resize((256, 256), Image.LANCZOS).save(f"{out}/icon.png", optimize=True)
