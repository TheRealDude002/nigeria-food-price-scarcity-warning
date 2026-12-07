import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = { title: "Link expired", robots: { index: false } };

export default function Expired() {
  return (
    <section className="hero">
      <h1>That link has expired</h1>
      <p className="lede">Confirmation links work for 3 days. Sign up again to get a new one.</p>
      <p><Link href="/alerts">Sign up for alerts</Link></p>
    </section>
  );
}
