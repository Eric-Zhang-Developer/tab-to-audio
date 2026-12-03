import type { PlayItem } from "./schedule";

// One renderer for both live playback and the WAV download. Pure and seeded:
// the same items and sample rate always give the same samples.

const MAX_RING = 3;      // seconds a note may ring before it is cut
const FADE = 0.005;      // seconds of linear fade at every cut
const TAIL = 1.5;        // seconds after the last item's end
const SOFT_GAIN = 0.45;  // hammer-on, pull-off and slide destinations
const PEAK = 0.9;        // final peak level
const STRUM = 0.015;     // seconds from the lowest to the highest string of a chord
const PICK = 0.13;       // pick position, as a fraction of the string from the bridge
const BODY = { freq: 110, gainDb: 4, q: 0.9 };   // low-mid peaking filter
const REVERB = { combs: [1116, 1188, 1277, 1356], allpasses: [556, 441], feedback: 0.7, damp: 0.3, allpassGain: 0.5, wet: 0.18 };

// mulberry32: small seeded PRNG, returns [0, 1).
function rng(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const midiToFreq = (midi: number) => 440 * 2 ** ((midi - 69) / 12);

// Target time for a note to fall 60 dB: long for low notes, short for high ones.
export function decayTime(freq: number): number {
  return Math.min(4, Math.max(0.3, 2.5 * (110 / freq) ** 0.7));
}

// Seconds each item starts after its timeSec: chords are strummed over STRUM
// seconds, lowest string (highest string number) first. Single notes get 0.
export function strumOffsets(items: PlayItem[]): number[] {
  const byEvent = new Map<string, number[]>();
  items.forEach((it, i) => byEvent.set(it.eventId, [...(byEvent.get(it.eventId) ?? []), i]));
  const offsets = items.map(() => 0);
  for (const idx of byEvent.values()) {
    if (idx.length < 2) continue;
    idx.sort((a, b) => items[b].string - items[a].string);
    idx.forEach((i, rank) => (offsets[i] = (rank * STRUM) / (idx.length - 1)));
  }
  return offsets;
}

// Extended Karplus-Strong string: a noise burst through a delay loop whose
// length is tuned to the exact period (integer delay + 2-point average + allpass).
function renderString(freq: number, gain: number, len: number, sampleRate: number, seed: number): Float32Array {
  const out = new Float32Array(len);
  const period = sampleRate / freq;
  // Loop delay = n (delay line) + 0.5 (average) + d (allpass), with d in [0.1, 1.1)
  // so the allpass coefficient stays well away from its unstable end.
  const n = Math.floor(period - 0.6);
  const d = period - 0.5 - n;
  const c = (1 - d) / (1 + d);
  // Loss per trip so the fundamental falls 60 dB in decayTime; the average
  // filter already loses cos(pi f / fs) per trip at the fundamental.
  const rho = Math.min(0.99999, 10 ** (-3 / (freq * decayTime(freq))) / Math.cos((Math.PI * freq) / sampleRate));

  // Excitation: one period of seeded noise, one-pole lowpassed (cutoff 6 x f0,
  // 1.5-8 kHz), then a pick-position comb, peak-normalised to `gain`.
  const burst = Math.round(period);
  const pick = Math.max(1, Math.round(PICK * period));
  const cutoff = Math.min(8000, Math.max(1500, 6 * freq));
  const k = Math.exp((-2 * Math.PI * cutoff) / sampleRate);
  const rand = rng(seed);
  const noise = new Float32Array(burst);
  let lp = 0;
  for (let i = 0; i < burst; i++) noise[i] = lp = (1 - k) * (rand() * 2 - 1) + k * lp;
  const exc = new Float32Array(burst + pick);
  let excPeak = 0;
  for (let i = 0; i < exc.length; i++) {
    exc[i] = (i < burst ? noise[i] : 0) - (i >= pick ? noise[i - pick] : 0);
    excPeak = Math.max(excPeak, Math.abs(exc[i]));
  }
  const scale = excPeak > 0 ? gain / excPeak : 0;

  const ring = new Float32Array(n + 2);   // past outputs y[i - 1 - j]
  let vPrev = 0;
  let aPrev = 0;
  const fadeLen = Math.max(1, Math.round(FADE * sampleRate));
  for (let i = 0; i < len; i++) {
    const yN = ring[(i - n + ring.length * 4) % ring.length];        // y[i - n]
    const yN1 = ring[(i - n - 1 + ring.length * 4) % ring.length];   // y[i - n - 1]
    const v = 0.5 * (yN + yN1);
    const a = c * v + vPrev - c * aPrev;
    vPrev = v;
    aPrev = a;
    const y = (i < exc.length ? exc[i] * scale : 0) + rho * a;
    ring[i % ring.length] = y;
    out[i] = y * Math.min(1, (len - i) / fadeLen);
  }
  return out;
}

// Samples in a render: the last item's end plus the tail.
export function renderLength(items: PlayItem[], sampleRate: number): number {
  const end = items.reduce((m, it) => Math.max(m, it.timeSec + it.durSec), 0);
  return Math.ceil((end + TAIL) * sampleRate);
}

// The strings alone: strummed, cut and summed, before body, reverb and level.
export function renderDry(items: PlayItem[], sampleRate: number): Float32Array {
  const out = new Float32Array(renderLength(items, sampleRate));
  const offsets = strumOffsets(items);
  const starts = items.map((it, i) => it.timeSec + offsets[i]);

  items.forEach((it, idx) => {
    let stopSec = starts[idx] + MAX_RING;
    items.forEach((other, j) => {
      if (other.string === it.string && starts[j] > starts[idx]) stopSec = Math.min(stopSec, starts[j]);
    });
    const start = Math.round(starts[idx] * sampleRate);
    const len = Math.min(Math.round(stopSec * sampleRate), out.length) - start;
    if (len <= 0) return;
    const note = renderString(midiToFreq(it.midi), it.soft ? SOFT_GAIN : 1, len, sampleRate, idx + 1);
    for (let i = 0; i < len; i++) out[start + i] += note[i];
  });
  return out;
}

// RBJ peaking filter, in place.
function peaking(x: Float32Array, sampleRate: number, freq: number, gainDb: number, q: number) {
  const A = 10 ** (gainDb / 40);
  const w = (2 * Math.PI * freq) / sampleRate;
  const alpha = Math.sin(w) / (2 * q);
  const a0 = 1 + alpha / A;
  const b0 = (1 + alpha * A) / a0, b1 = (-2 * Math.cos(w)) / a0, b2 = (1 - alpha * A) / a0;
  const a1 = (-2 * Math.cos(w)) / a0, a2 = (1 - alpha / A) / a0;
  let x1 = 0, x2 = 0, y1 = 0, y2 = 0;
  for (let i = 0; i < x.length; i++) {
    const y = b0 * x[i] + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2;
    x2 = x1; x1 = x[i]; y2 = y1; y1 = y;
    x[i] = y;
  }
}

// Small mono Schroeder reverb (Freeverb tunings): four damped feedback combs in
// parallel, then two allpasses in series. Returns only the wet signal.
function reverb(x: Float32Array, sampleRate: number): Float32Array {
  const scale = sampleRate / 44100;
  const wet = new Float32Array(x.length);
  for (const delay of REVERB.combs) {
    const buf = new Float32Array(Math.round(delay * scale));
    let store = 0;
    for (let i = 0; i < x.length; i++) {
      const p = i % buf.length;
      const y = buf[p];
      store = y * (1 - REVERB.damp) + store * REVERB.damp;
      buf[p] = x[i] + store * REVERB.feedback;
      wet[i] += y / REVERB.combs.length;
    }
  }
  for (const delay of REVERB.allpasses) {
    const buf = new Float32Array(Math.round(delay * scale));
    for (let i = 0; i < wet.length; i++) {
      const p = i % buf.length;
      const b = buf[p];
      buf[p] = wet[i] + b * REVERB.allpassGain;
      wet[i] = b - wet[i] * REVERB.allpassGain;
    }
  }
  return wet;
}

// Mono render of a schedule: strings, body, reverb, peak-normalised to 0.9.
export function renderSchedule(items: PlayItem[], sampleRate: number): Float32Array {
  const out = renderDry(items, sampleRate);
  peaking(out, sampleRate, BODY.freq, BODY.gainDb, BODY.q);
  const wet = reverb(out, sampleRate);
  for (let i = 0; i < out.length; i++) out[i] += REVERB.wet * wet[i];

  let peak = 0;
  for (const s of out) peak = Math.max(peak, Math.abs(s));
  if (peak > 0) for (let i = 0; i < out.length; i++) out[i] *= PEAK / peak;
  return out;
}
