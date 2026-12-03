"""Vision against the generator's perfect facts (the answer key; vision never reads them)."""
import json
import time

import cv2
import numpy as np
import pytest

from tabaudio import generate as gen
from tabaudio.config import COL_TOL, CONF_FLAG
from tabaudio.vision import NoStaffError, read_tab

DATA = gen.TEST_DIR
DRAWN = [name for case, name in gen.TEST_CASES if case <= "T10"]


def read(name: str):
    return read_tab(cv2.imread(str(DATA / f"{name}.png")))


def of_type(facts: list[dict], type_: str) -> list[dict]:
    return [f["attrs"] for f in facts if f["type"] == type_]


def vision_facts(result) -> list[dict]:
    return [{"type": f.type, "attrs": f.attrs} for f in result.facts]


def in_order(glyphs: list[dict]) -> list[dict]:
    """Glyphs as columns (x within COL_TOL) left to right, each column top string first."""
    cols: list[list[dict]] = []
    for g in sorted(glyphs, key=lambda g: g["x"]):
        if cols and g["x"] - cols[-1][0]["x"] <= COL_TOL:
            cols[-1].append(g)
        else:
            cols.append([g])
    return [g for c in cols for g in sorted(c, key=lambda g: g["string"] or 0)]


def reads(result) -> list[tuple[str, int | None]]:
    return [(g["value"], g["string"]) for g in in_order(of_type(vision_facts(result), "glyph"))]


@pytest.mark.parametrize("name", DRAWN)
def test_matches_perfect_facts(name):
    perfect = json.loads((DATA / f"{name}.facts.json").read_text())
    got = vision_facts(read(name))
    assert of_type(got, "staff_lines")[0]["count"] == of_type(perfect, "staff_lines")[0]["count"]
    assert len(of_type(got, "vline")) == len(of_type(perfect, "vline"))
    want, have = in_order(of_type(perfect, "glyph")), in_order(of_type(got, "glyph"))
    assert [(g["value"], g["string"], g["kind"]) for g in have] == [(g["value"], g["string"], g["kind"]) for g in want]
    for w, h in zip(want, have):
        assert abs(w["x"] - h["x"]) <= 3, (w, h)


def rotate(img, deg: float):
    """Rotates about the centre on a canvas grown to keep every corner, white border."""
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), deg, 1.0)
    c, s = abs(m[0, 0]), abs(m[0, 1])
    nw, nh = int(w * c + h * s) + 1, int(h * c + w * s) + 1
    m[:, 2] += ((nw - w) / 2, (nh - h) / 2)
    return cv2.warpAffine(img, m, (nw, nh), borderValue=(255, 255, 255))


def test_rotated_riff_reads_the_same():
    img = cv2.imread(str(DATA / "guitar_riff.png"))
    assert reads(read_tab(rotate(img, 3))) == reads(read_tab(img))


def segments(result) -> list[tuple[str, int | None]]:
    """(kind, string) of each glyph between the staff's ends, in column order."""
    staff = of_type(vision_facts(result), "staff_lines")[0]
    return [(g["kind"], g["string"]) for g in in_order(of_type(vision_facts(result), "glyph"))
            if staff["x0"] < g["x"] < staff["x1"]]


@pytest.mark.parametrize("seed", range(5))
def test_degraded_riff_keeps_every_glyph_whole(seed):
    """Blur, noise and JPEG thin the strokes and close the knockout gaps; each glyph must still
    come through as one component of the right kind on the right string (its value may be
    misread, which R12 flags)."""
    img = cv2.imread(str(DATA / "guitar_riff.png"))
    photo = cv2.imdecode(np.frombuffer(gen.degrade(img[:, :, 0], seed=seed), np.uint8), cv2.IMREAD_COLOR)
    assert segments(read_tab(photo)) == segments(read_tab(img))


@pytest.mark.parametrize("seed", [3, 6])
def test_deskew_border_makes_no_edge(seed):
    """The degraded page is darker on the right; a white deskew border used to leave a false
    edge there that read as a glyph past the closing bar."""
    img = cv2.imread(str(DATA / "guitar_riff.png"))
    facts = vision_facts(read_tab(cv2.imdecode(np.frombuffer(gen.degrade(img[:, :, 0], seed=seed), np.uint8),
                                               cv2.IMREAD_COLOR)))
    last_bar = max(v["x"] for v in of_type(facts, "vline"))
    assert [g for g in of_type(facts, "glyph") if g["x"] > last_bar] == []


@pytest.mark.parametrize("deg", [0, 3])
def test_clean_confidence_has_margin(deg):
    """Every digit of every clean test image, also after a rotate-deskew round trip, scores
    well clear of CONF_FLAG."""
    for name in DRAWN:
        img = cv2.imread(str(DATA / f"{name}.png"))
        result = read_tab(rotate(img, deg) if deg else img)
        for g in of_type(vision_facts(result), "glyph"):
            for part in g["parts"] or [g]:
                assert part["conf"] >= CONF_FLAG + 0.15, (name, part)


@pytest.mark.parametrize("name", gen.NO_STAFF_CASES)
def test_no_staff(name):
    with pytest.raises(NoStaffError) as e:
        read(name)
    assert [s.id for s in e.value.stages] == ["binary"]


def test_stages():
    stages = read("guitar_riff").stages
    assert [s.id for s in stages] == ["binary", "lines", "symbols"]
    assert stages[1].caption == "6 staff lines and 3 bar lines."
    assert all(s.data_url.startswith("data:image/png;base64,") for s in stages)


def test_2000px_image_is_rescaled_and_fast():
    img = cv2.imread(str(DATA / "guitar_riff.png"))
    big = cv2.resize(img, None, fx=2000 / img.shape[1], fy=2000 / img.shape[1], interpolation=cv2.INTER_CUBIC)
    read_tab(img)   # warm the template cache
    start = time.perf_counter()
    result = read_tab(big)
    elapsed = time.perf_counter() - start
    print(f"read_tab on {big.shape[1]}x{big.shape[0]}: {elapsed:.3f} s")
    assert of_type(vision_facts(result), "staff_lines")[0]["gap"] == pytest.approx(24, abs=0.75)
    assert reads(result) == reads(read_tab(img))
    assert elapsed < 1.5
