import { describe, expect, it } from "vitest";
import { encodeWav } from "../audio/wav";
import { decayTime, renderDry, renderSchedule, strumOffsets } from "../audio/pluck";
import { buildSchedule, type PlayItem } from "../audio/schedule";
import { fixture } from "./fixture";

const { events, notes } = fixture;

describe("encodeWav", () => {
  it("writes a 44-byte RIFF header for 16-bit PCM mono", async () => {
    const blob = encodeWav(new Float32Array(10), 44100);
    expect(blob.type).toBe("audio/wav");
    expect(blob.size).toBe(44 + 20);
    const v = new DataView(await blob.arrayBuffer());
    const str = (at: number) => String.fromCharCode(...new Uint8Array(v.buffer, at, 4));
    expect(str(0)).toBe("RIFF");
    expect(v.getUint32(4, true)).toBe(36 + 20);
    expect(str(8)).toBe("WAVE");
    expect(str(12)).toBe("fmt ");
    expect(v.getUint32(16, true)).toBe(16);
    expect(v.getUint16(20, true)).toBe(1);
    expect(v.getUint16(22, true)).toBe(1);
    expect(v.getUint32(24, true)).toBe(44100);
    expect(v.getUint32(28, true)).toBe(88200);
    expect(v.getUint16(32, true)).toBe(2);
    expect(v.getUint16(34, true)).toBe(16);
    expect(str(36)).toBe("data");
    expect(v.getUint32(40, true)).toBe(20);
  });

  it("clamps samples to the 16-bit range", async () => {
    const blob = encodeWav(Float32Array.from([2, -2, 1, -1, 0]), 8000);
    const v = new DataView(await blob.arrayBuffer());
    const s = [0, 1, 2, 3, 4].map((i) => v.getInt16(44 + i * 2, true));
    expect(s).toEqual([32767, -32768, 32767, -32768, 0]);
  });
});

describe("buildSchedule", () => {
  const data = { events, notes };

  it("converts beats to seconds at 120 and 60 BPM", () => {
    const at120 = buildSchedule(data, 120);
    expect(at120).toHaveLength(14);
    expect(at120.map((i) => i.timeSec)).toEqual([
      0, 0.25, 0.5, 0.75, 1.25, 1.5, 1.75, 1.75, 1.75, 1.75, 1.75, 2.25, 2.5, 2.75,
    ]);
    expect(at120[3].durSec).toBe(0.5);
    const at60 = buildSchedule(data, 60);
    expect(at60.map((i) => i.timeSec)).toEqual(at120.map((i) => i.timeSec * 2));
    expect(at60[3].durSec).toBe(1);
    expect(at120[6]).toMatchObject({ midi: 64, string: 1, noteId: "n7", eventId: "e7" });
  });

  it("marks hammer-on destinations and slide destinations soft", () => {
    const soft = (d: typeof data) => buildSchedule(d, 120).filter((i) => i.soft).map((i) => i.noteId);
    expect(soft(data)).toEqual(["n6"]);

    // A slide: destination is soft even though it is picked; the source is not.
    const slid = events.map((e) =>
      e.id === "e10" ? { ...e, technique: { kind: "slide_up" as const, fromNoteId: "n13", toNoteId: "n14" } } : e,
    );
    expect(soft({ events: slid, notes })).toEqual(["n6", "n14"]);
  });
});

describe("renderSchedule", () => {
  const sr = 8000;
  const items: PlayItem[] = [
    { timeSec: 0, durSec: 0.5, midi: 45, string: 5, noteId: "n1", eventId: "e1", soft: false },
    { timeSec: 0.5, durSec: 0.5, midi: 48, string: 5, noteId: "n2", eventId: "e2", soft: true },
  ];

  it("is deterministic", () => {
    expect(renderSchedule(items, sr)).toEqual(renderSchedule(items, sr));
  });

  it("is the schedule length plus a 1.5 s tail, not silent, peak 0.9", () => {
    const out = renderSchedule(items, sr);
    expect(out.length).toBe((1.0 + 1.5) * sr);
    const peak = out.reduce((m, s) => Math.max(m, Math.abs(s)), 0);
    expect(peak).toBeCloseTo(0.9, 5);
  });

  it("cuts a note with a 5 ms fade when the next note on its string starts", () => {
    // On the dry strings (before body and reverb, which ring on past a cut):
    // the first note's last 40 samples (5 ms at 8 kHz) are the uncut note times
    // a linear fade 40/40 ... 1/40. With the second note on another string
    // nothing is cut, and before 0.5 s only the first note sounds in both.
    const cut = renderDry(items, sr);
    const uncut = renderDry([items[0], { ...items[1], string: 4 }], sr);
    const at = 0.5 * sr;
    for (let j = 1; j <= 40; j++) expect(cut[at - j]).toBeCloseTo((uncut[at - j] * j) / 40, 6);
    expect(Math.max(...uncut.subarray(at - 40, at).map(Math.abs))).toBeGreaterThan(0.05);
  });

  it("plays soft notes at 45% amplitude", () => {
    const loud = renderDry([items[0]], sr);
    const soft = renderDry([{ ...items[0], soft: true }], sr);
    for (let i = 0; i < loud.length; i += 97) expect(soft[i]).toBeCloseTo(loud[i] * 0.45, 6);
  });

  it("plays a single A2 at 110 Hz within 2%", () => {
    const rate = 44100;
    const out = renderSchedule([{ ...items[0], durSec: 1 }], rate);
    const win = out.subarray(2000, 2000 + 8192);
    let bestLag = 0;
    let best = -Infinity;
    for (let lag = Math.floor(rate / 200); lag <= Math.ceil(rate / 60); lag++) {
      let sum = 0;
      for (let i = 0; i + lag < win.length; i++) sum += win[i] * win[i + lag];
      if (sum > best) [best, bestLag] = [sum, lag];
    }
    const f = rate / bestLag;
    expect(Math.abs(f - 110) / 110).toBeLessThan(0.02);
  });
});

describe("string model", () => {
  const rate = 44100;
  const note = (midi: number, string = 5): PlayItem =>
    ({ timeSec: 0, durSec: 3, midi, string, noteId: "n1", eventId: "e1", soft: false });
  const freq = (midi: number) => 440 * 2 ** ((midi - 69) / 12);

  // Fundamental by autocorrelation across about 30 ms of periods (so one sample
  // of lag is a small fraction of a cent), refined by parabolic interpolation.
  // The search spans +-0.4 period around the expected lag, so a note more than
  // a few semitones off cannot pass.
  function fundamental(x: Float32Array, expected: number): number {
    const w = x.subarray(Math.round(0.05 * rate), Math.round(0.05 * rate) + 16384);
    const periods = Math.max(1, Math.round(0.03 * expected));
    const centre = (periods * rate) / expected;
    const ac = (lag: number) => { let s = 0; for (let i = 0; i + lag < w.length; i++) s += w[i] * w[i + lag]; return s; };
    let bestLag = 0;
    let best = -Infinity;
    const span = (0.4 * rate) / expected;
    for (let lag = Math.floor(centre - span); lag <= Math.ceil(centre + span); lag++) {
      const v = ac(lag);
      if (v > best) [best, bestLag] = [v, lag];
    }
    const a = ac(bestLag - 1), c = ac(bestLag + 1);
    return (periods * rate) / (bestLag + (0.5 * (a - c)) / (a - 2 * best + c));
  }

  // Time for the envelope (RMS over 10 ms frames) to fall 60 dB, extrapolated
  // from its fall from -5 dB to -35 dB below the peak (notes are cut at 3 s).
  function t60(x: Float32Array): number {
    const frame = Math.round(0.01 * rate);
    const env: number[] = [];
    for (let i = 0; i + frame <= x.length; i += frame) {
      let s = 0;
      for (let j = i; j < i + frame; j++) s += x[j] * x[j];
      env.push(10 * Math.log10(s / frame + 1e-30));
    }
    const top = Math.max(...env);
    const from = env.findIndex((v, i) => i > env.indexOf(top) && v < top - 5);
    const to = env.findIndex((v, i) => i > from && v < top - 35);
    return (2 * (to - from) * frame) / rate;
  }

  it.each([
    ["low B on a 5-string bass", 23],
    ["E3, middle", 52],
    ["high E fret 24", 88],
  ])("plays %s within 5 cents", (_, midi) => {
    const f = fundamental(renderSchedule([note(midi)], rate), freq(midi));
    expect(Math.abs(1200 * Math.log2(f / freq(midi)))).toBeLessThan(5);
  });

  it("lets a low note ring for seconds and a high note die in under one", () => {
    const low = t60(renderSchedule([note(28)], rate));    // E1, bass
    const high = t60(renderSchedule([note(88, 1)], rate)); // E6
    expect(low).toBeGreaterThan(2.5);
    expect(low).toBeLessThan(5);
    expect(high).toBeGreaterThan(0.2);
    expect(high).toBeLessThan(0.8);
  });

  // Each note's decay follows its own target, so a single fixed loop loss fails.
  // The measured envelope falls a little faster than the target, because the
  // target is set for the fundamental and the upper partials die sooner.
  it.each([28, 64, 88])("decays MIDI %i in 0.75-1.1 x its target time", (midi) => {
    const ratio = t60(renderSchedule([note(midi)], rate)) / decayTime(freq(midi));
    expect(ratio).toBeGreaterThan(0.75);
    expect(ratio).toBeLessThan(1.1);
  });

  const chord = buildSchedule(fixture, 120).filter((i) => i.eventId === "e7");

  it("never goes above the 0.9 peak on the five-note chord", () => {
    const out = renderSchedule(chord, rate);
    expect(out.reduce((m, s) => Math.max(m, Math.abs(s)), 0)).toBeLessThanOrEqual(0.9 + 1e-6);
  });

  it("strums a chord over 15 ms, lowest string first, without moving timeSec", () => {
    const offsets = strumOffsets(chord);
    const byString = Object.fromEntries(chord.map((it, i) => [it.string, offsets[i]]));
    expect(byString[5]).toBe(0);
    expect(byString[4]).toBeCloseTo(0.00375, 9);
    expect(byString[3]).toBeCloseTo(0.0075, 9);
    expect(byString[2]).toBeCloseTo(0.01125, 9);
    expect(byString[1]).toBeCloseTo(0.015, 9);
    expect(chord.every((it) => it.timeSec === 1.75)).toBe(true);
    // Single notes are not moved.
    const all = buildSchedule(fixture, 120);
    expect(strumOffsets(all).filter((_, i) => all[i].eventId !== "e7").every((o) => o === 0)).toBe(true);
  });
});
