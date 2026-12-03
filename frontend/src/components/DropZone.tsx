interface Props {
  onFile: (file: File) => void;
  onChoose: () => void;
}

// The faint example tab shown on the empty page (decorative).
const LINES = [25, 45, 65, 85, 105, 125];
const BARS = [20, 400, 700];
const DIGITS: [number, number, string][] = [
  [60, 105, "0"], [110, 105, "3"], [160, 85, "2"], [210, 85, "0"],
  [310, 65, "2"], [335, 65, "h"], [360, 65, "4"],
  [450, 25, "0"], [450, 45, "1"], [450, 65, "0"], [450, 85, "2"], [450, 105, "3"],
  [530, 45, "12"], [590, 25, "10"], [650, 25, "7"],
];

export function DropZone({ onFile, onChoose }: Props) {
  return (
    <div
      className="dropzone"
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        const file = e.dataTransfer.files[0];
        if (file) onFile(file);
      }}
    >
      <svg className="dropzone-example" viewBox="0 0 720 150" aria-hidden="true">
        {LINES.map((y) => <line key={y} x1="20" y1={y} x2="700" y2={y} />)}
        {BARS.map((x) => <line key={x} x1={x} y1="25" x2={x} y2="125" />)}
        {DIGITS.map(([x, y, v]) => <text key={`${x},${y}`} x={x} y={y}>{v}</text>)}
      </svg>
      <div className="dropzone-title">Drop a tab image here</div>
      <button type="button" className="button" onClick={onChoose}>
        Choose a file
      </button>
      <div className="hint">PNG or JPG. Clean printed tab, one staff, guitar or bass.</div>
    </div>
  );
}
