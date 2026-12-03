"""analyze(bytes, filename, corrections) -> the POST /api/analyze response."""
import json
import time

import cv2
import numpy as np

from .config import MAX_FRET
from .core import ImageFact, ImageInfo, Stage
from .engine import InferenceEngine
from .generate import png_data_url
from .vision import NoStaffError, read_tab

MAX_BYTES = 10 * 1024 * 1024
MAX_CORRECTIONS = 200
PNG_MAGIC, JPEG_MAGIC = b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"


class AnalyzeError(Exception):
    """A failure the client is told about. `stages` holds any stage images made."""

    def __init__(self, status: int, code: str, message: str, stages: list[Stage] = ()):
        super().__init__(message)
        self.status, self.code, self.message, self.stages = status, code, message, list(stages)


def correction_facts(raw: str | None, facts: list[ImageFact]) -> list[ImageFact]:
    """The `corrections` field as `correction` facts `c1`, `c2`, …; raises
    `bad_correction` unless every entry names a distinct on-staff number glyph and a fret 0-24."""
    if not raw:
        return []
    try:
        items = json.loads(raw)
    except (ValueError, RecursionError):
        items = None
    glyphs = {f.id for f in facts if f.type == "glyph" and f.attrs["kind"] == "number" and f.attrs["string"] is not None}
    ok = isinstance(items, list) and len(items) <= MAX_CORRECTIONS and all(
        isinstance(c, dict) and c.keys() == {"glyphId", "fret"}
        and isinstance(c["glyphId"], str) and c["glyphId"] in glyphs
        and type(c["fret"]) is int and 0 <= c["fret"] <= MAX_FRET for c in items)
    if not ok or len({c["glyphId"] for c in items}) != len(items):
        raise AnalyzeError(400, "bad_correction", "That correction doesn't match this image.")
    return [ImageFact(f"c{i}", "correction", {"glyph_id": c["glyphId"], "fret": c["fret"]}, "user")
            for i, c in enumerate(items, 1)]


def analyze(data: bytes, filename: str, corrections: str | None = None) -> dict:
    """`corrections` is the raw multipart field (a JSON string), validated after vision."""
    start = time.perf_counter()
    if len(data) > MAX_BYTES:
        raise AnalyzeError(400, "too_large", "That image is larger than 10 MB.")
    if not data.startswith((PNG_MAGIC, JPEG_MAGIC)):
        raise AnalyzeError(400, "unsupported_type", "That file isn't a PNG or JPG.")
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise AnalyzeError(400, "unreadable_image", "Couldn't open that file as an image.")
    try:
        vision = read_tab(image)
    except NoStaffError as e:
        raise AnalyzeError(422, "no_staff", "Couldn't find a staff in this image.", e.stages) from e
    score = InferenceEngine().run(vision.facts + correction_facts(corrections, vision.facts))
    h, w = vision.normalized_image.shape[:2]
    info = ImageInfo(width=w, height=h, data_url=png_data_url(vision.normalized_image))
    elapsed_ms = round((time.perf_counter() - start) * 1000)
    return score.to_response(filename, info, vision.stages, elapsed_ms).model_dump(by_alias=True)
