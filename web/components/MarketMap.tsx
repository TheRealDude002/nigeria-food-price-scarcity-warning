import Link from "next/link";
import { PHASES, type Phase, type Place } from "@/lib/data";

const W = 360, H = 300;
const LON = [2.6, 14.8], LAT = [4.1, 14.0];
const x = (lon: number) => ((lon - LON[0]) / (LON[1] - LON[0])) * W;
const y = (lat: number) => ((LAT[1] - lat) / (LAT[1] - LAT[0])) * H;

const rank = (p: Phase | null) => (p ? PHASES.indexOf(p) : -1);

/** Markets as dots by their worst current food price; nearby markets (same town) share one dot. */
export default function MarketMap({ places }: { places: Place[] }) {
  const markets = places.filter((p) => p.level === "market" && p.lat != null && p.lon != null);
  const zones = places.filter((p) => p.level === "zone" && p.lat != null);
  const clusters = new Map<string, Place[]>();
  for (const p of markets) {
    const k = `${Math.round(p.lat! * 2)}:${Math.round(p.lon! * 2)}`;
    clusters.set(k, [...(clusters.get(k) ?? []), p]);
  }
  const dots = [...clusters.values()].map((ps) => {
    ps.sort((a, b) => b.score - a.score);
    const lat = ps.reduce((a, p) => a + p.lat!, 0) / ps.length;
    const lon = ps.reduce((a, p) => a + p.lon!, 0) / ps.length;
    return { ps, cx: x(lon), cy: y(lat), phase: ps[0].worst.phase };
  }).sort((a, b) => rank(a.phase) - rank(b.phase));

  return (
    <figure className="map">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-labelledby="map-title">
        <title id="map-title">Map of tracked markets, coloured by their worst food price level</title>
        {zones.map((z) => (
          <text key={z.slug} x={x(z.lon!)} y={y(z.lat!)} className="map-zone" textAnchor="middle">
            {z.zone}
          </text>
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
        Dots are markets, coloured by the worst food price there. A number means several markets in one town.
        Zone names show NBS regions.
      </figcaption>
    </figure>
  );
}
