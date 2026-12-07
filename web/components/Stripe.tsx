import type { ForecastPoint, Phase } from "@/lib/data";

type Props = {
  past: (Phase | null)[];
  forecast?: ForecastPoint[];
  label: string;
  size?: "s" | "m";
};

/** One cell per month: the last 24 months by alert level, then the 3-month outlook, hatched. */
export default function Stripe({ past, forecast = [], label, size = "m" }: Props) {
  const known = past.filter(Boolean) as Phase[];
  const summary = `${label}: ${known.length} of ${past.length} months scored` +
    (forecast.length ? `; outlook ${forecast.map((f) => f.ph ?? "unknown").join(", ")}` : "");
  return (
    <div className={`stripe stripe-${size}`} role="img" aria-label={summary}>
      {past.map((ph, i) => (
        <span key={i} className={`cell ${ph ? `ph-${ph}` : "ph-none"}`} />
      ))}
      {forecast.length > 0 && <span className="stripe-gap" aria-hidden />}
      {forecast.map((f, i) => (
        <span key={`f${i}`} className={`cell future ${f.ph ? `ph-${f.ph}` : "ph-none"}`} />
      ))}
    </div>
  );
}
