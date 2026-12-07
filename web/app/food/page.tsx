import type { Metadata } from "next";
import Link from "next/link";
import { getFoods, PHASES } from "@/lib/data";

export const metadata: Metadata = { title: "Foods" };

const GROUP = { food: "Food", livestock: "Livestock", fuel: "Fuel" } as const;

export default function FoodsPage() {
  const foods = getFoods();
  const groups = (["food", "livestock", "fuel"] as const).map((g) => ({ g, items: foods.filter((f) => f.group === g) }));
  return (
    <>
      <section className="hero">
        <h1>Foods</h1>
        <p className="lede">Pick a food to see it across every market we track, most stressed first.</p>
      </section>
      {groups.map(({ g, items }) => items.length > 0 && (
        <section key={g}>
          {g !== "food" && <h2>{GROUP[g]}</h2>}
          <ul className="foods">
            {items.map((f) => {
              const total = PHASES.reduce((a, p) => a + f.counts[p], 0) || 1;
              return (
                <li key={f.slug}>
                  <Link href={`/food/${f.slug}`} className="food">
                    <span className="food-name">{f.label}</span>
                    <span className="minibar" aria-hidden>
                      {PHASES.map((p) => f.counts[p] > 0 && (
                        <span key={p} className={`ph-${p}`} style={{ width: `${(100 * f.counts[p]) / total}%` }} />
                      ))}
                    </span>
                    <span className="muted small">
                      {f.rows.length} prices
                      {f.counts.Alert + f.counts.Crisis > 0 && `, ${f.counts.Alert + f.counts.Crisis} at Alert or worse`}
                    </span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </>
  );
}
