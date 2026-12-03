interface Props {
  chord: boolean;
  sounding: boolean;
  flagged: boolean;
  corrected: boolean;
  hovered: boolean;
}

export function Legend({ chord, sounding, flagged, corrected, hovered }: Props) {
  const entries: [string, string][] = [["swatch-read", "Read"]];
  if (chord) entries.push(["swatch-chord", "Chord"]);
  if (sounding) entries.push(["swatch-sounding", "Sounding now"]);
  if (flagged) entries.push(["swatch-flag", "Unsure, listed under Flagged reads"]);
  if (corrected) entries.push(["swatch-corrected", "Corrected by you"]);
  if (hovered) entries.push(["swatch-hot", "Notes the hovered rule used"]);
  return (
    <div className="legend">
      {entries.map(([cls, label]) => (
        <span key={label}><span className={`swatch ${cls}`} />{label}</span>
      ))}
    </div>
  );
}
