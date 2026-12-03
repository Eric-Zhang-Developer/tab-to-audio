"""Runs the test set through the whole pipeline and writes evidence/.

    python -m tabaudio.evaluate
"""
import base64
import csv
import datetime
import json
import platform
import shutil
import statistics
import subprocess
import sys
from importlib import metadata
from pathlib import Path

import cv2
import numpy as np

from .generate import BACKEND, SAMPLES_DIR, TEST_CASES, TEST_DIR
from .pipeline import AnalyzeError, analyze

EVIDENCE = BACKEND.parent / "evidence"
RUNS = 5
EXPECTED_FLAGS = {"misread_pair": 1}   # no flags unless stated
BLUE, ORANGE = (216, 78, 29), (9, 83, 180)   # #1d4ed8, #b45309 as BGR
PACKAGES = ["fastapi", "uvicorn", "python-multipart", "pydantic", "opencv-python-headless", "numpy", "pillow",
            "pytest", "httpx"]
COLUMNS = ["Case", "Instrument (expected / got)", "Notes expected", "Notes got", "Notes correct", "Note F1",
           "Rhythm accuracy", "Techniques correct", "Flags", "Rules fired", "Time ms", "Pass"]


# ---------- scoring ----------

def score(response: dict, truth: dict) -> dict:
    """Compares a response with a truth file. Columns are events (one column is one event);
    a predicted note is correct if a truth note has the same column index, string and fret."""
    got_notes = {n["id"]: n for n in response["notes"]}
    got = [{(got_notes[i]["string"], got_notes[i]["fret"]) for i in e["noteIds"]} for e in response["events"]]
    exp = [{(n["string"], n["fret"]) for n in e["notes"]} for e in truth["events"]]
    n_got, n_exp = sum(map(len, got)), sum(map(len, exp))
    matched = [i for i in range(min(len(got), len(exp))) if got[i] & exp[i]]
    correct = sum(len(got[i] & exp[i]) for i in matched)
    precision, recall = (correct / n_got if n_got else 0.0), (correct / n_exp if n_exp else 0.0)
    rhythm_ok = [i for i in matched if abs(response["events"][i]["dur"] - truth["events"][i]["dur"]) < 0.001]

    def technique(e, notes):
        t = e["technique"]
        if t is None:
            return None
        if "from" in t:   # truth
            return t["kind"], t["from"]["string"], t["from"]["fret"], t["to"]["string"], t["to"]["fret"]
        a, b = notes[t["fromNoteId"]], notes[t["toNoteId"]]
        return t["kind"], a["string"], a["fret"], b["string"], b["fret"]

    exp_tech = {i: technique(e, None) for i, e in enumerate(truth["events"]) if e["technique"]}
    got_tech = {i: technique(e, got_notes) for i, e in enumerate(response["events"]) if e["technique"]}
    tech_correct = sum(got_tech.get(i) == t for i, t in exp_tech.items())
    inst_ok = (response["instrument"]["name"], response["instrument"]["strings"]) == \
              (truth["instrument"]["name"], truth["instrument"]["strings"])
    times_ok = len(got) == len(exp) and all(
        abs(g["t"] - e["t"]) < 0.001 and abs(g["dur"] - e["dur"]) < 0.001
        for g, e in zip(response["events"], truth["events"]))
    exact = (inst_ok and got == exp and times_ok and got_tech == exp_tech
             and len(response["flags"]) == EXPECTED_FLAGS.get(truth["name"], 0))
    return {"notes_expected": n_exp, "notes_got": n_got, "notes_correct": correct,
            "f1": 2 * precision * recall / (precision + recall) if correct else 0.0,
            "matched": len(matched), "rhythm_ok": len(rhythm_ok),
            "tech_correct": tech_correct, "tech_total": len(exp_tech),
            "instrument_ok": inst_ok, "exact": exact, "flags": len(response["flags"])}


def meets_bad_photo_targets(s: dict) -> bool:
    """The bad-photo targets: staff found (the caller has a response), >= 70% of notes right, 1-5 flags."""
    return s["notes_correct"] >= 0.7 * s["notes_expected"] and 1 <= s["flags"] <= 5


def rules_fired(response: dict) -> str:
    counts: dict[str, int] = {}
    for t in response["trace"]:
        counts[t["rule"]] = counts.get(t["rule"], 0) + 1
    return " ".join(r if n == 1 else f"{r}×{n}" for r, n in sorted(counts.items(), key=lambda kv: int(kv[0][1:])))


# ---------- evidence ----------

def decode(data_url: str) -> np.ndarray:
    return cv2.imdecode(np.frombuffer(base64.b64decode(data_url.split(",", 1)[1]), np.uint8), cv2.IMREAD_COLOR)


def annotated(response: dict) -> np.ndarray:
    img = decode(response["image"]["dataUrl"])
    for m in response["notes"] + response["symbols"]:
        x, y, w, h = m["box"]
        cv2.rectangle(img, (x - 3, y - 3), (x + w + 2, y + h + 2), ORANGE if m["flagged"] else BLUE, 2 if m["flagged"] else 1)
    for f in response["flags"]:
        if f["box"] and not f["noteId"]:
            x, y, w, h = f["box"]
            cv2.rectangle(img, (x - 5, y - 5), (x + w + 4, y + h + 4), ORANGE, 2)
    return img


def run_case(case: str, name: str, path: Path, truth: dict | None) -> dict:
    data = path.read_bytes()
    folder = EVIDENCE / f"{case}_{name}"
    folder.mkdir(parents=True)
    cv2.imwrite(str(folder / "input.png"), cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED))
    times, response, err = [], None, None
    for _ in range(RUNS):
        try:
            response = analyze(data, path.name)
            times.append(response["summary"]["elapsedMs"])
        except AnalyzeError as e:
            err = e
    stages = response["stages"] if response else [s.model_dump(by_alias=True) for s in err.stages]
    for s in stages:
        cv2.imwrite(str(folder / f"stage_{s['id']}.png"), decode(s["dataUrl"]))
    if response is None:
        (folder / "response.json").write_text(json.dumps({"error": {"code": err.code, "message": err.message}}, indent=2) + "\n")
        (folder / "trace.txt").write_text("")
        expected = truth.get("error") if truth else None
        return {"Case": f"{case} {name}", "Instrument (expected / got)": f"— / {err.code}",
                "Notes expected": "—", "Notes got": "—", "Notes correct": "—", "Note F1": "—",
                "Rhythm accuracy": "—", "Techniques correct": "—", "Flags": "—", "Rules fired": "—",
                "Time ms": "—", "Pass": "yes" if err.code == expected else "no", "_score": None}
    cv2.imwrite(str(folder / "annotated.png"), annotated(response))
    (folder / "response.json").write_text(json.dumps(response, indent=2, ensure_ascii=False) + "\n")
    (folder / "trace.txt").write_text("".join(f"{t['step']}\t{t['rule']}\t{t['saw']} → {t['concluded']}\n"
                                              for t in response["trace"]))
    row = {"Case": f"{case} {name}", "Flags": len(response["flags"]), "Rules fired": rules_fired(response),
           "Time ms": statistics.median(times), "Notes got": len(response["notes"]), "_score": None}
    got_label = response["instrument"]["label"]
    if truth is None or "events" not in truth:
        return row | {"Instrument (expected / got)": f"— / {got_label}", "Notes expected": "—", "Notes correct": "—",
                      "Note F1": "—", "Rhythm accuracy": "—", "Techniques correct": "—",
                      "Pass": "report only" if truth is None else "no"}
    s = score(response, truth)
    passed = meets_bad_photo_targets(s) if name == "bad_photo" else s["exact"]
    return row | {"_score": s, "Instrument (expected / got)": f"{truth['instrument']['label']} / {got_label}",
                  "Notes expected": s["notes_expected"], "Notes correct": s["notes_correct"], "Note F1": f"{s['f1']:.2f}",
                  "Rhythm accuracy": f"{s['rhythm_ok']}/{s['matched']}",
                  "Techniques correct": f"{s['tech_correct']}/{s['tech_total']}", "Pass": "yes" if passed else "no"}


def cpu() -> str:
    if sys.platform == "darwin":
        out = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True)
        if out.returncode == 0:
            return out.stdout.strip()
    return platform.processor() or platform.machine()


def environment() -> str:
    lines = [f"Date: {datetime.datetime.now().astimezone().isoformat(timespec='seconds')}",
             f"OS: {platform.platform()}", f"CPU: {cpu()}", f"Python: {sys.version.split()[0]}"]
    lines += [f"{p}: {metadata.version(p)}" for p in PACKAGES]
    return "\n".join(lines) + "\n"


def cases() -> list[tuple[str, str, Path, dict | None]]:
    out = []
    for case, name in TEST_CASES:
        image = next(p for p in (TEST_DIR / f"{name}.png", TEST_DIR / f"{name}.jpg") if p.exists())
        out.append((case, name, image, json.loads((TEST_DIR / f"{name}.truth.json").read_text())))
    real = sorted(p for p in SAMPLES_DIR.glob("real_photo.*") if p.suffix.lower() in (".png", ".jpg", ".jpeg"))
    if real:
        truth = SAMPLES_DIR / "real_photo.truth.json"
        out.insert(11, ("T12", "real_photo", real[0], json.loads(truth.read_text()) if truth.exists() else None))
    return out


def main() -> None:
    shutil.rmtree(EVIDENCE, ignore_errors=True)
    EVIDENCE.mkdir()
    rows = [run_case(*c) for c in cases()]
    (EVIDENCE / "environment.txt").write_text(environment())

    scored = [r["_score"] for r in rows if r["_score"]]
    exp, got, ok = (sum(s[k] for s in scored) for k in ("notes_expected", "notes_got", "notes_correct"))
    p, rec = (ok / got if got else 0), (ok / exp if exp else 0)
    times = [r["Time ms"] for r in rows if r["Time ms"] != "—"]
    total = {"Case": "Total", "Instrument (expected / got)": f"{sum(s['instrument_ok'] for s in scored)}/{len(scored)} right",
             "Notes expected": exp, "Notes got": got, "Notes correct": ok,
             "Note F1": f"{2 * p * rec / (p + rec):.2f}" if ok else "0.00",
             "Rhythm accuracy": f"{sum(s['rhythm_ok'] for s in scored)}/{sum(s['matched'] for s in scored)}",
             "Techniques correct": f"{sum(s['tech_correct'] for s in scored)}/{sum(s['tech_total'] for s in scored)}",
             "Flags": sum(r["Flags"] for r in rows if r["Flags"] != "—"), "Rules fired": "",
             "Time ms": f"{statistics.median(times)} (median)",
             "Pass": f"{sum(r['Pass'] == 'yes' for r in rows)}/{sum(r['Pass'] in ('yes', 'no') for r in rows)}"}

    with open(EVIDENCE / "results.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows + [total])

    md = ["# Results", "",
          f"Every case run through the full pipeline (`analyze`), {RUNS} times; time is the median `elapsedMs`. "
          "T11 passes on the bad-photo targets (staff found, at least 70% of notes right, 1 to 5 flags); "
          "T01–T10 pass only if exact; T13 and T14 pass on `no_staff`. "
          "`bad_photo` is a synthetically degraded image, not a real photograph.", "",
          "| " + " | ".join(COLUMNS) + " |", "|" + "---|" * len(COLUMNS)]
    md += ["| " + " | ".join(str(r[c]) for c in COLUMNS) + " |" for r in rows]
    md += ["| " + " | ".join(f"**{total[c]}**" if total[c] != "" else "" for c in COLUMNS) + " |", ""]
    if not any(r["Case"].startswith("T12") for r in rows):
        md.append("T12 (`real_photo`) was not run: no real photo was supplied at `backend/samples/real_photo.jpg`.")
    md += ["", f"Median time across cases: {statistics.median(times)} ms.", ""]
    (EVIDENCE / "results.md").write_text("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
