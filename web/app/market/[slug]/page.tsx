import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import MarketDetail from "@/components/MarketDetail";
import PhaseBar from "@/components/PhaseBar";
import { getPlace, site, where } from "@/lib/data";
import { month } from "@/lib/format";

// every page is prebuilt from site.json, so a blocking navigation is fine
export const instant = false;

export function generateStaticParams() {
  return site.places.map((p) => ({ slug: p.slug }));
}

export async function generateMetadata({ params }: PageProps<"/market/[slug]">): Promise<Metadata> {
  const p = getPlace((await params).slug);
  return { title: p ? p.name : "Market" };
}

export default async function MarketPage({ params }: PageProps<"/market/[slug]">) {
  const place = getPlace((await params).slug);
  if (!place) notFound();
  const n = place.counts.Alert + place.counts.Crisis;
  return (
    <>
      <nav className="crumbs small" aria-label="Breadcrumb"><Link href="/">All markets</Link></nav>
      <section className="hero hero-market">
        <p className="asof">Data up to {month(place.asOf, true)}</p>
        <h1>{place.name}</h1>
        <p className="muted">{where(place)}</p>
        <p className="lede">
          {n > 0 ? `${n} of ${place.nFoods} prices here are at Alert or Crisis level` : `All ${place.nFoods} prices here are below Alert level`}
          {place.riskCount > 0 ? `, and ${place.riskCount} could be at Alert within 3 months.` : "."}
        </p>
        <PhaseBar counts={place.counts} />
      </section>
      <MarketDetail series={place.series} />
    </>
  );
}
