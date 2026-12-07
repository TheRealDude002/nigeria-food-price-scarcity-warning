import type { Metadata, Viewport } from "next";
import { Atkinson_Hyperlegible_Next } from "next/font/google";
import Link from "next/link";
import "./globals.css";

const atkinson = Atkinson_Hyperlegible_Next({ subsets: ["latin"], variable: "--font-atkinson", display: "swap" });

export const metadata: Metadata = {
  title: { default: "Nigeria food price early warning", template: "%s | Nigeria food price early warning" },
  description: "Where food prices in Nigerian markets are breaking from normal, and where they are heading in the next 3 months.",
};

export const viewport: Viewport = { themeColor: "#1D2B53", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en-NG" className={atkinson.variable}>
      <body>
        <a href="#main" className="skip">Skip to content</a>
        <header className="site-head">
          <Link href="/" className="brand">Nigeria food price early warning</Link>
          <nav aria-label="Main">
            <Link href="/">Markets</Link>
            <Link href="/food">Foods</Link>
            <Link href="/method">How it works</Link>
            <Link href="/alerts">Alerts</Link>
          </nav>
        </header>
        <main id="main">{children}</main>
        <footer className="site-foot small">
          <p>
            Prices from the National Bureau of Statistics, WFP VAM (CC BY-IGO) and FEWS NET.
            Alerts use WFP&apos;s ALPS method on inflation-adjusted prices.{" "}
            <Link href="/method">How it works and its limits</Link>.
          </p>
        </footer>
      </body>
    </html>
  );
}
