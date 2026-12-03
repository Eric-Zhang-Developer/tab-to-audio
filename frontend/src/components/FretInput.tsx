import { useEffect, useState } from "react";
import { MAX_FRET, parseFret } from "../lib/format";

interface Props {
  fret: number;
  disabled: boolean;
  onCommit: (fret: number) => void;
  onCancel?: () => void;
  id?: string;
  label?: string;          // aria-label, when there is no visible <label>
  autoFocus?: boolean;
}

// Correcting a fret: commits on Enter or blur, like the tempo input.
// Anything that is not a new integer from 0 to 24 is ignored and the old fret shown again.
export function FretInput({ fret, disabled, onCommit, onCancel, id, label, autoFocus }: Props) {
  const [text, setText] = useState(String(fret));
  useEffect(() => setText(String(fret)), [fret]);

  const commit = () => {
    const next = parseFret(text, fret);
    if (next === null) setText(String(fret));
    else onCommit(next);
  };

  return (
    <input
      id={id}
      aria-label={label}
      className="fret-input"
      type="number"
      min={0}
      max={MAX_FRET}
      step={1}
      value={text}
      disabled={disabled}
      autoFocus={autoFocus}
      onFocus={(e) => e.target.select()}   // typing replaces the fret instead of appending to it
      onChange={(e) => setText(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => {
        if (e.key === "Enter") commit();
        if (e.key === "Escape") {
          setText(String(fret));
          onCancel?.();
        }
      }}
    />
  );
}
