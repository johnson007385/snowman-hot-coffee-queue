#!/usr/bin/env python3
"""One deterministic cartoon, drawn from scratch with the standard library.

A snowman politely queues in a warm cafe for the one drink that could melt
him: a hot coffee.  He is already dripping into a small puddle while the
steam from the cups ahead of him curls his way, coins ready in one twig
hand, eyes fixed hopefully on the counter.

The picture is rendered at twice the final size and box-downsampled, which
gives clean anti-aliased edges without any third-party imaging library.
There is no randomness, no clock and no network access: every run writes
exactly the same 1024x1024 PNG to /output/entry.png (ENTRY_OUT may point
elsewhere for local checks).
"""

import math
import os
import struct
import zlib

W = H = 1024
SS = 2  # supersampling factor

# ---------------------------------------------------------------- palette
INK = (38, 44, 54)          # soft near-black for outlines and coal
WALL = (43, 92, 99)         # deep teal cafe wall (snow reads against it)
WALL_DARK = (34, 74, 82)
WALL_PANEL = (50, 100, 107)
CREAM = (250, 240, 219)
WOOD = (146, 92, 54)
WOOD_DARK = (110, 66, 38)
WOOD_LIGHT = (176, 118, 72)
FLOOR = (188, 132, 84)
FLOOR_LINE = (158, 104, 62)
SNOW = (252, 253, 255)
SNOW_SHADE = (205, 226, 242)
PUDDLE = (150, 199, 228)
PUDDLE_LIGHT = (190, 224, 244)
CARROT = (240, 122, 36)
CARROT_DARK = (205, 92, 24)
SCARF = (206, 48, 56)
SCARF_DARK = (164, 34, 44)
CHEEK = (250, 168, 168)
GOLD = (246, 196, 66)
GOLD_DARK = (206, 152, 34)
STEAM = (238, 246, 248)
COFFEE = (94, 58, 34)
SIGN_BOARD = (74, 48, 32)
LAMP = (255, 214, 130)
WINDOW_SKY = (176, 214, 238)


# ---------------------------------------------------------------- canvas
class Canvas:
    """A tiny RGB rasteriser.  Coordinates are in final-image pixels."""

    def __init__(self):
        self.w = W * SS
        self.h = H * SS
        self.px = bytearray(self.w * self.h * 3)

    def _span(self, y, x0, x1, color):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        row = y * self.w * 3
        self.px[row + x0 * 3: row + (x1 + 1) * 3] = bytes(color) * (x1 - x0 + 1)

    def rect(self, x, y, w, h, color):
        x0, x1 = int(x * SS), int((x + w) * SS) - 1
        for yy in range(int(y * SS), int((y + h) * SS)):
            self._span(yy, x0, x1, color)

    def vgrad(self, y0, y1, top, bottom):
        for y in range(int(y0), int(y1)):
            t = (y - y0) / max(1, (y1 - y0 - 1))
            col = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
            self.rect(0, y, W, 1, col)

    def ellipse(self, cx, cy, rx, ry, color):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        for yy in range(int(cy - ry), int(cy + ry) + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            half = rx * math.sqrt(1 - t * t)
            self._span(yy, int(cx - half), int(cx + half), color)

    def circle(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def poly(self, pts, color):
        pts = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if (y1 <= yy < y2) or (y2 <= yy < y1):
                    nodes.append(x1 + (yy - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._span(yy, int(nodes[i]), int(nodes[i + 1]), color)

    def line(self, x1, y1, x2, y2, width, color):
        """A capsule: stamp circles along the segment."""
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(1, int(dist / 2))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, width / 2, color)

    def path(self, pts, width, color):
        for i in range(len(pts) - 1):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                      width, color)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color):
        steps = max(8, int(abs(a1 - a0) * 40))
        pts = []
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        self.path(pts, width, color)

    def bezier(self, p0, p1, p2, width, color):
        pts = []
        for i in range(25):
            t = i / 24
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
            pts.append((x, y))
        self.path(pts, width, color)

    def rounded_rect(self, x, y, w, h, r, color):
        self.rect(x + r, y, w - 2 * r, h, color)
        self.rect(x, y + r, w, h - 2 * r, color)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                        (x + r, y + h - r), (x + w - r, y + h - r)):
            self.circle(cx, cy, r, color)

    def outlined_ellipse(self, cx, cy, rx, ry, fill, outline=INK, ow=5):
        self.ellipse(cx, cy, rx + ow, ry + ow, outline)
        self.ellipse(cx, cy, rx, ry, fill)

    def downsample(self):
        out = bytearray(W * H * 3)
        stride = self.w * 3
        for y in range(H):
            top = (2 * y) * stride
            bot = top + stride
            dst = y * W * 3
            for x in range(W):
                src = x * 6
                o = dst + x * 3
                for ch in range(3):
                    out[o + ch] = (self.px[top + src + ch] +
                                   self.px[top + src + 3 + ch] +
                                   self.px[bot + src + ch] +
                                   self.px[bot + src + 3 + ch] + 2) // 4
        return bytes(out)


# ---------------------------------------------------------------- lettering
# A hand-drawn 5x7 block font, only the glyphs the cafe sign needs.
FONT = {
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    " ": ("00000",) * 7,
}


def text(c, x, y, s, cell, color):
    cx = x
    for ch in s:
        glyph = FONT[ch]
        for row, line in enumerate(glyph):
            for col, bit in enumerate(line):
                if bit == "1":
                    c.rounded_rect(cx + col * cell, y + row * cell,
                                   cell * 0.92, cell * 0.92, cell * 0.28, color)
        cx += cell * 6.2
    return cx - cell * 1.2


def text_width(s, cell):
    return len(s) * cell * 6.2 - cell * 1.2


# ---------------------------------------------------------------- props
def steam(c, x, y, s=1.0, color=STEAM, width=9):
    """One S-curved wisp rising from (x, y)."""
    c.bezier((x, y), (x - 16 * s, y - 34 * s), (x + 4 * s, y - 62 * s),
             width * s, color)
    c.bezier((x + 4 * s, y - 62 * s), (x + 20 * s, y - 88 * s),
             (x - 2 * s, y - 116 * s), width * 0.8 * s, color)


def takeaway_cup(c, x, y, s=1.0, sleeve=SCARF):
    """A lidded paper cup; (x, y) is the centre of the lid."""
    w_top, w_bot, h = 30 * s, 21 * s, 62 * s
    c.poly([(x - w_top, y), (x + w_top, y), (x + w_bot, y + h),
            (x - w_bot, y + h)], CREAM)
    c.poly([(x - w_top, y), (x + w_top, y), (x + w_top * 0.94, y + h * 0.16),
            (x - w_top * 0.94, y + h * 0.16)], (232, 222, 200))
    # cardboard sleeve
    t0, t1 = 0.34, 0.72
    def half(t):
        return w_top + (w_bot - w_top) * t
    c.poly([(x - half(t0), y + h * t0), (x + half(t0), y + h * t0),
            (x + half(t1), y + h * t1), (x - half(t1), y + h * t1)], sleeve)
    c.ellipse(x, y + h * 0.53, 9 * s, 9 * s, CREAM)
    c.rounded_rect(x - w_top - 4 * s, y - 11 * s, (w_top + 4 * s) * 2,
                   13 * s, 6 * s, (90, 64, 44))
    steam(c, x - 8 * s, y - 18 * s, 0.62 * s)
    steam(c, x + 12 * s, y - 18 * s, 0.5 * s)


def mug(c, x, y, s=1.0, color=SCARF):
    c.rounded_rect(x - 26 * s, y - 20 * s, 52 * s, 44 * s, 9 * s, color)
    c.arc(x + 30 * s, y + 2 * s, 15 * s, 14 * s, -1.25, 1.25, 8 * s, color)
    c.ellipse(x, y - 19 * s, 24 * s, 7 * s, COFFEE)
    steam(c, x, y - 30 * s, 0.55 * s)


def hanging_lamp(c, x, y, s=1.0):
    c.line(x, 0, x, y, 5, INK)
    c.ellipse(x, y + 26 * s, 74 * s, 52 * s, (255, 226, 160))
    c.poly([(x - 52 * s, y + 30 * s), (x + 52 * s, y + 30 * s),
            (x + 20 * s, y - 16 * s), (x - 20 * s, y - 16 * s)], WOOD_DARK)
    c.circle(x, y + 34 * s, 15 * s, LAMP)


def window(c, x, y, w, h):
    c.rounded_rect(x - 10, y - 10, w + 20, h + 20, 18, WOOD_DARK)
    c.rounded_rect(x, y, w, h, 12, WINDOW_SKY)
    # snowy hills (clamped inside the glass) and falling snow outside
    for hx, hy, hrx, hry, col in ((0.20, 1.04, 0.44, 0.30, SNOW),
                                  (0.84, 1.08, 0.42, 0.34, (238, 246, 252))):
        pts = []
        for i in range(33):
            a = math.pi + math.pi * i / 32
            px = x + w * hx + w * hrx * math.cos(a)
            py = y + h * hy + h * hry * math.sin(a)
            pts.append((min(max(px, x + 3), x + w - 3),
                        min(max(py, y + 3), y + h - 3)))
        pts += [(x + w - 3, y + h - 3), (x + 3, y + h - 3)]
        c.poly(pts, col)
    for dx, dy, r in ((0.16, 0.18, 7), (0.38, 0.34, 6), (0.62, 0.14, 8),
                      (0.84, 0.40, 6), (0.50, 0.58, 6), (0.24, 0.66, 5),
                      (0.74, 0.68, 7)):
        c.circle(x + w * dx, y + h * dy, r, SNOW)
    c.rect(x + w / 2 - 6, y, 12, h, WOOD_DARK)
    c.rect(x, y + h / 2 - 6, w, 12, WOOD_DARK)
    c.rounded_rect(x - 18, y + h + 8, w + 36, 16, 7, WOOD)


def sign(c, cx, y, s=1.0):
    label = "HOT COFFEE"
    cell = 11 * s
    tw = text_width(label, cell)
    w = tw + 120 * s
    x = cx - w / 2
    c.line(x + 34 * s, y - 46 * s, x + 34 * s, y, 6, INK)
    c.line(x + w - 34 * s, y - 46 * s, x + w - 34 * s, y, 6, INK)
    c.rounded_rect(x - 6, y - 6, w + 12, 104 * s + 12, 22 * s, GOLD_DARK)
    c.rounded_rect(x, y, w, 104 * s, 18 * s, SIGN_BOARD)
    mug(c, x + 58 * s, y + 56 * s, 0.78 * s, GOLD)
    text(c, x + 104 * s, y + 14 * s, label, cell, CREAM)


def counter(c, x, top_y, w, floor_y):
    """Coffee counter with machine, stacked cups and a pastry dome."""
    # back shelf with jars
    c.rect(x + 6, top_y - 218, w - 12, 14, WOOD_DARK)
    for i, col in enumerate((COFFEE, GOLD, SCARF, (90, 140, 96))):
        jx = x + 34 + i * (w - 70) / 3
        c.rounded_rect(jx - 22, top_y - 282, 44, 64, 9, (222, 232, 230))
        c.rounded_rect(jx - 18, top_y - 252, 36, 30, 7, col)
        c.rounded_rect(jx - 24, top_y - 292, 48, 13, 6, WOOD_DARK)
    # espresso machine
    mx = x + w - 128
    c.rounded_rect(mx, top_y - 150, 118, 132, 14, (74, 82, 94))
    c.rounded_rect(mx + 10, top_y - 138, 98, 44, 10, (150, 164, 178))
    c.circle(mx + 32, top_y - 74, 11, GOLD)
    c.circle(mx + 62, top_y - 74, 11, SCARF)
    c.rect(mx + 40, top_y - 58, 34, 16, INK)
    mug(c, mx + 57, top_y - 18, 0.62, (64, 130, 150))
    # stacked cups + pastry dome on the top
    for i in range(3):
        c.poly([(x + 30, top_y - 26 - i * 20), (x + 78, top_y - 26 - i * 20),
                (x + 70, top_y - 4 - i * 20), (x + 38, top_y - 4 - i * 20)],
               CREAM)
    c.ellipse(x + 150, top_y - 4, 58, 12, WOOD_DARK)
    for dx in (-30, 0, 30):
        c.ellipse(x + 150 + dx, top_y - 22, 24, 17, (232, 168, 92))
        c.arc(x + 150 + dx, top_y - 24, 15, 10, 3.4, 6.0, 5, (196, 124, 58))
    c.arc(x + 150, top_y - 6, 62, 52, math.pi, 2 * math.pi, 6,
          (205, 230, 238))
    # counter body
    c.rounded_rect(x - 14, top_y - 16, w + 28, 30, 12, WOOD_LIGHT)
    c.rect(x, top_y + 12, w, floor_y - top_y - 12, WOOD)
    for i in range(4):
        px = x + 18 + i * (w - 36) / 4
        c.rounded_rect(px, top_y + 52, (w - 36) / 4 - 22,
                       floor_y - top_y - 110, 12, WOOD_DARK)
        c.rounded_rect(px + 8, top_y + 60, (w - 36) / 4 - 38,
                       floor_y - top_y - 126, 9, WOOD)
    c.rect(x, floor_y - 26, w, 26, WOOD_DARK)


def barista(c, x, top_y, s=1.0):
    """Smiling barista behind the counter, offering a steaming cup."""
    head_y = top_y - 252 * s
    # torso + apron (counter hides the rest)
    c.poly([(x - 58 * s, top_y), (x - 46 * s, head_y + 62 * s),
            (x + 46 * s, head_y + 62 * s), (x + 58 * s, top_y)], (64, 130, 150))
    c.poly([(x - 34 * s, top_y), (x - 28 * s, head_y + 92 * s),
            (x + 28 * s, head_y + 92 * s), (x + 34 * s, top_y)], CREAM)
    # arm reaching left with the cup
    c.line(x - 44 * s, head_y + 96 * s, x - 104 * s, head_y + 138 * s,
           26 * s, (64, 130, 150))
    c.circle(x - 108 * s, head_y + 140 * s, 14 * s, (238, 183, 140))
    takeaway_cup(c, x - 118 * s, head_y + 96 * s, 0.92 * s)
    # head, hair bun, cap
    c.circle(x, head_y, 46 * s, (238, 183, 140))
    c.arc(x, head_y - 6 * s, 47 * s, 45 * s, math.pi * 1.02, math.pi * 1.98,
          26 * s, (84, 52, 34))
    c.circle(x + 40 * s, head_y - 40 * s, 17 * s, (84, 52, 34))
    c.arc(x, head_y - 34 * s, 44 * s, 20 * s, math.pi, 2 * math.pi, 16 * s,
          SCARF)
    c.circle(x - 16 * s, head_y + 2 * s, 5 * s, INK)
    c.circle(x + 16 * s, head_y + 2 * s, 5 * s, INK)
    c.arc(x, head_y + 12 * s, 17 * s, 13 * s, 0.25, math.pi - 0.25, 6 * s, INK)
    c.ellipse(x - 30 * s, head_y + 16 * s, 10 * s, 7 * s, CHEEK)
    c.ellipse(x + 30 * s, head_y + 16 * s, 10 * s, 7 * s, CHEEK)


# ---------------------------------------------------------------- people
def person(c, x, ground, h, coat, skin, hair, pose="wait", hat=None):
    """A customer in profile, facing right (toward the counter)."""
    head_r = h * 0.105
    head_y = ground - h + head_r
    shoulder_y = head_y + head_r * 1.55
    hip_y = ground - h * 0.42
    # legs and shoes
    c.line(x - h * 0.045, hip_y, x - h * 0.07, ground - 8, h * 0.075,
           (52, 56, 72))
    c.line(x + h * 0.05, hip_y, x + h * 0.10, ground - 8, h * 0.075,
           (64, 68, 86))
    c.ellipse(x - h * 0.045, ground - 6, h * 0.075, h * 0.028, INK)
    c.ellipse(x + h * 0.13, ground - 6, h * 0.075, h * 0.028, INK)
    # coat
    c.poly([(x - h * 0.13, hip_y + h * 0.06), (x - h * 0.115, shoulder_y),
            (x + h * 0.10, shoulder_y), (x + h * 0.145, hip_y + h * 0.06)],
           coat)
    c.ellipse(x, shoulder_y + 4, h * 0.115, h * 0.05, coat)
    # arm by pose
    if pose == "cup":        # happily holding a steaming cup up
        c.line(x + h * 0.05, shoulder_y + h * 0.05, x + h * 0.20,
               shoulder_y + h * 0.16, h * 0.062, coat)
        c.circle(x + h * 0.215, shoulder_y + h * 0.17, h * 0.034, skin)
        takeaway_cup(c, x + h * 0.235, shoulder_y + h * 0.045, h / 430)
    elif pose == "phone":    # head-down, scrolling while waiting
        c.line(x + h * 0.05, shoulder_y + h * 0.05, x + h * 0.17,
               shoulder_y + h * 0.20, h * 0.062, coat)
        c.circle(x + h * 0.18, shoulder_y + h * 0.21, h * 0.034, skin)
        c.rounded_rect(x + h * 0.165, shoulder_y + h * 0.13, h * 0.055,
                       h * 0.10, 6, INK)
        c.rounded_rect(x + h * 0.175, shoulder_y + h * 0.145, h * 0.035,
                       h * 0.07, 4, (170, 214, 232))
    elif pose == "reach":    # reaching for the counter / paying
        c.line(x + h * 0.05, shoulder_y + h * 0.05, x + h * 0.24,
               shoulder_y + h * 0.10, h * 0.062, coat)
        c.circle(x + h * 0.255, shoulder_y + h * 0.105, h * 0.034, skin)
        c.circle(x + h * 0.27, shoulder_y + h * 0.085, h * 0.030, GOLD)
        c.circle(x + h * 0.27, shoulder_y + h * 0.085, h * 0.019, GOLD_DARK)
    else:                    # patient wait, hands together
        c.line(x + h * 0.05, shoulder_y + h * 0.05, x + h * 0.15,
               shoulder_y + h * 0.24, h * 0.062, coat)
        c.circle(x + h * 0.16, shoulder_y + h * 0.25, h * 0.034, skin)
    # head in profile: nose bump, eye, smile, hair sweep
    c.circle(x, head_y, head_r, skin)
    c.poly([(x + head_r * 0.82, head_y - head_r * 0.05),
            (x + head_r * 1.22, head_y + head_r * 0.22),
            (x + head_r * 0.80, head_y + head_r * 0.34)], skin)
    c.arc(x - head_r * 0.08, head_y - head_r * 0.10, head_r * 0.98,
          head_r * 0.92, math.pi * 0.95, math.pi * 1.95, head_r * 0.52, hair)
    c.circle(x - head_r * 0.72, head_y + head_r * 0.42, head_r * 0.30, hair)
    if hat:
        c.arc(x, head_y - head_r * 0.28, head_r * 1.02, head_r * 0.72,
              math.pi, 2 * math.pi, head_r * 0.55, hat)
        c.rounded_rect(x - head_r * 1.05, head_y - head_r * 0.42,
                       head_r * 2.1, head_r * 0.30, head_r * 0.15, hat)
        c.circle(x, head_y - head_r * 1.12, head_r * 0.26, CREAM)
    look_down = head_r * 0.30 if pose == "phone" else 0
    c.circle(x + head_r * 0.45, head_y - head_r * 0.08 + look_down,
             head_r * 0.10, INK)
    c.arc(x + head_r * 0.42, head_y + head_r * 0.34, head_r * 0.34,
          head_r * 0.26, 0.15, 1.45, head_r * 0.11, INK)
    c.ellipse(x + head_r * 0.30, head_y + head_r * 0.42, head_r * 0.22,
              head_r * 0.15, CHEEK)


# ---------------------------------------------------------------- snowman
def snowman(c, cx, ground, s=1.0, watch=False):
    """The hero: big, hopeful, and visibly melting while he waits.

    (cx, ground) is the centre of his base.  He faces right, toward the
    counter, coins ready in his front twig hand.
    """
    # melt puddle and wet footprints trailing behind him
    c.ellipse(cx + 6 * s, ground + 10 * s, 196 * s, 34 * s, PUDDLE)
    c.ellipse(cx - 30 * s, ground + 4 * s, 140 * s, 24 * s, PUDDLE_LIGHT)
    for dx, dy, r in ((-215, 26, 26), (-268, 40, 20), (-318, 52, 15)):
        c.ellipse(cx + dx * s, ground + dy * s, r * s, r * 0.36 * s, PUDDLE)

    base_cy = ground - 108 * s
    mid_cy = ground - 292 * s
    head_cy = ground - 452 * s
    # back twig arm (behind the body), raised in a small hopeful wave
    c.line(cx - 92 * s, mid_cy - 30 * s, cx - 196 * s, mid_cy - 128 * s,
           13 * s, WOOD_DARK)
    c.line(cx - 196 * s, mid_cy - 128 * s, cx - 232 * s, mid_cy - 176 * s,
           9 * s, WOOD_DARK)
    c.line(cx - 196 * s, mid_cy - 128 * s, cx - 168 * s, mid_cy - 186 * s,
           9 * s, WOOD_DARK)
    c.line(cx - 196 * s, mid_cy - 128 * s, cx - 214 * s, mid_cy - 196 * s,
           9 * s, WOOD_DARK)
    # three snowballs, each outlined, shaded on the lower right
    c.outlined_ellipse(cx, base_cy, 168 * s, 122 * s, SNOW, ow=6 * s)
    c.ellipse(cx + 52 * s, base_cy + 44 * s, 104 * s, 66 * s, SNOW_SHADE)
    c.ellipse(cx - 18 * s, base_cy - 16 * s, 138 * s, 96 * s, SNOW)
    c.outlined_ellipse(cx + 4 * s, mid_cy, 126 * s, 104 * s, SNOW, ow=6 * s)
    c.ellipse(cx + 44 * s, mid_cy + 40 * s, 78 * s, 54 * s, SNOW_SHADE)
    c.ellipse(cx - 12 * s, mid_cy - 14 * s, 102 * s, 82 * s, SNOW)
    # coal buttons
    for dy in (-38, 8, 54):
        c.circle(cx + 26 * s, mid_cy + dy * s, 11 * s, INK)
        c.circle(cx + 22 * s, mid_cy + dy * s - 4 * s, 3.5 * s, CREAM)
    # front twig arm reaching toward the counter, coins in hand
    hand = (cx + 208 * s, mid_cy + 26 * s)
    c.line(cx + 96 * s, mid_cy - 18 * s, hand[0], hand[1], 13 * s, WOOD_DARK)
    c.line(hand[0], hand[1], hand[0] + 40 * s, hand[1] - 30 * s, 9 * s,
           WOOD_DARK)
    c.line(hand[0], hand[1], hand[0] + 46 * s, hand[1] + 8 * s, 9 * s,
           WOOD_DARK)
    c.line(hand[0], hand[1], hand[0] + 30 * s, hand[1] + 36 * s, 9 * s,
           WOOD_DARK)
    for dx, dy in ((16, -16), (38, 2), (14, 14)):
        c.circle(hand[0] + dx * s, hand[1] + dy * s, 17 * s, GOLD)
        c.circle(hand[0] + dx * s, hand[1] + dy * s, 11 * s, GOLD_DARK)
        c.circle(hand[0] + dx * s, hand[1] + dy * s, 7 * s, GOLD)
    if watch:
        wx, wy = cx + 168 * s, mid_cy + 2 * s
        c.circle(wx, wy, 25 * s, INK)
        c.circle(wx, wy, 19 * s, CREAM)
        c.line(wx, wy, wx, wy - 13 * s, 5 * s, INK)
        c.line(wx, wy, wx + 10 * s, wy + 6 * s, 5 * s, INK)

    # head, slightly slumped toward the warmth
    hx = cx + 14 * s
    c.outlined_ellipse(hx, head_cy, 104 * s, 98 * s, SNOW, ow=6 * s)
    c.ellipse(hx + 34 * s, head_cy + 42 * s, 62 * s, 44 * s, SNOW_SHADE)
    c.ellipse(hx - 10 * s, head_cy - 12 * s, 84 * s, 76 * s, SNOW)
    # earmuffs
    c.arc(hx, head_cy - 18 * s, 100 * s, 92 * s, math.pi * 1.08,
          math.pi * 1.92, 13 * s, SCARF_DARK)
    c.outlined_ellipse(hx - 88 * s, head_cy + 6 * s, 26 * s, 34 * s, SCARF,
                       ow=5 * s)
    c.ellipse(hx - 88 * s, head_cy + 6 * s, 13 * s, 20 * s, SCARF_DARK)
    # hopeful eyes, both fixed on the counter; raised brows
    for ex in (hx + 18 * s, hx + 62 * s):
        c.ellipse(ex, head_cy - 26 * s, 13 * s, 16 * s, INK)
        c.circle(ex + 5 * s, head_cy - 33 * s, 4.5 * s, SNOW)
    c.arc(hx + 18 * s, head_cy - 52 * s, 17 * s, 11 * s, math.pi * 1.08,
          math.pi * 1.92, 7 * s, INK)
    c.arc(hx + 62 * s, head_cy - 52 * s, 17 * s, 11 * s, math.pi * 1.08,
          math.pi * 1.92, 7 * s, INK)
    # carrot nose, drooping a little in the warm room
    c.poly([(hx + 44 * s, head_cy - 8 * s), (hx + 172 * s, head_cy + 26 * s),
            (hx + 48 * s, head_cy + 26 * s)], CARROT)
    c.line(hx + 84 * s, head_cy + 2 * s, hx + 88 * s, head_cy + 18 * s,
           6 * s, CARROT_DARK)
    c.line(hx + 118 * s, head_cy + 10 * s, hx + 121 * s, head_cy + 22 * s,
           5 * s, CARROT_DARK)
    # patient, pleased smile of coal dots; rosy cheeks
    c.arc(hx + 14 * s, head_cy + 24 * s, 38 * s, 30 * s, 0.35, 2.45,
          8 * s, INK)
    c.ellipse(hx - 38 * s, head_cy + 30 * s, 20 * s, 13 * s, CHEEK)
    c.ellipse(hx + 76 * s, head_cy + 44 * s, 17 * s, 11 * s, CHEEK)
    # melt drips: from the chin, the scarf and the raised hand
    for dx, dy, ln in ((66, 88, 46), (-58, 74, 34), (6, 96, 30)):
        c.line(hx + dx * s, head_cy + dy * s, hx + dx * s,
               head_cy + (dy + ln) * s, 11 * s, PUDDLE)
        c.ellipse(hx + dx * s, head_cy + (dy + ln + 10) * s, 10 * s, 14 * s,
                  PUDDLE)
    c.ellipse(cx - 214 * s, mid_cy - 140 * s, 9 * s, 13 * s, PUDDLE)
    # scarf: wrap plus a striped tail down the front
    c.outlined_ellipse(cx + 8 * s, head_cy + 102 * s, 94 * s, 27 * s, SCARF,
                       ow=5 * s)
    c.ellipse(cx + 8 * s, head_cy + 96 * s, 82 * s, 20 * s, (222, 72, 80))
    c.poly([(cx - 66 * s, head_cy + 118 * s), (cx - 8 * s, head_cy + 126 * s),
            (cx - 22 * s, head_cy + 252 * s), (cx - 82 * s, head_cy + 240 * s)],
           SCARF)
    for i in range(3):
        yy = head_cy + (158 + i * 34) * s
        c.line(cx - 76 * s + i * 3 * s, yy, cx - 20 * s + i * 2 * s,
               yy + 8 * s, 10 * s, CREAM)
    for i in range(4):
        fx = cx - 78 * s + i * 17 * s
        c.line(fx, head_cy + 242 * s, fx - 3 * s, head_cy + 268 * s, 7 * s,
               SCARF_DARK)
    return (hx, head_cy)


# ---------------------------------------------------------------- room
def cafe(c, floor_y=856):
    c.vgrad(0, floor_y, WALL_PANEL, WALL)
    # wall panels
    for x in (36, 300, 564):
        c.rounded_rect(x, 210, 228, 560, 16, WALL_DARK)
        c.rounded_rect(x + 12, 222, 204, 536, 12, WALL)
    # floor boards
    c.rect(0, floor_y, W, H - floor_y, FLOOR)
    for i in range(5):
        y = floor_y + 26 + i * 32
        c.rect(0, y, W, 5, FLOOR_LINE)
    for x in range(70, W, 190):
        c.line(x, floor_y, x - 60, H, 5, FLOOR_LINE)
    c.rect(0, floor_y - 8, W, 12, WOOD_DARK)


def queue_rope(c, y=972):
    """Velvet rope in the foreground: this is unmistakably a line."""
    posts = (70, 596, 940)
    for x in posts:
        c.ellipse(x, y + 62, 40, 11, GOLD_DARK)
        c.rect(x - 7, y - 48, 14, 104, GOLD)
        c.circle(x, y - 58, 16, GOLD)
        c.circle(x - 5, y - 64, 5, CREAM)
    for a, b in zip(posts, posts[1:]):
        c.bezier((a + 8, y - 42), ((a + b) / 2, y + 22), (b - 8, y - 42),
                 17, SCARF_DARK)
        c.bezier((a + 8, y - 46), ((a + b) / 2, y + 14), (b - 8, y - 46),
                 11, SCARF)


def shadow(c, x, y, rx):
    c.ellipse(x, y, rx, rx * 0.16, (168, 112, 68))


# ---------------------------------------------------------------- scenes
def scene_a(c):
    """Side-on queue: two customers ahead, one behind, counter at right."""
    cafe(c)
    window(c, 54, 96, 228, 292)
    sign(c, 688, 84, 0.80)
    counter(c, 766, 560, 258, 856)
    barista(c, 918, 560, 0.95)
    # queue, back to front
    shadow(c, 112, 862, 84)
    person(c, 112, 858, 372, (90, 140, 96), (196, 138, 96), (40, 34, 30),
           pose="wait", hat=(64, 130, 150))
    shadow(c, 342, 876, 190)
    snowman(c, 342, 862, 0.94)
    shadow(c, 632, 864, 82)
    person(c, 632, 860, 408, (222, 164, 52), (238, 183, 140), (120, 72, 36),
           pose="phone")
    shadow(c, 726, 864, 80)
    person(c, 720, 860, 424, (150, 64, 84), (168, 108, 76), (30, 26, 24),
           pose="reach")
    queue_rope(c)


def scene_b(c):
    """Face-on hero in the middle, queue either side, counter behind."""
    cafe(c)
    window(c, 60, 110, 210, 280)
    hanging_lamp(c, 512, 58)
    sign(c, 512, 104, 1.0)
    counter(c, 760, 586, 264, 856)
    barista(c, 912, 586, 0.9)
    shadow(c, 168, 866, 82)
    person(c, 168, 862, 396, (90, 140, 96), (196, 138, 96), (40, 34, 30),
           pose="wait", hat=(64, 130, 150))
    shadow(c, 700, 868, 80)
    person(c, 696, 864, 414, (222, 164, 52), (238, 183, 140), (120, 72, 36),
           pose="cup")
    shadow(c, 452, 888, 215)
    snowman(c, 452, 874, 1.06, watch=True)
    queue_rope(c)


def scene_c(c):
    """Diagonal queue shrinking toward a counter in the top right."""
    cafe(c, floor_y=800)
    window(c, 668, 84, 196, 244)
    hanging_lamp(c, 330, 60)
    sign(c, 806, 356, 0.8)
    counter(c, 768, 640, 256, 800)
    barista(c, 906, 640, 0.82)
    shadow(c, 640, 742, 62)
    person(c, 640, 740, 318, (150, 64, 84), (168, 108, 76), (30, 26, 24),
           pose="reach")
    shadow(c, 512, 800, 72)
    person(c, 512, 798, 368, (222, 164, 52), (238, 183, 140), (120, 72, 36),
           pose="phone")
    shadow(c, 300, 902, 225)
    snowman(c, 300, 888, 1.12, watch=True)
    queue_rope(c, y=962)


SCENES = {"A": scene_a, "B": scene_b, "C": scene_c}
SCENE = "A"


def render(scene=SCENE):
    c = Canvas()
    SCENES[scene](c)
    return c.downsample()


def write_png(path, rgb):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + rgb[y * W * 3:(y + 1) * W * 3]
                   for y in range(H))
    png = (b"\x89PNG\r\n\x1a\n" +
           chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(raw, 9)) +
           chunk(b"IEND", b""))
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    out = os.environ.get("ENTRY_OUT", "/output/entry.png")
    size = write_png(out, render())
    print(f"wrote {out} ({size} bytes, {W}x{H})")


if __name__ == "__main__":
    main()
