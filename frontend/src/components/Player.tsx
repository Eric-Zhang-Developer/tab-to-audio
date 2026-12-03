import { useEffect, useState } from "react";
import type { PlayerState } from "../audio/player";

interface Props {
  state: PlayerState;
  time: string;
  bpm: number;
  onToggle: () => void;
  onBpm: (bpm: number) => void;
  onDownload: () => void;
  disabled: boolean;       // while a correction is being applied
}

const PLAY = "M4 2l10 6-10 6z";
const PAUSE = "M4 2h3v12H4zM9 2h3v12H9z";

export function Player({ state, time, bpm, onToggle, onBpm, onDownload, disabled }: Props) {
  const [text, setText] = useState(String(bpm));
  useEffect(() => setText(String(bpm)), [bpm]);
  const playing = state === "playing";

  // Integer BPM, 40-240, clamped on blur; anything unreadable keeps the old tempo.
  const commit = () => {
    const n = Math.round(Number(text));
    const next = text.trim() === "" || !Number.isFinite(n) ? bpm : Math.min(240, Math.max(40, n));
    setText(String(next));
    if (next !== bpm) onBpm(next);
  };

  return (
    <div className="player">
      <button type="button" className="play" aria-label={playing ? "Pause" : "Play"} disabled={disabled} onClick={onToggle}>
        <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d={playing ? PAUSE : PLAY} /></svg>
      </button>
      <div className="time">{time}</div>
      <div className="tempo">
        <label htmlFor="tempo">Tempo</label>
        <input
          id="tempo"
          type="number"
          min={40}
          max={240}
          step={1}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onBlur={commit}
        />
        <span className="muted">BPM</span>
      </div>
      <div className="download">
        <button type="button" className="button" onClick={onDownload}>Download WAV</button>
      </div>
    </div>
  );
}
