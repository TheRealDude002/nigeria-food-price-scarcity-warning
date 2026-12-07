import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import PhaseBar from "@/components/PhaseBar";
import Stripe from "@/components/Stripe";
import { getFoods, where } from "@/lib/data";
import { gapText, month, naira, unitText } from "@/lib/format";

// every page is prebuilt from site.json, so a blocking navigation is fine
export const instant = false;

export function generateStaticParams() {
  return getFoods().map((f) => ({ slug: f.slug }));
}

export async function generateMetadata({ params }: PageProps<"/food/[slug]">): Promise<Metadata> {
  const slug = (await params).slug;
  return { title: getFoods().find((x) => x.slug === slug)?.label ?? "Food" };
}

export default async function FoodPage({ params }: PageProps<"/food/[slug]">) {
  const slug = (await params).slug;
  const food = getFoods().find((f) => f.slug === slug);
  if (!food) notFound();
  const hot = food.counts.Alert + food.counts.Crisis;
  return (
    <>
      <nav className="crumbs small" aria-label="Breadcrumb"><Link href="/food">All foods</Link></nav>
      <section className="hero">
        <h1>{food.label}</h1>
        <p className="lede">
          {hot > 0 ? `${hot} of ${food.rows.length} prices are at Alert or Crisis level.` : `None of the ${food.rows.length} prices is at Alert level.`}
          {food.risk > 0 && ` ${food.risk} could be at Alert within 3 months.`}
        </p>
        <PhaseBar counts={food.counts} />
        <p className="muted small">
          Prices are in each market&apos;s own unit and month, so compare levels, not naira, across sources.
        </p>
      </section>
      <section>
        <ol className="places">
          {food.rows.map(({ place, series: s }) => (
            <li key={`${place.slug}-${s.item}-${s.unit}`}>
              <Link href={`/market/${place.slug}`} className="place">
                <span className="place-head">
                  <span className="place-name">{place.name}</span>
                  <span className="muted small">{where(place)}</span>
                </span>
                <span className="place-worst">
                  <span className={`chip ph-${s.phase ?? "none"}`}>{s.phase ?? "Not scored"}</span>{" "}
                  {s.item}: {naira(s.price)} {unitText(s.unit)}
                  {s.gap != null && <span className="muted">, {gapText(s.gap)}</span>}
                </span>
                <Stripe past={s.stripe} forecast={s.forecast} label={`${s.item} in ${place.name}`} size="s" />
                <span className="muted small">to {month(s.last)}{s.risk && ", could reach Alert within 3 months"}</span>
              </Link>
            </li>
          ))}
        </ol>
      </section>
    </>
  );
}
