"""Clawd v2: every animation for the bar, drawn pixel by pixel, written to clawd.ase.

Proportions: the official Clawd (12 x 8 units: body 8 x 6, arms 2 x 2 on unit rows 2-3, eyes
1 x 1 on unit row 1 at unit cols 1 and 6, legs 1 x 2 at unit cols 0, 2, 5, 7), at 2 pixels per
unit. Props (laptop, deerstalker, magnifier, headphones, chef hat, pan, thought bubble,
hammer...) are drawn from small pixel stamps. Each tag is a list of frames with their own
durations; "X_loop" plays after "X" once.

    ..\\venv\\Scripts\\python.exe draw-v2.py preview <dir>     # GIF per tag + contact sheet
    ..\\venv\\Scripts\\python.exe draw-v2.py write             # (re)write clawd.ase
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from PIL import Image             # noqa: E402

W, H = 40, 28                     # canvas
BX, BY = 8, 10                    # top-left of the body on the canvas
U = 2                             # pixels per unit
BODY_W, BODY_H, LEG_H = 16, 12, 4
ARM_Y = 4                         # arms on body rows 4-7
LEGS = (0, 2, 5, 7)               # unit columns
EYES = (1, 6)                     # unit columns
GROUND = BY + BODY_H + LEG_H      # first row below the feet (26)

COL = {
    "B": (0xD9, 0x77, 0x57, 255),  # body
    "S": (0xB8, 0x5C, 0x40, 255),  # body shade (hand in front)
    "E": (0x14, 0x14, 0x14, 255),  # eye / outline
    "K": (0x22, 0x22, 0x26, 255),  # dark outline
    "H": (0x8B, 0x5A, 0x2B, 255),  # wood
    "M": (0x9A, 0xA0, 0xA6, 255),  # metal
    "m": (0x6E, 0x74, 0x7A, 255),  # metal shade
    "L": (0xE2, 0xE6, 0xEA, 255),  # metal light / lens
    "w": (0xF4, 0xEF, 0xE6, 110),  # smear
    "W": (0xF8, 0xF6, 0xF0, 255),  # white
    "V": (0xD9, 0xD4, 0xCC, 255),  # white shade (chef hat)
    "Y": (0xF5, 0xC4, 0x51, 255),  # yellow
    "C": (0xF4, 0xEF, 0xE6, 255),  # cream
    "D": (0x2B, 0x2B, 0x30, 255),  # laptop / pan
    "d": (0x4A, 0x4A, 0x52, 255),  # laptop / pan edge
    "T": (0x6A, 0x55, 0x44, 255),  # hat
    "t": (0x45, 0x37, 0x2C, 255),  # hat shade
    "N": (0x1F, 0x3A, 0x70, 255),  # headphones navy
    "n": (0x3A, 0x6E, 0xC0, 255),  # headphones blue
    "P": (0xFF, 0x5C, 0x7A, 255),  # pink
    "G": (0x7D, 0xD3, 0xA0, 255),  # green
    "b": (0x8E, 0xC5, 0xFF, 255),  # light blue
    "R": (0xF0, 0x6A, 0x5F, 255),  # red
    "c": (0x6B, 0x42, 0x26, 255),  # coffee
}


# ------------------------------------------------------------------ drawing helpers
class F:
    """One frame being drawn."""

    def __init__(self):
        self.img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        self.px = self.img.load()

    def put(self, x, y, ch, over=True):
        x, y = int(math.floor(x)), int(math.floor(y))
        if 0 <= x < W and 0 <= y < H and (over or self.px[x, y][3] == 0):
            self.px[x, y] = COL[ch] if isinstance(ch, str) else ch

    def rect(self, x, y, w, h, ch, over=True):
        for j in range(h):
            for i in range(w):
                self.put(x + i, y + j, ch, over)

    def stamp(self, rows, x, y, over=True):
        x, y = int(math.floor(x)), int(math.floor(y))
        for j, row in enumerate(rows):
            for i, ch in enumerate(row):
                if ch != ".":
                    self.put(x + i, y + j, ch, over)

    def over(self, other):
        """Composite other on top of this frame."""
        self.img.alpha_composite(other.img)
        self.px = self.img.load()
        return self


def crab(eyes="open", tilt=0, sunk=0, dy=0, dx=0, arms=("side", "side"), legs=(0, 0, 0, 0),
         squash=False, body=None, look=0):
    """Clawd. eyes: open | blink | closed | happy | down | up | squint_r | wide | hearts |
    shades | x | none. arms (left, right): side | low | up | shrug | none. legs: lift in px per
    leg. tilt: whole crab, < 0 leans back (front up), > 0 forward (back up), in px."""
    f = F()
    bcol = body or COL["B"]
    sq = 1 if squash else 0
    top = BY + sunk + 2 * sq
    for y in range(top, BY + BODY_H):
        for x in range(BX - sq, BX + BODY_W + sq):
            f.put(x, y, bcol)
    arm_y = {"side": ARM_Y, "low": ARM_Y + 1, "up": ARM_Y - 7, "shrug": ARM_Y - 2}
    for side, kind in zip((-1, 1), arms):
        if kind == "none":
            continue
        ax = BX - 4 - sq if side < 0 else BX + BODY_W + sq
        ay = BY + arm_y[kind] + sunk + sq
        if kind == "up":
            ax = BX - 3 - sq if side < 0 else BX + BODY_W + sq - 1
            f.rect(ax, ay, 4, 4, bcol)
            f.rect(ax + (0 if side < 0 else 1), ay + 4, 3, 2, bcol)
        elif kind == "shrug":
            f.rect(ax, ay, 4, 4, bcol)
            f.rect(ax + (0 if side < 0 else 3), ay - 2, 1, 2, bcol)   # palm up
        else:
            f.rect(ax, ay, 4, 4, bcol)
    for i, lc in enumerate(LEGS):
        lift = legs[i] + (2 if squash else 0)
        for y in range(BY + BODY_H, GROUND - lift):
            f.rect(BX + lc * U, y, 2, 1, bcol)
    _eyes(f, eyes, sunk + 2 * sq, look)
    if tilt or dy or dx:
        f = _shift(f, tilt, dy, dx)
    return f


def _eyes(f, kind, dy, look):
    e = "E"
    for k, ec in enumerate(EYES):
        x, y = BX + ec * U + look, BY + U + dy
        if kind in ("none", "shades"):
            continue
        if kind == "open" or (kind in ("squint_r", "brow_r") and k == 0):
            f.rect(x, y, 2, 2, e)
        elif kind == "brow_r":                          # determined: brow over the right eye
            f.rect(x, y, 2, 2, e); f.put(x - 1, y - 2, e); f.put(x, y - 2, e); f.put(x + 1, y - 3, e)
        elif kind == "wide":
            f.rect(x, y - 1, 2, 3, e)
        elif kind == "up":
            f.rect(x, y - 1, 2, 2, e)
        elif kind == "down":
            f.rect(x, y + 1, 2, 2, e)
        elif kind in ("blink", "closed", "squint_r"):
            f.rect(x, y + 1, 2, 1, e)
        elif kind == "happy":                         # ^ ^
            f.put(x - 1, y + 1, e); f.put(x, y, e); f.put(x + 1, y, e); f.put(x + 2, y + 1, e)
        elif kind == "hearts":
            f.stamp(["P.P", "PPP", ".P."], x - 1 + (k == 1), y - 1)
        elif kind == "x":
            f.stamp(["E.E", ".E.", "E.E"], x - 1 + (k == 1), y - 1)
    if kind == "shades":
        y = BY + U + dy
        f.rect(BX + 1, y - 1, BODY_W - 2, 1, "K")
        f.rect(BX + 1, y, 5, 3, "K"); f.rect(BX + BODY_W - 6, y, 5, 3, "K")
        f.put(BX + 2, y, "W"); f.put(BX + BODY_W - 5, y, "W")


def _shift(f, tilt, dy, dx):
    xl, xr = BX - 4, BX + BODY_W + 3

    def rise(x):
        if not tilt:
            return 0
        xs = BX + ((x - BX) // U) * U + U / 2          # whole units step together
        fr = (xs - xl) / (xr - xl) if tilt < 0 else (xr - xs) / (xr - xl)
        return -int(round(abs(tilt) * max(0.0, min(1.0, fr))))
    out = F()
    for x in range(W):
        r = rise(x)
        for y in range(H):
            p = f.px[x, y]
            if p[3]:
                out.put(x + dx, y + r + dy, p)
    out.rise = rise
    return out


# ------------------------------------------------------------------ props
QUESTION = [".YYY.", "Y...Y", "....Y", "...Y.", "..Y..", ".....", "..Y.."]
NOTE = [".YYY", ".Y.Y", ".Y.Y", "YY.Y", "YY.."]
NOTE2 = [".Y.", ".YY", ".Y.", "YY.", "YY."]
HEART = [".PP.PP.", "PPPPPPP", "PPPPPPP", ".PPPPP.", "..PPP..", "...P..."]
HEART_S = ["P.P", "PPP", ".P."]
STAR = [".Y.", "YYY", ".Y."]
ZED = ["CCC", "..C", ".C.", "CCC"]
BUBBLE_L = ["...KKKKKKK...", ".KKWWWWWWWKK.", "KWWWWWWWWWWWK", "KWWWWWWWWWWWK", "KWWWWWWWWWWWK",
            "KWWWWWWWWWWWK", ".KKWWWWWWWKK.", "...KKKKKKK..."]
BUBBLE_M = ["..KKKK..", ".KWWWWK.", "KWWWWWWK", "KWWWWWWK", ".KWWWWK.", "..KKKK.."]
RING = [".KK.", "KWWK", "KWWK", ".KK."]
DOT = ["KK", "KK"]
LAPTOP = [
    "DDDDDDDDDDDDd..",
    "DDDDDDDDDDDDd..",
    "DDDDDDDDDDDDd..",
    "DDDDDWDDDDDDd..",
    "DDDDDDWWDDDDd..",
    "DDDDDWDDWDDDd..",
    "DDDDDDDDDDDDd..",
    ".ddddddddddddd.",
    "..ddddddddddddd",
]
HAT = [
    ".....tt...tt.....",
    "......tt.tt......",
    "....TTTTTTTTT....",
    "...TTtTTTTTtTT...",
    "..TTTTtTTTtTTTT..",
    ".TTTTTTTTTTTTTTT.",
    "ttttttttttttttttt",
    "..ttttttttttttt..",
]
CHEF = [
    "...WWW..WWWW..WW..",
    "..WWWWWWWWWWWWWWW.",
    ".WWWVWWWWVWWWWVWWW",
    ".WWWWWWWWWWWWWWWWW",
    "..WWWVWWWWWVWWWWW.",
    "...VWWWWWWWWWWWV..",
    "...WWWWWWWWWWWWW..",
    "...VVVVVVVVVVVVV..",
]
LENS = [".KKKKK.", "KKbbWKK", "KbbbbWK", "KbbbbbK", "KbbbbbK", "KKbbbKK", ".KKKKK."]
HEADPHONES_BAND = [
    "....NNNNNNNNNNNN....",
    "..NNWWWWWWWWWWWWNN..",
    ".NN..............NN.",
    "NN................NN",
]
CUP = ["NNNN", "NnnN", "NnnN", "NnnN", "NnnN", "NNNN"]
PARTY_HAT = ["...W...", "...P...", "..YPY..", "..PYP..", ".YPYPY.", ".PYPYP.", "YPYPYPY"]
MUG = ["CCCC.", "CccCC", "CCCC.C", "CCCC.", ".CC.."]
BOLT = ["..YY", ".YY.", "YYYY", ".YY.", "YY..", "Y..."]
DROP = [".b.", "bbb", "bbb", ".b."]
CONFETTI = "YGbPCR"
PAN = {                                              # handle on the left, pan to the right
    "flat": ["...dDDDDDDd", "KKKDDDDDDDD", "....DDDDDD."],
    "flick": ["........dDD", "......dDDDD", "...KdDDDDD.", "KKK.DDDD..."],
}


def question(f, t, x=30, y=2):
    f.stamp(QUESTION, x, y + (1 if int(t / 0.3) % 2 else 0))


def confetti(f, t, n=16, x0=16, y0=6, spread=1.0):
    for i in range(n):
        vx = ((i * 37) % 15 - 7) * 1.9 * spread
        vy = -16 - (i * 53 % 7) * 1.3
        tt = t - (i % 3) * 0.06
        if tt <= 0:
            continue
        x, y = x0 + vx * tt, y0 + vy * tt + 24 * tt * tt
        if y < GROUND:
            f.put(x, y, CONFETTI[i % len(CONFETTI)], over=False)


# ------------------------------------------------------------------ hammer (working)
def hammer(f, grip, angle, handle=6, head=(5, 3)):
    a = math.radians(angle)
    ux, uy = math.sin(a), -math.cos(a)
    vx, vy = math.cos(a), math.sin(a)
    gx, gy = grip[0] + 0.5, grip[1] + 0.5
    for i in range(1, handle + 1):
        f.put(gx + ux * i, gy + uy * i, "H")
    hw, hl = head
    cx, cy = gx + ux * (handle + hl / 2), gy + uy * (handle + hl / 2)
    for y in range(H):
        for x in range(W):
            ddx, ddy = x + 0.5 - cx, y + 0.5 - cy
            along, across = ddx * ux + ddy * uy, ddx * vx + ddy * vy
            if abs(along) <= hl / 2 and abs(across) <= hw / 2:
                f.put(x, y, "L" if across > hw / 2 - 1.05 else ("m" if across < -hw / 2 + 1.05 else "M"))
    return cx, cy, (vx, vy)


WORKING = [   # (angle, tilt, sunk, eyes, smear-from, impact, ms)
    (0,    0, 0, "open",    None, 0, 110),
    (-30, -3, 0, "up",      None, 0, 120),
    (-34, -3, 0, "up",      None, 0, 130),
    (5,   -1, 0, "open",    -30,  0, 40),
    (45,   2, 0, "open",    5,    0, 40),
    (75,   3, 0, "closed",  40,   0, 40),
    (95,   3, 2, "closed",  70,   1, 70),
    (95,   3, 2, "closed",  None, 2, 130),
    (95,   2, 1, "open",    None, 3, 90),
    (78,   0, 0, "open",    None, 4, 110),
    (88,   0, 0, "open",    None, 0, 110),
]
IMPACT = {
    1: [((0, 0), "W"), ((-1, 0), "Y"), ((1, 0), "Y"), ((0, 1), "Y"), ((0, -1), "Y"),
        ((-2, -2), "Y"), ((2, -2), "Y"), ((-2, 2), "Y"), ((2, 2), "Y")],
    2: [((-3, -2), "Y"), ((3, -2), "Y"), ((-3, 2), "Y"), ((3, 3), "Y"), ((0, 3), "W"), ((-1, -3), "W")],
    3: [((-4, -4), "Y"), ((4, -4), "Y"), ((-4, 3), "Y"), ((5, 2), "W")],
    4: [((-5, -6), "Y"), ((5, -5), "Y")],
}


def working():
    out, t = [], 0
    for ang, tilt, sunk, eyes, smear_from, impact, ms in WORKING:
        body = crab(eyes, tilt=tilt, sunk=sunk)
        rise = getattr(body, "rise", lambda x: 0)
        gx = BX + BODY_W + 3
        grip = (gx, BY + ARM_Y + sunk + 1 + rise(gx))
        behind = ang < 20                              # raised: the hammer is behind him
        f = F() if behind else body
        if smear_from is not None:
            for k in range(25):
                a = math.radians(smear_from + (ang - smear_from) * k / 24)
                for rad in (8.0, 9.5):
                    f.put(grip[0] + 0.5 + rad * math.sin(a), grip[1] + 0.5 - rad * math.cos(a), "w", over=False)
        cx, cy, (vx, vy) = hammer(f, grip, ang)
        if behind:
            f.over(body)
        fx, fy = round(cx + vx * 2.5 - 1), round(cy + vy * 2.5)
        for (ddx, ddy), ch in IMPACT.get(impact, []):
            f.put(fx + ddx, fy + ddy, ch, over=False)
        if (t // 450) % 2 == 0:
            f.rect(33, GROUND - 1, 3, 1, "C")              # typing cursor
        out.append((f, ms))
        t += ms
    return out


# ------------------------------------------------------------------ other animations
def idle():
    seq = [("open", 0, "side", 900), ("open", 0, "low", 500), ("open", 0, "side", 600),
           ("blink", 0, "side", 90), ("open", 0, "side", 700), ("open", 1, "side", 700),
           ("blink", 1, "side", 90), ("open", 1, "side", 500), ("open", 0, "side", 300)]
    return [(crab(e, look=lk, arms=(a, a)), ms) for e, lk, a, ms in seq]


def thinking():
    """Hand on chin, thought bubble growing, then dots appearing (thinking_loop)."""
    def base(eyes="up"):
        f = crab(eyes, arms=("side", "none"), look=1)
        f.stamp([".SS.", "SBBS", "SBBS", ".SBS", "..SS"], BX + 11, BY + 6)   # hand on chin
        return f
    intro = []
    f = base(); f.stamp(DOT, 25, 9); intro.append((f, 140))
    f = base(); f.stamp(DOT, 25, 9); f.stamp(RING, 26, 6); intro.append((f, 140))
    f = base(); f.stamp(DOT, 25, 9); f.stamp(RING, 26, 6); f.stamp(BUBBLE_M, 29, 1); intro.append((f, 160))
    loop = []
    for n, eyes, ms in ((0, "up", 260), (1, "up", 320), (2, "up", 320), (3, "up", 320),
                        (3, "blink", 90), (3, "up", 420)):
        f = base(eyes)
        f.stamp(DOT, 25, 9); f.stamp(RING, 26, 6)
        f.stamp(BUBBLE_L, 27, 1)
        for i in range(n):
            f.rect(30 + i * 3, 5 - (i % 2), 2, 2, "B")
        loop.append((f, ms))
    return intro, loop


def typing():
    out = []
    seq = [(1, 0, "down", 110), (0, 1, "down", 110), (0, 0, "down", 110), (0, 1, "down", 110),
           (1, 0, "down", 110), (0, 0, "down", 260), (0, 0, "blink", 90), (1, 0, "down", 110),
           (0, 1, "down", 110), (1, 0, "down", 110), (0, 0, "down", 300)]
    for ld, rd, eyes, ms in seq:
        f = crab(eyes, arms=("none", "none"))
        f.stamp(LAPTOP, 4, 16)
        f.stamp(["SSSS", "SBBS", "SSSS"], 3, 13 + ld)          # left hand over the lid
        f.stamp(["SSSS", "SBBS", "SSSS"], 17, 21 + rd)         # right hand on the keys
        if ld or rd:
            f.put(17 if rd else 8, 25, "W")              # key click
        out.append((f, ms))
    return out


def searching():
    out = []
    seq = [(0, 0, 0, "squint_r", 260), (1, -1, 0, "squint_r", 220), (2, 0, 1, "squint_r", 220),
           (1, 1, 1, "squint_r", 220), (0, 0, 0, "squint_r", 220), (0, 0, 0, "blink", 90),
           (-1, 0, 0, "squint_r", 260)]
    for lx, ly, tilt, eyes, ms in seq:
        f = crab(eyes, arms=("side", "none"), tilt=tilt)
        f.stamp(HAT, BX - 1, BY - 7)
        hx, hy = 27 + lx, 11 + ly                        # lens top-left
        f.rect(BX + BODY_W, BY + 7, 4, 3, "B")           # arm up to the handle
        f.put(hx + 1, hy + 7, "H"); f.put(hx, hy + 8, "H"); f.put(hx - 1, hy + 9, "H")
        f.stamp(LENS, hx, hy)
        out.append((f, ms))
    return out


def cooking():
    """Chef hat, tossing in a pan: the food flies up and lands back."""
    out = []
    # (pan pose, pan dy, food points [(x, y)], tilt, ms)
    seq = [("flat", 0, [(29, 13), (31, 13), (33, 13)], 0, 180),
           ("flat", 1, [(29, 14), (31, 14), (33, 14)], 0, 90),
           ("flick", -1, [(30, 9), (32, 8), (34, 10)], -1, 80),
           ("flick", -1, [(29, 5), (32, 3), (35, 6)], -1, 90),
           ("flat", 0, [(28, 3), (32, 1), (36, 4)], 0, 110),
           ("flat", 0, [(28, 6), (32, 4), (35, 7)], 0, 90),
           ("flat", 0, [(29, 10), (31, 8), (34, 10)], 0, 80),
           ("flat", 1, [(29, 13), (31, 13), (33, 13)], 1, 90),
           ("flat", 0, [(29, 13), (31, 13), (33, 13)], 0, 200)]
    for pose, pdy, food, tilt, ms in seq:
        f = crab("brow_r", arms=("side", "none"), tilt=tilt)
        f.stamp(CHEF, BX - 1, BY - 8)
        f.rect(BX + BODY_W, BY + ARM_Y + 1, 3, 3, "B")    # arm out to the pan
        f.stamp(PAN[pose], BX + BODY_W + 2, BY + ARM_Y + 3 + pdy - (1 if pose == "flick" else 0))
        for i, (x, y) in enumerate(food):
            f.rect(x, y, 2, 2 if i != 1 else 1, "Y", over=False)
        out.append((f, ms))
    return out


def attention():
    out = []
    seq = [("wide", "side", 0, (0, 0, 0, 0), 300), ("wide", "side", 0, (0, 0, 0, 2), 150),
           ("wide", "side", 0, (0, 0, 0, 0), 150), ("open", "shrug", 1, (0, 0, 0, 0), 90),
           ("open", "shrug", 1, (0, 0, 0, 0), 520), ("open", "side", 0, (0, 0, 0, 0), 90),
           ("blink", "side", 0, (0, 0, 0, 0), 90)]
    t = 0
    for eyes, arms, sunk, legs, ms in seq:
        f = crab(eyes, arms=(arms, arms), sunk=sunk, legs=legs)
        question(f, t / 1000)
        out.append((f, ms))
        t += ms
    return out


def happy():
    """Two hops with squash and a confetti burst; then happy_loop holds up a waving flag."""
    hops = [(0, True, 70), (-3, False, 60), (-6, False, 70), (-7, False, 80), (-6, False, 70),
            (-3, False, 60), (0, True, 70), (0, False, 60), (-3, False, 60), (-4, False, 80),
            (-3, False, 60), (0, True, 70), (0, False, 120)]
    out, t = [], 0
    for dy, sq, ms in hops:
        f = crab("happy", dy=dy, squash=sq, arms=("up", "up") if dy < 0 else ("side", "side"),
                 legs=(1, 1, 1, 1) if dy < -2 else (0, 0, 0, 0))
        confetti(f, t + 0.05)
        out.append((f, ms))
        t += ms / 1000
    loop = []
    for k, ms in ((0, 220), (1, 220), (0, 220), (1, 220)):
        f = crab("happy", arms=("side", "up"))
        f.rect(27, 2, 1, 14, "C")                         # pole, in his raised hand
        for i in range(6):
            for j in range(4):
                yo = (1 if (i + k) % 2 else 0) if i > 1 else 0
                f.put(28 + i, 2 + j + yo, "W" if (i + j) % 2 == 0 else "K")
        if k:
            f.stamp(STAR, 2, 4)
        loop.append((f, ms))
    return out, loop


def sleepy():
    out = []
    for k in range(8):
        f = crab("closed", sunk=1 if k % 4 >= 2 else 0, arms=("low", "low"))
        for z in range(2):
            ph = ((k + z * 4) % 8) / 8
            f.stamp(ZED, 26 + ph * 6, 8 - ph * 8)
        out.append((f, 330))
    return out


def jam():
    out = []
    for k, (tilt, sunk, ms) in enumerate(((1, 0, 230), (0, 1, 230), (-1, 0, 230), (0, 1, 230))):
        f = crab("closed", tilt=tilt, sunk=sunk, arms=("low", "low"))
        band = F()
        band.stamp(HEADPHONES_BAND, BX - 2, BY - 4 + sunk)
        band.stamp(CUP, BX - 4, BY + 1 + sunk); band.stamp(CUP, BX + BODY_W, BY + 1 + sunk)
        if tilt:
            band = _shift(band, tilt, 0, 0)
        f.over(band)
        for i, note in enumerate((NOTE, NOTE2)):
            ph = ((k + i * 2) % 4) / 4
            f.stamp(note, 28 + i * 5 + ph * 2, 6 - ph * 6 + i * 2)
        out.append((f, ms))
    return out


def love():
    out = []
    for k, (dy, ms) in enumerate(((0, 160), (-2, 160), (0, 160), (0, 300))):
        f = crab("hearts", dy=dy)
        ph = k / 4
        f.stamp(HEART, 27 + ph * 2, 6 - ph * 6)
        f.stamp(HEART_S, 33, 12 - ph * 6)
        out.append((f, ms))
    return out


def dance():
    out = []
    for tilt, arms, legs in ((-2, ("up", "side"), (0, 2, 0, 0)), (0, ("side", "side"), (0, 0, 0, 0)),
                             (2, ("side", "up"), (0, 0, 2, 0)), (0, ("side", "side"), (0, 0, 0, 0))):
        out.append((crab("happy", tilt=tilt, arms=arms, legs=legs), 150))
    return out


def cool():
    out = []
    for k, ms in enumerate((90, 90, 90, 90, 300, 160, 160, 160, 600)):
        f = crab("open" if k < 4 else "shades", dy=1 if k in (5, 7) else 0)
        if k < 4:                                         # shades slide down
            g = F()
            _eyes(g, "shades", -(8 - k * 2), 0)
            f.over(g)
        if k == 6:
            f.put(BX + 3, BY + 2, "W"); f.put(BX + 4, BY + 1, "W")
        out.append((f, ms))
    return out


def wave():
    out = []
    for k in range(4):
        f = crab("happy", arms=("side", "up" if k % 2 == 0 else "shrug"))
        if k % 2 == 0:
            f.put(30, 8, "C"); f.put(31, 10, "C")
        out.append((f, 140))
    return out


def dizzy():
    out = []
    for k in range(8):
        f = crab("x", tilt=(1 if k % 4 < 2 else -1))
        for i in range(3):
            a = k / 8 * 2 * math.pi + i * 2.094
            f.stamp(STAR, 15 + 10 * math.cos(a), 4 + 2 * math.sin(a))
        out.append((f, 90))
    return out


def party():
    out = []
    for k in range(10):
        dy = -2 if k % 2 == 0 else 0
        f = crab("happy", dy=dy, arms=("up", "up"))
        f.stamp(PARTY_HAT, BX + 5, BY - 7 + dy)
        confetti(f, (k % 5) * 0.08 + 0.05, n=18, x0=16, y0=0, spread=1.3)
        out.append((f, 110))
    return out


def coffee():
    out = []
    for k in range(6):
        f = crab("closed" if k < 3 else "open", arms=("side", "none"))
        f.rect(BX + BODY_W, BY + 5, 3, 3, "B")
        f.stamp(MUG, BX + BODY_W + 2, BY + 3)
        for i in range(2):
            ph = ((k + i * 3) % 6) / 6
            f.put(BX + BODY_W + 3 + i * 2 + (1 if ph > 0.5 else 0), BY + 2 - ph * 6,
                  (255, 255, 255, int(200 * (1 - ph))))
        out.append((f, 200))
    return out


def charged():
    out = []
    for k in range(4):
        f = crab("happy", arms=("up", "up"), body=COL["Y"] if k % 2 else None)
        f.stamp(BOLT, 30, 6 - (k % 2))
        out.append((f, 110))
    return out


def worried():
    out = []
    for k in range(6):
        f = crab("wide", dx=(1 if k % 2 else 0))
        f.stamp(DROP, 5, 6 + k)
        out.append((f, 120))
    return out


def all_tags():
    th_intro, th_loop = thinking()
    hp, hp_loop = happy()
    return [
        ("idle", idle()), ("thinking", th_intro), ("thinking_loop", th_loop), ("typing", typing()),
        ("searching", searching()), ("cooking", cooking()), ("working", working()),
        ("attention", attention()), ("happy", hp), ("happy_loop", hp_loop), ("sleepy", sleepy()),
        ("jam", jam()), ("worried", worried()), ("love", love()), ("dance", dance()),
        ("cool", cool()), ("wave", wave()), ("dizzy", dizzy()), ("party", party()),
        ("coffee", coffee()), ("charged", charged()),
    ]


# ------------------------------------------------------------------ output
def save_gif(frames, path, scale=10):
    out = []
    for f, _ms in frames:
        bg = Image.new("RGBA", (W, H), (34, 36, 48, 255))
        bg.alpha_composite(f.img)
        out.append(bg.resize((W * scale, H * scale), Image.NEAREST).convert("RGB"))
    out[0].save(path, save_all=True, append_images=out[1:], duration=[m for _f, m in frames],
                loop=0, disposal=1)


def save_sheet(tags, path, scale=5):
    cols = max(len(fr) for _n, fr in tags)
    sheet = Image.new("RGBA", (cols * W * scale, len(tags) * H * scale), (34, 36, 48, 255))
    for r, (_n, frames) in enumerate(tags):
        for c, (f, _ms) in enumerate(frames):
            sheet.alpha_composite(f.img.resize((W * scale, H * scale), Image.NEAREST),
                                  (c * W * scale, r * H * scale))
    sheet.save(path)


def write(path):
    import clawd_art
    frames, tags = [], []
    for name, fr in all_tags():
        tags.append((name, len(frames), len(frames) + len(fr) - 1))
        frames += [(f.img, ms) for f, ms in fr]
    clawd_art.write_aseprite(path, frames, tags, [c for c in COL.values() if c[3] == 255])
    return len(frames), len(tags)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "preview":
        d = sys.argv[2]
        os.makedirs(d, exist_ok=True)
        tags = all_tags()
        for name, fr in tags:
            save_gif(fr, os.path.join(d, name + ".gif"))
        save_sheet(tags, os.path.join(d, "sheet.png"))
        print("preview in", d)
    elif cmd == "write":
        path = os.path.join(HERE, "clawd.ase")
        n, k = write(path)
        print(f"wrote {path}: {n} frames, {k} tags")
    else:
        print(__doc__)
