const SAMPLES = [
  { id: "guitar_riff", label: "Guitar riff" },
  { id: "bass_line", label: "Bass line" },
  { id: "bad_photo", label: "Bad photo" },
];

interface Props {
  intro: string;
  onSample: (id: string) => void;
}

export function SampleLinks({ intro, onSample }: Props) {
  return (
    <div className="samples">
      <span className="muted">{intro}</span>
      {SAMPLES.map((s) => (
        <button key={s.id} type="button" className="link" onClick={() => onSample(s.id)}>
          {s.label}
        </button>
      ))}
    </div>
  );
}
