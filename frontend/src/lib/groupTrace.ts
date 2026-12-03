import type { Box, TraceEntry } from "../types";

export interface RuleGroup {
  rule: string;
  count: number;
  saw: string;          // first firing's text
  concluded: string;
  noteIds: string[];    // union over all firings
  boxes: Box[];         // all firings' boxes
  staffWide: boolean;
}

// One group per rule that fired, in rule-number order (R1 before R12).
export function groupTrace(trace: TraceEntry[]): RuleGroup[] {
  const groups = new Map<string, RuleGroup>();
  for (const e of trace) {
    const g = groups.get(e.rule);
    if (!g) {
      groups.set(e.rule, {
        rule: e.rule,
        count: 1,
        saw: e.saw,
        concluded: e.concluded,
        noteIds: [...e.noteIds],
        boxes: [...e.boxes],
        staffWide: e.staffWide,
      });
      continue;
    }
    g.count++;
    for (const id of e.noteIds) if (!g.noteIds.includes(id)) g.noteIds.push(id);
    g.boxes.push(...e.boxes);
    g.staffWide ||= e.staffWide;
  }
  const num = (r: string) => Number(r.slice(1));
  return [...groups.values()].sort((a, b) => num(a.rule) - num(b.rule));
}
