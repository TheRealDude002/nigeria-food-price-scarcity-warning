import type { Metadata } from "next";
import AlertForm, { type Option } from "@/components/AlertForm";
import { getFoods, site, SOURCE, where } from "@/lib/data";

export const metadata: Metadata = {
  title: "Email alerts",
  description: "Get an email when a food price you care about could rise to Alert level in the next 3 months.",
};

export default function AlertsPage() {
  const names = new Map<string, number>();
  for (const p of site.places) names.set(p.name, (names.get(p.name) ?? 0) + 1);
  const places: Option[] = [...site.places]
    .sort((a, b) => (a.level === "market" ? 1 : 0) - (b.level === "market" ? 1 : 0)
      || (a.state ?? "").localeCompare(b.state ?? "") || a.name.localeCompare(b.name))
    .map((p) => ({ value: p.slug, label: p.name, group: p.level === "market" ? `${p.state} State` : "Averages",
                   hint: p.level !== "market" ? where(p) : names.get(p.name)! > 1 ? SOURCE[p.source] : undefined }));
  const foods: Option[] = getFoods().map((f) => ({
    value: f.slug, label: f.label, group: { food: "Food", livestock: "Livestock", fuel: "Fuel" }[f.group] }));
  return (
    <>
      <section className="hero">
        <h1>Email alerts</h1>
        <p className="lede">
          Get an email when a food price you care about could rise to Alert level in the next 3 months.
        </p>
      </section>
      <AlertForm places={places} foods={foods} />
      <section className="prose-tight">
        <h2>What you&apos;ll get</h2>
        <p>
          At most one email a week, on Mondays, and only when something new comes up for the places and foods
          you pick. Each one names the food, its price now, and how high it could go.
        </p>
        <p>
          These are warnings, not certainties. In testing, the model flagged 94% of price jumps at least a month
          ahead, but about 1 in 3 warnings didn&apos;t end in an Alert. Sudden shocks, like a road closure, can&apos;t
          be forecast.
        </p>
        <p className="muted small">
          We keep only your email and your choices, with our email provider (Resend), to send these alerts. Every
          email has an unsubscribe link.
        </p>
      </section>
    </>
  );
}
