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

from PIL import ImageDraw, ImageFont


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
SPINNER = ["·", "✢", "✳", "✶", "✻", "✽", "✻", "✶", "✳", "✢"]
_SYM_FONT = r"C:\Windows\Fonts\seguisym.ttf"
_font_cache = {}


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

        if mood == "idle":
            if t < self.wiggle_until:
                arm_r = 1
        elif mood == "working":
            legs = [2, 1, 2, 1] if int(t * 6) % 2 == 0 else [1, 2, 1, 2]
        elif mood == "happy":
            if mt < 2.2:
                dy = -int(round(abs(math.sin(mt * math.pi * 1.6)) * 2.4))
            arm_l = arm_r = 1
            if dy < 0:
                legs = [1, 1, 1, 1]
        elif mood == "attention":
            w = int(t * 5) % 2
            arm_l, arm_r = w, 1 - w
            if int(t * 3) % 2 == 0:
                body = ORANGE_LIGHT if self.body_color == ORANGE else _lighten(self.body_color)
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

        # body, arms, legs
        px(2, top, 12, 8 - top, body)
        px(0, 2 if arm_l else 4, 2, 2, body)
        px(14, 2 if arm_r else 4, 2, 2, body)
        for i, c in enumerate((3, 5, 10, 12)):
            if legs[i] > 0:
                px(c, 8, 1, legs[i], body)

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

        if mood == "happy":                                          # sparkles
            spots = [(17, 1.5), (14.8, -0.6), (-0.6, 1.2)]
            for i in range(3):
                ph = (mt * 1.6 + i * 0.33) % 1
                if ph >= 0.6:
                    continue
                c, r = spots[i]
                col = CREAM if i == 1 else AMBER
                epx(c, r - 1, 1, 3, col); epx(c - 1, r, 3, 1, col)
        elif mood == "attention":                                    # red "!"
            epx(17, 0, 1, 3, RED); epx(17, 4, 1, 1, RED)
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
        elif mood == "working":                                      # Claude Code spinner
            g = SPINNER[int(t * 8) % len(SPINNER)]
            size = max(6, int(p * 4))
            f = _font_cache.get(size)
            if f is None:
                try:
                    f = ImageFont.truetype(_SYM_FONT, size)
                except OSError:
                    f = ImageFont.load_default()
                _font_cache[size] = f
            d.text((ox + 16.4 * p + p * 2.2, oy + p * 1.8), g, font=f, fill=ACCENT, anchor="mm")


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
