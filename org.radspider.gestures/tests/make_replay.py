"""Writes tests/replay.jsonl: synthetic MediaPipe hand landmarks (no camera, no person), 30 frames a second.

Script: nothing, open hand still (engage), index down (scroll), pinch right (window), open hand up (pan), fast swipe
right (next series), V held (open MPR), two-hand pinch spread (zoom), fist held (pause), nothing.
Run from this folder: python make_replay.py > replay.jsonl
"""

import json

PALM = 0.15  # wrist to middle-finger base, in frame units
MCP = {"index": (-0.3, -0.95), "middle": (0.0, -1.0), "ring": (0.25, -0.95), "pinky": (0.45, -0.85)}
STRAIGHT = [(0, -0.4), (0, -0.7), (0, -0.95)]
CURLED = [(0, -0.3), (0, -0.1), (0, 0.2)]


def hand(extended, thumb_tip=(-0.72, -0.62), index_tip=None):
    pts = [(0.0, 0.0), (-0.25, -0.15), (-0.45, -0.35), (-0.6, -0.5), thumb_tip]
    for name in ("index", "middle", "ring", "pinky"):
        mx, my = MCP[name]
        pts.append((mx, my))
        pts += [(mx + dx, my + dy) for dx, dy in (STRAIGHT if name in extended else CURLED)]
    if index_tip:
        pts[6], pts[7], pts[8] = (-0.38, -1.25), (-0.42, -1.3), index_tip
    return pts


POSES = {
    "open": hand({"index", "middle", "ring", "pinky"}),
    "fist": hand(set(), thumb_tip=(-0.1, -0.6)),
    "index": hand({"index"}, thumb_tip=(-0.2, -0.6)),
    "v": hand({"index", "middle"}, thumb_tip=(-0.2, -0.6)),
    "pinch": hand({"middle", "ring", "pinky"}, thumb_tip=(-0.43, -1.28), index_tip=(-0.45, -1.3)),
}


def place(pose, x, y, right=True):
    return {"right": right, "points": [[round(x + px * PALM, 4), round(y + py * PALM, 4), 0.0] for px, py in POSES[pose]]}


def lerp(a, b, f):
    return a + (b - a) * min(max(f, 0.0), 1.0)


# (start, end, hands(f) -> list), f = 0..1 through the segment
SCRIPT = [
    (0.0, 0.5, lambda f: []),
    (0.5, 2.0, lambda f: [place("open", 0.5, 0.8)]),
    (2.0, 2.3, lambda f: [place("index", 0.5, 0.8)]),
    (2.3, 2.8, lambda f: [place("index", 0.5, lerp(0.8, 0.9, f))]),
    (2.8, 3.0, lambda f: [place("pinch", 0.5, 0.9)]),
    (3.0, 3.5, lambda f: [place("pinch", lerp(0.5, 0.6, f), 0.9)]),
    (3.5, 3.7, lambda f: [place("open", 0.6, 0.9)]),
    (3.7, 4.2, lambda f: [place("open", 0.6, lerp(0.9, 0.8, f))]),
    (4.2, 4.5, lambda f: [place("open", 0.6, 0.8)]),
    (4.5, 4.65, lambda f: [place("open", lerp(0.6, 0.9, f), 0.8)]),
    (4.65, 5.0, lambda f: [place("open", 0.9, 0.8)]),
    (5.0, 5.7, lambda f: [place("v", 0.9, 0.8)]),
    (5.7, 6.0, lambda f: [place("pinch", 0.4, 0.8, False), place("pinch", 0.6, 0.8)]),
    (6.0, 6.5, lambda f: [place("pinch", lerp(0.4, 0.3, f), 0.8, False), place("pinch", lerp(0.6, 0.7, f), 0.8)]),
    (6.5, 8.0, lambda f: [place("fist", 0.5, 0.8)]),
    (8.0, 8.5, lambda f: []),
]

if __name__ == "__main__":
    frame = 0
    for start, end, make in SCRIPT:
        while frame / 30 < end - 1e-9:
            t = frame / 30
            print(json.dumps({"t": round(t, 4), "hands": make((t - start) / (end - start))}, separators=(",", ":")))
            frame += 1
