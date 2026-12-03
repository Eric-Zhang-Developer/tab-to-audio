import { describe, expect, it } from "vitest";
import { flagsText, formatTime, notesText, parseFret, stringName, summaryParts } from "../lib/format";
import { beatToX, eventAt } from "../lib/playhead";
import { groupTrace } from "../lib/groupTrace";
import type { AnalyzeResponse, ScoreEvent, TraceEntry } from "../types";
import { fixture, flaggedFixture } from "./fixture";

// Playhead tests use guitar_riff's column x positions and times directly, so they
// test beatToX's arithmetic and not whichever x convention the fixture uses.
const events: ScoreEvent[] = ([
  [68, 0, 0.5], [124, 0.5, 0.5], [180, 1, 0.5], [236, 1.5, 1], [348, 2.5, 0.5],
  [404, 3, 0.5], [460, 3.5, 1], [572, 4.5, 0.5], [628, 5, 0.5], [684, 5.5, 0.5],
] as const).map(([x, t, dur], i) => ({
  id: `e${i + 1}`, x, t, dur, measure: i < 6 ? 1 : 2, noteIds: [], chord: false, technique: null,
}));
const staff: AnalyzeResponse["staff"] = { lineYs: [40, 64, 88, 112, 136, 160], x0: 40, x1: 712, gap: 24 };

describe("format", () => {
  it("formats time as m:ss / m:ss, elapsed floored, total rounded", () => {
    expect(formatTime(0, 3)).toBe("0:00 / 0:03");
    expect(formatTime(1.99, 2.5)).toBe("0:01 / 0:03");
    expect(formatTime(65.4, 125.4)).toBe("1:05 / 2:05");
  });

  it("formats the summary line, singular and flagged forms", () => {
    const summary = (notes: number, flags: number, corrected = 0) =>
      summaryParts({
        instrument: { name: "guitar", strings: 6, label: "Guitar", tuning: [] },
        summary: { notes, events: 0, measures: 0, flags, elapsedMs: 212, corrected },
      }).join(" · ");
    expect(summary(14, 0)).toBe("Guitar · 14 notes · nothing flagged · read in 212 ms");
    expect(summary(1, 3)).toBe("Guitar · 1 note · 3 flagged · read in 212 ms");
    expect(summary(14, 2, 2)).toBe("Guitar · 14 notes · 2 flagged · read in 212 ms · 2 corrected");
    expect(notesText(0)).toBe("0 notes");
    expect(flagsText(1)).toBe("1 flagged");
  });
});

describe("corrections", () => {
  it("takes a new integer fret from 0 to 24 and ignores anything else", () => {
    expect(parseFret("2", 7)).toBe(2);
    expect(parseFret(" 0 ", 3)).toBe(0);
    expect(parseFret("24", 3)).toBe(24);
    expect(parseFret("7", 7)).toBeNull();      // unchanged
    for (const t of ["", " ", "25", "-1", "2.5", "1e1", "abc", "+3"]) expect(parseFret(t, 7)).toBeNull();
  });

  it("names strings as the backend does, string 1 highest", () => {
    expect(stringName(6, 1)).toBe("high E");
    expect(stringName(6, 4)).toBe("D");
    expect(stringName(4, 4)).toBe("E");
    expect(stringName(5, 5)).toBe("low B");
  });
});

describe("playhead", () => {
  it("is at the event's x at its start", () => {
    expect(beatToX(events, staff, 0)).toBe(68);
    expect(beatToX(events, staff, 1.5)).toBe(236);
    expect(beatToX(events, staff, 5.5)).toBe(684);
  });

  it("interpolates between events", () => {
    expect(beatToX(events, staff, 0.25)).toBe(96);
    expect(beatToX(events, staff, 2.0)).toBe(292); // across a 1-beat hold
  });

  it("runs from the last event toward x1, then stops there", () => {
    expect(beatToX(events, staff, 5.75)).toBe(698);
    expect(beatToX(events, staff, 6)).toBe(712);
    expect(beatToX(events, staff, 9)).toBe(712);
  });

  it("finds the sounding event with t <= beat < t + dur", () => {
    expect(eventAt(events, 0)?.id).toBe("e1");
    expect(eventAt(events, 0.5)?.id).toBe("e2");
    expect(eventAt(events, 2.4)?.id).toBe("e4");
    expect(eventAt(events, 6)).toBeUndefined();
  });
});

describe("groupTrace", () => {
  const entry = (step: number, rule: string, noteIds: string[], staffWide = false): TraceEntry => ({
    step, rule, saw: `saw ${step}`, concluded: `concluded ${step}`, noteIds, boxes: [], staffWide,
  });
  const trace = [
    entry(1, "R1", [], true),
    entry(2, "R3", ["n1"]),
    entry(3, "R3", ["n2"]),
    entry(4, "R12", ["n2"]),
    entry(5, "R4", ["n1", "n2"]),
    entry(6, "R3", ["n2"]),
    entry(7, "R9", []),
  ];

  it("groups by rule in rule-number order with counts and first-firing text", () => {
    const g = groupTrace(trace);
    expect(g.map((r) => [r.rule, r.count])).toEqual([
      ["R1", 1], ["R3", 3], ["R4", 1], ["R9", 1], ["R12", 1],
    ]);
    expect(g[1]).toMatchObject({ saw: "saw 2", concluded: "concluded 2", noteIds: ["n1", "n2"] });
    expect(g[0].staffWide).toBe(true);
    expect(g[1].staffWide).toBe(false);
  });
});

describe("groupTrace on the fixture", () => {
  it("matches guitar_riff's firing counts, in rule-number order", () => {
    const g = groupTrace(fixture.trace);
    expect(g.map((r) => `${r.rule}×${r.count}`)).toEqual([
      "R1×1", "R3×14", "R4×1", "R5×1", "R7×2", "R8×1", "R9×2",
    ]);
    expect(g.find((r) => r.rule === "R4")!.noteIds).toEqual(["n7", "n8", "n9", "n10", "n11"]);
    expect(g.filter((r) => r.staffWide).map((r) => r.rule)).toEqual(["R1", "R8"]);
  });

  it("puts R12 after R9 for the flagged copy", () => {
    const rules = groupTrace(flaggedFixture.trace).map((r) => r.rule);
    expect(rules).toEqual(["R1", "R3", "R4", "R5", "R7", "R8", "R9", "R12"]);
  });
});

describe("fixtures", () => {
  // The values a JSON import's type cannot check at compile time.
  it.each([fixture, flaggedFixture])("has the literal values and tuples of the response type", (d) => {
    expect(["guitar", "bass"]).toContain(d.instrument.name);
    expect(d.stages.map((s) => s.id)).toEqual(["binary", "lines", "symbols"]);
    const boxes = [
      ...d.notes.map((n) => n.box), ...d.symbols.map((s) => s.box),
      ...d.trace.flatMap((t) => t.boxes), ...d.flags.flatMap((f) => (f.box ? [f.box] : [])),
    ];
    for (const b of boxes) expect(b).toHaveLength(4);
    for (const s of d.symbols) expect(["h", "p", "/", "\\"]).toContain(s.value);
    for (const e of d.events) {
      if (e.technique) expect(["hammer_on", "pull_off", "slide_up", "slide_down"]).toContain(e.technique.kind);
    }
  });

  it.each([fixture, flaggedFixture])("carries the correction fields", (d) => {
    for (const n of d.notes) {
      expect(n.glyphId === null || typeof n.glyphId === "string").toBe(true);
      expect(typeof n.corrected).toBe("boolean");
    }
    expect(d.summary.corrected).toBe(d.notes.filter((n) => n.corrected).length);
  });
});
