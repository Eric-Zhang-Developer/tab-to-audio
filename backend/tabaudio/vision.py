"""Reads a tab image into facts and draws the three stage images.

The steps, as the comments below label them:
  V1  downscale and convert to grey        V7  find bar lines
  V2  straighten a tilted image            V8  find the glyphs (connected ink)
  V3  threshold to ink / paper             V9  name each glyph by template matching
  V4  find the staff (4-6 even lines)      V10 put each glyph on a string
  V5  rescale so the line gap is G_TARGET  V11 merge touching digits into one number
  V6  erase the staff lines

Coordinates follow generate.py: pixel i spans [i, i + 1), a box [x, y, w, h] has its centre
at (x + w / 2, y + h / 2), and a line covering rows t .. b has its centre at (t + b + 1) / 2.
"""
import json
import statistics
from dataclasses import dataclass
from functools import cache

import cv2
import numpy as np

from .config import CONF_DROP, CONF_FLAG, G_TARGET, MAX_SIDE, MERGE_GAP, ON_LINE_TOL
from .core import ImageFact, Stage
from .generate import TEMPLATE_DIR, normalize_glyph, png_data_url

STAGE_MAX_W = 1200
BIN_C = 12            # V3 adaptive threshold offset
BIN_BLOCK = G_TARGET | 1   # V3 window on the normalised image: about one line gap, wider than a glyph
MATCH_BLUR = 1.5      # V9: sigma (template pixels) applied to glyph and template before matching
BLUE, ORANGE = (216, 78, 29), (9, 83, 180)   # #1d4ed8, #b45309 as BGR


class NoStaffError(Exception):
    def __init__(self, stages: list[Stage]):
        super().__init__("Couldn't find a staff in this image.")
        self.stages = stages


@dataclass
class VisionResult:
    facts: list[ImageFact]
    normalized_image: np.ndarray   # grey, deskewed, G = 24
    stages: list[Stage]


@cache
def templates() -> dict[str, np.ndarray]:
    index = json.loads((TEMPLATE_DIR / "index.json").read_text())
    return {ch: cv2.imread(str(TEMPLATE_DIR / f), cv2.IMREAD_GRAYSCALE) for ch, f in index.items()}


def stage(id_: str, title: str, caption: str, img: np.ndarray) -> Stage:
    if img.shape[1] > STAGE_MAX_W:
        s = STAGE_MAX_W / img.shape[1]
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return Stage(id=id_, title=title, caption=caption, data_url=png_data_url(img))


def binary_stage(binary: np.ndarray) -> Stage:
    return stage("binary", "Black and white", "Ink becomes white, paper black.", binary)


# ---------- V1-V5 ----------

def load(img: np.ndarray) -> np.ndarray:
    """V1: downscale so the longer side is at most MAX_SIDE, then grey."""
    h, w = img.shape[:2]
    if max(h, w) > MAX_SIDE:
        s = MAX_SIDE / max(h, w)
        img = cv2.resize(img, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA)
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY if img.shape[2] == 4 else cv2.COLOR_BGR2GRAY)
    return img


def deskew(gray: np.ndarray) -> np.ndarray:
    """V2: rotate by the median angle of long near-horizontal segments."""
    h, w = gray.shape
    segs = cv2.HoughLinesP(cv2.Canny(gray, 50, 150), 1, np.pi / 360, threshold=max(20, w // 10),
                           minLineLength=0.25 * w, maxLineGap=w / 40)
    if segs is None:
        return gray
    x1, y1, x2, y2 = segs.reshape(-1, 4).T.astype(float)
    a = (np.degrees(np.arctan2(y2 - y1, x2 - x1)) + 90) % 180 - 90
    a = a[np.abs(a) <= 15]
    if not len(a):
        return gray
    angle = float(np.median(a))
    if not 0.2 <= abs(angle) <= 15:
        return gray
    rot = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    # replicate the edge, not white: a white fill makes a false edge on a page that is not white
    return cv2.warpAffine(gray, rot, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def binarize(gray: np.ndarray, block: int | None = None) -> np.ndarray:
    """V3: ink = 255. Before G is known the window is 1/20 of the shorter side; after
    normalisation it is BIN_BLOCK, because a window smaller than a glyph lets the glyph's own
    ink darken the local mean and thin strokes drop out."""
    block = block or max(3, min(gray.shape) // 20 | 1)
    return cv2.adaptiveThreshold(cv2.GaussianBlur(gray, (3, 3), 0), 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                 cv2.THRESH_BINARY_INV, block, BIN_C)


def even(ys: list[float]) -> bool:
    gaps = np.diff(ys)
    med = statistics.median(gaps)
    return bool(np.all(np.abs(gaps - med) <= 0.2 * med))


def find_staff(binary: np.ndarray) -> dict | None:
    """V4: the longest run of 4-6 evenly spaced line rows, or None."""
    rows = binary.sum(1, dtype=np.int64)
    if rows.max() == 0:
        return None
    idx = np.flatnonzero(rows >= 0.35 * rows.max())
    lines = [(int(g[0]), int(g[-1])) for g in np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1)]
    ys = [(t + b + 1) / 2 for t, b in lines]
    far = []
    for i in range(len(ys)):
        j = i
        while j + 1 < len(ys) and even(ys[i:j + 2]):
            j += 1
        far.append(j)
    runs = [(i, j) for i, j in enumerate(far) if i == 0 or far[i - 1] < j]   # maximal runs, top first
    i, j = max(runs, key=lambda r: r[1] - r[0])                              # ties: topmost
    if not 4 <= j - i + 1 <= 6:
        return None
    multi = any(b - a + 1 >= 4 and (b < i or a > j) for a, b in runs)
    lines, ys = lines[i:j + 1], ys[i:j + 1]
    line_rows = np.concatenate([np.arange(t, b + 1) for t, b in lines])
    cols = np.flatnonzero((binary[line_rows] > 0).sum(0) >= len(line_rows) / 2)
    return {"lines": lines, "ys": ys, "gap": float(statistics.median(np.diff(ys))),
            "x0": int(cols[0]), "x1": int(cols[-1]), "multi": multi}


# ---------- V6-V11 ----------

def classify(crop: np.ndarray) -> list[tuple[str, float]]:
    """V9: all templates by TM_CCOEFF_NORMED score, best first, clipped to [0, 1]."""
    norm = soften(normalize_glyph(crop))
    scores = [(ch, float(np.nan_to_num(np.clip(cv2.matchTemplate(norm, t, cv2.TM_CCOEFF_NORMED)[0, 0], 0, 1))))
              for ch, t in soft_templates().items()]
    return sorted(scores, key=lambda s: -s[1])


def soften(img: np.ndarray) -> np.ndarray:
    return cv2.GaussianBlur(img, (0, 0), MATCH_BLUR) if MATCH_BLUR else img


@cache
def soft_templates() -> dict[str, np.ndarray]:
    return {ch: soften(t) for ch, t in templates().items()}


def ink_crop(gray: np.ndarray, glyph: np.ndarray, x: int, y: int, w: int, h: int) -> np.ndarray:
    """The component's ink for V9, cut at the midpoint between its own ink and paper (Otsu on
    the grey box), as the templates are cut at 50 % grey; limited to the component's mask so
    removed line pixels stay out. Returns a tight crop."""
    _, ink = cv2.threshold(gray[y:y + h, x:x + w], 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    ink &= cv2.dilate(glyph[y:y + h, x:x + w], np.ones((3, 3), np.uint8))
    ys, xs = np.nonzero(ink)
    return ink[ys[0]:ys[-1] + 1, xs.min():xs.max() + 1] if len(ys) else glyph[y:y + h, x:x + w]


def merge(group: list[dict]) -> dict:
    """V11: one number glyph from touching digits. Candidates vary the least sure digit."""
    k = min(range(len(group)), key=lambda i: group[i]["conf"])
    x0 = min(g["box"][0] for g in group)
    y0 = min(g["box"][1] for g in group)
    x1 = max(g["box"][0] + g["box"][2] for g in group)
    y1 = max(g["box"][1] + g["box"][3] for g in group)
    values = [g["value"] for g in group]
    cands = [{"value": "".join(values[:k] + [c["value"]] + values[k + 1:]), "score": c["score"]}
             for c in group[k]["candidates"] if c["value"].isdigit()]
    return {"value": "".join(values), "string": group[0]["string"], "box": [x0, y0, x1 - x0, y1 - y0],
            "conf": min(g["conf"] for g in group), "candidates": cands,
            "parts": [{"value": g["value"], "box": g["box"], "conf": g["conf"]} for g in group]}


def read_tab(image_bgr: np.ndarray) -> VisionResult:
    G = G_TARGET
    gray = deskew(load(image_bgr))                                   # V1, V2
    binary = binarize(gray)                                          # V3
    staff = find_staff(binary)                                       # V4
    if staff is None:
        raise NoStaffError([binary_stage(binary)])
    if abs(staff["gap"] / G - 1) > 0.03:                             # V5
        s = G / staff["gap"]
        gray = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    binary = binarize(gray, BIN_BLOCK)
    staff = find_staff(binary)
    if staff is None:
        raise NoStaffError([binary_stage(binary)])
    lines, ys, n = staff["lines"], staff["ys"], len(staff["ys"])
    top, bot = lines[0][0], lines[-1][1]

    # V6: per line, a band around it; keep horizontal ink runs >= 0.75 G. Where ink continues
    # just outside the band, a stroke crosses the line there: those columns are not line.
    line_mask = np.zeros_like(binary)
    # kernels are made odd: OpenCV shifts an opening by 1 px when the kernel length is even
    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (round(0.75 * G) | 1, 1))
    d = np.ones((3, 3), np.uint8)
    for t, b in lines:
        r0, r1 = max(0, t - 3), b + 4
        band = cv2.dilate(cv2.morphologyEx(binary[r0:r1], cv2.MORPH_OPEN, hk), d)
        band[:, (binary[max(0, r0 - 1)] > 0) | (binary[min(len(binary) - 1, r1)] > 0)] = 0
        line_mask[r0:r1] = band

    # V7: vertical opening inside the staff band
    bar_mask = np.zeros_like(binary)
    b0, b1 = max(0, top - G // 2), bot + G // 2 + 1
    vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, round(0.5 * (n - 1) * G) | 1))
    bar_mask[b0:b1] = cv2.morphologyEx(binary[b0:b1], cv2.MORPH_OPEN, vk)
    _, _, st, _ = cv2.connectedComponentsWithStats(bar_mask, connectivity=8)
    bars = sorted(({"x": int(x) + int(w) / 2, "y0": int(y), "y1": int(y + h)} for x, y, w, h, _ in st[1:]),
                  key=lambda v: v["x"])

    # V8: glyph mask and components
    glyph = cv2.subtract(cv2.subtract(binary, line_mask), cv2.dilate(bar_mask, d))
    ext = round(1.2 * G)
    glyph[:max(0, top - ext)] = 0
    glyph[bot + ext + 1:] = 0
    glyph = cv2.morphologyEx(glyph, cv2.MORPH_CLOSE, np.ones((3, 1), np.uint8))
    _, _, st, _ = cv2.connectedComponentsWithStats(glyph, connectivity=8)
    found = []
    for x, y, w, h, area in st[1:]:
        if not (0.35 * G <= h <= 1.2 * G and 0.08 * G <= w <= 1.0 * G and area >= 0.02 * G * G):
            continue
        scores = classify(ink_crop(gray, glyph, x, y, w, h))        # V9
        if scores[0][1] < CONF_DROP:
            continue
        dist, i = min((abs(y + h / 2 - ly), i) for i, ly in enumerate(ys))   # V10
        found.append({"value": scores[0][0], "string": i + 1 if dist <= ON_LINE_TOL else None,
                      "box": [int(x), int(y), int(w), int(h)], "conf": round(scores[0][1], 3),
                      "candidates": [{"value": c, "score": round(s, 3)} for c, s in scores[:3]], "parts": []})

    # V11: merge digits on each string whose ink gap is at most MERGE_GAP
    glyphs, run = [], []
    for g in sorted(found, key=lambda g: (g["string"] is None, g["string"] or 0, g["box"][0])):
        prev = run[-1] if run else None
        if (prev and g["value"].isdigit() and prev["value"].isdigit() and g["string"] is not None
                and g["string"] == prev["string"] and g["box"][0] - (prev["box"][0] + prev["box"][2]) <= MERGE_GAP):
            run.append(g)
            continue
        if run:
            glyphs.append(merge(run) if len(run) > 1 else run[0])
        run = [g]
    if run:
        glyphs.append(merge(run) if len(run) > 1 else run[0])

    facts = [ImageFact("", "staff_lines", {"count": n, "ys": ys, "x0": staff["x0"], "x1": staff["x1"], "gap": staff["gap"]})]
    facts += [ImageFact("", "vline", v) for v in bars]
    for g in sorted(glyphs, key=lambda g: (g["box"][0] + g["box"][2] / 2, g["string"] or 0)):
        x, y, w, h = g["box"]
        facts.append(ImageFact("", "glyph", {"kind": "number" if g["value"].isdigit() else "symbol",
                                             "value": g["value"], "string": g["string"], "x": x + w / 2,
                                             "y": y + h / 2, "box": g["box"], "conf": g["conf"],
                                             "candidates": g["candidates"], "parts": g["parts"]}))
    if staff["multi"]:
        facts.append(ImageFact("", "warning", {"code": "multi_staff",
                                               "message": "More than one staff found; only the first was read."}))
    for k, f in enumerate(facts, 1):
        f.id = f"f{k}"

    # stage images
    lines_img = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    for ly in ys:
        cv2.line(lines_img, (staff["x0"], round(ly)), (staff["x1"], round(ly)), BLUE, 3)
    for v in bars:
        cv2.line(lines_img, (round(v["x"]), v["y0"]), (round(v["x"]), v["y1"]), BLUE, 3)
    symbols_img = np.full((*gray.shape, 3), 255, np.uint8)
    for g in glyphs:
        x, y, w, h = g["box"]
        symbols_img[y:y + h, x:x + w][glyph[y:y + h, x:x + w] > 0] = 0
        cv2.rectangle(symbols_img, (x - 2, y - 2), (x + w + 1, y + h + 1), BLUE if g["conf"] >= CONF_FLAG else ORANGE, 2)
    stages = [binary_stage(binary),
              stage("lines", "Lines found", f"{n} staff lines and {len(bars)} bar lines.", lines_img),
              stage("symbols", "Symbols found", "Lines removed, each symbol boxed and matched.", symbols_img)]
    return VisionResult(facts=facts, normalized_image=gray, stages=stages)
