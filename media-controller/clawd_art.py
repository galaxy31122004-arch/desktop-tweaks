"""Clawd drawn in LibreSprite: read / write .ase files (the Aseprite format LibreSprite uses) and play their tags in the bar.

The bar loads clawd-art/clawd.ase (if it exists) and plays the tag named after Clawd's
mood (idle, working, attention, happy, ...). A tag "X_loop" (if present) plays after "X" has
played once; otherwise "X" loops. Moods without a tag fall back to the code-drawn Clawd.
The file is re-read when it changes, so saving in LibreSprite updates the bar within a second.

Canvas: 40 x 28 pixels (clawd-art/draw-v2.py): Clawd's left arm starts at canvas x ANCHOR_X and
his feet end at row FEET (exclusive); everything above is room for hats, hammers and bubbles.
In the bar the art is drawn at ART_SCALE x the code-drawn Clawd's pixel, feet near the bottom
of his row. Only RGBA (32-bit) sprites, normal blend mode.
File format: https://github.com/aseprite/aseprite/blob/main/docs/ase-file-specs.md
"""
import os
import struct
import time
import zlib

from PIL import Image

CANVAS_W, CANVAS_H = 40, 28
ANCHOR_X, FEET = 4, 26
ART_SCALE = 0.78          # art pixel / code-Clawd pixel (3.2 logical -> 2.5)
ORIGIN_X, ORIGIN_Y = 3, 5  # legacy (make-template.py, 28 x 17 template)


# ------------------------------------------------------------------ reading
def read_aseprite(path):
    """Returns (frames, tags): frames = [(RGBA Image, duration_ms)], tags = {name: (from, to, dir)}."""
    data = open(path, "rb").read()
    (_size, magic, nframes, w, h, depth, flags) = struct.unpack_from("<IHHHHHI", data, 0)
    if magic != 0xA5E0:
        raise ValueError("not an .ase file")
    if depth != 32:
        raise ValueError("only RGBA (32-bit) sprites are supported; use Sprite > Color Mode > RGB")
    layers = []           # (visible incl. parents, opacity)
    vis_stack = []        # visibility of open groups by child level
    tags = {}
    frames = []
    cels_by_frame = []
    pos = 128
    for fi in range(nframes):
        fsize, fmagic, old_n, dur, _r, new_n = struct.unpack_from("<IHHH2sI", data, pos)
        if fmagic != 0xF1FA:
            raise ValueError("bad frame header")
        n = new_n or old_n
        cp = pos + 16
        cels = {}
        for _ in range(n):
            csize, ctype = struct.unpack_from("<IH", data, cp)
            body = cp + 6
            if ctype == 0x2004:                                   # layer
                lflags, ltype, level, _dw, _dh, _blend, opacity = struct.unpack_from("<HHHHHHB", data, body)
                visible = bool(lflags & 1)
                del vis_stack[level:]
                parent_ok = all(vis_stack)
                eff = visible and parent_ok
                if ltype == 1:                                    # group: only affects children
                    vis_stack.append(visible)
                layers.append((eff and ltype == 0, opacity if flags & 1 else 255))
            elif ctype == 0x2005:                                 # cel
                li, x, y, op, ctype2, z = struct.unpack_from("<HhhBHh", data, body)
                p = body + 16
                if ctype2 == 1:                                   # linked
                    (src,) = struct.unpack_from("<H", data, p)
                    if src < len(cels_by_frame) and li in cels_by_frame[src]:
                        cels[li] = cels_by_frame[src][li]
                elif ctype2 in (0, 2):
                    cw, ch = struct.unpack_from("<HH", data, p)
                    raw = data[p + 4:cp + csize]
                    if ctype2 == 2:
                        raw = zlib.decompress(raw)
                    if cw and ch:
                        img = Image.frombytes("RGBA", (cw, ch), raw[:cw * ch * 4])
                        cels[li] = (x, y, op, z, img)
            elif ctype == 0x2018:                                 # tags
                (nt,) = struct.unpack_from("<H", data, body)
                tp = body + 10
                for _t in range(nt):
                    fr, to, direction = struct.unpack_from("<HHB", data, tp)
                    tp += 17
                    (ln,) = struct.unpack_from("<H", data, tp)
                    name = data[tp + 2:tp + 2 + ln].decode("utf-8", "replace")
                    tp += 2 + ln
                    tags[name.strip().lower()] = (fr, to, direction)
            cp += csize
        cels_by_frame.append(cels)
        canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        order = sorted(cels.items(), key=lambda kv: (kv[0] + kv[1][3], kv[1][3]))
        for li, (x, y, op, _z, img) in order:
            if li >= len(layers) or not layers[li][0]:
                continue
            a = op * layers[li][1] // 255
            if a < 255:
                img = img.copy()
                img.putalpha(img.getchannel("A").point(lambda v: v * a // 255))
            tmp = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            tmp.paste(img, (x, y))
            canvas = Image.alpha_composite(canvas, tmp)
        frames.append((canvas, max(10, dur or 100)))
        pos += fsize
    return frames, tags


# ------------------------------------------------------------------ writing
def _string(s):
    b = s.encode("utf-8")
    return struct.pack("<H", len(b)) + b


def _chunk(ctype, payload):
    return struct.pack("<IH", len(payload) + 6, ctype) + payload


def write_aseprite(path, frames, tags, palette=(), layer_name="Clawd"):
    """frames: [(RGBA Image of CANVAS size, duration_ms)]; tags: [(name, from, to)];
    palette: [(r, g, b, a)] shown in LibreSprite's palette."""
    w, h = frames[0][0].size
    out = []
    for i, (img, dur) in enumerate(frames):
        chunks = []
        if i == 0:
            chunks.append(_chunk(0x2007, struct.pack("<HHI8x", 1, 0, 0)))          # sRGB
            pal = list(palette) or [(0, 0, 0, 255)]
            pay = struct.pack("<III8x", len(pal), 0, len(pal) - 1)
            for r, g, b, a in pal:
                pay += struct.pack("<HBBBB", 0, r, g, b, a)
            chunks.append(_chunk(0x2019, pay))
            chunks.append(_chunk(0x2004, struct.pack("<HHHHHHB3x", 3, 0, 0, 0, 0, 0, 255)
                                 + _string(layer_name)))
            pay = struct.pack("<H8x", len(tags))
            for name, fr, to in tags:
                pay += struct.pack("<HHBH6x3BB", fr, to, 0, 0, 0, 0, 0, 0) + _string(name)
            chunks.append(_chunk(0x2018, pay))
        bbox = img.getbbox()
        if bbox:
            crop = img.crop(bbox)
            pay = struct.pack("<HhhBHh5x", 0, bbox[0], bbox[1], 255, 2, 0)
            pay += struct.pack("<HH", crop.width, crop.height) + zlib.compress(crop.tobytes(), 9)
            chunks.append(_chunk(0x2005, pay))
        body = b"".join(chunks)
        out.append(struct.pack("<IHHH2xI", 16 + len(body), 0xF1FA, len(chunks), int(dur), len(chunks)) + body)
    frames_b = b"".join(out)
    header = struct.pack("<IHHHHHIHIIB3xHBBhhHH84x", 128 + len(frames_b), 0xA5E0, len(frames), w, h, 32,
                         1, 100, 0, 0, 0, 0, 1, 1, 0, 0, 16, 16)
    assert len(header) == 128
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(header + frames_b)
    os.replace(tmp, path)


# ------------------------------------------------------------------ playing in the bar
class SpriteClawd:
    """Same interface as clawd.Clawd (set_mood / draw), backed by an .ase file.
    recolor: {(r, g, b): (r, g, b)} applied to every frame (e.g. Codex's blue body)."""

    def __init__(self, path, fallback, recolor=None):
        self.path = path
        self.fallback = fallback
        self.recolor = recolor or {}
        self.mood = "idle"
        self.mood_start = 0.0
        self.frames, self.tags = [], {}
        self.mtime = None
        self.checked = 0.0
        self.error = None
        self._scaled = {}
        self._reload()

    def _reload(self):
        try:
            mt = os.path.getmtime(self.path)
        except OSError:
            self.frames, self.tags, self.mtime = [], {}, None
            return
        if mt == self.mtime:
            return
        try:
            frames, tags = read_aseprite(self.path)
            if self.recolor:
                frames = [(self._apply_recolor(img), d) for img, d in frames]
            self.frames, self.tags, self.error = frames, tags, None
        except Exception as e:        # half-written file or unsupported sprite: keep the old one
            self.error = f"{type(e).__name__}: {e}"
        self.mtime = mt
        self._scaled = {}

    def _apply_recolor(self, img):
        px = [(*self.recolor[p[:3]], p[3]) if p[:3] in self.recolor and p[3] else p for p in img.getdata()]
        out = Image.new("RGBA", img.size)
        out.putdata(px)
        return out

    def set_mood(self, mood, t):
        if mood != self.mood:
            self.mood = mood
            self.mood_start = t
        self.fallback.set_mood(mood, t)

    def has(self, mood):
        return mood in self.tags

    def _frame_index(self, t):
        mood = self.mood
        el_ms = (t - self.mood_start) * 1000
        first = self.tags[mood]
        loop = self.tags.get(mood + "_loop")
        seq = self._seq(first)
        total = sum(self.frames[i][1] for i in seq)
        if loop is None:
            el_ms %= max(1, total)
        elif el_ms >= total:
            seq = self._seq(loop)
            el_ms = (el_ms - total) % max(1, sum(self.frames[i][1] for i in seq))
        for i in seq:
            el_ms -= self.frames[i][1]
            if el_ms < 0:
                return i
        return seq[-1]

    def _seq(self, tag):
        fr, to, direction = tag
        fr, to = min(fr, len(self.frames) - 1), min(to, len(self.frames) - 1)
        fwd = list(range(fr, to + 1))
        if direction == 1:
            return fwd[::-1]
        if direction == 2:
            return fwd + fwd[-2:0:-1] if len(fwd) > 2 else fwd
        if direction == 3:
            r = fwd[::-1]
            return r + r[-2:0:-1] if len(r) > 2 else r
        return fwd

    def pixel(self, p):
        return max(1, round(p * ART_SCALE))

    def draw(self, layer, ox, oy, p, t):
        now = time.monotonic()
        if now - self.checked > 1.0:
            self.checked = now
            self._reload()
        if not self.frames or self.mood not in self.tags:
            self.fallback.draw(layer, ox, oy, p, t)
            return
        i = self._frame_index(t)
        q = self.pixel(p)
        key = (i, q)
        img = self._scaled.get(key)
        if img is None:
            src = self.frames[i][0]
            img = self._scaled[key] = src.resize((src.width * q, src.height * q), Image.NEAREST)
        _paste(layer, img, ox - ANCHOR_X * q, layer.height - p - FEET * q)


def _paste(layer, img, x, y):
    """alpha_composite that allows negative / overhanging positions."""
    sx, sy = max(0, -x), max(0, -y)
    dx, dy = max(0, x), max(0, y)
    w = min(img.width - sx, layer.width - dx)
    h = min(img.height - sy, layer.height - dy)
    if w > 0 and h > 0:
        layer.alpha_composite(img, dest=(dx, dy), source=(sx, sy, sx + w, sy + h))
