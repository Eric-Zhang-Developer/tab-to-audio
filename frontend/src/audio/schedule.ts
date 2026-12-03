import type { AnalyzeResponse } from "../types";

export interface PlayItem {
  timeSec: number;
  durSec: number;
  midi: number;
  string: number;
  noteId: string;
  eventId: string;
  soft: boolean;
}

export function buildSchedule(
  response: Pick<AnalyzeResponse, "events" | "notes">,
  bpm: number,
): PlayItem[] {
  const notes = new Map(response.notes.map((n) => [n.id, n]));
  const sec = 60 / bpm;
  return response.events.flatMap((e) =>
    e.noteIds.map((id) => {
      const n = notes.get(id)!;
      const slideTo =
        (e.technique?.kind === "slide_up" || e.technique?.kind === "slide_down") &&
        e.technique.toNoteId === id;
      return {
        timeSec: e.t * sec,
        durSec: e.dur * sec,
        midi: n.midi,
        string: n.string,
        noteId: id,
        eventId: e.id,
        soft: !n.picked || slideTo,
      };
    }),
  );
}
