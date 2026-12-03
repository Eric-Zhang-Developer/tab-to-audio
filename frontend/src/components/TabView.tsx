import type { AnalyzeResponse, Box, ScoreEvent } from "../types";
import { stringName } from "../lib/format";

// What a hovered or focused table row highlights on the tab.
export interface Emphasis {
  noteIds: string[];
  boxes: Box[];
  staffWide: boolean;
}

interface Props {
  data: AnalyzeResponse;
  emphasis: Emphasis | null;
  sounding: ScoreEvent | undefined;
  playheadX: number | null;
  onChoose: (noteId: string) => void;   // a note with a glyphId was chosen for correcting
  busy: boolean;
}

const grow = ([x, y, w, h]: Box, d: number) => ({ x: x - d, y: y - d, width: w + 2 * d, height: h + 2 * d });

function union(boxes: Box[]): Box {
  const x0 = Math.min(...boxes.map((b) => b[0]));
  const y0 = Math.min(...boxes.map((b) => b[1]));
  const x1 = Math.max(...boxes.map((b) => b[0] + b[2]));
  const y1 = Math.max(...boxes.map((b) => b[1] + b[3]));
  return [x0, y0, x1 - x0, y1 - y0];
}

// A rect as CSS percentages of the image, for the note buttons over it.
const place = (r: ReturnType<typeof grow>, width: number, height: number) => ({
  left: `${(r.x / width) * 100}%`, top: `${(r.y / height) * 100}%`,
  width: `${(r.width / width) * 100}%`, height: `${(r.height / height) * 100}%`,
});

export function TabView({ data, emphasis, sounding, playheadX, onChoose, busy }: Props) {
  const { image, staff } = data;
  const notes = new Map(data.notes.map((n) => [n.id, n]));
  const marks = [...data.notes, ...data.symbols];
  const top = staff.lineYs[0];
  const bottom = staff.lineYs[staff.lineYs.length - 1];
  const dim = emphasis !== null && !emphasis.staffWide;
  const hot = emphasis && !emphasis.staffWide
    ? [...emphasis.noteIds.flatMap((id) => { const n = notes.get(id); return n ? [n.box] : []; }), ...emphasis.boxes]
    : [];

  return (
    <div className="tab">
      <img
        src={image.dataUrl}
        width={image.width}
        height={image.height}
        alt={`${data.instrument.label} tab, ${data.notes.length} ${data.notes.length === 1 ? "note" : "notes"} read`}
      />
      <svg viewBox={`0 0 ${image.width} ${image.height}`} aria-hidden="true">
        {/* 1. Chord bands */}
        {data.events.filter((e) => e.chord).map((e) => (
          <rect key={e.id} className="chord" rx={2} {...grow(union(e.noteIds.map((id) => notes.get(id)!.box)), 6)} />
        ))}
        {/* 2-3. Read, corrected and flagged boxes */}
        <g opacity={dim ? 0.3 : 1}>
          {marks.map((m) => m.flagged
            ? <rect key={m.id} className="flagged" rx={2} {...grow(m.box, 5)} />
            : <rect key={m.id} className={"corrected" in m && m.corrected ? "corrected" : "read"} rx={2} {...grow(m.box, 3)} />)}
        </g>
        {/* 4. Hover emphasis */}
        {hot.map((b, i) => <rect key={i} className="hot" rx={2} {...grow(b, 3)} />)}
        {emphasis?.staffWide && (
          <rect className="hot-staff" rx={2} x={staff.x0} y={top - 6} width={staff.x1 - staff.x0} height={bottom - top + 12} />
        )}
        {/* 5. Playhead and sounding notes */}
        {sounding?.noteIds.map((id) => {
          const n = notes.get(id)!;
          const [x, y, w, h] = n.box;
          return (
            <g key={id}>
              <rect className="sounding" rx={2} {...grow(n.box, 3)} />
              <text className="sounding-fret" x={x + w / 2} y={y + h / 2} fontSize={staff.gap * 0.9}>{n.fret}</text>
            </g>
          );
        })}
        {playheadX !== null && (
          <line className="playhead" x1={playheadX} x2={playheadX} y1={top - 0.8 * staff.gap} y2={bottom + 0.8 * staff.gap} />
        )}
      </svg>
      {/* Known limit: buttons are the read box, not 44 px; bigger ones would overlap their neighbours */}
      {data.notes.filter((n) => n.glyphId !== null).map((n) => (
        <button
          key={n.id}
          type="button"
          className="note-hit"
          style={place(grow(n.box, 3), image.width, image.height)}
          aria-label={`Correct ${stringName(data.instrument.strings, n.string)} string, fret ${n.fret}`}
          disabled={busy}
          onClick={() => onChoose(n.id)}
        />
      ))}
    </div>
  );
}
