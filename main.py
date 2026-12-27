# SPDX-License-Identifier: MIT
"""Tiny deterministic stdlib rasteriser: shapes at 2x, box-downsampled PNG."""
import math
import os
import random
import struct
import zlib

W = H = 1024
S = 2
IW, IH = W * S, H * S
buf = bytearray(IW * IH * 3)


def _span(y, x0, x1, color, alpha=255):
    if y < 0 or y >= IH:
        return
    x0 = max(0, x0)
    x1 = min(IW - 1, x1)
    if x1 < x0:
        return
    i = (y * IW + x0) * 3
    n = x1 - x0 + 1
    if alpha >= 255:
        buf[i:i + 3 * n] = bytes(color) * n
    else:
        a = alpha / 255.0
        b = 1.0 - a
        r, g, bl = color
        for j in range(i, i + 3 * n, 3):
            buf[j] = int(buf[j] * b + r * a)
            buf[j + 1] = int(buf[j + 1] * b + g * a)
            buf[j + 2] = int(buf[j + 2] * b + bl * a)


def rect(x0, y0, x1, y1, color, alpha=255):
    for y in range(int(y0 * S), int(y1 * S) + 1):
        _span(y, int(x0 * S), int(x1 * S), color, alpha)


def ellipse(cx, cy, rx, ry, color, alpha=255):
    for yy in range(int((cy - ry) * S), int((cy + ry) * S) + 1):
        dy = (yy / S - cy) / ry
        if abs(dy) > 1:
            continue
        span = rx * math.sqrt(1 - dy * dy)
        _span(yy, int((cx - span) * S), int((cx + span) * S), color, alpha)


def circle(cx, cy, r, color, alpha=255):
    ellipse(cx, cy, r, r, color, alpha)


def poly(points, color, alpha=255):
    ys = [p[1] for p in points]
    for yy in range(int(min(ys) * S), int(max(ys) * S) + 1):
        py = yy / S
        nodes = []
        for i in range(len(points)):
            xa, ya = points[i]
            xb, yb = points[(i + 1) % len(points)]
            if (ya <= py < yb) or (yb <= py < ya):
                nodes.append(xa + (py - ya) / (yb - ya) * (xb - xa))
        nodes.sort()
        for i in range(0, len(nodes) - 1, 2):
            _span(yy, int(nodes[i] * S), int(nodes[i + 1] * S), color, alpha)


def rellipse(cx, cy, rx, ry, angle_deg, color, alpha=255):
    a = math.radians(angle_deg)
    ca, sa = math.cos(a), math.sin(a)
    pts = []
    for i in range(48):
        t = 2 * math.pi * i / 48
        ex, ey = rx * math.cos(t), ry * math.sin(t)
        pts.append((cx + ex * ca - ey * sa, cy + ex * sa + ey * ca))
    poly(pts, color, alpha)


def capsule(x0, y0, x1, y1, r, color, alpha=255, r1=None):
    dist = math.hypot(x1 - x0, y1 - y0)
    steps = max(2, int(dist / max(2.0, r * 0.35)))
    for i in range(steps + 1):
        t = i / steps
        rr = r if r1 is None else r + (r1 - r) * t
        circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, rr, color, alpha)


def curve(p0, p1, p2, r, color, alpha=255, r1=None):
    """Quadratic bezier as a tapered thick stroke."""
    steps = 42
    prev = None
    for i in range(steps + 1):
        t = i / steps
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
        rr = r if r1 is None else r + (r1 - r) * t
        if prev is not None:
            capsule(prev[0], prev[1], x, y, rr, color, alpha)
        prev = (x, y)


def arc(cx, cy, rx, ry, a0, a1, r, color, alpha=255):
    steps = 40
    prev = None
    for i in range(steps + 1):
        t = math.radians(a0 + (a1 - a0) * i / steps)
        x, y = cx + rx * math.cos(t), cy + ry * math.sin(t)
        if prev is not None:
            capsule(prev[0], prev[1], x, y, r, color, alpha)
        prev = (x, y)


def vgradient(top, bottom, y0=0, y1=H):
    for yy in range(int(y0 * S), int(y1 * S) + 1):
        t = (yy / S - y0) / max(1.0, y1 - y0)
        c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        _span(yy, 0, IW - 1, c)


def glow(cx, cy, r, color, alpha=26):
    for i in range(14, 0, -1):
        ellipse(cx, cy, r * i / 14, r * i / 14, color, alpha)


def speckle(n, x0, y0, x1, y1, colors, seed=7, rmax=3.2, alpha=160):
    rng = random.Random(seed)
    for _ in range(n):
        x = rng.uniform(x0, x1)
        y = rng.uniform(y0, y1)
        circle(x, y, rng.uniform(0.8, rmax), rng.choice(colors), alpha)


def save_png(path):
    raw = bytearray()
    for y in range(H):
        raw.append(0)
        row0 = (2 * y) * IW * 3
        row1 = (2 * y + 1) * IW * 3
        for x in range(W):
            i0 = row0 + 6 * x
            i1 = row1 + 6 * x
            for c in range(3):
                raw.append((buf[i0 + c] + buf[i0 + 3 + c] + buf[i1 + c] + buf[i1 + 3 + c]) // 4)
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def write_entry():
    try:
        os.makedirs("/output", exist_ok=True)
        out = "/output/entry.png"
        size = save_png(out)
    except OSError:
        os.makedirs("output", exist_ok=True)
        out = os.path.join("output", "entry.png")
        size = save_png(out)
    print(f"wrote {out}: {W}x{H} PNG, {size} bytes")


# ---- Eight Arms, One Ramen Pot: wordless scene, no text anywhere ----
CORAL = (233, 107, 82)
CORAL_D = (196, 74, 62)
CORAL_L = (250, 150, 118)
CREAM = (252, 240, 214)
WOOD = (128, 76, 42)
WOOD_D = (94, 52, 30)

def bowl(cx, cy, w, broth=(238, 154, 62), body=(44, 74, 96)):
    """Ramen bowl with toppings; cy is the rim centre."""
    ellipse(cx, cy + w * 0.34, w * 0.52, w * 0.10, (0, 0, 0), 70)  # shadow
    poly([(cx - w / 2, cy), (cx + w / 2, cy), (cx + w * 0.30, cy + w * 0.38),
          (cx - w * 0.30, cy + w * 0.38)], body)
    ellipse(cx, cy + w * 0.38, w * 0.30, w * 0.07, body)
    rect(cx - w * 0.16, cy + w * 0.40, cx + w * 0.16, cy + w * 0.47, (30, 52, 70))
    arc(cx, cy + w * 0.05, w * 0.44, w * 0.30, 15, 165, 3, (255, 214, 150), 120)
    ellipse(cx, cy, w / 2, w * 0.16, (250, 246, 236))
    ellipse(cx, cy, w * 0.44, w * 0.125, broth)
    for i, dx in enumerate((-0.26, -0.08, 0.12, 0.28)):  # noodle swirls
        arc(cx + dx * w, cy + (i % 2) * 4 - 2, w * 0.10, w * 0.045, 180, 360, 3.2, (252, 214, 120))
    # halved egg, nori, narutomaki, scallions
    ellipse(cx - w * 0.27, cy - 2, w * 0.11, w * 0.075, (255, 250, 238))
    circle(cx - w * 0.27, cy - 2, w * 0.052, (246, 164, 44))
    poly([(cx + w * 0.20, cy - w * 0.20), (cx + w * 0.38, cy - w * 0.16),
          (cx + w * 0.34, cy + w * 0.03), (cx + w * 0.18, cy)], (24, 58, 44))
    circle(cx + w * 0.05, cy + 3, w * 0.075, (255, 248, 240))
    arc(cx + w * 0.05, cy + 3, w * 0.045, w * 0.045, 0, 300, 3, (244, 120, 150))
    speckle(16, cx - w * 0.4, cy - w * 0.08, cx + w * 0.4, cy + w * 0.08,
            [(70, 160, 80), (120, 200, 110)], seed=int(cx), rmax=3.4, alpha=230)

def steam(cx, cy, scale=1.0, alpha=120):
    for dx, ph in ((-46, 0), (0, 26), (46, -14)):
        curve((cx + dx * scale, cy), (cx + (dx - 34) * scale, cy - 62 * scale),
              (cx + (dx + 18) * scale, cy - (128 + ph) * scale), 11 * scale,
              (255, 250, 240), alpha, r1=5 * scale)

def tentacle(points, r=34):
    """points: root, control, tip. Coral arm with pale suckers."""
    curve(points[0], points[1], points[2], r + 4, (146, 54, 46), r1=r * 0.55 + 4)
    curve(points[0], points[1], points[2], r, CORAL_D, r1=r * 0.55)
    curve((points[0][0], points[0][1] - 7), (points[1][0], points[1][1] - 7),
          (points[2][0], points[2][1] - 5), r * 0.82, CORAL, r1=r * 0.45)
    for t in (0.35, 0.52, 0.69, 0.85):
        x = (1 - t) ** 2 * points[0][0] + 2 * (1 - t) * t * points[1][0] + t * t * points[2][0]
        y = (1 - t) ** 2 * points[0][1] + 2 * (1 - t) * t * points[1][1] + t * t * points[2][1]
        circle(x, y + r * 0.34, r * 0.20, (252, 196, 168), 220)

def scene():
    vgradient((46, 28, 44), (104, 54, 40))
    for x in range(64, 1024, 128):  # wall planks
        rect(x, 0, x + 3, 770, (0, 0, 0), 36)
    glow(512, 430, 470, (255, 166, 84), 13)
    # shelf with jars and stacked bowls
    rect(56, 196, 968, 212, WOOD_D)
    rect(56, 196, 968, 202, (150, 96, 56))
    for i, x in enumerate((110, 190, 800, 878)):
        rect(x, 128, x + 52, 196, [(86, 110, 96), (140, 84, 62), (96, 96, 128), (150, 110, 66)][i])
        ellipse(x + 26, 128, 26, 8, (60, 44, 40))
        ellipse(x + 26, 162, 17, 24, (255, 226, 170), 70)
    for x in (300, 660):
        for k in range(3):
            ellipse(x, 186 - k * 17, 46 - k * 5, 13, (52, 84, 104) if k % 2 else (196, 84, 66))
    # hanging lanterns
    for x, y in ((176, 96), (512, 74), (848, 96)):
        capsule(x, 0, x, y - 42, 3, (30, 20, 24))
        glow(x, y, 96, (255, 170, 80), 30)
        ellipse(x, y, 52, 44, (250, 166, 76))
        ellipse(x - 14, y - 10, 30, 26, (255, 204, 120), 160)
        for dy in (-26, -9, 9, 26):
            arc(x, y + dy, 50, 12, 10, 170, 2.4, (196, 104, 52), 170)
        rect(x - 16, y - 50, x + 16, y - 40, (70, 40, 34))
        rect(x - 16, y + 40, x + 16, y + 50, (70, 40, 34))
    # counter
    rect(0, 758, 1024, 1024, WOOD)
    rect(0, 758, 1024, 782, (166, 104, 58))
    rect(0, 884, 1024, 1024, WOOD_D)
    for y in (824, 884, 948):
        rect(0, y, 1024, y + 4, (0, 0, 0), 60)
    for i in range(26):  # wood grain
        y = 790 + (i * 37) % 220
        x = (i * 173) % 900
        capsule(x, y, x + 90 + (i % 4) * 30, y + 3, 1.8, (80, 44, 24), 90)

    # --- eight arms (roots hidden behind the body) ---
    tentacle(((350, 610), (215, 495), (240, 552)))          # 1 ladle over pot
    tentacle(((355, 665), (190, 585), (118, 648)))          # 2 strainer
    tentacle(((665, 545), (765, 415), (818, 478)))          # 5 chopstick noodle pull
    tentacle(((655, 635), (800, 590), (868, 652)))          # 6 serving bowl

    # --- body and apron ---
    ellipse(512, 660, 178, 168, CORAL)
    ellipse(452, 600, 120, 120, CORAL_L, 90)
    poly([(424, 618), (600, 618), (636, 800), (388, 800)], CREAM)
    poly([(424, 618), (600, 618), (610, 700), (414, 700)], (240, 226, 196))
    rect(472, 716, 552, 776, (238, 222, 190))
    arc(512, 716, 40, 14, 0, 180, 3, (196, 170, 132))
    capsule(452, 560, 438, 622, 9, CREAM)
    capsule(572, 560, 586, 622, 9, CREAM)
    circle(512, 648, 13, (214, 64, 56))  # apron button dot

    # --- head ---
    ellipse(512, 424, 214, 202, CORAL)
    ellipse(596, 470, 150, 160, CORAL_D, 80)
    ellipse(428, 348, 118, 96, CORAL_L, 110)
    for x, y, r in ((368, 420, 15), (352, 478, 11), (656, 402, 13), (672, 462, 10), (512, 262, 12)):
        circle(x, y, r, CORAL_D, 90)
    # headband with red disc and flying tails
    poly([(318, 352), (360, 292), (664, 292), (706, 352), (664, 386), (360, 386)], CREAM)
    poly([(318, 352), (360, 292), (664, 292), (706, 352), (690, 366), (334, 366)], (255, 250, 238))
    circle(512, 334, 34, (214, 52, 48))
    circle(500, 322, 11, (240, 110, 96), 180)
    curve((692, 330), (772, 322), (806, 392), 13, CREAM, r1=7)
    curve((688, 362), (756, 388), (778, 452), 11, (240, 226, 196), r1=6)
    # focused face: brows down, eyes on the pot, gritted mouth
    capsule(382, 424, 458, 446, 10, (120, 44, 40))
    capsule(642, 424, 566, 446, 10, (120, 44, 40))
    ellipse(424, 482, 42, 48, (255, 252, 246))
    ellipse(600, 482, 42, 48, (255, 252, 246))
    circle(408, 492, 19, (38, 28, 34))
    circle(584, 492, 19, (38, 28, 34))
    circle(401, 484, 6, (255, 255, 255))
    circle(577, 484, 6, (255, 255, 255))
    ellipse(366, 548, 34, 20, (248, 130, 116), 170)
    ellipse(658, 548, 34, 20, (248, 130, 116), 170)
    arc(512, 556, 34, 22, 200, 340, 7, (120, 44, 40))
    circle(512, 540, 7, CORAL_D, 140)  # nose bump

    # lower four arms in front of the apron so all eight read clearly
    tentacle(((395, 725), (265, 800), (205, 848)))          # 3 wiping cloth
    tentacle(((450, 715), (395, 745), (432, 798)), r=29)    # 4 scallion sprinkle
    tentacle(((648, 758), (772, 832), (826, 842)))          # 7 service bell
    tentacle(((598, 702), (622, 800), (652, 852)), r=29)    # 8 tongs with egg

    # --- big stock pot, left ---
    ellipse(252, 762, 158, 26, (0, 0, 0), 80)
    poly([(112, 640), (392, 640), (368, 756), (136, 756)], (58, 62, 72))
    poly([(112, 640), (210, 640), (196, 756), (136, 756)], (84, 90, 104))
    ellipse(252, 640, 140, 34, (96, 102, 116))
    ellipse(252, 640, 126, 28, (240, 146, 52))
    ellipse(216, 632, 62, 14, (252, 190, 96), 200)
    for x, y, r in ((196, 646, 12), (262, 630, 9), (316, 648, 14), (240, 652, 7)):
        circle(x, y, r, (255, 214, 140), 200)
    arc(112, 682, 26, 30, 90, 270, 8, (40, 44, 54))
    arc(392, 682, 26, 30, 270, 90, 8, (40, 44, 54))
    steam(252, 596, 1.05, 88)

    # --- props in the eight arm-tips ---
    capsule(240, 552, 252, 646, 8, (150, 104, 58))           # ladle handle into pot
    ellipse(252, 652, 30, 13, (150, 156, 170))
    ellipse(252, 648, 24, 9, (240, 146, 52))
    capsule(118, 648, 96, 700, 7, (70, 50, 36))             # strainer
    ellipse(88, 722, 44, 30, (120, 126, 140))
    ellipse(88, 718, 36, 23, (252, 214, 120))
    for dx in (-24, -8, 8, 24):
        arc(88 + dx, 718, 12, 16, 200, 340, 2.4, (226, 170, 74))
    poly([(142, 838), (238, 830), (254, 884), (160, 896)], (240, 236, 224))  # cloth
    poly([(142, 838), (238, 830), (246, 858), (152, 868)], (214, 208, 192))
    for i in range(9):                                       # falling scallions
        circle(414 + (i * 11) % 48, 812 + (i * 9) % 30, 5.5, (70, 190, 90))
    capsule(806, 486, 884, 398, 6, (96, 60, 34))             # chopsticks
    capsule(822, 500, 906, 424, 6, (110, 70, 40))
    for i, dx in enumerate((-30, -14, 2, 18, 32)):           # noodle pull strands
        curve((848 + dx, 452 + abs(dx) // 3), (838 + dx * 1.3, 560),
              (868 + dx, 646), 4.6, (252, 214, 120))
    bowl(868, 668, 190, body=(196, 84, 66))                  # serving bowl
    steam(868, 612, 0.62, 100)
    ellipse(826, 866, 52, 14, (0, 0, 0), 70)                 # bell
    ellipse(826, 846, 44, 30, (236, 186, 84))
    ellipse(810, 832, 20, 13, (255, 226, 150), 200)
    circle(826, 812, 10, (196, 140, 52))
    rect(778, 862, 874, 872, (150, 104, 44))
    capsule(652, 852, 682, 874, 6, (90, 94, 108))            # tongs + egg
    capsule(664, 846, 696, 868, 6, (120, 126, 140))
    ellipse(700, 880, 24, 17, (255, 250, 238))
    circle(700, 880, 11, (246, 164, 44))

    # --- counter bowls and garnish ---
    bowl(500, 856, 250)
    steam(500, 800, 0.55, 70)
    bowl(706, 902, 196, body=(66, 110, 84))
    capsule(612, 820, 700, 884, 6, (96, 60, 34))             # resting chopsticks
    capsule(626, 810, 712, 876, 6, (110, 70, 40))
    ellipse(150, 934, 56, 16, (240, 236, 224))               # side plate, egg halves
    ellipse(128, 926, 24, 16, (255, 250, 238)); circle(128, 926, 11, (246, 164, 44))
    ellipse(176, 930, 24, 16, (255, 250, 238)); circle(176, 930, 11, (246, 164, 44))
    speckle(60, 40, 790, 990, 1000, [(90, 180, 96), (252, 214, 120)], seed=11, rmax=3.6, alpha=200)
    speckle(450, 0, 0, 1024, 1024, [(255, 220, 180), (40, 24, 30)], seed=5, rmax=1.7, alpha=36)
    

scene()


if __name__ == "__main__":
    write_entry()
