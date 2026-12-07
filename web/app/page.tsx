import Link from "next/link";
import MarketMap from "@/components/MarketMap";
import PhaseBar from "@/components/PhaseBar";
import Stripe from "@/components/Stripe";
import { site, where } from "@/lib/data";
import { gapText, month } from "@/lib/format";

export default function Home() {
  const { totals, places } = site;
  const hot = totals.byPhase.Alert + totals.byPhase.Crisis;
  const hotPlaces = places.filter((p) => p.counts.Alert + p.counts.Crisis > 0).length;
  const newest = Object.values(site.asOf).sort().at(-1)!;
  const atRisk = places.flatMap((p) => p.series)
    .filter((s) => s.group === "food" && s.risk && s.phase !== "Alert" && s.phase !== "Crisis").length;

  return (
    <>
      <section className="hero">
        <p className="asof">Data up to {month(newest, true)}</p>
        <h1>
          {hot} food prices are at Alert or Crisis level, across {hotPlaces} of {places.length} markets and regions.
        </h1>
        <p className="lede">
          Each price is compared with what that market usually pays at this time of year, after inflation.
          {atRisk > 0 && <> Another {atRisk} could reach Alert within 3 months.</>}
        </p>
        <PhaseBar counts={totals.byPhase} />
      </section>

      <MarketMap places={places} />

      <section>
        <h2>Markets and regions, most stressed first</h2>
        <p className="muted small">
          Each stripe follows the market&apos;s most stressed food: one cell per month for the last 24 months,
          then the 3-month outlook, hatched.
        </p>
        <ol className="places">
          {places.map((p) => {
            const top = p.series.find((s) => s.item === p.worst.item) ?? p.series[0];
            return (
              <li key={p.slug}>
                <Link href={`/market/${p.slug}`} className="place">
                  <span className="place-head">
                    <span className="place-name">{p.name}</span>
                    <span className="muted small">{where(p)}</span>
                  </span>
                  <span className="place-worst">
                    {p.worst.phase ? (
                      <>
                        <span className={`chip ph-${p.worst.phase}`}>{p.worst.phase}</span>{" "}
                        {p.worst.item}{p.worst.gap != null && p.worst.phase !== "Normal" && <>, {gapText(p.worst.gap)}</>}
                      </>
                    ) : <span className="muted">Not enough history to score yet</span>}
                  </span>
                  <Stripe past={top.stripe} forecast={top.forecast} label={top.item} size="s" />
                  <span className="muted small">
                    {p.counts.Alert + p.counts.Crisis > 0
                      ? `${p.counts.Alert + p.counts.Crisis} of ${p.nFoods} prices at Alert or worse`
                      : `${p.nFoods} prices tracked`}
                    {p.riskCount > 0 && `, ${p.riskCount} at risk`}. Data to {month(p.asOf)}.
                  </span>
                </Link>
              </li>
            );
          })}
        </ol>
      </section>
    </>
  );
}
