import "server-only";
import raw from "@/data/site.json";

export type Phase = "Normal" | "Stress" | "Alert" | "Crisis";
export const PHASES: Phase[] = ["Normal", "Stress", "Alert", "Crisis"];

export type HistoryPoint = { m: string; p: number | null; lo: number | null; mid: number | null; hi: number | null; ph: Phase | null };
export type ForecastPoint = {
  m: string; p: number | null; lo: number | null; hi: number | null;
  nlo: number | null; nmid: number | null; nhi: number | null; ph: Phase | null; risk: boolean;
};
export type Series = {
  item: string; food: string; foodLabel: string; group: "food" | "livestock" | "fuel";
  unit: string | null; last: string; price: number | null; phase: Phase | null; gap: number | null;
  risk: boolean; worstForecast: number; stripe: (Phase | null)[];
  history: HistoryPoint[]; forecast: ForecastPoint[];
};
export type Place = {
  slug: string; name: string; state: string | null; zone: string | null;
  source: "wfp" | "fews" | "nbs"; level: "market" | "zone" | "national";
  lat: number | null; lon: number | null; asOf: string;
  series: Series[];
  worst: { item: string; phase: Phase | null; gap: number | null; food: string };
  counts: Record<Phase, number>; riskCount: number; nFoods: number; score: number;
};
export type Site = {
  asOf: Record<string, string>; built: string;
  totals: { places: number; markets: number; series: number; byPhase: Record<Phase, number>; risk: number };
  places: Place[];
};

export const site = raw as unknown as Site;

export function getPlace(slug: string): Place | undefined {
  return site.places.find((p) => p.slug === slug);
}

export type FoodRow = { place: Place; series: Series };
export type Food = { slug: string; label: string; group: Series["group"]; rows: FoodRow[]; counts: Record<Phase, number>; risk: number };

export function getFoods(): Food[] {
  const map = new Map<string, Food>();
  for (const place of site.places) {
    for (const s of place.series) {
      let f = map.get(s.food);
      if (!f) {
        f = { slug: s.food, label: s.foodLabel, group: s.group, rows: [], risk: 0,
              counts: { Normal: 0, Stress: 0, Alert: 0, Crisis: 0 } };
        map.set(s.food, f);
      }
      f.rows.push({ place, series: s });
      if (s.phase) f.counts[s.phase] += 1;
      if (s.risk) f.risk += 1;
    }
  }
  const rank = (p: Phase | null) => (p ? PHASES.indexOf(p) : -1);
  for (const f of map.values()) {
    f.rows.sort((a, b) => rank(b.series.phase) - rank(a.series.phase) || b.series.worstForecast - a.series.worstForecast
      || (b.series.gap ?? 0) - (a.series.gap ?? 0));
  }
  const groupOrder = { food: 0, livestock: 1, fuel: 2 };
  return [...map.values()].sort((a, b) => groupOrder[a.group] - groupOrder[b.group]
    || (b.counts.Alert + b.counts.Crisis) - (a.counts.Alert + a.counts.Crisis) || a.label.localeCompare(b.label));
}

export const SOURCE: Record<Place["source"], string> = { wfp: "WFP", fews: "FEWS NET", nbs: "NBS" };

export function where(p: Place): string {
  if (p.level === "national") return "National average, NBS";
  if (p.level === "zone") return "Zone average, NBS";
  return `${p.state} State, ${SOURCE[p.source]}`;
}
