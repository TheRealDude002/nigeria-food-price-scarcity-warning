import type { Metadata } from "next";
import Stripe from "@/components/Stripe";
import { site } from "@/lib/data";
import { month } from "@/lib/format";

export const metadata: Metadata = { title: "How it works" };

export default function MethodPage() {
  const sample = site.places[0].series[0];
  return (
    <article className="prose">
      <h1>How it works</h1>

      <h2>What the levels mean</h2>
      <p>
        For each market and food we fit the usual price for each month of the year, plus its long-run trend,
        using only the months before. Then we measure how far this month&apos;s price sits from that usual
        price, in units of its normal ups and downs. This is the World Food Programme&apos;s Alert for Price
        Spikes (ALPS) method.
      </p>
      <ul className="levels">
        <li><span className="swatch ph-Normal" aria-hidden /><strong>Normal</strong>: about where it usually is.</li>
        <li><span className="swatch ph-Stress" aria-hidden /><strong>Stress</strong>: a little higher than usual.</li>
        <li><span className="swatch ph-Alert" aria-hidden /><strong>Alert</strong>: clearly higher than usual for the time of year.</li>
        <li><span className="swatch ph-Crisis" aria-hidden /><strong>Crisis</strong>: far above anything normal for that market.</li>
      </ul>
      <p>
        We use prices after inflation, so general price rises don&apos;t read as a food crisis. Each month is scored
        against a baseline built only from earlier months, so a spike can&apos;t hide itself by pulling its own
        baseline up.
      </p>

      <h2>Reading a stripe</h2>
      <Stripe past={sample.stripe} forecast={sample.forecast} label={sample.item} />
      <p>
        Each cell is one month, oldest on the left. Grey cells are months with no price. The three hatched cells
        on the right are the forecast for the next 3 months.
      </p>

      <h2>The forecast, and how good it is</h2>
      <p>
        A LightGBM model, trained on every market at once, forecasts each price 1 to 3 months ahead. We tested it
        honestly: train only on the past, forecast, then compare with what really happened, over 439,000 forecasts
        since 2019.
      </p>
      <ul>
        <li>
          <strong>Early warning is the strong part.</strong> About 80% of the times a price newly tipped into Alert,
          the model had flagged a risk beforehand, usually a month or more ahead.
        </li>
        <li>
          <strong>Exact prices are hard.</strong> Month-to-month food prices are mostly unpredictable. One month
          ahead, 86% of forecasts land within 10% of the real price, only slightly better than assuming no change.
          Treat the 3-month price as a rough guide.
        </li>
        <li>
          <strong>False alarms happen.</strong> Only 56–69% of &ldquo;could reach Alert&rdquo; flags turn into a real
          Alert.
        </li>
      </ul>

      <h2>Data</h2>
      <ul>
        <li>National Bureau of Statistics, Selected Food Prices: zone and national averages, to {month(site.asOf.nbs, true)}.
          State figures stop in August 2023, so states aren&apos;t shown.</li>
        <li>WFP VAM market prices for Borno and Yobe, to {month(site.asOf.wfp, true)}. CC BY-IGO.</li>
        <li>FEWS NET market prices, to {month(site.asOf.fews, true)}. Market locations are approximate.</li>
        <li>Inflation: NBS headline CPI.</li>
        <li>State boundaries: geoBoundaries (CC BY 4.0), from GRID3 data.</li>
      </ul>
      <p className="muted small">Site data built {site.built}. Code and full test results: the project&apos;s GitHub repository.</p>
    </article>
  );
}
