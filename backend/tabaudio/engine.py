"""The inference engine: a forward-chaining match-select-fire loop over the rules
in rulebase.py, then `assemble`, which only reads the facts the rules concluded."""
from .config import INSTRUMENTS
from .core import (Activation, ExpertRule, Flag, ImageFact, Instrument, Note, ScoreEvent, Staff, SymbolMark,
                   TabScore, Technique, TraceEntry, WorkingMemory)
from .rulebase import RULES, TECHNIQUES

MAX_CYCLES = 10_000


class InferenceEngine:
    def __init__(self, rules: list[ExpertRule] = RULES, max_cycles: int = MAX_CYCLES):
        self.rules = {r.id: r for r in rules}
        self.max_cycles = max_cycles
        self.firings: list[tuple[str, tuple]] = []   # (rule id, key) in firing order, for inspection

    def priority(self, a: Activation) -> tuple:
        """Highest salience first; ties → lowest rule number, then leftmost x, then lowest string."""
        return (-self.rules[a.rule_id].salience, int(a.rule_id[1:]),
                a.bindings.get("x", 0), a.bindings.get("string") or 0)

    def run(self, facts: list[ImageFact]) -> TabScore:
        wm = WorkingMemory(facts)
        fired: set[tuple[str, tuple]] = set()
        trace = []
        self.firings = []
        for _ in range(self.max_cycles):
            agenda = [a for rule in self.rules.values() for a in rule.match(wm) if (a.rule_id, a.key) not in fired]
            if not agenda:
                return assemble(wm, trace)
            a = min(agenda, key=self.priority)
            result = self.rules[a.rule_id].fire(a, wm)
            wm.add(result.new_facts)
            fired.add((a.rule_id, a.key))
            self.firings.append((a.rule_id, a.key))
            trace.append((a.rule_id, result))
        raise RuntimeError(f"no quiescence after {self.max_cycles} cycles")


def assemble(wm: WorkingMemory, trace: list) -> TabScore:
    """Lays the concluded facts out as a score: columns left to right, each lasting
    `hold.slots` (default 1) × the rhythm unit; measures from `measure_end`; techniques,
    chords and flags as the rules concluded them."""
    staff = wm.first("staff_lines").attrs
    inst = wm.first("instrument").attrs
    names = INSTRUMENTS[inst["strings"]]["string_names"]
    unit = wm.first("rhythm_unit")
    beats = unit.attrs["beats"] if unit else 0.0
    holds = {h.attrs["x"]: h.attrs["slots"] for h in wm.by_type("hold")}
    ends = [m.attrs["x"] for m in wm.by_type("measure_end")]
    chord_notes = {i for c in wm.by_type("chord") for i in c.attrs["note_ids"]}
    techniques = {t.attrs["to_note"]: t.attrs for t in wm.by_type("technique")}
    not_picked = {t["to_note"] for t in techniques.values() if t["kind"] in ("hammer_on", "pull_off")}
    flags = wm.by_type("flag")
    flagged = {f.attrs["glyph_id"] for f in flags}
    corrected = {g.attrs["glyph_id"] for g in wm.by_type("guess") if g.origin == "R13"}

    def measure_at(x: float) -> int:
        return 1 + sum(e < x for e in ends)

    note_ids: dict[str, str] = {}   # note fact id → "n1"…
    notes: list[Note] = []
    notes_by_glyph: dict[str, Note] = {}
    events: list[ScoreEvent] = []
    t = 0.0
    for col in wm.columns():
        cx = col[0].attrs["col_x"]
        dur = holds.get(cx, 1) * beats
        # the parts of a split number each get their own event, left to right
        split = any(n.attrs["split_of"] for n in col)
        groups = [[n] for n in sorted(col, key=lambda n: n.attrs["x"])] if split else [col]
        for group in groups:
            ids = []
            for n in group:
                a = n.attrs
                note_ids[n.id] = f"n{len(notes) + 1}"
                ids.append(note_ids[n.id])
                notes.append(Note(id=note_ids[n.id], string=a["string"], fret=a["fret"], midi=a["midi"],
                                  pitch=a["pitch"], box=a["box"], conf=a["conf"],
                                  flagged=a["glyph_id"] in flagged or a["split_of"] in flagged,
                                  picked=n.id not in not_picked,
                                  glyph_id=None if a["split_of"] else a["glyph_id"],
                                  corrected=a["glyph_id"] in corrected, x=a["x"],
                                  col_x=a["col_x"], split_of=a["split_of"]))
                notes_by_glyph[a["glyph_id"]] = notes[-1]
            tech = next((techniques[n.id] for n in group if n.id in techniques), None)
            events.append(ScoreEvent(
                id=f"e{len(events) + 1}", t=t, dur=dur / len(groups), measure=measure_at(cx),
                x=group[0].attrs["x"] if split else cx, note_ids=ids,
                chord=any(n.id in chord_notes for n in group),
                technique=tech and Technique(kind=tech["kind"], from_note_id=note_ids[tech["from_note"]],
                                             to_note_id=note_ids[tech["to_note"]])))
            t += dur / len(groups)

    out_flags = []
    for f in flags:
        a = f.attrs
        glyph = wm.get(a["glyph_id"])
        note = notes_by_glyph.get(a["glyph_id"])
        out_flags.append(Flag(id=f"fl{len(out_flags) + 1}", rule=a["rule"], note_id=note and note.id,
                              box=note.box if note else glyph.attrs["box"],
                              where=f"Measure {measure_at(glyph.attrs['x'])}, {names[glyph.attrs['string'] - 1]} string",
                              read_as=a["read_as"], conf=a["conf"], action=a["action"]))
    for w in wm.by_type("warning"):
        if w.attrs["code"] == "multi_staff":
            out_flags.append(Flag(id=f"fl{len(out_flags) + 1}", rule="V4", note_id=None, box=None,
                                  where="Whole image", read_as="First staff", conf=None,
                                  action="More than one staff found; only the first was read"))

    guesses = {g.attrs["glyph_id"]: g.attrs["value"] for g in wm.by_type("guess")}
    symbol_glyphs = sorted((g for g in wm.by_type("glyph") if g.attrs["kind"] == "symbol"
                            and g.attrs["string"] is not None and guesses.get(g.id, g.attrs["value"]) in TECHNIQUES),
                           key=lambda g: g.attrs["x"])
    symbols = [SymbolMark(id=f"s{i}", value=guesses.get(g.id, g.attrs["value"]), box=g.attrs["box"],
                          conf=g.attrs["conf"], flagged=g.id in flagged)
               for i, g in enumerate(symbol_glyphs, 1)]

    return TabScore(
        instrument=Instrument(name=inst["name"], strings=inst["strings"], label=inst["label"], tuning=inst["tuning"]),
        staff=Staff(line_ys=staff["ys"], x0=staff["x0"], x1=staff["x1"], gap=staff["gap"]),
        events=events, notes=notes, symbols=symbols,
        bars=sorted(v.attrs["x"] for v in wm.by_type("vline")),
        trace=[TraceEntry(step=i, rule=rule_id, saw=r.saw, concluded=r.concluded,
                          note_ids=[note_ids[n] for n in r.note_ids if n in note_ids],
                          boxes=r.boxes, staff_wide=r.staff_wide)
               for i, (rule_id, r) in enumerate(trace, 1)],
        flags=out_flags, total_beats=t)
