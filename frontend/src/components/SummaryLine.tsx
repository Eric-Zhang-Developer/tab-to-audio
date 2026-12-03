import type { AnalyzeResponse } from "../types";
import { summaryParts } from "../lib/format";

interface Props {
  data: AnalyzeResponse;
  busy: boolean;
  failed: boolean;
  onReset: () => void;
}

export function SummaryLine({ data, busy, failed, onReset }: Props) {
  const [label, notes, flags, time, corrected] = summaryParts(data);
  return (
    <div className="summary">
      {label} · {notes} · {data.summary.flags > 0 ? <span className="flag-count">{flags}</span> : flags} · {time}
      {corrected && (
        <>
          {` · ${corrected} `}
          <button type="button" className="link" disabled={busy} onClick={onReset}>Reset corrections</button>
          {failed && <span className="fret-error" role="alert">Couldn't apply that correction.</span>}
        </>
      )}
    </div>
  );
}
