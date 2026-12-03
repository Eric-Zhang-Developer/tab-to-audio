import type { AnalyzeResponse, ScoreEvent } from "../types";

// Linear between consecutive event x positions; after the last event,
// linear from its x toward staff.x1 over its duration, then held at x1.
export function beatToX(
  events: ScoreEvent[],
  staff: AnalyzeResponse["staff"],
  beat: number,
): number {
  if (events.length === 0) return staff.x0;
  if (beat <= events[0].t) return events[0].x;
  for (let i = 0; i < events.length - 1; i++) {
    const a = events[i];
    const b = events[i + 1];
    if (beat < b.t) return a.x + ((beat - a.t) / (b.t - a.t)) * (b.x - a.x);
  }
  const last = events[events.length - 1];
  const f = Math.min(1, (beat - last.t) / last.dur);
  return last.x + f * (staff.x1 - last.x);
}

// The event sounding at this beat: t <= beat < t + dur.
export function eventAt(events: ScoreEvent[], beat: number): ScoreEvent | undefined {
  return events.find((e) => e.t <= beat && beat < e.t + e.dur);
}
