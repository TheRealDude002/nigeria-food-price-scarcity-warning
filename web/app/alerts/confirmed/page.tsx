import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = { title: "Alerts confirmed", robots: { index: false } };

export default function Confirmed() {
  return (
    <section className="hero">
      <h1>You&apos;re signed up</h1>
      <p className="lede">
        We&apos;ll email you on a Monday when a food you picked could rise to Alert level in the next 3 months.
      </p>
      <p><Link href="/">See today&apos;s prices</Link></p>
    </section>
  );
}
