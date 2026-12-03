"""The knowledge base: the expert rules R1-R9 and R11-R13.

Each rule is data: an id, its Milestone 2 statement, a salience, a `match` that reads
working memory and returns activations, and a `fire` that returns the facts it adds.
Rules never call each other and never change or remove a fact.
"""
import statistics

from .config import (AMBIG_MARGIN, COL_TOL, CONF_FLAG, G_TARGET, HOLD_RATIO, INSTRUMENTS, LINE_W, MAX_FRET,
                     NUMBER_WORDS, ORDINALS, SLOT_W, pitch_name)
from .core import Activation, ExpertRule, FireResult, ImageFact, WorkingMemory

TECHNIQUES = {"h": "hammer_on", "p": "pull_off", "/": "slide_up", "\\": "slide_down"}


# ---------- queries shared by several rules ----------

def new_fact(wm: WorkingMemory, type_: str, origin: str, derived_from: list[str], **attrs) -> ImageFact:
    return ImageFact(wm.new_id(), type_, attrs, origin, derived_from)


def value_of(wm: WorkingMemory, glyph: ImageFact) -> str:
    """A glyph's value after any guess (R12)."""
    guess = next((g for g in wm.by_type("guess") if g.attrs["glyph_id"] == glyph.id), None)
    return guess.attrs["value"] if guess else glyph.attrs["value"]


def has_guess(wm: WorkingMemory, glyph: ImageFact) -> bool:
    return any(g.attrs["glyph_id"] == glyph.id for g in wm.by_type("guess"))


def on_staff(wm: WorkingMemory, kind: str) -> list[ImageFact]:
    return [g for g in wm.by_type("glyph") if g.attrs["kind"] == kind and g.attrs["string"] is not None]


def full_height_lines(wm: WorkingMemory) -> list[ImageFact]:
    """vlines that span from the top staff line to the bottom one (± 0.25 G), left to right."""
    ys = wm.first("staff_lines").attrs["ys"]
    tol = 0.25 * G_TARGET
    return sorted((v for v in wm.by_type("vline")
                   if abs(v.attrs["y0"] - ys[0]) <= tol and abs(v.attrs["y1"] - ys[-1]) <= tol),
                  key=lambda v: v.attrs["x"])


def vline_box(v: ImageFact) -> list[int]:
    a = v.attrs
    return [round(a["x"]) - LINE_W // 2, round(a["y0"]) - LINE_W // 2, LINE_W, round(a["y1"] - a["y0"]) + LINE_W]


def col_x(col: list[ImageFact]) -> float:
    return col[0].attrs["col_x"]


def column_gaps(wm: WorkingMemory, unit: float) -> list[float]:
    """Gap of each column: distance to the next column; for the last, the distance
    to the closing bar plus half a unit if a full-height line lies to its right, else one unit."""
    xs = [col_x(c) for c in wm.columns()]
    gaps = [b - a for a, b in zip(xs, xs[1:])]
    if xs:
        right = [v.attrs["x"] for v in full_height_lines(wm) if v.attrs["x"] > xs[-1]]
        gaps.append(right[0] - xs[-1] + unit / 2 if right else unit)
    return gaps


def string_name(wm: WorkingMemory, string: int) -> str:
    return INSTRUMENTS[wm.first("instrument").attrs["strings"]]["string_names"][string - 1]


# ---------- R1, R2: instrument from the line count ----------

def match_staff(rule_id: str, counts: tuple[int, ...]):
    def match(wm):
        return [Activation(rule_id, (s.id,), {"staff": s}) for s in wm.by_type("staff_lines")
                if s.attrs["count"] in counts]
    return match


def fire_staff(rule_id: str):
    def fire(a, wm):
        n = a.bindings["staff"].attrs["count"]
        inst = INSTRUMENTS[n]
        fact = new_fact(wm, "instrument", rule_id, list(a.key), name=inst["name"], strings=n,
                        label=inst["label"], tuning=inst["tuning"])
        return FireResult([fact], f"{n} evenly spaced lines", f"{inst['label']}, standard tuning", staff_wide=True)
    return fire


# ---------- R13: a person's correction ----------

def match_r13(wm):
    acts = []
    for c in wm.by_type("correction"):
        g = wm.get(c.attrs["glyph_id"])
        acts.append(Activation("R13", (c.id, g.id), {"correction": c, "glyph": g, "x": g.attrs["x"],
                                                     "string": g.attrs["string"]}))
    return acts


def fire_r13(a, wm):
    c, g = a.bindings["correction"], a.bindings["glyph"]
    fret = c.attrs["fret"]
    guess = new_fact(wm, "guess", "R13", list(a.key), glyph_id=g.id, value=str(fret))
    return FireResult([guess], f"Corrected by a person: {g.attrs['value']} on the {ORDINALS[g.attrs['string'] - 1]} "
                      f"line is {fret}", f"Used {fret} in place of the image's read", boxes=[g.attrs["box"]])


# ---------- R12: an unclear symbol ----------

def match_r12(wm):
    return [Activation("R12", (g.id,), {"glyph": g, "x": g.attrs["x"], "string": g.attrs["string"]})
            for g in wm.by_type("glyph")
            if g.attrs["string"] is not None and g.attrs["conf"] < CONF_FLAG and not has_guess(wm, g)]


def neighbour_frets(wm: WorkingMemory, glyph: ImageFact) -> list[int]:
    """Frets read confidently within three columns of `glyph`; those on its string if any.
    (R12 fires before R3, so the confident number glyphs stand in for the notes.)"""
    confident = [g for g in on_staff(wm, "number") if g is not glyph and g.attrs["conf"] >= CONF_FLAG
                 and g.attrs["value"].isdigit() and int(g.attrs["value"]) <= MAX_FRET]
    xs: list[float] = []
    for x in sorted([g.attrs["x"] for g in confident] + [glyph.attrs["x"]]):
        if not xs or x - xs[-1] > COL_TOL:
            xs.append(x)

    def column(x):
        return min(range(len(xs)), key=lambda i: abs(xs[i] - x))

    near = [g for g in confident if abs(column(g.attrs["x"]) - column(glyph.attrs["x"])) <= 3]
    same = [g for g in near if g.attrs["string"] == glyph.attrs["string"]]
    return [int(g.attrs["value"]) for g in (same or near)]


def fire_r12(a, wm):
    g = a.bindings["glyph"]
    cands = g.attrs["candidates"]
    value = cands[0]["value"] if cands else g.attrs["value"]
    action = ("Two digits close together, read as one fret" if len(g.attrs["parts"]) >= 2
              else "Kept the best match and flagged it")
    if (len(cands) >= 2 and cands[0]["score"] - cands[1]["score"] <= AMBIG_MARGIN
            and cands[0]["value"].isdigit() and cands[1]["value"].isdigit()):
        frets = neighbour_frets(wm, g)
        if frets:
            median = statistics.median(frets)
            # min() keeps the better-scoring candidate on a tie
            value = min(cands[:2], key=lambda c: abs(int(c["value"]) - median))["value"]
            action = f"Could be {cands[0]['value']} or {cands[1]['value']}; chose {value} from the notes around it"
    conf = g.attrs["conf"]
    guess = new_fact(wm, "guess", "R12", [g.id], glyph_id=g.id, value=value)
    flag = new_fact(wm, "flag", "R12", [g.id], rule="R12", glyph_id=g.id, read_as=value, conf=conf, action=action)
    return FireResult([guess, flag], f"A symbol too blurry to be sure of ({conf:.2f})",
                      f"Kept the best guess ({value}) and flagged it", boxes=[g.attrs["box"]])


# ---------- R11: a fret above 24 is two digits ----------

def match_r11(wm):
    acts = []
    for g in on_staff(wm, "number"):
        v = value_of(wm, g)
        if v.isdigit() and int(v) > MAX_FRET and len(g.attrs["parts"]) >= 2:
            acts.append(Activation("R11", (g.id,), {"glyph": g, "x": g.attrs["x"], "string": g.attrs["string"]}))
    return acts


def fire_r11(a, wm):
    g = a.bindings["glyph"]
    value, s = value_of(wm, g), g.attrs["string"]
    parts = sorted(g.attrs["parts"], key=lambda p: p["box"][0])
    new = []
    for p in parts:
        x, y, w, h = p["box"]
        new.append(new_fact(wm, "glyph", "R11", [g.id], kind="number", value=p["value"], string=s,
                            x=x + w / 2, y=y + h / 2, box=p["box"], conf=p["conf"],
                            candidates=[{"value": p["value"], "score": p["conf"]}], parts=[],
                            split_of=g.id, col_x=g.attrs["x"]))
    digits = [p["value"] for p in parts]
    new.append(new_fact(wm, "flag", "R11", [g.id], rule="R11", glyph_id=g.id, read_as=" then ".join(digits),
                        conf=g.attrs["conf"],
                        action=f"Read {value}, above fret 24; split into {', '.join(digits[:-1])} and {digits[-1]}"))
    return FireResult(new, f"{value} on the {ORDINALS[s - 1]} line, above fret 24",
                      f"Misread: treated as {' then '.join(digits)}", boxes=[g.attrs["box"]])


# ---------- R3: a number on a line is a fret on a string ----------

def match_r3(wm):
    inst = wm.first("instrument")
    if inst is None:
        return []
    acts = []
    for g in on_staff(wm, "number"):
        v = value_of(wm, g)
        if v.isdigit() and int(v) <= MAX_FRET and (g.attrs["conf"] >= CONF_FLAG or has_guess(wm, g)):
            acts.append(Activation("R3", (g.id, inst.id), {"glyph": g, "x": g.attrs["x"], "string": g.attrs["string"]}))
    return acts


def fire_r3(a, wm):
    g = a.bindings["glyph"]
    s, fret = g.attrs["string"], int(value_of(wm, g))
    midi = wm.get(a.key[1]).attrs["tuning"][s - 1] + fret
    pitch = pitch_name(midi)
    note = new_fact(wm, "note", "R3", list(a.key), string=s, fret=fret, midi=midi, pitch=pitch,
                    x=g.attrs["x"], box=g.attrs["box"], conf=g.attrs["conf"], glyph_id=g.id,
                    col_x=g.attrs.get("col_x", g.attrs["x"]), split_of=g.attrs.get("split_of"))
    return FireResult([note], f"{fret} on the {ORDINALS[s - 1]} line",
                      f"{string_name(wm, s)} string, fret {fret} ({pitch})", [note.id])


# ---------- R4: numbers stacked in a column are a chord ----------

def match_r4(wm):
    acts = []
    for col in wm.columns():
        # the parts of one split number count as a single note
        if len({n.attrs["split_of"] or n.id for n in col}) >= 2:
            acts.append(Activation("R4", tuple(sorted(n.id for n in col)), {"col": col, "x": col_x(col)}))
    return acts


def fire_r4(a, wm):
    col = a.bindings["col"]
    chord = new_fact(wm, "chord", "R4", list(a.key), note_ids=[n.id for n in col], x=col_x(col))
    return FireResult([chord], f"{len(col)} numbers in one column", "Play them together as a chord",
                      [n.id for n in col])


# ---------- R9: a full-height vertical line ends a measure ----------

def match_r9(wm):
    if wm.first("staff_lines") is None:
        return []
    xs = [col_x(c) for c in wm.columns()]
    acts, prev, measure = [], float("-inf"), 0
    for v in full_height_lines(wm):
        if any(prev < x < v.attrs["x"] for x in xs):
            measure += 1
            acts.append(Activation("R9", (v.id,), {"vline": v, "measure": measure, "x": v.attrs["x"]}))
        prev = v.attrs["x"]
    return acts


def fire_r9(a, wm):
    v, m = a.bindings["vline"], a.bindings["measure"]
    n = wm.first("staff_lines").attrs["count"]
    end = new_fact(wm, "measure_end", "R9", [v.id], x=v.attrs["x"], measure=m)
    return FireResult([end], f"A line crossing all {NUMBER_WORDS[n]} strings", f"End of measure {m}",
                      boxes=[vline_box(v)])


# ---------- R8: even spacing with no rhythm marks is steady eighths ----------

def match_r8(wm):
    if wm.by_type("note") and not wm.by_type("rhythm_unit"):
        return [Activation("R8", ())]
    return []


def fire_r8(a, wm):
    xs = [col_x(c) for c in wm.columns()]
    gaps = [b - a for a, b in zip(xs, xs[1:])]
    # Known limit: a single column has no spacing to read; assume the generator's slot width
    px = statistics.median(gaps) if gaps else float(SLOT_W)
    unit = new_fact(wm, "rhythm_unit", "R8", [n.id for n in wm.by_type("note")], px=px, beats=0.5)
    if all(abs(g - px) <= 0.25 * px for g in gaps):
        saw, concluded = "Even spacing, no rhythm marks", "Steady eighth notes"
    else:
        saw, concluded = f"No rhythm marks; the usual gap is {round(px)} px", "The usual gap is an eighth note"
    return FireResult([unit], saw, concluded, staff_wide=True)


# ---------- R7: a long gap after a note holds it ----------

def match_r7(wm):
    unit = wm.first("rhythm_unit")
    if unit is None:
        return []
    px = unit.attrs["px"]
    return [Activation("R7", (unit.id, *(n.id for n in col)), {"col": col, "gap": gap, "x": col_x(col)})
            for col, gap in zip(wm.columns(), column_gaps(wm, px)) if gap / px >= HOLD_RATIO]


def fire_r7(a, wm):
    col = a.bindings["col"]
    k = round(a.bindings["gap"] / wm.get(a.key[0]).attrs["px"])
    hold = new_fact(wm, "hold", "R7", list(a.key), x=col_x(col), slots=k)
    if k == 2:
        saw, concluded = "A gap about twice the normal one", "Hold that note twice as long"
    else:
        saw, concluded = f"A gap about {k}× the normal one", f"Hold that note {k}× as long"
    return FireResult([hold], saw, concluded, [n.id for n in col])


# ---------- R5, R6: a symbol between two notes on its string ----------

def match_link(rule_id: str, symbols: str):
    def match(wm):
        unit = wm.first("rhythm_unit")
        if unit is None:
            return []
        reach = 2.5 * unit.attrs["px"]
        acts = []
        for g in on_staff(wm, "symbol"):
            if value_of(wm, g) not in symbols:
                continue
            x, s = g.attrs["x"], g.attrs["string"]
            on_string = [n for n in wm.by_type("note") if n.attrs["string"] == s]
            left = max((n for n in on_string if n.attrs["x"] < x), key=lambda n: n.attrs["x"], default=None)
            right = min((n for n in on_string if n.attrs["x"] > x), key=lambda n: n.attrs["x"], default=None)
            if left and right and x - left.attrs["x"] <= reach and right.attrs["x"] - x <= reach:
                acts.append(Activation(rule_id, (g.id, left.id, right.id),
                                       {"symbol": g, "from": left, "to": right, "x": x, "string": s}))
        return acts
    return match


def fire_link(rule_id: str):
    def fire(a, wm):
        g, frm, to = a.bindings["symbol"], a.bindings["from"], a.bindings["to"]
        sym, fa, fb = value_of(wm, g), frm.attrs["fret"], to.attrs["fret"]
        kind = TECHNIQUES[sym]
        new = [new_fact(wm, "technique", rule_id, list(a.key), kind=kind, from_note=frm.id, to_note=to.id,
                        symbol_glyph_id=g.id)]
        if rule_id == "R5":
            saw = f"{'An' if sym == 'h' else 'A'} {sym} between {fa} and {fb}"
            concluded = f"{'Hammer-on' if sym == 'h' else 'Pull-off'}: second note not re-picked"
            wrong = "down" if sym == "h" and to.attrs["midi"] < frm.attrs["midi"] else \
                    "up" if sym == "p" and to.attrs["midi"] > frm.attrs["midi"] else None
            if wrong:
                new.append(new_fact(wm, "flag", "R5", list(a.key), rule="R5", glyph_id=g.id,
                                    read_as=f"{fa}{sym}{fb}", conf=g.attrs["conf"],
                                    action=f"{sym} between {fa} and {fb} goes {wrong}; played as written"))
        else:
            saw = f"A {sym} between {fa} and {fb}"
            concluded = f"Slide {'up' if sym == '/' else 'down'} from fret {fa} to fret {fb}"
        return FireResult(new, saw, concluded, [frm.id, to.id], [g.attrs["box"]])
    return fire


# The numbers are the design's. R10 (repeats) was not built; R13 was added for corrections.
RULES = [
    ExpertRule("R1", "Guitar staff",
               "IF there are 6 evenly spaced horizontal lines, THEN it is a guitar tab staff.",
               100, match_staff("R1", (6,)), fire_staff("R1")),
    ExpertRule("R2", "Bass staff",
               "IF there are 4 or 5 evenly spaced horizontal lines, THEN it is a bass tab staff.",
               100, match_staff("R2", (4, 5)), fire_staff("R2")),
    ExpertRule("R3", "Fret on a string",
               "IF a number is on a line, THEN play that fret on that string.",
               70, match_r3, fire_r3),
    ExpertRule("R4", "Chord",
               "IF numbers are stacked in the same column, THEN play them together as a chord.",
               60, match_r4, fire_r4),
    ExpertRule("R5", "Hammer-on or pull-off",
               "IF an \"h\" or \"p\" is between two numbers, THEN play a hammer-on or pull-off "
               "(don't re-pick the second note).",
               20, match_link("R5", "hp"), fire_link("R5")),
    ExpertRule("R6", "Slide",
               "IF a \"/\" or \"\\\" is between two numbers, THEN slide between the frets.",
               20, match_link("R6", "/\\"), fire_link("R6")),
    ExpertRule("R7", "Hold",
               "IF the gap after a note is about twice the normal gap, THEN hold the note about twice as long.",
               30, match_r7, fire_r7),
    ExpertRule("R8", "Steady eighths",
               "IF notes are evenly spaced with no rhythm marks, THEN assume steady eighth notes.",
               40, match_r8, fire_r8),
    ExpertRule("R9", "Measure end",
               "IF a vertical line crosses all strings, THEN it marks the end of a measure.",
               50, match_r9, fire_r9),
    ExpertRule("R11", "Misread fret",
               "IF a fret number reads higher than 24, THEN it is probably a misread; treat it as two separate digits.",
               80, match_r11, fire_r11),
    ExpertRule("R12", "Unclear symbol",
               "IF a symbol is unclear, THEN guess from the notes around it and flag it for the user.",
               90, match_r12, fire_r12),
    ExpertRule("R13", "Corrected read",
               "IF a person has corrected a read, THEN use their value in place of the image's.",
               95, match_r13, fire_r13),
]
