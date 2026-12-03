"""Each rule on small hand-built fact lists, firing and not firing."""
import pytest

from tabaudio.core import ImageFact, WorkingMemory
from tabaudio.engine import InferenceEngine
from tabaudio.rulebase import RULES

R = {r.id: r for r in RULES}
YS = [40, 64, 88, 112, 136, 160]


def fact(id_, type_, **attrs):
    return ImageFact(id_, type_, attrs, "test" if type_ not in ("staff_lines", "vline", "glyph") else "vision")


def staff(count=6):
    return fact("st", "staff_lines", count=count, ys=YS[:count], x0=40, x1=712, gap=24)


def glyph(id_, value, string, x, conf=1.0, kind="number", parts=(), candidates=None):
    return fact(id_, "glyph", kind=kind, value=value, string=string, x=x, y=YS[(string or 1) - 1],
                box=[int(x) - 5, 32, 11, 16], conf=conf, parts=list(parts),
                candidates=candidates or [{"value": value, "score": conf}])


def note(id_, string, fret, x, col_x=None, split_of=None, midi=None):
    return fact(id_, "note", string=string, fret=fret, midi=midi if midi is not None else 40 + fret,
                pitch="?", x=x, box=[int(x) - 5, 32, 11, 16], conf=1.0, glyph_id="g" + id_,
                col_x=x if col_x is None else col_x, split_of=split_of)


def vline(id_, x, y0=40, y1=160):
    return fact(id_, "vline", x=x, y0=y0, y1=y1)


GUITAR = fact("inst", "instrument", name="guitar", strings=6, label="Guitar", tuning=[64, 59, 55, 50, 45, 40])
UNIT = fact("unit", "rhythm_unit", px=56.0, beats=0.5)


def fire(rule_id, facts):
    """Matches `rule_id` against `facts`; fires each activation; returns (activations, results)."""
    wm = WorkingMemory(facts)
    acts = R[rule_id].match(wm)
    return acts, [R[rule_id].fire(a, wm) for a in acts]


def added(results, type_):
    return [f for r in results for f in r.new_facts if f.type == type_]


# ---------- R1, R2 ----------

def test_r1_six_lines_is_guitar():
    _, res = fire("R1", [staff(6)])
    inst, = added(res, "instrument")
    assert inst.attrs["name"] == "guitar" and inst.attrs["tuning"] == [64, 59, 55, 50, 45, 40]
    assert (res[0].saw, res[0].concluded, res[0].staff_wide) == ("6 evenly spaced lines", "Guitar, standard tuning", True)


def test_r1_not_on_four_lines():
    assert fire("R1", [staff(4)])[0] == []


@pytest.mark.parametrize("count, label, tuning", [(4, "Bass", [43, 38, 33, 28]),
                                                  (5, "5-string bass", [43, 38, 33, 28, 23])])
def test_r2_four_or_five_lines_is_bass(count, label, tuning):
    _, res = fire("R2", [staff(count)])
    inst, = added(res, "instrument")
    assert (inst.attrs["name"], inst.attrs["tuning"], inst.attrs["strings"]) == ("bass", tuning, count)
    assert (res[0].saw, res[0].concluded) == (f"{count} evenly spaced lines", f"{label}, standard tuning")


def test_r2_not_on_six_lines():
    assert fire("R2", [staff(6)])[0] == []


# ---------- R12 ----------

def test_r12_flags_a_blurry_glyph_and_keeps_the_best_match():
    _, res = fire("R12", [staff(), glyph("g1", "7", 3, 100, conf=0.45,
                                         candidates=[{"value": "7", "score": 0.45}, {"value": "1", "score": 0.20}])])
    guess, = added(res, "guess")
    flag, = added(res, "flag")
    assert guess.attrs == {"glyph_id": "g1", "value": "7"}
    assert flag.attrs["action"] == "Kept the best match and flagged it" and flag.attrs["conf"] == 0.45
    assert (res[0].saw, res[0].concluded) == ("A symbol too blurry to be sure of (0.45)", "Kept the best guess (7) and flagged it")


def test_r12_guesses_from_the_notes_around_it():
    near = [glyph(f"n{i}", v, 3, x) for i, (v, x) in enumerate([("7", 44), ("8", 100), ("9", 212)])]
    other_string = glyph("o", "0", 1, 156)
    blurry = glyph("g1", "3", 3, 156, conf=0.50,
                   candidates=[{"value": "3", "score": 0.50}, {"value": "8", "score": 0.46}])
    _, res = fire("R12", [staff(), *near, other_string, blurry])
    assert added(res, "guess")[0].attrs["value"] == "8"
    assert added(res, "flag")[0].attrs["action"] == "Could be 3 or 8; chose 8 from the notes around it"


def test_r12_merged_number_action():
    parts = [{"value": "1", "box": [90, 32, 9, 16], "conf": 0.5}, {"value": "2", "box": [102, 32, 9, 16], "conf": 0.9}]
    _, res = fire("R12", [staff(), glyph("g1", "12", 1, 100, conf=0.5, parts=parts)])
    assert added(res, "flag")[0].attrs["action"] == "Two digits close together, read as one fret"


def test_r12_not_on_confident_off_staff_or_already_guessed_glyphs():
    facts = [staff(), glyph("a", "7", 3, 100, conf=0.9), glyph("b", "7", None, 200, conf=0.2),
             glyph("c", "7", 3, 300, conf=0.2), fact("gs", "guess", glyph_id="c", value="7")]
    assert fire("R12", facts)[0] == []


# ---------- R11 ----------

PARTS_35 = [{"value": "3", "box": [169, 56, 11, 16], "conf": 1.0}, {"value": "5", "box": [181, 56, 11, 16], "conf": 1.0}]


def test_r11_splits_a_number_above_24():
    _, res = fire("R11", [staff(), glyph("g1", "35", 2, 180.5, parts=PARTS_35)])
    parts = added(res, "glyph")
    assert [(p.attrs["value"], p.attrs["x"], p.attrs["col_x"], p.attrs["split_of"]) for p in parts] == \
        [("3", 174.5, 180.5, "g1"), ("5", 186.5, 180.5, "g1")]
    flag, = added(res, "flag")
    assert flag.attrs["action"] == "Read 35, above fret 24; split into 3 and 5"
    assert (res[0].saw, res[0].concluded) == ("35 on the second line, above fret 24", "Misread: treated as 3 then 5")


def test_r11_not_on_24_single_glyphs_or_a_guess_below_24():
    facts = [staff(), glyph("a", "24", 2, 100, parts=PARTS_35), glyph("b", "35", 2, 300),
             glyph("c", "35", 2, 500, conf=0.4, parts=PARTS_35), fact("gs", "guess", glyph_id="c", value="15")]
    assert fire("R11", facts)[0] == []


# ---------- R3 ----------

def test_r3_number_on_a_line_is_a_note():
    _, res = fire("R3", [staff(), GUITAR, glyph("g1", "3", 5, 124)])
    n, = added(res, "note")
    assert (n.attrs["string"], n.attrs["fret"], n.attrs["midi"], n.attrs["pitch"]) == (5, 3, 48, "C3")
    assert n.attrs["col_x"] == 124 and n.attrs["split_of"] is None
    assert (res[0].saw, res[0].concluded, res[0].note_ids) == ("3 on the fifth line", "A string, fret 3 (C3)", [n.id])


def test_r3_uses_a_guess_for_a_blurry_glyph():
    _, res = fire("R3", [staff(), GUITAR, glyph("g1", "3", 1, 124, conf=0.4), fact("gs", "guess", glyph_id="g1", value="8")])
    assert added(res, "note")[0].attrs["fret"] == 8


def test_r3_not_without_instrument_guess_string_or_above_24():
    assert fire("R3", [staff(), glyph("g1", "3", 5, 124)])[0] == []
    facts = [staff(), GUITAR, glyph("a", "3", 5, 124, conf=0.4), glyph("b", "3", None, 200),
             glyph("c", "35", 2, 300, parts=PARTS_35), glyph("d", "h", 3, 400, kind="symbol")]
    assert fire("R3", facts)[0] == []


# ---------- R4 ----------

def test_r4_stacked_notes_are_a_chord():
    _, res = fire("R4", [note("a", 1, 0, 460.5), note("b", 2, 1, 460), note("c", 3, 0, 300)])
    chord, = added(res, "chord")
    assert chord.attrs["note_ids"] == ["a", "b"]
    assert (res[0].saw, res[0].concluded) == ("2 numbers in one column", "Play them together as a chord")


def test_r4_not_for_split_parts_or_a_single_note():
    facts = [note("a", 2, 3, 174.5, col_x=180.5, split_of="g"), note("b", 2, 5, 186.5, col_x=180.5, split_of="g"),
             note("c", 1, 0, 300)]
    assert fire("R4", facts)[0] == []


# ---------- R9 ----------

def test_r9_full_height_line_after_notes_ends_a_measure():
    facts = [staff(), vline("v0", 40), vline("v1", 432), vline("v2", 712), note("a", 1, 0, 68), note("b", 1, 0, 460)]
    _, res = fire("R9", facts)
    assert [f.attrs for f in added(res, "measure_end")] == [{"x": 432, "measure": 1}, {"x": 712, "measure": 2}]
    assert (res[0].saw, res[0].concluded, res[0].boxes) == ("A line crossing all six strings", "End of measure 1",
                                                           [[431, 39, 2, 122]])


def test_r9_not_for_the_left_edge_a_short_line_or_an_empty_measure():
    facts = [staff(), vline("v0", 40), vline("short", 200, 64, 136), vline("v1", 432), vline("v2", 712),
             note("a", 1, 0, 460)]
    _, res = fire("R9", facts)
    assert [f.attrs["x"] for f in added(res, "measure_end")] == [712]


# ---------- R8 ----------

def test_r8_even_spacing_is_steady_eighths():
    _, res = fire("R8", [note("a", 1, 0, 68), note("b", 1, 0, 124), note("c", 1, 0, 180)])
    unit, = added(res, "rhythm_unit")
    assert unit.attrs == {"px": 56, "beats": 0.5}
    assert (res[0].saw, res[0].concluded, res[0].staff_wide) == ("Even spacing, no rhythm marks", "Steady eighth notes", True)


def test_r8_uneven_spacing_wording():
    _, res = fire("R8", [note("a", 1, 0, 68), note("b", 1, 0, 124), note("c", 1, 0, 236), note("d", 1, 0, 292)])
    assert (res[0].saw, res[0].concluded) == ("No rhythm marks; the usual gap is 56 px", "The usual gap is an eighth note")


def test_r8_not_without_notes_or_with_a_unit():
    assert fire("R8", [staff()])[0] == []
    assert fire("R8", [note("a", 1, 0, 68), UNIT])[0] == []


# ---------- R7 ----------

def test_r7_long_gaps_are_holds():
    # gaps: 112 (2 units), 56, 168 (3 units), then the last column to the closing bar: 28 + 28
    facts = [staff(), UNIT, vline("v", 520), note("a", 1, 0, 100), note("b", 1, 0, 212), note("c", 1, 0, 268),
             note("d", 1, 0, 436), note("e", 1, 0, 492)]
    _, res = fire("R7", facts)
    assert [(h.attrs["x"], h.attrs["slots"]) for h in added(res, "hold")] == [(100, 2), (268, 3)]
    assert (res[0].saw, res[0].concluded) == ("A gap about twice the normal one", "Hold that note twice as long")
    assert (res[1].saw, res[1].concluded) == ("A gap about 3× the normal one", "Hold that note 3× as long")


def test_r7_last_column_gap_uses_the_closing_bar():
    facts = [staff(), UNIT, vline("v", 712), note("a", 1, 0, 600), note("b", 1, 0, 656)]   # 2 slots before the bar
    _, res = fire("R7", facts)
    assert [(h.attrs["x"], h.attrs["slots"]) for h in added(res, "hold")] == [(656, 2)]


def test_r7_not_for_normal_gaps_or_without_a_unit():
    facts = [staff(), vline("v", 712), note("a", 1, 0, 628), note("b", 1, 0, 684)]
    assert fire("R7", facts)[0] == []
    assert fire("R7", facts + [UNIT])[0] == []


# ---------- R5, R6 ----------

def link_facts(symbol, fret_a, fret_b, x_b=404):
    return [staff(), UNIT, note("a", 3, fret_a, 348, midi=55 + fret_a), note("b", 3, fret_b, x_b, midi=55 + fret_b),
            glyph("s", symbol, 3, 376, kind="symbol")]


def test_r5_hammer_on():
    _, res = fire("R5", link_facts("h", 2, 4))
    tech, = added(res, "technique")
    assert tech.attrs == {"kind": "hammer_on", "from_note": "a", "to_note": "b", "symbol_glyph_id": "s"}
    assert added(res, "flag") == []
    assert (res[0].saw, res[0].concluded, res[0].note_ids) == ("An h between 2 and 4", "Hammer-on: second note not re-picked", ["a", "b"])


def test_r5_pull_off_and_wrong_direction_flag():
    _, res = fire("R5", link_facts("p", 7, 5))
    assert added(res, "technique")[0].attrs["kind"] == "pull_off" and added(res, "flag") == []
    assert (res[0].saw, res[0].concluded) == ("A p between 7 and 5", "Pull-off: second note not re-picked")
    _, res = fire("R5", link_facts("h", 7, 5))
    assert added(res, "technique")[0].attrs["kind"] == "hammer_on"
    assert added(res, "flag")[0].attrs["action"] == "h between 7 and 5 goes down; played as written"


def test_r5_not_for_a_far_note_a_slide_or_another_string():
    assert fire("R5", link_facts("h", 2, 4, x_b=376 + 2.5 * 56 + 1))[0] == []
    assert fire("R5", link_facts("/", 2, 4))[0] == []
    facts = link_facts("h", 2, 4)
    facts[-1] = glyph("s", "h", 2, 376, kind="symbol")
    assert fire("R5", facts)[0] == []


@pytest.mark.parametrize("symbol, kind, text", [("/", "slide_up", "Slide up from fret 5 to fret 7"),
                                                ("\\", "slide_down", "Slide down from fret 5 to fret 7")])
def test_r6_slides(symbol, kind, text):
    _, res = fire("R6", link_facts(symbol, 5, 7))
    assert added(res, "technique")[0].attrs["kind"] == kind
    assert (res[0].saw, res[0].concluded) == (f"A {symbol} between 5 and 7", text)


def test_r6_not_for_a_hammer_on_or_without_a_unit():
    assert fire("R6", link_facts("h", 5, 7))[0] == []
    assert fire("R6", [f for f in link_facts("/", 5, 7) if f.type != "rhythm_unit"])[0] == []


# ---------- R13 ----------

def correction(id_, glyph_id, fret):
    return ImageFact(id_, "correction", {"glyph_id": glyph_id, "fret": fret}, "user")


def test_r13_matches_once_per_correction_and_adds_a_guess():
    facts = [staff(), glyph("g1", "4", 5, 70, conf=0.49), glyph("g2", "1", 5, 466),
             correction("c1", "g1", 0), correction("c2", "g2", 3)]
    acts, res = fire("R13", facts)
    assert [a.key for a in acts] == [("c1", "g1"), ("c2", "g2")]
    guesses = added(res, "guess")
    assert [(g.attrs, g.origin, g.derived_from) for g in guesses] == \
        [({"glyph_id": "g1", "value": "0"}, "R13", ["c1", "g1"]), ({"glyph_id": "g2", "value": "3"}, "R13", ["c2", "g2"])]
    assert (res[0].saw, res[0].concluded, res[0].boxes) == \
        ("Corrected by a person: 4 on the fifth line is 0", "Used 0 in place of the image's read", [[65, 32, 11, 16]])
    assert fire("R13", [staff(), glyph("g1", "4", 5, 70)])[0] == []


def run_engine(facts):
    engine = InferenceEngine()
    score = engine.run(facts)
    return [rule for rule, _ in engine.firings], score


def test_r12_does_not_fire_on_a_corrected_glyph_and_r3_uses_the_correction():
    rules, score = run_engine([staff(), glyph("g1", "4", 5, 70, conf=0.49), correction("c1", "g1", 0)])
    assert rules == ["R1", "R13", "R3", "R8"]
    n, = score.notes
    assert (n.fret, n.midi, n.glyph_id, n.corrected, n.flagged, n.conf) == (0, 45, "g1", True, False, 0.49)
    assert score.flags == []
    # the same glyph uncorrected: R12 flags it, nothing is corrected
    rules, score = run_engine([staff(), glyph("g1", "4", 5, 70, conf=0.49)])
    assert "R12" in rules and (score.notes[0].fret, score.notes[0].corrected, len(score.flags)) == (4, False, 1)


def test_a_corrected_number_above_24_is_not_split():
    rules, score = run_engine([staff(), glyph("g1", "35", 2, 180.5, parts=PARTS_35), correction("c1", "g1", 5)])
    assert "R11" not in rules and "R13" in rules
    n, = score.notes
    assert (n.fret, n.corrected, n.glyph_id) == (5, True, "g1") and score.flags == []
    # uncorrected, R11 splits it and the parts have no glyphId on the wire
    _, score = run_engine([staff(), glyph("g1", "35", 2, 180.5, parts=PARTS_35)])
    assert [(n.fret, n.glyph_id) for n in score.notes] == [(3, None), (5, None)]


# ---------- the rule base itself ----------

def test_statements_are_the_milestone_2_sentences():
    assert sorted(R, key=lambda r: int(r[1:])) == ["R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8", "R9", "R11", "R12",
                                                   "R13"]
    assert all(r.statement.startswith("IF ") and ", THEN " in r.statement for r in RULES)
    assert R["R5"].statement == ('IF an "h" or "p" is between two numbers, THEN play a hammer-on or pull-off '
                                 "(don't re-pick the second note).")
    assert [R[r].salience for r in ("R1", "R2", "R13", "R12", "R11", "R3", "R4", "R9", "R8", "R7", "R5", "R6")] == \
        [100, 100, 95, 90, 80, 70, 60, 50, 40, 30, 20, 20]


def test_rules_only_add_facts():
    facts = [staff(), GUITAR, glyph("g1", "3", 5, 124)]
    before = [(f.id, f.type, dict(f.attrs)) for f in facts]
    fire("R3", facts)
    assert [(f.id, f.type, f.attrs) for f in facts] == before
