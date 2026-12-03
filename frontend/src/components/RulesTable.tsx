import type { TraceEntry } from "../types";
import { groupTrace } from "../lib/groupTrace";
import type { Emphasis } from "./TabView";

interface Props {
  trace: TraceEntry[];
  onEmphasis: (e: Emphasis | null) => void;
}

export function RulesTable({ trace, onEmphasis }: Props) {
  return (
    <section className="section">
      <h2>Rules fired</h2>
      <div className="table-scroll">
        <table>
          <thead>
            <tr><th className="col-rule">Rule</th><th className="col-fired">Fired</th><th>Saw</th><th>Concluded</th></tr>
          </thead>
          <tbody>
            {groupTrace(trace).map((g) => (
              <tr
                key={g.rule}
                tabIndex={0}
                onMouseEnter={() => onEmphasis(g)}
                onMouseLeave={() => onEmphasis(null)}
                onFocus={() => onEmphasis(g)}
                onBlur={() => onEmphasis(null)}
              >
                <td className="data">{g.rule}</td>
                <td className="data">×{g.count}</td>
                <td>{g.saw}</td>
                <td>{g.concluded}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
