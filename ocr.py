"""The built-in reader's eyes: text from a page's picture, on this machine.

RapidOCR (PaddleOCR's models on ONNX Runtime) with the models that ship in its wheel: nothing is
downloaded, and no picture leaves the service. It reads Latin text with å, ä, ö. About two seconds
a page on two cores, about half a gigabyte of memory once loaded.
"""
import math
import os
import re
import statistics
import threading

THREADS = os.environ.get("OCR_THREADS", "")
MIN_SCORE, MIN_CHARS = 0.6, 12  # under these the page counts as unreadable
SURE = 0.85  # under this the picture is also tried upside down
NOT_LATIN = re.compile(r"[⺀-鿿가-힯＀-￯]")  # the model also knows Chinese; a receipt here does not

_engine = None
_lock = threading.Lock()


def available():
    try:
        import rapidocr  # noqa: F401
        return True
    except ImportError:
        return False


def version():
    from importlib.metadata import version as v
    return "rapidocr " + v("rapidocr")


def cores():
    """How many cores the reader may use: what the container is allowed, at most four."""
    if THREADS.isdigit() and int(THREADS) > 0:
        return int(THREADS)
    try:
        with open("/sys/fs/cgroup/cpu.max") as f:
            quota, period = f.read().split()
        if quota != "max":
            return max(1, min(4, int(float(quota) / float(period))))
    except (OSError, ValueError):
        pass
    return max(1, min(4, os.cpu_count() or 1))


def engine():
    global _engine
    with _lock:
        if _engine is None:
            from rapidocr import RapidOCR
            _engine = RapidOCR(params={"Global.log_level": "error",
                                       "EngineConfig.onnxruntime.intra_op_num_threads": cores(),
                                       "EngineConfig.onnxruntime.inter_op_num_threads": 1})
        return _engine


def rows(boxes, texts):
    """The page's lines, top to bottom, each left to right. The model gives one box per piece of
    text; on a photo taken a little askew the price lands before the article, or on its own
    line. The boxes are straightened by their common tilt and gathered by height."""
    tilt = [math.atan2(b[1][1] - b[0][1], b[1][0] - b[0][0]) for b in boxes
            if math.dist(b[0], b[1]) > 2 * math.dist(b[0], b[3])]
    a = -statistics.median(tilt) if tilt else 0.0
    cos, sin = math.cos(a), math.sin(a)
    items = []
    for b, t in zip(boxes, texts):
        pts = [(x * cos - y * sin, x * sin + y * cos) for x, y in b]
        items.append((sum(p[1] for p in pts) / 4, min(p[0] for p in pts), math.dist(b[0], b[3]), t))
    items.sort()
    out = []
    for y, x, h, t in items:
        if out and abs(y - out[-1]["y"]) < 0.6 * min(h, out[-1]["h"]):
            row = out[-1]
            row["parts"].append((x, t))
            row["y"] += (y - row["y"]) / len(row["parts"])
        else:
            out.append({"y": y, "h": h, "parts": [(x, t)]})
    return ["  ".join(t for _, t in sorted(r["parts"])) for r in out]


def once(image):
    """(lines, score, sideways) for one picture as an array, read as it stands: a line that is
    upside down is not turned, so it scores badly and the picture's direction shows."""
    r = engine()(image, use_cls=False)
    if r is None or r.txts is None or not len(r.txts):
        return [], 0.0, False
    boxes = [[(float(x), float(y)) for x, y in b] for b in r.boxes]
    texts = [NOT_LATIN.sub("", t).strip() for t in r.txts]
    kept = [(b, t, float(s)) for b, t, s in zip(boxes, texts, r.scores) if t]
    if not kept:
        return [], 0.0, False
    weight = sum(len(t) for _, t, _ in kept)
    score = sum(len(t) * s for _, t, s in kept) / weight
    tall = sum(1 for b, t, _ in kept if len(t) > 2 and math.dist(b[0], b[3]) > 1.5 * math.dist(b[0], b[1]))
    return rows([b for b, _, _ in kept], [t for _, t, _ in kept]), score, tall > len(kept) / 2


def legible(lines, score):
    return score >= MIN_SCORE and sum(c.isalnum() for c in "".join(lines)) >= MIN_CHARS


def read(path):
    """(text, score 0-1, quarter turns) of the picture at path. A page photographed lying on its
    side or upside down is read turned; the turns say how, so the page's picture can be set
    upright as well. A good upright photo, the usual case, costs one pass."""
    import numpy as np
    from PIL import Image

    def worth(found):
        return found[1] * sum(c.isalnum() for c in "".join(found[0]))

    with Image.open(path) as im:
        im = im.convert("RGB")
        best, turns = once(np.asarray(im)), 0
        if best[2] or best[1] < SURE:
            for k in ((1, 3) if best[2] else (2,)):
                other = once(np.asarray(im.rotate(90 * k, expand=True)))
                if not other[2] and (best[2] or worth(other) > worth(best) * 1.15):
                    if turns == 0 or worth(other) > worth(best):
                        best, turns = other, k
    return "\n".join(best[0]), round(best[1], 3), turns
