"""Clawd, the pixel Claude Code mascot, for the glass media bar's crab card.

Python/PIL port of Sources/Widgets/Clawd.swift and the poke pool of ClaudeWidgets.swift from
ClaudeBar (https://github.com/DanielIbraev/claude-touch-bar), MIT License,
Copyright (c) 2026 Daniel Ibraev. Full licence text: third_party/claudebar/LICENSE.
Changes: drawing goes to a PIL RGBA layer instead of a CGContext; hard hat / hammer intro left out;
pokes take a small dict instead of ClaudeBar's Env.

Grid: 16 x 10 square pixels. Body cols 2-13 / rows 0-7, eyes at cols 4 & 11 (rows 2-3),
arms cols 0-1 & 14-15 (rows 4-5), legs at cols 3, 5, 10, 12 (rows 8-9). Effects reach to
about col 19 on the right and row -4 above.
"""
import math
import random
from datetime import datetime

from PIL import ImageDraw


def _rgb(h, a=255):
    return ((h >> 16) & 255, (h >> 8) & 255, h & 255, a)


ORANGE = _rgb(0xD97757)
ORANGE_LIGHT = _rgb(0xF0A285)
CREAM = _rgb(0xF4EFE6)
GREEN = _rgb(0x7DD3A0)
AMBER = _rgb(0xF5C451)
RED = _rgb(0xF06A5F)
BLUE = _rgb(0x8EC5FF)
HEART = _rgb(0xFF5C7A)
ACCENT = ORANGE
EYE = _rgb(0x141414)

MOODS = ("idle", "working", "happy", "attention", "sleepy", "love", "worried", "dance",
         "cool", "wave", "dizzy", "party", "jam", "coffee", "charged")
COLS, ROWS = 16, 10


def _alpha(c, a):
    return (c[0], c[1], c[2], max(0, min(255, int(a * 255))))


class Clawd:
    def __init__(self, body=ORANGE):
        self.body_color = body
        self.mood = "idle"
        self.mood_start = 0.0
        self.next_blink = 0.0
        self.blink_start = -10.0
        self.look_x = 0
        self.next_look = 0.0
        self.wiggle_until = 0.0
        self.next_wiggle = 3.0
        self.shuffle_start = -10.0         # idle "shuffle in place" (a few quick steps)
        self.next_shuffle = 2.0

    def set_mood(self, mood, t):
        if mood != self.mood:
            self.mood = mood
            self.mood_start = t

    def _tick_idle(self, t):
        if t > self.next_blink:
            self.blink_start = t
            self.next_blink = t + random.uniform(2.4, 5.5)
            if random.random() < 0.15:
                self.next_blink = t + 0.3        # double blink now and then
        if t > self.next_look:
            self.next_look = t + random.uniform(1.4, 4)
            self.look_x = random.choice([0, 0, -1, 1]) if self.mood in ("idle", "worried") else 0
        if self.mood == "idle" and t > self.next_wiggle:
            self.wiggle_until = t + 0.35
            self.next_wiggle = t + random.uniform(5, 10)
        if self.mood == "idle" and t > self.next_shuffle:
            self.shuffle_start = t
            self.next_shuffle = t + random.uniform(3, 7)

    def draw(self, layer, ox, oy, p, t):
        """Draw onto an RGBA layer (transparent where nothing is drawn); (ox, oy) is the grid's
        top-left in layer pixels, p the size of one sprite pixel in layer pixels."""
        mood = self.mood
        mt = t - self.mood_start
        self._tick_idle(t)
        d = ImageDraw.Draw(layer)
        dx = dy = 0
        arm_l = arm_r = 0                  # 0 = down (rows 4-5), 1 = up (rows 2-3)
        legs = [2, 2, 2, 2]
        body = self.body_color
        top = 0
        shrug = False
        wide = 0                           # 1 = squashed: body one pixel wider on each side
        squash = lambda: (1, 1, 1, [1, 1, 1, 1])   # (dy, top, wide, legs)

        if mood == "idle":
            if t < self.wiggle_until:
                arm_r = 1
            st = t - self.shuffle_start
            if st < 1.2:                   # shuffle: step left, step right, back
                step = int(st * 6)
                legs = [2, 1, 2, 1] if step % 2 == 0 else [1, 2, 1, 2]
                dx = [0, -1, -1, 0, 1, 1, 0, 0][min(step, 7)]
        elif mood == "working":
            step = int(t * 6) % 2
            legs = [2, 1, 2, 1] if step == 0 else [1, 2, 1, 2]
            hammer = 0
            if mt < 0.5:                   # "!" startle hop when a prompt arrives
                dy = -1 if mt < 0.22 else 0
                arm_l = arm_r = 1
            else:                          # hammering away: raise, strike
                hammer = 1 if ((mt - 0.5) % 0.55) < 0.33 else 2
                arm_r = 1 if hammer == 1 else 0
        elif mood == "happy":
            if mt < 1.8:                   # two hops: squash, jump, land
                f = (mt % 0.9) / 0.9
                if f < 0.2 or f > 0.92:
                    dy, top, wide, legs = squash()
                else:
                    dy = -int(round(math.sin((f - 0.2) / 0.72 * math.pi) * 3))
                    arm_l = arm_r = 1
            else:                          # holds up the finish flag
                arm_r = 1
                if int(mt * 2) % 2 == 0:
                    legs = [2, 1, 2, 2]
        elif mood == "attention":
            sh = (t % 1.6) / 1.6           # shrug: shoulders up, head sinks, hold, drop
            if 0.1 < sh < 0.55:
                shrug = True
                top = 1
                self.look_x = 0
            else:
                legs = [2, 2, 1, 2] if int(t * 4) % 2 == 0 else [2, 2, 2, 2]   # foot tapping
        elif mood == "sleepy":
            if t % 2.6 < 1.3:
                top = 1                    # slow breathing
        elif mood == "love":
            if mt < 1.5:
                dy = -int(round(abs(math.sin(mt * math.pi * 2)) * 1.4))
        elif mood == "worried":
            dx = 0 if int(t * 10) % 2 == 0 else 1
            if int(t * 10) % 4 == 0:
                dx = 0
        elif mood == "dance":
            b = int(t * 4) % 2
            arm_l, arm_r = b, 1 - b
            dx = -1 if b == 0 else 1
            dy = -1 if int(t * 8) % 2 == 0 else 0
        elif mood == "cool":
            if int(mt * 2.5) % 2 == 1 and mt < 2:
                dy = 1                     # slow nod
            arm_r = 1 if 0.4 < mt < 1.2 else 0   # adjusts the shades
        elif mood == "wave":
            arm_r = int(t * 7) % 2
        elif mood == "dizzy":
            dx = [0, 1, 0, -1][int(t * 6) % 4]
        elif mood == "party":
            arm_l = arm_r = 1
            dy = -1 if int(t * 5) % 2 == 0 else 0
            if dy < 0:
                legs = [1, 1, 1, 1]
        elif mood == "jam":
            dy = 0 if int(t * 4.3) % 2 == 0 else 1     # head-bob on the beat
            arm_l = int(t * 4.3) % 2
        elif mood == "coffee":
            arm_r = 1
        elif mood == "charged":
            body = AMBER if int(t * 8) % 2 == 0 else self.body_color
            arm_l = arm_r = 1

        bx, by = ox + dx * p, oy + dy * p

        def px(c, r, w, h, col):
            x0, y0 = bx + c * p, by + r * p
            d.rectangle([round(x0), round(y0), round(x0 + w * p) - 1, round(y0 + h * p) - 1], fill=col)

        # body (rows 0-6), arms, long legs (rows 7-9; legs value 2 = full 3 rows, 1 = lifted)
        px(2 - wide, top, 12 + 2 * wide, 7 - top, body)
        if shrug:                          # shoulders up, palms up
            px(0, 1, 2, 2, body); px(14, 1, 2, 2, body)
            px(-1, 0, 1, 2, body); px(16, 0, 1, 2, body)
        else:
            px(0 - wide, 2 if arm_l else 4, 2, 2, body)
            px(14 + wide, 2 if arm_r else 4, 2, 2, body)
        for i, c in enumerate((3, 5, 10, 12)):
            if legs[i] > 0:
                px(c, 7, 1, legs[i] + 1, body)

        if mood == "working" and hammer == 1:      # raised over his head (from ClaudeBar)
            px(16, -1, 1, 4, _rgb(0x8B5A2B)); px(15, -3, 3, 2, _rgb(0x9AA0A6)); px(15, -3, 3, 1, _rgb(0xC9CED3))
        elif mood == "working" and hammer == 2:    # swung down in front
            px(16, 5, 3, 1, _rgb(0x8B5A2B)); px(19, 3, 2, 4, _rgb(0x9AA0A6)); px(19, 3, 1, 4, _rgb(0xC9CED3))

        # eyes
        el, er = 4 + self.look_x, 11 + self.look_x
        blinking = t - self.blink_start < 0.13
        if mood in ("happy", "dance", "party", "jam", "wave"):        # ^ ^
            for e in (el, er):
                px(e - 1, 3, 1, 1, EYE); px(e, 2, 1, 1, EYE); px(e + 1, 3, 1, 1, EYE)
        elif mood == "cool":                                         # pixel shades
            px(2, 2, 5, 2, EYE); px(9, 2, 5, 2, EYE); px(7, 2, 2, 1, EYE)
            px(3, 2, 1, 1, (255, 255, 255, 140)); px(10, 2, 1, 1, (255, 255, 255, 140))
        elif mood == "dizzy":                                        # eyes rolling
            k = int(t * 6) % 4
            o1 = [(0, 0), (1, 0), (1, 1), (0, 1)][k]
            o2 = [(1, 1), (0, 1), (0, 0), (1, 0)][k]
            px(4 + o1[0], 2 + o1[1], 1, 1, EYE); px(11 + o2[0], 2 + o2[1], 1, 1, EYE)
        elif mood in ("coffee", "sleepy"):                           # sleepy lids
            px(3, 3, 2, 1, EYE); px(11, 3, 2, 1, EYE)
        elif mood == "charged":
            px(4, 2, 1, 2, EYE); px(11, 2, 1, 2, EYE); px(5, 2, 1, 1, EYE); px(12, 2, 1, 1, EYE)
        elif mood == "love":                                         # heart eyes
            for e in (4, 11):
                px(e - 1, 1, 1, 1, HEART); px(e + 1, 1, 1, 1, HEART)
                px(e - 1, 2, 3, 1, HEART); px(e, 3, 1, 1, HEART)
        elif mood == "attention":                                    # wide eyes
            px(4, 2, 1, 2, EYE); px(11, 2, 1, 2, EYE)
            px(5, 2, 1, 2, EYE); px(10, 2, 1, 2, EYE)
        elif mood == "working":                                      # looking ahead
            r = 3 if blinking else 2
            px(5, r, 1, 1 if blinking else 2, EYE); px(12, r, 1, 1 if blinking else 2, EYE)
        else:
            if blinking:
                px(el, 3, 1, 1, EYE); px(er, 3, 1, 1, EYE)
            else:
                px(el, 2, 1, 2, EYE); px(er, 2, 1, 2, EYE)

        # extras, relative to the undisplaced origin so they don't jitter
        def epx(c, r, w, h, col, scale=1.0):
            q = p * scale
            x0, y0 = ox + c * q, oy + r * q
            d.rectangle([round(x0), round(y0), max(round(x0), round(x0 + w * q) - 1),
                         max(round(y0), round(y0 + h * q) - 1)], fill=col)

        if mood == "happy":
            if mt < 2.6:                                             # confetti burst
                colors = [AMBER, GREEN, BLUE, HEART, CREAM]
                for i in range(16):
                    vx = ((i * 37) % 15 - 7) * 1.6
                    vy = -7 - (i * 53 % 7) * 0.6
                    tt = max(0.0, mt - (i % 3) * 0.15)
                    c = 7.5 + vx * tt
                    r = -1 + vy * tt + 8 * tt * tt
                    if tt > 0 and r < 7 and not (1.5 < c < 14.5 and dy - 0.5 < r < dy + 8):   # not over him
                        a = 1 if mt < 1.6 else (2.6 - mt)
                        epx(c, r, 0.7, 0.7, _alpha(colors[i % 5], a))
            if mt >= 1.8:                                            # waving checkered flag
                epx(15.9, -3.4, 0.6, 8.4, CREAM)                         # pole, top above the head
                wave = int(mt * 5) % 2
                for col in range(4):
                    yo = -3.4 + (0.5 if (col + wave) % 2 else 0) * (col > 0)
                    for row in range(3):
                        ink = CREAM if (col + row) % 2 == 0 else (60, 60, 60, 255)
                        epx(16.5 + col * 0.95, yo + row * 0.95, 0.95, 0.95, ink)
        elif mood == "attention":                                    # bobbing "?"
            yo = -1.6 + (0.5 if int(t * 2) % 2 else 0)
            q = 0.7
            for c, r in ((1, 0), (2, 0), (0, 1), (3, 1), (3, 2), (2, 3), (1, 4), (1, 6)):
                epx(17.3 / q + c, yo / q + r, 1, 1, AMBER, q)
        elif mood == "sleepy":                                       # drifting "z"
            ph = (t * 0.5) % 1
            q = 0.6
            zc, zr = 16.5 / q + ph * 2, (3 - ph * 4) / q
            col = _alpha(CREAM, math.sin(ph * math.pi))
            epx(zc, zr, 4, 1, col, q); epx(zc + 2, zr + 1, 1, 1, col, q)
            epx(zc + 1, zr + 2, 1, 1, col, q); epx(zc, zr + 3, 4, 1, col, q)
        elif mood == "love":                                         # floating heart
            ph = (mt * 0.8) % 1
            q = 0.6
            c, r = 16.5 / q, (4 - ph * 5) / q
            col = _alpha(HEART, 1 - ph)
            epx(c, r, 1, 1, col, q); epx(c + 2, r, 1, 1, col, q)
            epx(c, r + 1, 3, 1, col, q); epx(c + 1, r + 2, 1, 1, col, q)
        elif mood == "worried":                                      # sweat drops
            ph = (t * 0.9) % 1
            epx(1, -0.5 + ph * 2, 1, 1, BLUE)
            epx(1, 0.5 + ph * 2, 1, 1, _alpha(BLUE, 0.6))
        elif mood == "cool":
            if 0.6 < mt < 1.6 and int(mt * 10) % 2 == 0:
                epx(13, 1.6, 1, 1, (255, 255, 255, 255))             # glint
        elif mood == "wave":
            if int(t * 7) % 2 == 1:
                epx(16.6, 0.5, 0.6, 0.6, CREAM); epx(17.4, 1.6, 0.6, 0.6, CREAM)
        elif mood == "dizzy":                                        # orbiting stars
            for i in range(3):
                a = t * 4 + i * 2.094
                epx(7.5 + 9.5 * math.cos(a), 1 + 0.9 * math.sin(a), 1, 1, CREAM if i == 1 else AMBER)
        elif mood == "party":                                        # hat + confetti
            epx(7, -1, 2, 1, AMBER)
            epx(6, 0, 4, 1, BLUE); epx(5, 1, 6, 1, HEART)
            epx(7, 0, 1, 1, CREAM)
            colors = [AMBER, GREEN, BLUE, HEART, CREAM]
            for i in range(12):
                seed = i * 7.31
                fall = (mt * (1.1 + (i % 4) * 0.25) + seed % 1) % 1.4
                c = (seed * 13) % 22 - 3 + math.sin(mt * 3 + seed) * 0.8
                epx(c, fall * 10 - 4, 0.7, 0.7, colors[i % len(colors)])
        elif mood == "jam":                                          # music notes
            for i in range(2):
                ph = (mt * 0.9 + i * 0.5) % 1
                q = 0.6
                c, r = (16.4 + i * 1.6) / q, (5 - ph * 7) / q
                col = _alpha(CREAM if i == 0 else AMBER, 1 - ph)
                epx(c, r + 3, 2, 2, col, q); epx(c + 1, r, 1, 3, col, q); epx(c + 2, r, 1, 1, col, q)
        elif mood == "coffee":                                       # mug + steam
            epx(15.5, 3, 3, 3, CREAM); epx(16, 3.5, 2, 1, _rgb(0x6B4226)); epx(18.5, 3.6, 0.8, 1.6, CREAM)
            for i in range(2):
                ph = (mt * 0.7 + i * 0.5) % 1
                epx(16 + i + math.sin(ph * 6) * 0.4, 2 - ph * 3, 0.6, 0.6, (255, 255, 255, int(153 * (1 - ph))))
        elif mood == "charged":                                      # lightning bolt
            yo = 0 if int(t * 8) % 2 == 0 else -0.3
            for c, r in ((18, 0), (17.5, 1), (17, 2), (17, 3), (18, 3), (18.5, 3), (18, 4), (17.5, 5)):
                epx(c, r + yo, 1, 1, AMBER)
        elif mood == "working":
            if mt < 0.5:                                             # startle "!"
                epx(17, -1, 1, 3, CREAM); epx(17, 3, 1, 1, CREAM)
            elif hammer == 2 and ((mt - 0.5) % 0.55) < 0.45:          # impact sparks
                k = ((mt - 0.5) % 0.55 - 0.33) / 0.12
                for sx, sy in ((-1, -0.6), (1, -0.8), (1.4, 0.2)):
                    epx(19.7 + dx + sx * (0.8 + k * 1.2), 7.4 + sy * (0.6 + k), 0.6, 0.6, AMBER)
            epx(17.6, 8.6, 2.2, 0.8, CREAM if int(t * 2.5) % 2 == 0 else _alpha(CREAM, 0.35))  # cursor

def _lighten(c):
    return tuple(min(255, int(v + (255 - v) * 0.35)) for v in c[:3]) + (255,)


# ------------------------------------------------------------------ pokes (tap reactions)
class Pokes:
    """What Clawd does when tapped: mostly random, but he notices what's going on (music,
    late night, morning, charging, a nearly full 5-hour limit). Tap fast for secrets."""

    def __init__(self):
        self.taps = []
        self.last = None

    def poke(self, t, env):
        """env: {"music": "artist or title" or "", "charging": bool, "battery": int|None,
        "five_pct": float|None}. Returns (mood, until, quip)."""
        self.taps = [x for x in self.taps if t - x < 2] + [t]
        if len(self.taps) >= 5:
            self.taps = []
            return "party", t + 4.5, "secret party unlocked!"
        if len(self.taps) == 3:
            return "dizzy", t + 2.6, "whoa… the room is spinning"
        hour = datetime.now().hour
        pool = [("love", "hi friend ♥"), ("dance", "dance break!"), ("cool", "deal with it"),
                ("wave", "hey there!"), ("happy", "you're doing great")]
        if env.get("music"):
            pool += [("jam", f"♪ vibing to {env['music']}")]
        if hour < 5:
            pool += [("sleepy", f"it's {12 if hour == 0 else hour} AM… bed soon?")]
        elif hour < 11:
            pool += [("coffee", "coffee first"), ("coffee", "good morning!")]
        if env.get("charging") and env.get("battery") is not None:
            pool.append(("charged", f"charging up ⚡ {env['battery']}%"))
        fp = env.get("five_pct")
        if fp is not None and fp >= 80:
            pool.append(("worried", f"5-hour limit at {int(fp)}%… pace yourself"))
        choices = [x for x in pool if x[0] != self.last] or pool
        mood, quip = random.choice(choices)
        self.last = mood
        return mood, t + 2.8, quip
