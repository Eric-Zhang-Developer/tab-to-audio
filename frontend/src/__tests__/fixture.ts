import raw from "../fixtures/guitar_riff.response.json";
import flaggedRaw from "../fixtures/guitar_riff.flagged.response.json";
import type { AnalyzeResponse } from "../types";

// Compile-time check that the fixtures satisfy AnalyzeResponse. A JSON import's
// type widens string literals to string and tuples to arrays, so compare against
// AnalyzeResponse with exactly those two things widened; every field name, nesting
// level, nullability and primitive type is still checked by tsc.
type Widen<T> = T extends string ? string
  : T extends number ? number
  : T extends boolean ? boolean
  : T extends null ? null
  : T extends readonly (infer U)[] ? Widen<U>[]
  : { [K in keyof T]: Widen<T[K]> };

const checked: Widen<AnalyzeResponse> = raw;
const checkedFlagged: Widen<AnalyzeResponse> = flaggedRaw;

export const fixture = checked as AnalyzeResponse;
export const flaggedFixture = checkedFlagged as AnalyzeResponse;
