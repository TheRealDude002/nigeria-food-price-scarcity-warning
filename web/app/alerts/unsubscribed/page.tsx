import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = { title: "Unsubscribed", robots: { index: false } };

export default function Unsubscribed() {
  return (
    <section className="hero">
      <h1>You&apos;re unsubscribed</h1>
      <p className="lede">You won&apos;t get any more alert emails.</p>
      <p><Link href="/alerts">Sign up again</Link></p>
    </section>
  );
}
