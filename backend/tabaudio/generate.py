"""Draws tab images with known answers.

    python -m tabaudio.generate --all       templates, samples, test set
    python -m tabaudio.generate --fixture   frontend/src/fixtures/guitar_riff.response.json

Coordinates: pixel i spans [i, i + 1); a box [x, y, w, h] covers pixels x .. x + w - 1
and its centre is (x + w / 2, y + h / 2). A staff or bar line "at v" covers pixels
v - 1 and v, so its centre is exactly v.
"""
import argparse
import base64
import io
import json
import shutil
from dataclasses import asdict
from functools import cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .config import FONT_SIZE, G_TARGET, INSTRUMENTS, LINE_W, MARGIN, SLOT_W, TEMPLATE_H, TEMPLATE_W
from .core import AnalyzeResponse, ImageFact, ImageInfo, Stage
from .engine import InferenceEngine

BACKEND = Path(__file__).resolve().parent.parent
FONT_PATH = BACKEND / "assets" / "fonts" / "DejaVuSansMono.ttf"
TEMPLATE_DIR = BACKEND / "assets" / "templates"
SAMPLES_DIR = BACKEND / "samples"
TEST_DIR = BACKEND / "tests" / "data"
FIXTURE_PATH = BACKEND.parent / "frontend" / "src" / "fixtures" / "guitar_riff.response.json"

TEST_CASES = [("T01", "guitar_single"), ("T02", "guitar_chords"), ("T03", "two_digit"),
              ("T04", "hammer_pull"), ("T05", "slides"), ("T06", "holds"), ("T07", "bass_line"),
              ("T08", "bass5"), ("T09", "guitar_riff"), ("T10", "misread_pair"),
              ("T11", "bad_photo"), ("T13", "blank"), ("T14", "not_a_tab")]
SAMPLE_TABS = ["guitar_riff", "bass_line"]
NO_STAFF_CASES = ["blank", "not_a_tab"]

TEMPLATE_CHARS = "0123456789hp/\\x"   # x is for repeat marks (rule R10), which no rule reads yet
TEMPLATE_FILES = {"/": "slash", "\\": "backslash"}
LINK_KINDS = {"h": "hammer_on", "p": "pull_off", "/": "slide_up", "\\": "slide_down"}
GENERATED_MARK = b"tabaudio.generate"   # JPEG comment that tells our bad_photo from a human one
BLUE = (216, 78, 29)   # #1d4ed8 as BGR
PAD = FONT_SIZE


@cache
def font() -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_PATH), FONT_SIZE)


def render(text: str) -> np.ndarray:
    """Ink mask (True = ink) of `text` drawn at (PAD, PAD) on a white scratch canvas."""
    img = Image.new("L", (FONT_SIZE * (len(text) + 2), FONT_SIZE * 3), 255)
    ImageDraw.Draw(img).text((PAD, PAD), text, font=font(), fill=0)
    return np.array(img) < 128


def ink_box(ink: np.ndarray) -> tuple[int, int, int, int]:
    rows, cols = np.flatnonzero(ink.any(1)), np.flatnonzero(ink.any(0))
    return int(cols[0]), int(rows[0]), int(cols[-1] - cols[0] + 1), int(rows[-1] - rows[0] + 1)


def text_geometry(text: str, cx: int, cy: int):
    """Where to draw `text` so its ink box is centred on (cx, cy).
    Returns (ink box, one box per character, draw position)."""
    ink = render(text)
    l, t, w, h = ink_box(ink)
    dx, dy = cx - w // 2 - l, cy - h // 2 - t
    cols = np.flatnonzero(ink.any(0))
    runs = np.split(cols, np.flatnonzero(np.diff(cols) > 1) + 1)
    assert len(runs) == len(text), f"characters of {text!r} touch"
    parts = []
    for r in runs:
        _, pt, _, ph = ink_box(ink[:, r[0]:r[-1] + 1])
        parts.append([int(r[0] + dx), pt + dy, int(r[-1] - r[0] + 1), ph])
    return [l + dx, t + dy, w, h], parts, (PAD + dx, PAD + dy)


def put(d: ImageDraw.ImageDraw, text: str, cx: int, cy: int, string: int, kind: str) -> ImageFact:
    """Draws a knockout then `text` centred on (cx, cy); returns its perfect glyph fact."""
    box, parts, pos = text_geometry(text, cx, cy)
    x, y, w, h = box
    d.rectangle([x - 3, y - 3, x + w - 1 + 3, y + h - 1 + 3], fill=255)
    d.text(pos, text, font=font(), fill=0)
    return ImageFact("", "glyph", {
        "kind": kind, "value": text, "string": string, "x": x + w / 2, "y": y + h / 2,
        "box": box, "conf": 1.0, "candidates": [{"value": text, "score": 1.0}],
        "parts": [{"value": c, "box": b, "conf": 1.0} for c, b in zip(text, parts)] if len(text) > 1 else [],
    })


def line_box(x0: int, y0: int, x1: int, y1: int) -> list[int]:
    """Pixel box of a line drawn from (x0, y0) to (x1, y1), LINE_W thick."""
    o = LINE_W // 2
    return [x0 - o, y0 - o, x1 - x0 + LINE_W, y1 - y0 + LINE_W]


def draw(tab: dict) -> tuple[Image.Image, dict, list[ImageFact]]:
    """Returns the image, the truth and the perfect facts for a tab description."""
    lines = tab["lines"]
    inst = INSTRUMENTS[lines]
    ys = [MARGIN + i * G_TARGET for i in range(lines)]

    cursor, bars, cols, measure, t = MARGIN, [MARGIN], [], 1, 0.0
    for it in tab["items"]:
        if it["type"] == "bar":
            bars.append(cursor)
            measure += 1
            continue
        cols.append({"item": it, "x": cursor + SLOT_W // 2, "t": t, "dur": it["slots"] * 0.5, "measure": measure})
        t += it["slots"] * 0.5
        cursor += it["slots"] * SLOT_W
    bars.append(cursor)

    img = Image.new("L", (cursor + MARGIN, 2 * MARGIN + (lines - 1) * G_TARGET), 255)
    d = ImageDraw.Draw(img)
    for y in ys:
        x, y0, w, h = line_box(MARGIN, y, cursor, y)
        d.rectangle([x, y0, x + w - 1, y0 + h - 1], fill=0)
    for bx in bars:
        x, y0, w, h = line_box(bx, ys[0], bx, ys[-1])
        d.rectangle([x, y0, x + w - 1, y0 + h - 1], fill=0)

    facts = [ImageFact("", "staff_lines", {"count": lines, "ys": ys, "x0": MARGIN, "x1": cursor, "gap": G_TARGET})]
    facts += [ImageFact("", "vline", {"x": bx, "y0": ys[0], "y1": ys[-1]}) for bx in bars]

    def note(s, f):
        return {"string": s, "fret": f, "midi": inst["tuning"][s - 1] + f}

    events, pending = [], None
    for i, c in enumerate(cols):
        it = c["item"]
        if it["type"] == "pair":
            s = it["string"]
            g = put(d, "".join(map(str, it["frets"])), c["x"], ys[s - 1], s, "number")
            facts.append(g)
            half = c["dur"] / 2
            for k, (fret, part) in enumerate(zip(it["frets"], g.attrs["parts"])):
                events.append({"t": c["t"] + k * half, "dur": half, "measure": c["measure"],
                               "x": part["box"][0] + part["box"][2] / 2,
                               "notes": [note(s, fret)], "technique": None})
            continue
        for n in sorted(it["notes"], key=lambda n: n["string"]):
            facts.append(put(d, str(n["fret"]), c["x"], ys[n["string"] - 1], n["string"], "number"))
        events.append({"t": c["t"], "dur": c["dur"], "measure": c["measure"], "x": c["x"],
                       "notes": [note(n["string"], n["fret"]) for n in sorted(it["notes"], key=lambda n: n["string"])],
                       "technique": pending})
        pending = None
        if "link" in it:
            s = it["notes"][0]["string"]
            nxt = cols[i + 1]
            to = next(n for n in nxt["item"]["notes"] if n["string"] == s)
            frm = next(n for n in it["notes"] if n["string"] == s)
            facts.append(put(d, it["link"], (c["x"] + nxt["x"]) // 2, ys[s - 1], s, "symbol"))
            pending = {"kind": LINK_KINDS[it["link"]], "from": {"string": s, "fret": frm["fret"]},
                       "to": {"string": s, "fret": to["fret"]}}

    for i, f in enumerate(facts, 1):
        f.id = f"f{i}"
    instrument = {k: inst[k] for k in ("name", "label", "tuning")} | {"strings": lines}
    truth = {"name": tab["name"], "instrument": instrument, "events": events, "total_beats": t}
    return img, truth, facts


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def write_tab(tab_path: Path, out_dir: Path) -> Image.Image:
    tab = json.loads(tab_path.read_text())
    img, truth, facts = draw(tab)
    img.save(out_dir / f"{tab['name']}.png")
    write_json(out_dir / f"{tab['name']}.truth.json", truth)
    write_json(out_dir / f"{tab['name']}.facts.json", [asdict(f) for f in facts])
    return img


# ---------- templates ----------

def normalize_glyph(mask: np.ndarray) -> np.ndarray:
    """V9: scale a tight ink crop (ink = 255) to fit TEMPLATE_W x TEMPLATE_H keeping its
    aspect ratio, centred on black."""
    h, w = mask.shape
    s = min(TEMPLATE_W / w, TEMPLATE_H / h)
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    out = np.zeros((TEMPLATE_H, TEMPLATE_W), np.uint8)
    y0, x0 = (TEMPLATE_H - nh) // 2, (TEMPLATE_W - nw) // 2
    out[y0:y0 + nh, x0:x0 + nw] = cv2.resize(mask, (nw, nh), interpolation=cv2.INTER_LINEAR)
    return out


def build_templates() -> None:
    TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
    index = {}
    for ch in TEMPLATE_CHARS:
        ink = render(ch)
        x, y, w, h = ink_box(ink)
        name = TEMPLATE_FILES.get(ch, ch) + ".png"
        cv2.imwrite(str(TEMPLATE_DIR / name), normalize_glyph(ink[y:y + h, x:x + w].astype(np.uint8) * 255))
        index[ch] = name
    write_json(TEMPLATE_DIR / "index.json", index)


# ---------- bad photo ----------

def degrade(image: np.ndarray, seed: int = 0, scale: float = 0.8, angle: float = 1.5, blur: float = 1.2,
            gradient: float = 0.25, noise: float = 8.0, quality: int = 35) -> bytes:
    """A synthetic bad photo of a grey image, as JPEG bytes. Seeded and deterministic."""
    rng = np.random.default_rng(seed)
    h, w = image.shape
    img = cv2.resize(image, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    h, w = img.shape
    rot = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    img = cv2.warpAffine(img, rot, (w, h), flags=cv2.INTER_LINEAR, borderValue=255)
    img = cv2.GaussianBlur(img, (0, 0), blur).astype(np.float32)
    img *= np.linspace(1.0, 1.0 - gradient, w, dtype=np.float32)[None, :]
    img += rng.normal(0, noise, img.shape).astype(np.float32)
    buf = io.BytesIO()
    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).save(buf, "JPEG", quality=quality, comment=GENERATED_MARK)
    return buf.getvalue()


def write_bad_photo(riff: Image.Image) -> None:
    path = SAMPLES_DIR / "bad_photo.jpg"
    if path.exists() and Image.open(path).info.get("comment") != GENERATED_MARK:
        print(f"keeping human-supplied {path.name}")
    else:
        path.write_bytes(degrade(np.array(riff)))
    truth = json.loads((SAMPLES_DIR / "guitar_riff.truth.json").read_text())
    truth["name"] = "bad_photo"
    for e in truth["events"]:
        del e["x"]   # the photo is scaled and rotated; drawn x positions no longer apply
    write_json(SAMPLES_DIR / "bad_photo.truth.json", truth)


# ---------- CLI: --all ----------

def generate_all() -> None:
    build_templates()
    imgs = {name: write_tab(SAMPLES_DIR / f"{name}.tab.json", SAMPLES_DIR) for name in SAMPLE_TABS}
    write_bad_photo(imgs["guitar_riff"])
    for _, name in TEST_CASES:
        if name in SAMPLE_TABS:
            write_tab(SAMPLES_DIR / f"{name}.tab.json", TEST_DIR)
        elif name == "bad_photo":
            for suffix in (".jpg", ".truth.json"):
                shutil.copyfile(SAMPLES_DIR / f"{name}{suffix}", TEST_DIR / f"{name}{suffix}")
        elif name in NO_STAFF_CASES:
            if name == "blank":
                arr = np.full((200, 752), 255, np.uint8)
            else:   # a smooth diagonal gradient: no lines, no ink
                arr = (np.linspace(40, 230, 752)[None, :] * 0.7 + np.linspace(0, 60, 200)[:, None]).astype(np.uint8)
            Image.fromarray(arr).save(TEST_DIR / f"{name}.png")
            write_json(TEST_DIR / f"{name}.truth.json", {"name": name, "error": "no_staff"})
        else:
            write_tab(TEST_DIR / f"{name}.tab.json", TEST_DIR)


# ---------- CLI: --fixture ----------

def png_data_url(img: np.ndarray) -> str:
    return "data:image/png;base64," + base64.b64encode(cv2.imencode(".png", img)[1].tobytes()).decode()


def fixture_stages(gray: np.ndarray, staff: dict, bars: list, glyphs: list) -> list[Stage]:
    """Stage images drawn from the known geometry instead of by vision, styled like the ones vision draws."""
    binary = np.where(gray < 128, 255, 0).astype(np.uint8)
    lines = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    for y in staff["ys"]:
        cv2.line(lines, (staff["x0"], y), (staff["x1"], y), BLUE, 3)
    for v in bars:
        cv2.line(lines, (v["x"], v["y0"]), (v["x"], v["y1"]), BLUE, 3)
    symbols = np.full((*gray.shape, 3), 255, np.uint8)
    for g in glyphs:
        x, y, w, h = g["box"]
        symbols[y:y + h, x:x + w][binary[y:y + h, x:x + w] > 0] = 0
        cv2.rectangle(symbols, (x - 2, y - 2), (x + w + 1, y + h + 1), BLUE, 2)
    return [
        Stage(id="binary", title="Black and white", caption="Ink becomes white, paper black.", data_url=png_data_url(binary)),
        Stage(id="lines", title="Lines found", caption=f"{len(staff['ys'])} staff lines and {len(bars)} bar lines.",
              data_url=png_data_url(lines)),
        Stage(id="symbols", title="Symbols found", caption="Lines removed, each symbol boxed and matched.",
              data_url=png_data_url(symbols)),
    ]


def build_fixture(name: str = "guitar_riff") -> AnalyzeResponse:
    """The AnalyzeResponse for a sample with the rule engine run on its perfect facts.
    Only the stage images (drawn from the known geometry) and `elapsedMs` (a fixed value) come from elsewhere."""
    png = (SAMPLES_DIR / f"{name}.png").read_bytes()
    facts = json.loads((SAMPLES_DIR / f"{name}.facts.json").read_text())
    gray = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
    staff = next(f["attrs"] for f in facts if f["type"] == "staff_lines")
    vlines = [f["attrs"] for f in facts if f["type"] == "vline"]
    glyphs = [f["attrs"] for f in facts if f["type"] == "glyph"]
    score = InferenceEngine().run([ImageFact(**f) for f in facts])
    image = ImageInfo(width=gray.shape[1], height=gray.shape[0],
                      data_url="data:image/png;base64," + base64.b64encode(png).decode())
    # elapsedMs is a fixed value, so the fixture is the same on every run
    return score.to_response(f"{name}.png", image, fixture_stages(gray, staff, vlines, glyphs), 212)


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m tabaudio.generate")
    p.add_argument("--all", action="store_true", help="templates, samples and the test set")
    p.add_argument("--fixture", action="store_true", help="frontend/src/fixtures/guitar_riff.response.json")
    args = p.parse_args()
    if not (args.all or args.fixture):
        p.error("nothing to do: pass --all and/or --fixture")
    if args.all:
        generate_all()
        print(f"wrote templates, samples and test set under {BACKEND}")
    if args.fixture:
        FIXTURE_PATH.write_text(build_fixture().model_dump_json(by_alias=True, indent=2) + "\n")
        print(f"wrote {FIXTURE_PATH}")


if __name__ == "__main__":
    main()
