import { PHASES, type Phase } from "@/lib/data";

export default function PhaseBar({ counts }: { counts: Record<Phase, number> }) {
  const total = PHASES.reduce((a, p) => a + counts[p], 0) || 1;
  return (
    <figure className="phasebar">
      <div className="phasebar-track" aria-hidden>
        {PHASES.map((p) => counts[p] > 0 && (
          <span key={p} className={`ph-${p}`} style={{ flexGrow: counts[p] }} />
        ))}
      </div>
      <figcaption>
        <ul className="legend">
          {PHASES.map((p) => (
            <li key={p}>
              <span className={`swatch ph-${p}`} aria-hidden />
              <strong>{counts[p]}</strong> {p}
              <span className="muted"> ({Math.round((100 * counts[p]) / total)}%)</span>
            </li>
          ))}
        </ul>
      </figcaption>
    </figure>
  );
}
