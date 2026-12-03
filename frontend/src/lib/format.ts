import type { AnalyzeResponse } from "../types";

function clock(sec: number): string {
  return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;
}

// "m:ss / m:ss": elapsed rounded down, total rounded to the nearest second.
export function formatTime(elapsedSec: number, totalSec: number): string {
  return `${clock(Math.floor(elapsedSec))} / ${clock(Math.round(totalSec))}`;
}

export function notesText(n: number): string {
  return n === 1 ? "1 note" : `${n} notes`;
}

export function flagsText(k: number): string {
  return k === 0 ? "nothing flagged" : `${k} flagged`;
}

// The parts of the summary line, joined with " · " on screen:
// "Guitar · 14 notes · nothing flagged · read in 212 ms", plus "2 corrected" when
// any note was corrected. The flags part is styled separately.
export function summaryParts(data: Pick<AnalyzeResponse, "instrument" | "summary">): string[] {
  const s = data.summary;
  const parts = [
    data.instrument.label,
    notesText(s.notes),
    flagsText(s.flags),
    `read in ${Math.round(s.elapsedMs)} ms`,
  ];
  if (s.corrected > 0) parts.push(`${s.corrected} corrected`);
  return parts;
}

export const MAX_FRET = 24;

// A typed fret to send, or null to ignore it: anything that is not an integer
// from 0 to MAX_FRET, or the fret the note already has.
export function parseFret(text: string, current: number): number | null {
  if (!/^\d+$/.test(text.trim())) return null;
  const n = Number(text);
  return n <= MAX_FRET && n !== current ? n : null;
}

// Mirrors string_names in backend/tabaudio/config.py; string 1 is the highest.
const STRING_NAMES: Record<number, string[]> = {
  6: ["high E", "B", "G", "D", "A", "low E"],
  4: ["G", "D", "A", "E"],
  5: ["G", "D", "A", "E", "low B"],
};

export function stringName(strings: number, string: number): string {
  return STRING_NAMES[strings]?.[string - 1] ?? `${string}`;
}
