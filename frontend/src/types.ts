// Mirrors the wire models in backend/tabaudio/core.py, plus the page's own AppState.

export type Box = [number, number, number, number];

export interface AnalyzeResponse {
  filename: string;
  image: { width: number; height: number; dataUrl: string };   // normalised image, PNG data URL
  staff: { lineYs: number[]; x0: number; x1: number; gap: number };
  instrument: { name: "guitar" | "bass"; strings: number; label: string; tuning: number[] };
  summary: { notes: number; events: number; measures: number; flags: number; elapsedMs: number; corrected: number };
  totalBeats: number;
  events: ScoreEvent[];        // sorted by t
  notes: Note[];
  symbols: SymbolMark[];       // technique glyphs, for drawing their boxes
  bars: number[];              // x of each bar line
  trace: TraceEntry[];         // one per rule firing, in firing order
  flags: Flag[];
  stages: Stage[];             // exactly three, in order
}

export interface Note {
  id: string;                  // "n1"…
  string: number; fret: number; midi: number; pitch: string;
  box: Box; conf: number;
  flagged: boolean;
  picked: boolean;             // false for the second note of a hammer-on or pull-off
  glyphId: string | null;      // the vision glyph it was read from; null for a note R11 made by splitting
  corrected: boolean;          // true when a correction set its fret
}

export interface ScoreEvent {
  id: string;                  // "e1"…
  t: number; dur: number;      // beats
  measure: number;             // 1-based
  x: number;                   // column centre
  noteIds: string[];
  chord: boolean;
  technique: null | {
    kind: "hammer_on" | "pull_off" | "slide_up" | "slide_down";
    fromNoteId: string; toNoteId: string;
  };                           // set on the event that holds the destination note
}

export interface SymbolMark { id: string; value: "h" | "p" | "/" | "\\"; box: Box; conf: number; flagged: boolean }

export interface TraceEntry {
  step: number;                // 1-based firing order
  rule: string;                // "R1"…"R13"
  saw: string; concluded: string;
  noteIds: string[];           // notes this firing used or produced
  boxes: Box[];                // other things to highlight (bar lines, symbols)
  staffWide: boolean;          // true for rules about the whole staff (R1, R2, R8)
}

export interface Flag {
  id: string; rule: string;
  noteId: string | null; box: Box | null;
  where: string;               // "Measure 1, D string" or "Whole image"
  readAs: string;              // what the system went with
  conf: number | null;
  action: string;              // what it did about it
}

export interface Stage { id: "binary" | "lines" | "symbols"; title: string; caption: string; dataUrl: string }

export type AppState =
  | { kind: "empty" }
  | { kind: "reading"; filename: string; previewUrl: string }
  | { kind: "result"; data: AnalyzeResponse; file: File; corrections: Corrections }
  | { kind: "error"; filename: string | null; heading: string; body: string };

// Corrections made so far, glyphId -> fret.
export type Corrections = Record<string, number>;
