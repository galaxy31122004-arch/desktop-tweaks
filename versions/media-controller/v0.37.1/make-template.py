"""Make clawd.ase from the code-drawn Clawd (clawd.py): one tag per mood, so the
animation can be redrawn in LibreSprite. Refuses to overwrite an existing file unless --force.

    venv\\Scripts\\python.exe clawd-art\\make-template.py [--force] [out.ase]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import clawd                      # noqa: E402
import clawd_art                  # noqa: E402
from PIL import Image             # noqa: E402

# tag, mood, start (s into the mood), length (s), frames per second
PLAN = [
    ("idle", "idle", 0.0, 3.0, 10),
    ("working", "working", 0.5, 1.0, 20),       # one hammer swing (the startle "!" is skipped)
    ("attention", "attention", 0.0, 1.6, 10),   # "Needs you": shrug + foot tap
    ("happy", "happy", 0.0, 2.6, 15),           # "Done!": hops + confetti, played once ...
    ("happy_loop", "happy", 2.6, 0.8, 10),      # ... then the flag waves
    ("sleepy", "sleepy", 0.0, 5.2, 5),
    ("worried", "worried", 0.0, 1.1, 10),
    ("love", "love", 0.0, 2.5, 10),
    ("dance", "dance", 0.0, 1.0, 16),
    ("cool", "cool", 0.0, 2.8, 10),
    ("wave", "wave", 0.0, 1.0, 14),
    ("dizzy", "dizzy", 0.0, 1.57, 12),
    ("party", "party", 0.0, 1.4, 10),
    ("jam", "jam", 0.0, 2.0, 20),
    ("coffee", "coffee", 0.0, 1.43, 10),
    ("charged", "charged", 0.0, 0.5, 16),
]
PALETTE = [clawd.ORANGE, clawd.ORANGE_LIGHT, clawd.CREAM, clawd.EYE, clawd.GREEN, clawd.AMBER,
           clawd.RED, clawd.BLUE, clawd.HEART, clawd.HANDLE, clawd.HEAD, clawd.HEAD_HI,
           (60, 60, 60, 255), (107, 66, 38, 255), (255, 255, 255, 255)]


def render(mood, t0, length, fps):
    c = clawd.Clawd()
    c.next_blink = c.next_look = c.next_wiggle = c.next_shuffle = 1e9
    c.look_x = 0
    base = 100.0
    if mood == "idle":                 # one blink and one shuffle inside the loop
        c.blink_start = base + 0.9
        c.shuffle_start = base + 1.6
    c.set_mood(mood, base)
    out = []
    n = max(1, round(length * fps))
    for i in range(n):
        img = Image.new("RGBA", (clawd_art.CANVAS_W, clawd_art.CANVAS_H), (0, 0, 0, 0))
        c.draw(img, clawd_art.ORIGIN_X, clawd_art.ORIGIN_Y, 1, base + t0 + i / fps)
        dur = round(1000 / fps)
        if out and out[-1][0].tobytes() == img.tobytes():
            out[-1] = (out[-1][0], out[-1][1] + dur)       # merge identical neighbours
        else:
            out.append((img, dur))
    return out


def main():
    args = [a for a in sys.argv[1:] if a != "--force"]
    path = args[0] if args else os.path.join(HERE, "clawd.ase")
    if os.path.exists(path) and "--force" not in sys.argv:
        sys.exit(f"{path} exists; pass --force to overwrite it")
    frames, tags = [], []
    for tag, mood, t0, length, fps in PLAN:
        seq = render(mood, t0, length, fps)
        tags.append((tag, len(frames), len(frames) + len(seq) - 1))
        frames += seq
    pal = [tuple(c[:3]) + (255,) for c in PALETTE]
    clawd_art.write_aseprite(path, frames, tags, pal)
    print(f"wrote {path}: {len(frames)} frames, {len(tags)} tags")


if __name__ == "__main__":
    main()
