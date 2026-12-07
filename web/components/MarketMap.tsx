import Link from "next/link";
import geo from "@/data/nigeria-states.json";
import { PHASES, type Phase, type Place } from "@/lib/data";

type Geo = { bounds: [number, number, number, number]; states: { name: string; rings: [number, number][][] }[] };
const { bounds, states } = geo as unknown as Geo;

// equirectangular, with longitude squeezed by cos(mid-latitude) so Nigeria keeps its shape
const PAD = 8, W = 360;
const K = Math.cos((((bounds[1] + bounds[3]) / 2) * Math.PI) / 180);
const S = (W - 2 * PAD) / ((bounds[2] - bounds[0]) * K);
const H = Math.round((bounds[3] - bounds[1]) * S + 2 * PAD);
const x = (lon: number) => PAD + (lon - bounds[0]) * K * S;
const y = (lat: number) => PAD + (bounds[3] - lat) * S;

const statePaths = states.map((s) => ({
  name: s.name,
  d: s.rings.map((r) => "M" + r.map(([lo, la]) => `${x(lo).toFixed(1)},${y(la).toFixed(1)}`).join("L") + "Z").join(""),
  cx: x(avg(s.rings[0].map((p) => p[0]))),
  cy: y(avg(s.rings[0].map((p) => p[1]))),
}));

function avg(v: number[]) {
  return v.reduce((a, b) => a + b, 0) / v.length;
}

const rank = (p: Phase | null) => (p ? PHASES.indexOf(p) : -1);

/** Markets as dots by their worst current food price; nearby markets (same town) share one dot. */
export default function MarketMap({ places }: { places: Place[] }) {
  const markets = places.filter((p) => p.level === "market" && p.lat != null && p.lon != null);
  const tracked = new Set(markets.map((p) => p.state));
  const clusters = new Map<string, Place[]>();
  for (const p of markets) {
    const k = `${Math.round(p.lat! * 2)}:${Math.round(p.lon! * 2)}`;
    clusters.set(k, [...(clusters.get(k) ?? []), p]);
  }
  const dots = [...clusters.values()].map((ps) => {
    ps.sort((a, b) => b.score - a.score);
    return { ps, cx: x(avg(ps.map((p) => p.lon!))), cy: y(avg(ps.map((p) => p.lat!))), phase: ps[0].worst.phase };
  }).sort((a, b) => rank(a.phase) - rank(b.phase));

  return (
    <figure className="map">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-labelledby="map-title">
        <title id="map-title">Map of Nigeria&apos;s states with tracked markets, coloured by their worst food price level</title>
        {statePaths.map((s) => (
          <path key={s.name} d={s.d} className={`map-state ${tracked.has(s.name) ? "is-tracked" : ""}`}>
            <title>{s.name}</title>
          </path>
        ))}
        {statePaths.filter((s) => tracked.has(s.name)).map((s) => (
          <text key={s.name} x={s.cx} y={s.cy + 16} className="map-label" textAnchor="middle">{s.name}</text>
        ))}
        {dots.map((d, i) => {
          const r = 5 + Math.sqrt(d.ps.length) * 2.5;
          const names = d.ps.map((p) => `${p.name}: ${p.worst.item} ${p.worst.phase ?? "not scored"}`).join("\n");
          return (
            <Link key={i} href={`/market/${d.ps[0].slug}`} className="map-dot">
              <title>{names}</title>
              <circle cx={d.cx} cy={d.cy} r={r} className={`fill-${d.phase ?? "none"}`} />
              {d.ps.length > 1 && (
                <text x={d.cx} y={d.cy} dy="0.35em" textAnchor="middle" className="map-count">{d.ps.length}</text>
              )}
            </Link>
          );
        })}
      </svg>
      <figcaption className="muted small">
        Dots are markets, coloured by the worst food price there; a number means several markets in one town.
        Shaded states have tracked markets. Boundaries: geoBoundaries (CC BY 4.0).
      </figcaption>
    </figure>
  );
}
