import type { Series } from "@/lib/data";

const W = 360, H = 210, L = 44, R = 8, T = 10, B = 26;

function niceTicks(lo: number, hi: number, n = 4): number[] {
  const step0 = (hi - lo) / n;
  const mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((k) => k * mag).find((s) => s >= step0) ?? step0;
  const out: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) out.push(v);
  return out;
}

const short = (v: number) => (v >= 1e6 ? `${+(v / 1e6).toFixed(1)}m` : v >= 1e4 ? `${Math.round(v / 1e3)}k`
  : v >= 1e3 ? `${+(v / 1e3).toFixed(1)}k` : `${Math.round(v)}`);

type Pt = { i: number; a: number; b: number };

function areaPaths(pts: (Pt | null)[], sx: (i: number) => number, sy: (v: number) => number): string[] {
  const segs: Pt[][] = [];
  let cur: Pt[] = [];
  for (const p of pts) {
    if (p) cur.push(p);
    else if (cur.length) { segs.push(cur); cur = []; }
  }
  if (cur.length) segs.push(cur);
  return segs.filter((s) => s.length > 1).map((s) =>
    "M" + s.map((p) => `${sx(p.i)},${sy(p.b)}`).join("L") + "L" +
    [...s].reverse().map((p) => `${sx(p.i)},${sy(p.a)}`).join("L") + "Z");
}

function linePaths(pts: ({ i: number; v: number } | null)[], sx: (i: number) => number, sy: (v: number) => number): string[] {
  const segs: string[][] = [];
  let cur: string[] = [];
  for (const p of pts) {
    if (p) cur.push(`${sx(p.i)},${sy(p.v)}`);
    else if (cur.length) { segs.push(cur); cur = []; }
  }
  if (cur.length) segs.push(cur);
  return segs.filter((c) => c.length > 1).map((c) => "M" + c.join("L"));
}

export default function PriceChart({ s }: { s: Series }) {
  const hist = s.history;
  const fc = s.forecast;
  const n = hist.length + fc.length;
  const vals: number[] = [];
  for (const h of hist) [h.p, h.lo, h.hi].forEach((v) => v != null && vals.push(v));
  for (const f of fc) [f.lo, f.hi, f.nlo, f.nhi].forEach((v) => v != null && vals.push(v));
  if (!vals.length) return <p className="muted">No price history to chart.</p>;
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = (hi - lo) * 0.08 || hi * 0.1;
  lo = Math.max(0, lo - pad); hi += pad;
  const sx = (i: number) => L + (i / (n - 1)) * (W - L - R);
  const sy = (v: number) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const k = hist.length;
  const lastIdx = [...hist].reverse().findIndex((h) => h.p != null);
  const i0 = lastIdx >= 0 ? k - 1 - lastIdx : -1;
  const p0 = i0 >= 0 ? hist[i0].p! : null;

  const band = areaPaths([
    ...hist.map((h, i) => (h.lo != null && h.hi != null ? { i, a: h.lo, b: h.hi } : null)),
    ...fc.map((f, j) => (f.nlo != null && f.nhi != null ? { i: k + j, a: f.nlo, b: f.nhi } : null)),
  ], sx, sy);
  const price = linePaths(hist.map((h, i) => (h.p != null ? { i, v: h.p } : null)), sx, sy);
  const cone = p0 != null ? areaPaths([{ i: i0, a: p0, b: p0 },
    ...fc.map((f, j) => (f.lo != null && f.hi != null ? { i: k + j, a: f.lo, b: f.hi } : null))], sx, sy) : [];
  const median = p0 != null ? linePaths([{ i: i0, v: p0 },
    ...fc.map((f, j) => (f.p != null ? { i: k + j, v: f.p } : null))], sx, sy) : [];
  const ticks = niceTicks(lo, hi);
  const xLabels = [...hist.map((h) => h.m), ...fc.map((f) => f.m)]
    .map((m, i) => ({ m, i })).filter(({ m }) => m.endsWith("-01"));

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img"
      aria-label={`${s.item}: price history with usual range and 3-month forecast`}>
      <defs>
        <pattern id="hatch" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <line x1="0" y1="0" x2="0" y2="5" className="hatch-line" />
        </pattern>
      </defs>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={L} x2={W - R} y1={sy(t)} y2={sy(t)} className="grid" />
          <text x={L - 6} y={sy(t)} dy="0.32em" textAnchor="end" className="tick">₦{short(t)}</text>
        </g>
      ))}
      {xLabels.map(({ m, i }) => (
        <text key={m} x={sx(i)} y={H - 8} textAnchor="middle" className="tick">{m.slice(0, 4)}</text>
      ))}
      <line x1={sx(k - 0.5)} x2={sx(k - 0.5)} y1={T} y2={H - B} className="now-line" />
      {band.map((d, i) => <path key={i} d={d} className="band" />)}
      {cone.map((d, i) => <path key={i} d={d} className="cone" />)}
      {price.map((d, i) => <path key={i} d={d} className="price" />)}
      {median.map((d, i) => <path key={i} d={d} className="median" />)}
      {hist.map((h, i) => h.p != null && h.ph && (
        <circle key={i} cx={sx(i)} cy={sy(h.p)} r={2.6} className={`fill-${h.ph}`} />
      ))}
    </svg>
  );
}
