"""The HTTP API: four endpoints and the error mapping, plus the built frontend if present."""
import logging

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from . import pipeline
from .core import AnalyzeResponse
from .generate import SAMPLES_DIR

log = logging.getLogger("tabaudio")
app = FastAPI(title="Tab-to-Audio")

SAMPLES = [
    {"id": "guitar_riff", "label": "Guitar riff", "filename": "guitar_riff.png"},
    {"id": "bass_line", "label": "Bass line", "filename": "bass_line.png"},
    {"id": "bad_photo", "label": "Bad photo", "filename": "bad_photo.jpg"},
]


def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


@app.exception_handler(HTTPException)
def http_error(request, exc: HTTPException):
    return error(exc.status_code, "not_found" if exc.status_code == 404 else "bad_request", str(exc.detail))


@app.exception_handler(RequestValidationError)
def validation_error(request, exc: RequestValidationError):
    return error(400, "bad_request", 'Send the image as the form field "file".')


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/analyze", response_model=AnalyzeResponse)
def analyze(file: UploadFile = File(...), corrections: str | None = Form(None)):
    data = file.file.read(pipeline.MAX_BYTES + 1)   # one byte over is enough to know it is too large
    try:
        return pipeline.analyze(data, file.filename or "upload", corrections)
    except pipeline.AnalyzeError as e:
        return error(e.status, e.code, e.message)
    except Exception:
        log.exception("analyze failed for %r", file.filename)
        return error(500, "internal", "Something went wrong while reading this image.")


@app.get("/api/samples")
def samples():
    return SAMPLES


@app.get("/api/samples/{sample_id}/image")
def sample_image(sample_id: str):
    sample = next((s for s in SAMPLES if s["id"] == sample_id), None)
    if sample is None:
        return error(404, "not_found", f"No sample called {sample_id!r}.")
    return FileResponse(SAMPLES_DIR / sample["filename"])


# Serves the built frontend on the same port, so the whole app can be shared as one URL.
# Only when `npm run build` has been run; in development Vite serves the page instead.
DIST = SAMPLES_DIR.parents[1] / "frontend" / "dist"
if DIST.is_dir():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="frontend")
