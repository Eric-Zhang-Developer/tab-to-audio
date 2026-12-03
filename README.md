# Tab-to-Audio

A multimedia expert system for CIS4930. It reads an image of printed guitar or bass tablature with computer vision, interprets the symbols with a forward-chaining rule engine, and plays the result as plucked-string audio in the browser. Next to the audio it shows the image with every read symbol boxed, the rules that fired, and the reads it was unsure about. A person can correct any read fret; the correction goes back through the rule engine and the result and the audio are produced again.

Team: Johan Diaz (lead), Miguel Gutierrez, Patrick Ouano, Eric Zhang, Bryan Zheng.

`LIMITATIONS.md` lists what the system does not do.

## How an image becomes sound

Read the code in this order; it is the order an image passes through it.

| Step | File | What it does |
|---|---|---|
| 1 | `backend/tabaudio/api.py` | Receives the upload at `POST /api/analyze` |
| 2 | `backend/tabaudio/pipeline.py` | Checks the file, then runs steps 3 to 5 |
| 3 | `backend/tabaudio/vision.py` | OpenCV: finds the staff, bar lines and symbols, and returns them as facts |
| 4 | `backend/tabaudio/rulebase.py` | The expert rules (R1–R9, R11–R13), each one data: when it matches and what fact it adds |
| 5 | `backend/tabaudio/engine.py` | The forward-chaining loop that fires the rules, then lays the concluded facts out as a score |
| 6 | `frontend/src/App.tsx` | Draws the reads over the image, lists flagged reads and rules fired |
| 7 | `frontend/src/audio/` | Turns the score into a schedule, synthesises the plucked strings, plays it and exports WAV |

`core.py` holds the classes the steps share (facts, working memory, the response models) and `config.py` every constant. `generate.py` draws the test tabs and `evaluate.py` scores the system on them; neither runs when the app is used.

## Requirements

- Python 3.13
- Node 24 (current LTS) and npm

Nothing needs the network at run time. The font for the generator is vendored in `backend/assets/fonts/`, and the UI fonts come from the `@fontsource` packages.

## Install

```
cd backend
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

```
cd frontend
npm install
```

## Run

Run the two servers in two terminals.

```
cd backend && source .venv/bin/activate
uvicorn tabaudio.api:app --reload --port 8000
```

```
cd frontend
npm run dev                              # http://localhost:5173
```

The Vite dev server forwards `/api` to `http://localhost:8000`. Open http://localhost:5173. Drop a PNG or JPG of one staff of tab on the page, or pick one of the three samples.

**One port instead of two.** Run `npm run build` in `frontend/` once. The backend then serves the built page itself at http://localhost:8000, so only the first server is needed.

## Test

```
cd backend && source .venv/bin/activate
pytest
```

```
cd frontend
npm test
npm run build                            # type-checks, then builds
```

## Evaluate

```
cd backend && source .venv/bin/activate
python -m tabaudio.evaluate
```

This runs every test case through the whole pipeline (5 timed runs each) and writes a folder named `evidence/` at the project root. Git ignores it; run the command to get it.

- `results.md` and `results.csv`: the results table.
- `environment.txt`: the machine the run used.
- One folder per case: the input, the three stage images, an annotated image, the full response, and the rule trace.

To include a real phone photo as case T12, save it as `backend/samples/real_photo.jpg`. Add `real_photo.truth.json` beside it if you want it scored; without one, the case is reported only.

## The test tabs and their answer files

Every test image is drawn by the generator, so the right answer is known exactly. Each tab has up to four files with the same name, in `backend/samples/` (the three tabs the page offers) and `backend/tests/data/` (the test set):

| File | Written by | What it is |
|---|---|---|
| `name.tab.json` | A person | The tab itself: which frets on which strings, in which order |
| `name.png` | The generator | The image drawn from it |
| `name.facts.json` | The generator | The facts a perfect read of the image gives. The answer key for vision; vision never reads it |
| `name.truth.json` | The generator | The notes and timing that should come out. The answer key for the whole pipeline |

`bad_photo.jpg` is the guitar riff's image, scaled, tilted, blurred, shaded and saved as a low-quality JPEG by the generator. It is not a real photograph.

The generator's outputs are committed, so a fresh clone runs without this step. To redraw them:

```
cd backend && source .venv/bin/activate
python -m tabaudio.generate --all        # glyph templates, the three samples, the test set
python -m tabaudio.generate --fixture    # frontend/src/fixtures/guitar_riff.response.json
```

## Frontend fixtures and two URL switches

- `frontend/src/fixtures/guitar_riff.response.json` is what a perfect read of `guitar_riff.png` returns: the real rule engine run on the generator's perfect facts. The frontend tests use it. `--fixture` above rebuilds it.
- `guitar_riff.flagged.response.json` is a copy edited by hand to contain flagged reads, for testing that state. No command produces it.
- `?fixture=guitar_riff` (or `guitar_riff.flagged`) on the dev server shows a fixture without calling the backend.
- `?capture=1` swaps in a silent player that runs on the page clock instead of the audio clock. It exists so a script can record the page frame by frame for the demo video. Nothing else uses it.

## Layout

```
backend/tabaudio/   api.py pipeline.py vision.py rulebase.py engine.py core.py config.py generate.py evaluate.py
backend/assets/     fonts/ (DejaVu Sans Mono + licence), templates/ (the digit and symbol images vision matches against)
backend/samples/    guitar_riff, bass_line, bad_photo
backend/tests/      pytest suites; data/ is the test set
frontend/src/       App.tsx, components/, audio/ (playback, string synthesis, WAV), lib/, fixtures/, __tests__/
```
