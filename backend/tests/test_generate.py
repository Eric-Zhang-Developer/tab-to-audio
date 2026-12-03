"""Generator output. Reads the files written by `python -m tabaudio.generate --all --fixture`."""
import io
import json
from collections import Counter

import numpy as np
import pytest
from PIL import Image

from tabaudio import generate as gen
from tabaudio.config import COL_TOL, G_TARGET, MARGIN, MAX_FRET, SLOT_W, TEMPLATE_H, TEMPLATE_W
from tabaudio.core import AnalyzeResponse

DATA = gen.TEST_DIR
DRAWN = [name for case, name in gen.TEST_CASES if case <= "T10"]   # T01-T10 have png, truth and facts


def load(name: str, kind: str):
    return json.loads((DATA / f"{name}.{kind}.json").read_text())


def tab_path(name: str):
    return gen.SAMPLES_DIR / f"{name}.tab.json" if name in gen.SAMPLE_TABS else DATA / f"{name}.tab.json"


def ink(img: np.ndarray, box) -> tuple[int, int, int, int]:
    x, y, w, h = box
    return gen.ink_box(img[y:y + h, x:x + w] < 128)


# guitar_riff: (t, dur, measure, x, [(string, fret, midi)])
RIFF = [
    (0.0, 0.5, 1, 68, [(5, 0, 45)]),
    (0.5, 0.5, 1, 124, [(5, 3, 48)]),
    (1.0, 0.5, 1, 180, [(4, 2, 52)]),
    (1.5, 1.0, 1, 236, [(4, 0, 50)]),
    (2.5, 0.5, 1, 348, [(3, 2, 57)]),
    (3.0, 0.5, 1, 404, [(3, 4, 59)]),
    (3.5, 1.0, 2, 460, [(1, 0, 64), (2, 1, 60), (3, 0, 55), (4, 2, 52), (5, 3, 48)]),
    (4.5, 0.5, 2, 572, [(2, 12, 71)]),
    (5.0, 0.5, 2, 628, [(1, 10, 74)]),
    (5.5, 0.5, 2, 684, [(1, 7, 71)]),
]


def test_guitar_riff_truth_matches_spec():
    truth = json.loads((gen.SAMPLES_DIR / "guitar_riff.truth.json").read_text())
    assert truth["instrument"]["name"] == "guitar" and truth["instrument"]["strings"] == 6
    assert truth["total_beats"] == 6.0
    assert len(truth["events"]) == 10
    assert sum(len(e["notes"]) for e in truth["events"]) == 14
    for e, (t, dur, measure, x, notes) in zip(truth["events"], RIFF):
        assert (e["t"], e["dur"], e["measure"], e["x"]) == (t, dur, measure, x)
        assert [(n["string"], n["fret"], n["midi"]) for n in e["notes"]] == notes
    techniques = [e["technique"] for e in truth["events"]]
    assert techniques[5] == {"kind": "hammer_on", "from": {"string": 3, "fret": 2}, "to": {"string": 3, "fret": 4}}
    assert techniques[:5] + techniques[6:] == [None] * 9


def test_guitar_riff_geometry():
    img = Image.open(gen.SAMPLES_DIR / "guitar_riff.png")
    assert img.size == (752, 200)
    facts = json.loads((gen.SAMPLES_DIR / "guitar_riff.facts.json").read_text())
    assert [f["attrs"]["x"] for f in facts if f["type"] == "vline"] == [40, 432, 712]
    staff = facts[0]["attrs"]
    assert staff == {"count": 6, "ys": [40, 64, 88, 112, 136, 160], "x0": 40, "x1": 712, "gap": 24}


@pytest.mark.parametrize("name", DRAWN)
def test_image_size(name):
    tab = json.loads(tab_path(name).read_text())
    slots = sum(it.get("slots", 0) for it in tab["items"])
    img = Image.open(DATA / f"{name}.png")
    assert img.size == (2 * MARGIN + slots * SLOT_W, 2 * MARGIN + (tab["lines"] - 1) * G_TARGET)


@pytest.mark.parametrize("name", DRAWN)
def test_facts_agree_with_truth(name):
    truth, facts = load(name, "truth"), load(name, "facts")
    assert len({f["id"] for f in facts}) == len(facts)
    staff = [f["attrs"] for f in facts if f["type"] == "staff_lines"]
    assert len(staff) == 1 and staff[0]["count"] == truth["instrument"]["strings"]
    glyphs = [f["attrs"] for f in facts if f["type"] == "glyph"]
    numbers = [g for g in glyphs if g["kind"] == "number"]
    symbols = [g for g in glyphs if g["kind"] == "symbol"]

    # Every truth note is one number glyph, or one part of a merged number above MAX_FRET (a `pair`).
    readings = []
    for g in numbers:
        if int(g["value"]) > MAX_FRET:
            assert len(g["parts"]) == 2
            readings += [(g["string"], int(p["value"]), p["box"][0] + p["box"][2] / 2) for p in g["parts"]]
        else:
            readings.append((g["string"], int(g["value"]), g["x"]))
    expected = [(n["string"], n["fret"], e["x"]) for e in truth["events"] for n in e["notes"]]
    assert len(readings) == len(expected)
    for s, f, x in expected:
        assert sum(r[0] == s and r[1] == f and abs(r[2] - x) <= COL_TOL for r in readings) == 1, (s, f, x)

    # One symbol per technique, on its string, between its two notes.
    techs = [(e["technique"], prev["x"], e["x"]) for prev, e in zip(truth["events"], truth["events"][1:])
             if e["technique"]]
    assert len(symbols) == len(techs)
    for (tq, x0, x1), g in zip(techs, symbols):
        assert gen.LINK_KINDS[g["value"]] == tq["kind"]
        assert g["string"] == tq["from"]["string"] == tq["to"]["string"]
        assert x0 < g["x"] < x1

    measures = {e["measure"] for e in truth["events"]}
    assert len([f for f in facts if f["type"] == "vline"]) == len(measures) + 1


@pytest.mark.parametrize("name", DRAWN)
def test_glyph_boxes_are_real_ink(name):
    img = np.array(Image.open(DATA / f"{name}.png"))
    for f in load(name, "facts"):
        if f["type"] != "glyph":
            continue
        x, y, w, h = f["attrs"]["box"]
        # The knockout is 3 px around the box, so only this glyph's ink lies inside it.
        assert ink(img, (x - 3, y - 3, w + 6, h + 6)) == (3, 3, w, h)
        for p in f["attrs"]["parts"]:
            px, py, pw, ph = p["box"]
            assert ink(img, (px - 1, py - 1, pw + 2, ph + 2)) == (1, 1, pw, ph)


@pytest.mark.parametrize("name", ["guitar_riff", "misread_pair"])
def test_files_are_current(name):
    _, truth, facts = gen.draw(json.loads(tab_path(name).read_text()))
    assert truth == load(name, "truth")
    assert [f.__dict__ for f in facts] == load(name, "facts")


def test_misread_pair_truth():
    events = load("misread_pair", "truth")["events"]
    pair = [e for e in events if e["notes"][0]["fret"] in (3, 5) and e["notes"][0]["string"] == 2]
    assert [(e["t"], e["dur"], e["notes"][0]["fret"]) for e in pair] == [(1.0, 0.5, 3), (1.5, 0.5, 5)]
    merged = [f["attrs"] for f in load("misread_pair", "facts") if f["type"] == "glyph" and f["attrs"]["value"] == "35"]
    assert len(merged) == 1 and [p["value"] for p in merged[0]["parts"]] == ["3", "5"]


def test_templates():
    index = json.loads((gen.TEMPLATE_DIR / "index.json").read_text())
    assert sorted(index) == sorted(gen.TEMPLATE_CHARS)
    for name in index.values():
        t = np.array(Image.open(gen.TEMPLATE_DIR / name))
        assert t.shape == (TEMPLATE_H, TEMPLATE_W) and t.max() == 255


def test_degrade_is_seeded():
    riff = np.array(Image.open(gen.SAMPLES_DIR / "guitar_riff.png"))
    a, b, c = gen.degrade(riff, seed=0), gen.degrade(riff, seed=0), gen.degrade(riff, seed=1)
    assert a == b != c
    assert Image.open(io.BytesIO(a)).size == (round(752 * 0.8), round(200 * 0.8))
    assert (gen.SAMPLES_DIR / "bad_photo.jpg").exists() and (DATA / "bad_photo.jpg").exists()


@pytest.mark.parametrize("name", gen.NO_STAFF_CASES)
def test_no_staff_cases(name):
    assert Image.open(DATA / f"{name}.png").size == (752, 200)
    assert load(name, "truth")["error"] == "no_staff"


def test_fixture_is_valid_and_current():
    text = gen.FIXTURE_PATH.read_text()
    r = AnalyzeResponse.model_validate_json(text)
    assert json.loads(text) == json.loads(gen.build_fixture().model_dump_json(by_alias=True))
    assert (len(r.notes), len(r.events), r.summary.measures, r.total_beats) == (14, 10, 2, 6.0)
    assert r.flags == [] and [s.id for s in r.stages] == ["binary", "lines", "symbols"]
    assert Counter(t.rule for t in r.trace) == {"R1": 1, "R3": 14, "R4": 1, "R5": 1, "R7": 2, "R8": 1, "R9": 2}
    assert r.events[5].technique.kind == "hammer_on"
    assert [n.id for n in r.notes if not n.picked] == [r.events[5].technique.to_note_id]
    assert r.bars == [40, 432, 712]
    # event x is the measured ink centre of the column's glyphs: the drawn column x, or 0.5 px
    # right of it for a glyph with an odd pixel width
    assert [e.x - row[3] for e, row in zip(r.events, RIFF)] == [0.5] * 7 + [0.5, 0.0, 0.5]
