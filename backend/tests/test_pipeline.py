"""The whole pipeline, image bytes in, response out."""
import cv2
import json

import pytest

from tabaudio import generate as gen
from tabaudio.core import AnalyzeResponse, ImageFact
from tabaudio.evaluate import meets_bad_photo_targets, score
from tabaudio.pipeline import AnalyzeError, analyze, correction_facts

DATA = gen.TEST_DIR
DRAWN = [name for case, name in gen.TEST_CASES if case <= "T10"]


def truth(name):
    return json.loads((DATA / f"{name}.truth.json").read_text())


def rotate(img, deg: float):
    """Rotates about the centre on a canvas grown to keep every corner, white border."""
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), deg, 1.0)
    c, s = abs(m[0, 0]), abs(m[0, 1])
    nw, nh = int(w * c + h * s) + 1, int(h * c + w * s) + 1
    m[:, 2] += ((nw - w) / 2, (nh - h) / 2)
    return cv2.warpAffine(img, m, (nw, nh), borderValue=(255, 255, 255))


def assert_exact(response, name):
    s = score(response, truth(name))
    assert s["exact"], s
    assert (s["notes_correct"], s["notes_got"]) == (s["notes_expected"],) * 2


@pytest.mark.parametrize("name", DRAWN)
def test_exact_end_to_end(name):
    response = analyze((DATA / f"{name}.png").read_bytes(), f"{name}.png")
    AnalyzeResponse.model_validate(response)
    assert_exact(response, name)


def test_rotated_riff_is_exact():
    img = rotate(cv2.imread(str(DATA / "guitar_riff.png")), 3)
    assert_exact(analyze(cv2.imencode(".png", img)[1].tobytes(), "rotated.png"), "guitar_riff")


def test_bad_photo_meets_targets():
    response = analyze((DATA / "bad_photo.jpg").read_bytes(), "bad_photo.jpg")
    s = score(response, truth("bad_photo"))
    assert meets_bad_photo_targets(s), s


@pytest.mark.parametrize("name", gen.NO_STAFF_CASES)
def test_no_staff(name):
    with pytest.raises(AnalyzeError) as e:
        analyze((DATA / f"{name}.png").read_bytes(), f"{name}.png")
    assert (e.value.status, e.value.code) == (422, "no_staff")
    assert [s.id for s in e.value.stages] == ["binary"]


def test_response_shape():
    r = analyze((gen.SAMPLES_DIR / "guitar_riff.png").read_bytes(), "guitar_riff.png")
    assert r["filename"] == "guitar_riff.png" and r["image"]["dataUrl"].startswith("data:image/png;base64,")
    assert (r["image"]["width"], r["image"]["height"]) == (752, 200)
    assert [s["id"] for s in r["stages"]] == ["binary", "lines", "symbols"]
    assert r["summary"]["notes"] == 14 and r["summary"]["elapsedMs"] > 0


# ---------- corrections ----------

BAD_PHOTO = DATA / "bad_photo.jpg"
# the two wrong reads: the A string's first note (0, read 4 at 0.49, flagged) and the chord's A string (3, read 1)
FIXES = json.dumps([{"glyphId": "f5", "fret": 0}, {"glyphId": "f16", "fret": 3}])


def without_time(r):
    return {**r, "summary": {**r["summary"], "elapsedMs": 0}}


def test_bad_photo_corrections_match_the_truth():
    r = analyze(BAD_PHOTO.read_bytes(), "bad_photo.jpg", FIXES)
    AnalyzeResponse.model_validate(r)
    s = score(r, truth("bad_photo"))
    assert (s["notes_correct"], s["notes_got"], s["notes_expected"]) == (14, 14, 14)
    assert len(r["flags"]) == 2 and r["summary"]["corrected"] == 2
    assert [t["rule"] for t in r["trace"]].count("R13") == 2
    fixed = [n for n in r["notes"] if n["corrected"]]
    assert sorted((n["glyphId"], n["fret"], n["flagged"]) for n in fixed) == [("f16", 3, False), ("f5", 0, False)]
    assert not any(f["noteId"] in {n["id"] for n in fixed} for f in r["flags"])


def test_no_corrections_is_the_old_response():
    plain = analyze(BAD_PHOTO.read_bytes(), "bad_photo.jpg")
    assert plain["summary"]["corrected"] == 0 and not any(n["corrected"] for n in plain["notes"])
    assert all(n["glyphId"] for n in plain["notes"]) and "R13" not in {t["rule"] for t in plain["trace"]}
    assert len(plain["flags"]) == 3   # unchanged
    for empty in ("", "[]"):
        assert without_time(analyze(BAD_PHOTO.read_bytes(), "bad_photo.jpg", empty)) == without_time(plain)


def test_same_corrections_same_response():
    a, b = (analyze(BAD_PHOTO.read_bytes(), "bad_photo.jpg", FIXES) for _ in range(2))
    assert without_time(a) == without_time(b)


def test_at_most_200_corrections():
    glyphs = [ImageFact(f"f{i}", "glyph", {"kind": "number", "string": 1}) for i in range(201)]
    fixes = [{"glyphId": g.id, "fret": 0} for g in glyphs]
    assert [c.id for c in correction_facts(json.dumps(fixes[:200]), glyphs)][-1] == "c200"
    with pytest.raises(AnalyzeError) as e:
        correction_facts(json.dumps(fixes), glyphs)
    assert (e.value.status, e.value.code) == (400, "bad_correction")


def test_bad_correction_is_checked_after_vision():
    with pytest.raises(AnalyzeError) as e:
        analyze((DATA / "blank.png").read_bytes(), "blank.png", "not json")
    assert e.value.code == "no_staff"


@pytest.mark.parametrize("data, code", [
    (b"GIF89a" + b"\0" * 100, "unsupported_type"),
    (b"just some text\n", "unsupported_type"),
    (b"\x89PNG\r\n\x1a\n" + b"not really a png", "unreadable_image"),
    (b"\x89PNG\r\n\x1a\n" + b"\0" * (10 * 1024 * 1024), "too_large"),
])
def test_bad_bytes(data, code):
    with pytest.raises(AnalyzeError) as e:
        analyze(data, "x")
    assert (e.value.status, e.value.code) == (400, code)
