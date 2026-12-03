import type { Flag, Note } from "../types";
import type { Emphasis } from "./TabView";
import { FretInput } from "./FretInput";

interface Props {
  flags: Flag[];
  notes: Note[];
  onEmphasis: (e: Emphasis | null) => void;
  onCorrect: (glyphId: string, fret: number) => void;
  busy: boolean;
  failed: string | null;   // glyphId whose correction last failed
}

// A flag with neither a note nor a box ("Whole image") outlines the staff.
const emphasisOf = (f: Flag): Emphasis => ({
  noteIds: f.noteId ? [f.noteId] : [],
  boxes: f.box ? [f.box] : [],
  staffWide: !f.noteId && !f.box,
});

export function FlagsTable({ flags, notes, onEmphasis, onCorrect, busy, failed }: Props) {
  const byId = new Map(notes.map((n) => [n.id, n]));
  return (
    <section className="section">
      <h2>Flagged reads</h2>
      <div className="table-scroll">
        <table>
          <thead>
            <tr><th>Where</th><th className="col-read-as">Read as</th><th className="col-conf">Confidence</th><th>What it did</th></tr>
          </thead>
          <tbody>
            {flags.map((f) => {
              const note = f.noteId ? byId.get(f.noteId) : undefined;
              const glyphId = note?.glyphId;
              return (
              <tr
                key={f.id}
                tabIndex={0}
                onMouseEnter={() => onEmphasis(emphasisOf(f))}
                onMouseLeave={() => onEmphasis(null)}
                onFocus={() => onEmphasis(emphasisOf(f))}
                onBlur={() => onEmphasis(null)}
              >
                <td>{f.where}</td>
                {note && glyphId ? (
                  <td className="data">
                    <FretInput
                      fret={note.fret}
                      label={`Correct fret, ${f.where}`}
                      disabled={busy}
                      onCommit={(fret) => onCorrect(glyphId, fret)}
                    />
                    {failed === glyphId && <div className="fret-error" role="alert">Couldn't apply that correction.</div>}
                  </td>
                ) : (
                  <td className="data">{f.readAs}</td>
                )}
                <td className="data">{f.conf === null ? "—" : f.conf.toFixed(2)}</td>
                <td>{f.action}</td>
              </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
