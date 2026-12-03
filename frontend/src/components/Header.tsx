interface Props {
  filename: string | null;
  onReplace: () => void;
}

export function Header({ filename, onReplace }: Props) {
  return (
    <header className="header">
      <h1>Tab-to-Audio</h1>
      {filename === null ? (
        <div className="tagline">Scan a guitar or bass tab and hear it.</div>
      ) : (
        <div className="file">
          <span className="data">{filename}</span>
          <button type="button" className="link" onClick={onReplace}>
            Replace
          </button>
        </div>
      )}
    </header>
  );
}
