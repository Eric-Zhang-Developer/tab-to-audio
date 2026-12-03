"""The engine on perfect facts equals the truth; firing counts; termination; refraction."""
import json
from collections import Counter

import pytest

from tabaudio import generate as gen
from tabaudio.core import Activation, ExpertRule, FireResult, ImageFact, WorkingMemory
from tabaudio.engine import InferenceEngine
from tabaudio.rulebase import RULES

DRAWN = [name for case, name in gen.TEST_CASES if case <= "T10"]
FLAGS = {"misread_pair": ["R11"]}   # no flags unless stated


def load(name, kind):
    return json.loads((gen.TEST_DIR / f"{name}.{kind}.json").read_text())


def run(name):
    engine = InferenceEngine()
    score = engine.run([ImageFact(**f) for f in load(name, "facts")])
    return engine, score


def counts(score):
    return dict(Counter(t.rule for t in score.trace))


@pytest.mark.parametrize("name", DRAWN)
def test_perfect_facts_give_the_truth(name):
    truth = load(name, "truth")
    _, score = run(name)
    assert score.instrument.model_dump() == truth["instrument"]
    notes = {n.id: n for n in score.notes}
    assert len(score.events) == len(truth["events"])
    for got, exp in zip(score.events, truth["events"]):
        assert got.t == pytest.approx(exp["t"], abs=0.001) and got.dur == pytest.approx(exp["dur"], abs=0.001)
        assert got.measure == exp["measure"]
        assert [(notes[i].string, notes[i].fret, notes[i].midi) for i in got.note_ids] == \
            [(n["string"], n["fret"], n["midi"]) for n in exp["notes"]]
        if exp["technique"] is None:
            assert got.technique is None
        else:
            frm, to = notes[got.technique.from_note_id], notes[got.technique.to_note_id]
            assert (got.technique.kind, frm.string, frm.fret, to.string, to.fret) == (
                exp["technique"]["kind"], exp["technique"]["from"]["string"], exp["technique"]["from"]["fret"],
                exp["technique"]["to"]["string"], exp["technique"]["to"]["fret"])
            assert notes[got.technique.to_note_id].picked == (got.technique.kind not in ("hammer_on", "pull_off"))
    assert score.total_beats == pytest.approx(truth["total_beats"], abs=0.001)
    assert [f.rule for f in score.flags] == FLAGS.get(name, [])


@pytest.mark.parametrize("name, expected", [
    ("guitar_riff", {"R1": 1, "R3": 14, "R4": 1, "R5": 1, "R7": 2, "R8": 1, "R9": 2}),
    ("bass_line", {"R2": 1, "R3": 7, "R6": 1, "R7": 1, "R8": 1, "R9": 2}),
])
def test_sample_firing_counts(name, expected):
    assert counts(run(name)[1]) == expected


@pytest.mark.parametrize("name, rule, n", [("guitar_chords", "R4", 3), ("hammer_pull", "R5", 2),
                                           ("slides", "R6", 2), ("holds", "R7", 2), ("misread_pair", "R11", 1)])
def test_test_set_firing_counts(name, rule, n):
    assert counts(run(name)[1])[rule] == n


def test_five_string_bass():
    assert run("bass5")[1].instrument.label == "5-string bass"


def test_misread_pair_splits_into_two_events():
    _, score = run("misread_pair")
    flag, = score.flags
    assert (flag.rule, flag.read_as, flag.action, flag.where) == (
        "R11", "3 then 5", "Read 35, above fret 24; split into 3 and 5", "Measure 1, B string")
    split = [e for e in score.events if e.t in (1.0, 1.5)]
    assert [len(e.note_ids) for e in split] == [1, 1] and split[0].x < split[1].x
    assert not any(e.chord for e in score.events)


@pytest.mark.parametrize("name", DRAWN)
def test_no_rule_fires_twice_on_the_same_facts_and_memory_is_quiet(name):
    engine = InferenceEngine()
    facts = [ImageFact(**f) for f in load(name, "facts")]
    engine.run(facts)
    assert len(set(engine.firings)) == len(engine.firings)
    # replay: at the end no rule has an activation it has not already fired
    wm = WorkingMemory([ImageFact(**f) for f in load(name, "facts")])
    replay = InferenceEngine()
    for rule_id, key in engine.firings:
        rule = replay.rules[rule_id]
        act = next(a for a in rule.match(wm) if a.key == key)
        wm.add(rule.fire(act, wm).new_facts)
    assert all((a.rule_id, a.key) in set(engine.firings) for r in RULES for a in r.match(wm))


def test_trace_follows_salience_then_rule_then_x():
    _, score = run("guitar_riff")
    order = [t.rule for t in score.trace]
    assert order == ["R1"] + ["R3"] * 14 + ["R4", "R9", "R9", "R8", "R7", "R7", "R5"]
    assert [t.concluded for t in score.trace if t.rule == "R9"] == ["End of measure 1", "End of measure 2"]
    r3 = [t.note_ids[0] for t in score.trace if t.rule == "R3"]
    assert r3 == [f"n{i}" for i in range(1, 15)]   # left to right, chord top to bottom


def test_blurry_glyph_and_second_staff_become_flags():
    facts = [ImageFact(**f) for f in load("guitar_riff", "facts")]
    blurry = next(f for f in facts if f.type == "glyph" and f.attrs["value"] == "3")   # 5/3, column 2
    blurry.attrs.update(conf=0.5, candidates=[{"value": "3", "score": 0.5}, {"value": "8", "score": 0.2}])
    facts.append(ImageFact("w1", "warning", {"code": "multi_staff", "message": "second staff"}))
    score = InferenceEngine().run(facts)
    r12, staff = score.flags
    note = next(n for n in score.notes if n.id == r12.note_id)
    assert (note.string, note.fret, note.flagged) == (5, 3, True)
    assert (r12.rule, r12.where, r12.read_as, r12.conf, r12.action) == (
        "R12", "Measure 1, A string", "3", 0.5, "Kept the best match and flagged it")
    assert (staff.where, staff.action, staff.note_id) == (
        "Whole image", "More than one staff found; only the first was read", None)
    assert counts(score)["R3"] == 14 and sum(n.flagged for n in score.notes) == 1


def test_refraction_and_termination():
    """A rule that always matches the same facts fires once; one that always matches new facts hits the cap."""
    def same(wm):
        return [Activation("R1", ("f1",))]

    def fresh(wm):
        return [Activation("R1", (len(wm.facts),))]

    def add_one(a, wm):
        return FireResult([ImageFact(wm.new_id(), "x", {})], "saw", "concluded")

    base = [ImageFact("f1", "staff_lines", {"count": 6, "ys": [40, 64, 88, 112, 136, 160], "x0": 40, "x1": 100, "gap": 24}),
            ImageFact("f2", "instrument", {"name": "guitar", "strings": 6, "label": "Guitar",
                                           "tuning": [64, 59, 55, 50, 45, 40]})]
    once = InferenceEngine([ExpertRule("R1", "t", "IF a, THEN b.", 1, same, add_one)])
    score = once.run(base)
    assert once.firings == [("R1", ("f1",))] and len(score.trace) == 1

    forever = InferenceEngine([ExpertRule("R1", "t", "IF a, THEN b.", 1, fresh, add_one)], max_cycles=50)
    with pytest.raises(RuntimeError):
        forever.run(base)
    assert len(forever.firings) == 50
