"""The HTTP API, in process."""
import pytest
from fastapi.testclient import TestClient

from tabaudio import api, generate as gen, pipeline
from tabaudio.core import AnalyzeResponse

client = TestClient(api.app)


def post(data: bytes, name="x.png", mime="image/png"):
    return client.post("/api/analyze", files={"file": (name, data, mime)})


def assert_error(r, status, code):
    assert r.status_code == status
    body = r.json()
    assert list(body) == ["error"] and body["error"]["code"] == code and body["error"]["message"]


def test_health():
    r = client.get("/api/health")
    assert (r.status_code, r.json()) == (200, {"status": "ok"})


def test_analyze_sample_is_schema_valid():
    r = post((gen.SAMPLES_DIR / "guitar_riff.png").read_bytes(), "guitar_riff.png")
    assert r.status_code == 200
    body = AnalyzeResponse.model_validate(r.json())
    assert body.filename == "guitar_riff.png" and body.summary.notes == 14 and "elapsedMs" in r.json()["summary"]


def test_blank_page_is_no_staff():
    assert_error(post((gen.TEST_DIR / "blank.png").read_bytes()), 422, "no_staff")


def test_text_file_is_rejected():
    assert_error(post(b"not an image", "notes.txt", "text/plain"), 400, "unsupported_type")


def test_text_dressed_as_png_is_rejected():
    assert_error(post(b"not an image", "fake.png", "image/png"), 400, "unsupported_type")


def test_oversized_file_is_rejected():
    assert_error(post(b"\x89PNG\r\n\x1a\n" + b"\0" * (10 * 1024 * 1024)), 400, "too_large")


def test_unreadable_image():
    assert_error(post(b"\xff\xd8\xff" + b"garbage"), 400, "unreadable_image")


def test_missing_file_field():
    assert_error(client.post("/api/analyze", files={"image": ("x.png", b"x", "image/png")}), 400, "bad_request")


BAD_PHOTO = (gen.SAMPLES_DIR / "bad_photo.jpg").read_bytes()


def post_corrections(corrections: str):
    return client.post("/api/analyze", files={"file": ("bad_photo.jpg", BAD_PHOTO, "image/jpeg")},
                       data={"corrections": corrections})


def test_valid_correction():
    r = post_corrections('[{"glyphId": "f5", "fret": 0}]')
    assert r.status_code == 200
    body = AnalyzeResponse.model_validate(r.json())
    assert body.summary.corrected == 1
    assert [(n.glyph_id, n.fret) for n in body.notes if n.corrected] == [("f5", 0)]


@pytest.mark.parametrize("corrections", [
    "not json",
    "[",
    '{"glyphId": "f5", "fret": 0}',                      # not an array
    '["f5"]',                                            # not objects
    '[{"glyphId": "f5"}]',                               # missing key
    '[{"glyphId": "f5", "fret": 0, "note": "x"}]',       # extra key
    '[{"glyphId": "f5", "fret": 25}]',
    '[{"glyphId": "f5", "fret": -1}]',
    '[{"glyphId": "f5", "fret": 1.5}]',
    '[{"glyphId": "f5", "fret": 2.0}]',
    '[{"glyphId": "f5", "fret": "3"}]',
    '[{"glyphId": "f5", "fret": true}]',
    '[{"glyphId": "f5", "fret": null}]',
    '[{"glyphId": "f5", "fret": 0}, {"glyphId": "f5", "fret": 1}]',   # twice
    '[{"glyphId": "f99", "fret": 0}]',                   # no such glyph
    '[{"glyphId": "f10", "fret": 0}]',                   # a symbol (h), not a number
    '[{"glyphId": "f1", "fret": 0}]',                    # the staff_lines fact
    '[{"glyphId": 5, "fret": 0}]',
    '[{"glyphId": ["f5"], "fret": 0}]',
    "[" * 100_000,                                       # nests too deep to parse
    "[" + ",".join('{"glyphId": "f5", "fret": 0}' for _ in range(201)) + "]",   # over 200 (also repeats)
])
def test_bad_correction(corrections):
    r = post_corrections(corrections)
    assert_error(r, 400, "bad_correction")
    assert r.json()["error"]["message"] == "That correction doesn't match this image."


def test_internal_error_hides_the_traceback(monkeypatch):
    def boom(*args):
        raise ValueError("secret detail")
    monkeypatch.setattr(pipeline, "analyze", boom)
    r = post((gen.SAMPLES_DIR / "guitar_riff.png").read_bytes())
    assert_error(r, 500, "internal")
    assert "secret" not in r.text and "Traceback" not in r.text


def test_samples_list():
    r = client.get("/api/samples")
    assert r.status_code == 200
    assert r.json() == [
        {"id": "guitar_riff", "label": "Guitar riff", "filename": "guitar_riff.png"},
        {"id": "bass_line", "label": "Bass line", "filename": "bass_line.png"},
        {"id": "bad_photo", "label": "Bad photo", "filename": "bad_photo.jpg"},
    ]


@pytest.mark.parametrize("sample_id, filename, mime", [("guitar_riff", "guitar_riff.png", "image/png"),
                                                       ("bass_line", "bass_line.png", "image/png"),
                                                       ("bad_photo", "bad_photo.jpg", "image/jpeg")])
def test_sample_images(sample_id, filename, mime):
    r = client.get(f"/api/samples/{sample_id}/image")
    assert r.status_code == 200 and r.headers["content-type"] == mime
    assert r.content == (gen.SAMPLES_DIR / filename).read_bytes()


def test_unknown_sample():
    assert_error(client.get("/api/samples/nope/image"), 404, "not_found")
