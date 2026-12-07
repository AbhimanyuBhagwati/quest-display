"""Neutral desktop pictures for the screens in the shots: a dark-mode desktop drawn from scratch, with no real
text, apps or logos. Text is "greeked" (rounded bars), icons are plain gradient tiles.

    blender -b --factory-startup -P desktop.py        → build/desktop/{main,left,right}.png (2560 × 1600)

Three layouts: main (code editor and a preview), left (a document and a photo), right (a dashboard and a
terminal). Drawn in sRGB like a real UI, saved as 16-bit PNG so the gradients don't band.
"""
import math
import os
import sys

import numpy as np
import OpenImageIO as oiio

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shots  # noqa: E402

W, H = 2560, 1600
OUT = os.path.join(shots.BUILD, "desktop")


def hexrgb(value):
    value = value.lstrip("#")
    return np.array([int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)], np.float32)


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.img = np.zeros((h, w, 3), np.float32)
        self.yy, self.xx = np.mgrid[0:h, 0:w].astype(np.float32) + 0.5

    def _region(self, x0, y0, x1, y1, pad=2):
        x0, y0 = max(0, int(math.floor(x0)) - pad), max(0, int(math.floor(y0)) - pad)
        x1, y1 = min(self.w, int(math.ceil(x1)) + pad), min(self.h, int(math.ceil(y1)) + pad)
        return slice(y0, y1), slice(x0, x1)

    def blend(self, sl, coverage, colour, alpha=1.0):
        a = np.clip(coverage, 0, 1)[..., None] * alpha
        colour = np.asarray(colour, np.float32)
        if colour.ndim == 1:
            colour = colour[None, None, :]
        self.img[sl] = self.img[sl] * (1 - a) + colour * a

    def rrect_sdf(self, sl, x, y, w, h, r):
        px, py = self.xx[sl] - (x + w / 2), self.yy[sl] - (y + h / 2)
        qx, qy = np.abs(px) - (w / 2 - r), np.abs(py) - (h / 2 - r)
        outside = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0))
        return outside + np.minimum(np.maximum(qx, qy), 0) - r

    def rect(self, x, y, w, h, colour, r=0.0, alpha=1.0):
        sl = self._region(x, y, x + w, y + h)
        d = self.rrect_sdf(sl, x, y, w, h, min(r, w / 2, h / 2))
        self.blend(sl, 0.5 - d, colour, alpha)

    def gradient_rect(self, x, y, w, h, top, bottom, r=0.0, alpha=1.0, horizontal=False):
        sl = self._region(x, y, x + w, y + h)
        d = self.rrect_sdf(sl, x, y, w, h, min(r, w / 2, h / 2))
        t = ((self.xx[sl] - x) / w if horizontal else (self.yy[sl] - y) / h).clip(0, 1)[..., None]
        colour = np.asarray(top) * (1 - t) + np.asarray(bottom) * t
        self.blend(sl, 0.5 - d, colour, alpha)

    def shadow(self, x, y, w, h, r, blur=40, alpha=0.55, dy=18):
        sl = self._region(x - blur, y - blur + dy, x + w + blur, y + h + blur + dy)
        d = self.rrect_sdf(sl, x, y + dy, w, h, r)
        self.blend(sl, np.clip(1 - d / blur, 0, 1) ** 2.2, (0, 0, 0), alpha)

    def circle(self, cx, cy, radius, colour, alpha=1.0):
        sl = self._region(cx - radius, cy - radius, cx + radius, cy + radius)
        d = np.hypot(self.xx[sl] - cx, self.yy[sl] - cy) - radius
        self.blend(sl, 0.5 - d, colour, alpha)

    def ring(self, cx, cy, radius, width, colour, start=0.0, sweep=2 * math.pi, alpha=1.0):
        sl = self._region(cx - radius - width, cy - radius - width, cx + radius + width, cy + radius + width)
        dx, dy = self.xx[sl] - cx, self.yy[sl] - cy
        d = np.abs(np.hypot(dx, dy) - radius) - width / 2
        angle = (np.arctan2(dy, dx) - start) % (2 * math.pi)
        self.blend(sl, (0.5 - d) * (angle <= sweep), colour, alpha)

    def polyline(self, points, width, colour, alpha=1.0):
        for (ax, ay), (bx, by) in zip(points[:-1], points[1:]):
            sl = self._region(min(ax, bx) - width, min(ay, by) - width, max(ax, bx) + width, max(ay, by) + width)
            px, py = self.xx[sl] - ax, self.yy[sl] - ay
            ex, ey = bx - ax, by - ay
            t = np.clip((px * ex + py * ey) / max(ex * ex + ey * ey, 1e-6), 0, 1)
            d = np.hypot(px - ex * t, py - ey * t) - width / 2
            self.blend(sl, 0.5 - d, colour, alpha)

    def area_under(self, points, base_y, colour, alpha=0.25):
        xs = np.array([p[0] for p in points])
        ys = np.array([p[1] for p in points])
        sl = self._region(xs.min(), ys.min(), xs.max(), base_y)
        line = np.interp(self.xx[sl], xs, ys)
        inside = (self.yy[sl] >= line) & (self.xx[sl] >= xs.min()) & (self.xx[sl] <= xs.max())
        fade = np.clip(1 - (self.yy[sl] - line) / max(base_y - ys.min(), 1), 0, 1)
        self.blend(sl, inside * fade, colour, alpha)


def wallpaper(c, rng, palette):
    """Soft glowing colour fields on deep navy, with a sweeping ribbon of light."""
    x, y = c.xx / c.w, c.yy / c.h
    img = np.zeros_like(c.img) + hexrgb("0b0e1a")
    for cx, cy, radius, colour, strength in palette:
        d2 = ((x - cx) * 1.6) ** 2 + (y - cy) ** 2
        img += hexrgb(colour) * strength * np.exp(-d2 / (radius * radius))[..., None]
    # a ribbon: a soft band along a sine curve
    curve = 0.62 + 0.12 * np.sin(x * 3.1 + 0.8) - 0.25 * x
    band = np.exp(-((y - curve) / 0.035) ** 2) * (0.35 + 0.65 * x)
    img += hexrgb("9fb6ff") * 0.22 * band[..., None]
    img += hexrgb("ffd2a8") * 0.08 * np.exp(-((y - curve - 0.05) / 0.08) ** 2)[..., None]
    c.img[:] = np.clip(img, 0, 1)


def greek(c, x, y, width, height, colour, rng, alpha=1.0, words=True):
    """A line of greeked text: rounded word bars filling `width`."""
    if not words:
        c.rect(x, y, width, height, colour, height / 2, alpha)
        return
    pos = x
    while pos < x + width - height:
        w = min(rng.uniform(2.5, 9) * height, x + width - pos)
        if w > height:
            c.rect(pos, y, w, height, colour, height / 2, alpha)
        pos += w + height * 0.8


def window(c, x, y, w, h, title_rng, bg="1c1f27", bar="262a33", radius=22):
    c.shadow(x, y, w, h, radius)
    c.rect(x, y, w, h, hexrgb(bar), radius)
    c.rect(x, y + 52, w, h - 52, hexrgb(bg), radius)
    c.rect(x, y + 52, w, 30, hexrgb(bg))          # square the top of the body under the title bar
    c.rect(x + 0.5, y + 0.5, w - 1, h - 1, hexrgb("ffffff"), radius, alpha=0.0)
    for k in range(3):                             # neutral window buttons
        c.circle(x + 28 + k * 26, y + 26, 8, hexrgb("5a5f6b"))
    greek(c, x + w / 2 - 90, y + 20, 180, 12, hexrgb("8d93a0"), title_rng, words=False)
    return x, y + 52, w, h - 52


def menu_bar(c, rng):
    c.rect(0, 0, c.w, 40, hexrgb("0a0c12"), alpha=0.55)
    c.circle(34, 20, 9, hexrgb("e8ebf2"))
    pos = 70
    for k, length in enumerate((70, 52, 48, 64, 58, 46)):
        c.rect(pos, 14, length, 12, hexrgb("e8ebf2" if k == 0 else "c4c9d4"), 6)
        pos += length + 30
    for k, length in enumerate((24, 24, 24, 110)):
        c.rect(c.w - 420 + k * 70 + (0 if k < 3 else 0), 14, length, 12, hexrgb("c4c9d4"), 6)


def dock(c, rng, colours):
    n = len(colours)
    size, gap = 76, 18
    width = n * size + (n + 1) * gap
    x0, y0 = (c.w - width) / 2, c.h - size - 2 * gap - 14
    c.shadow(x0, y0, width, size + 2 * gap, 30, blur=30, alpha=0.4, dy=8)
    c.rect(x0, y0, width, size + 2 * gap, hexrgb("2a2f3d"), 30, alpha=0.55)
    c.rect(x0, y0, width, size + 2 * gap, hexrgb("ffffff"), 30, alpha=0.04)
    for k, (a, b) in enumerate(colours):
        x = x0 + gap + k * (size + gap)
        c.gradient_rect(x, y0 + gap, size, size, hexrgb(a), hexrgb(b), 18)
        # a simple geometric glyph so the tiles read as icons, not swatches
        glyph = k % 4
        cx, cy = x + size / 2, y0 + gap + size / 2
        if glyph == 0:
            c.circle(cx, cy, 16, hexrgb("ffffff"), 0.85)
        elif glyph == 1:
            c.rect(cx - 18, cy - 14, 36, 28, hexrgb("ffffff"), 6, 0.85)
        elif glyph == 2:
            c.ring(cx, cy, 15, 6, hexrgb("ffffff"), alpha=0.85)
        else:
            c.rect(cx - 20, cy - 4, 40, 8, hexrgb("ffffff"), 4, 0.85)
            c.rect(cx - 4, cy - 20, 8, 40, hexrgb("ffffff"), 4, 0.85)


SYNTAX = ["c678dd", "61afef", "e5c07b", "98c379", "e06c75", "56b6c2", "abb2bf", "abb2bf", "abb2bf"]


def code(c, x, y, w, h, rng, lines=None, size=13, pitch=30):
    c.rect(x, y, 64, h, hexrgb("181a20"))
    indent = 0
    row = 0
    while y + 24 + row * pitch < y + h - 20 and (lines is None or row < lines):
        ly = y + 24 + row * pitch
        greek(c, x + 18, ly, 26, size - 2, hexrgb("4b5160"), rng, words=False)
        if rng.random() < 0.12:
            row += 1
            indent = max(0, indent - 1)
            continue
        if rng.random() < 0.25:
            indent = min(4, indent + rng.choice((-1, 1)))
            indent = max(indent, 0)
        pos = x + 90 + indent * 44
        for _ in range(rng.integers(1, 5)):
            length = rng.uniform(40, 200)
            if pos + length > x + w - 40:
                break
            c.rect(pos, ly, length, size, hexrgb(rng.choice(SYNTAX)), size / 2)
            pos += length + 14
        row += 1


def photo(c, x, y, w, h, rng, hue="dusk"):
    """A synthetic landscape: a sky gradient, a low sun, layered ridges and their reflection in a lake."""
    sl = c._region(x, y, x + w, y + h, pad=0)
    u = (c.xx[sl] - x) / w
    v = (c.yy[sl] - y) / h
    sky_top, sky_low, sun_col = ((hexrgb("1d2350"), hexrgb("f0915a"), hexrgb("ffe2b0")) if hue == "dusk"
                                 else (hexrgb("0f2a44"), hexrgb("7fb7d6"), hexrgb("fff4d6")))
    img = sky_top * (1 - v[..., None]) + sky_low * v[..., None]
    sun = np.exp(-(((u - 0.62) * w / h) ** 2 + (v - 0.55) ** 2) / 0.006)
    img = img + sun_col * sun[..., None] * 0.9
    for k, (base, amp, freq, colour) in enumerate(((0.58, 0.06, 7.0, "3a2c4a"), (0.63, 0.05, 11.0, "2a2238"),
                                                   (0.68, 0.04, 17.0, "1a1626"))):
        ridge = base + amp * (np.sin(u * freq + k * 1.7) * 0.6 + np.sin(u * freq * 2.3 + k) * 0.4)
        mask = (v > ridge) & (v < 0.72)
        img = np.where(mask[..., None], hexrgb(colour), img)
    lake = v >= 0.72
    mirror = np.clip(2 * 0.72 - v, 0, 1)
    reflection = sky_top * (1 - mirror[..., None]) + sky_low * mirror[..., None]
    reflection = reflection * 0.55 + sun_col * 0.3 * np.exp(-((u - 0.62) * w / h / 0.04) ** 2)[..., None] * (
        0.5 + 0.5 * np.sin(v * 300))[..., None] * 0.6
    img = np.where(lake[..., None], reflection, img)
    c.img[sl] = np.clip(img, 0, 1)


def chart(c, x, y, w, h, rng, colour, kind="line"):
    c.rect(x, y, w, h, hexrgb("232733"), 16)
    greek(c, x + 24, y + 22, 120, 12, hexrgb("8d93a0"), rng, words=False)
    c.rect(x + 24, y + 48, rng.uniform(80, 150), 26, hexrgb("e8ebf2"), 8)
    gx, gy, gw, gh = x + 24, y + 96, w - 48, h - 120
    for k in range(4):
        c.rect(gx, gy + gh * k / 3, gw, 2, hexrgb("343947"))
    if kind == "line":
        n = 24
        values = np.cumsum(rng.normal(0.4, 1.0, n))
        values = (values - values.min()) / (values.max() - values.min() + 1e-6)
        pts = [(gx + gw * i / (n - 1), gy + gh * (1 - 0.1 - 0.8 * values[i])) for i in range(n)]
        c.area_under(pts, gy + gh, hexrgb(colour), 0.35)
        c.polyline(pts, 5, hexrgb(colour))
    elif kind == "bars":
        n = 12
        for i in range(n):
            value = 0.25 + 0.7 * rng.random()
            bw = gw / n * 0.6
            c.rect(gx + gw * i / n + bw * 0.3, gy + gh * (1 - value), bw, gh * value, hexrgb(colour), 6)
    else:  # donut
        cx, cy, radius = x + w / 2, gy + gh / 2, min(gw, gh) / 2 - 12
        start = -math.pi / 2
        for share, col in ((0.42, colour), (0.27, "61afef"), (0.18, "e5c07b"), (0.13, "56b6c2")):
            c.ring(cx, cy, radius, 26, hexrgb(col), start, share * 2 * math.pi - 0.04)
            start += share * 2 * math.pi


def terminal(c, x, y, w, h, rng):
    for row in range(int((h - 40) / 30)):
        ly = y + 22 + row * 30
        if row % 4 == 0:
            c.rect(x + 22, ly, 18, 13, hexrgb("98c379"), 6)
            greek(c, x + 52, ly, rng.uniform(200, 520), 13, hexrgb("e8ebf2"), rng)
        else:
            greek(c, x + 22, ly, rng.uniform(150, w - 80), 13, hexrgb("7f8696"), rng)


DOCK = [("5b8cff", "3a5bd9"), ("ff8a5b", "e0503a"), ("4fd1a5", "2a9d7a"), ("c59bff", "8a5be0"), ("ffd36b", "f0a53a"),
        ("6be0ff", "2fa8d6"), ("ff6b9a", "d63a6a"), ("a7b0c0", "6b7383"), ("7be07b", "3aa84a")]


def main_desktop(rng):
    c = Canvas(W, H)
    wallpaper(c, rng, [(0.2, 0.25, 0.45, "3a3fd0", 0.55), (0.85, 0.8, 0.4, "1a8fa0", 0.45),
                       (0.7, 0.15, 0.25, "e0884a", 0.3), (0.45, 0.95, 0.3, "8a3ad0", 0.3)])
    menu_bar(c, rng)
    bx, by, bw, bh = window(c, 120, 110, 1420, 1220, rng)
    c.rect(bx, by, 260, bh, hexrgb("181a20"))                    # file tree
    for row in range(26):
        greek(c, bx + 28 + (row % 5 > 2) * 24, by + 30 + row * 40, rng.uniform(80, 180), 12, hexrgb("7f8696"),
              rng, words=False)
    c.rect(bx + 260, by, bw - 260, 44, hexrgb("1f222b"))         # tabs
    for k in range(3):
        c.rect(bx + 268 + k * 210, by + 6, 196, 38, hexrgb("2b2f3a" if k == 0 else "1f222b"), 8)
        greek(c, bx + 290 + k * 210, by + 20, 120, 11, hexrgb("c4c9d4" if k == 0 else "6b7180"), rng,
              words=False)
    code(c, bx + 260, by + 44, bw - 260, bh - 44, rng)
    px, py, pw, ph = window(c, 1620, 190, 820, 600, rng, bg="12141a")
    photo(c, px + 16, py + 16, pw - 32, ph - 32, rng, "dusk")
    tx, ty, tw, th = window(c, 1620, 860, 820, 470, rng, bg="0f1115")
    terminal(c, tx, ty, tw, th, rng)
    dock(c, rng, DOCK)
    return c


def left_desktop(rng):
    c = Canvas(W, H)
    wallpaper(c, rng, [(0.15, 0.7, 0.45, "2a6ad0", 0.5), (0.8, 0.3, 0.4, "c0507a", 0.35),
                       (0.5, 0.1, 0.3, "e0a04a", 0.25)])
    menu_bar(c, rng)
    bx, by, bw, bh = window(c, 140, 120, 1100, 1220, rng, bg="20232c")
    c.rect(bx + 90, by + 70, rng.uniform(420, 620), 34, hexrgb("eef0f5"), 10)
    y = by + 150
    for para in range(6):
        for line in range(rng.integers(3, 6)):
            greek(c, bx + 90, y, bw - 180 - (rng.uniform(0, 300) if line == 4 else 0), 14, hexrgb("a9afbc"), rng)
            y += 34
        y += 30
        if para == 2:
            c.rect(bx + 90, y, bw - 180, 200, hexrgb("2a2e39"), 14)
            chart(c, bx + 90, y, bw - 180, 200, rng, "61afef", "line")
            y += 240
    px, py, pw, ph = window(c, 1320, 170, 1100, 760, rng, bg="111318")
    photo(c, px + 16, py + 16, pw - 32, ph - 32, rng, "day")
    for k in range(5):
        c.gradient_rect(px + 40 + k * 210, py + ph + 40, 190, 120, hexrgb(DOCK[k][0]), hexrgb(DOCK[k][1]), 12,
                        alpha=0.9)
    dock(c, rng, DOCK)
    return c


def right_desktop(rng):
    c = Canvas(W, H)
    wallpaper(c, rng, [(0.75, 0.3, 0.45, "1f9a8a", 0.45), (0.2, 0.85, 0.4, "5a3ad0", 0.45),
                       (0.4, 0.2, 0.3, "d06a3a", 0.25)])
    menu_bar(c, rng)
    bx, by, bw, bh = window(c, 120, 110, 1560, 1230, rng, bg="171a21")
    c.rect(bx, by, 220, bh, hexrgb("13151b"))
    for row in range(9):
        c.rect(bx + 24, by + 40 + row * 64, 172, 44, hexrgb("2b3040" if row == 1 else "13151b"), 10)
        greek(c, bx + 44, by + 56 + row * 64, rng.uniform(70, 120), 12, hexrgb("c4c9d4" if row == 1 else "7f8696"),
              rng, words=False)
    gx, gy = bx + 250, by + 30
    cw, ch = (bw - 250 - 60) / 3, 160
    for k, colour in enumerate(("61afef", "98c379", "e5c07b")):
        x = gx + k * (cw + 20)
        c.rect(x, gy, cw, ch, hexrgb("232733"), 16)
        greek(c, x + 24, gy + 26, 110, 12, hexrgb("8d93a0"), rng, words=False)
        c.rect(x + 24, gy + 60, rng.uniform(120, 200), 40, hexrgb("eef0f5"), 10)
        c.rect(x + 24, gy + 118, rng.uniform(60, 90), 14, hexrgb(colour), 7)
    chart(c, gx, gy + ch + 20, (bw - 250 - 40) * 0.62, 470, rng, "61afef", "line")
    chart(c, gx + (bw - 250 - 40) * 0.62 + 20, gy + ch + 20, (bw - 250 - 40) * 0.38 - 20, 470, rng, "c678dd",
          "donut")
    chart(c, gx, gy + ch + 510, bw - 250 - 30, 470, rng, "98c379", "bars")
    tx, ty, tw, th = window(c, 1760, 210, 680, 1000, rng, bg="0f1115")
    terminal(c, tx, ty, tw, th, rng)
    dock(c, rng, DOCK)
    return c


def save(c, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    rng = np.random.default_rng(3)
    noise = (rng.random(c.img.shape, dtype=np.float32) - rng.random(c.img.shape, dtype=np.float32)) / 65535
    pixels = np.clip(c.img + noise, 0, 1)
    spec = oiio.ImageSpec(c.w, c.h, 3, oiio.UINT16)
    out = oiio.ImageOutput.create(path)
    out.open(path, spec)
    out.write_image(pixels)
    out.close()
    print("Wrote", path)


if __name__ == "__main__":
    for name, make, seed in (("main", main_desktop, 1), ("left", left_desktop, 2), ("right", right_desktop, 3)):
        save(make(np.random.default_rng(seed)), os.path.join(OUT, name + ".png"))
