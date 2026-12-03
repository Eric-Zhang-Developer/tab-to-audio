import type { Stage } from "../types";

export function Stages({ stages }: { stages: Stage[] }) {
  return (
    <details className="stages">
      <summary>How it read this</summary>
      <div className="stage-row">
        {stages.map((s, i) => (
          <figure key={s.id}>
            <img src={s.dataUrl} alt={s.title} />
            <figcaption>
              <span className="stage-title">{i + 1} · {s.title}.</span> <span className="muted">{s.caption}</span>
            </figcaption>
          </figure>
        ))}
      </div>
    </details>
  );
}
