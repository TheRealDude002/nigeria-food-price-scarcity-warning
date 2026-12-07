"use client";

import { useRef, useState } from "react";
import type { Series } from "@/lib/data";
import PriceChart from "./PriceChart";
import SeriesSummary from "./SeriesSummary";
import Stripe from "./Stripe";

export default function MarketDetail({ series }: { series: Series[] }) {
  const [sel, setSel] = useState(0);
  const top = useRef<HTMLElement>(null);
  const s = series[sel];

  function pick(i: number) {
    setSel(i);
    top.current?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  }

  return (
    <>
      <section ref={top} className="detail" aria-live="polite">
        <h2>{s.item}</h2>
        <SeriesSummary s={s} />
        <PriceChart s={s} />
        <ul className="chart-key small">
          <li><span className="key key-price" aria-hidden />Price, in today&apos;s naira</li>
          <li><span className="key key-band" aria-hidden />Usual range for the time of year</li>
          <li><span className="key key-cone" aria-hidden />Forecast range</li>
        </ul>
      </section>

      <section>
        <h2>Every price here</h2>
        <p className="muted small">Each row shows the last 24 months, then the 3-month outlook (hatched).</p>
        <ul className="rows">
          {series.map((x, i) => (
            <li key={`${x.item}-${x.unit}`}>
              <button type="button" className={`row ${i === sel ? "is-selected" : ""}`} onClick={() => pick(i)}
                aria-pressed={i === sel}>
                <span className="row-head">
                  <span className="row-name">{x.item}</span>
                  <span className={`chip ph-${x.phase ?? "none"}`}>{x.phase ?? "Not scored"}</span>
                </span>
                <Stripe past={x.stripe} forecast={x.forecast} label={x.item} />
              </button>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
