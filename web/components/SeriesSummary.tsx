import type { Series } from "@/lib/data";
import { gapText, month, monthName, naira, unitText } from "@/lib/format";

/** Plain-English read-out of one food price: where it is, and where it's heading. */
export default function SeriesSummary({ s }: { s: Series }) {
  const end = s.forecast[s.forecast.length - 1];
  const now = s.phase ? `${s.phase} level` : "not scored yet";
  const g = gapText(s.gap);
  return (
    <div className="summary">
      <p className="summary-price">
        <span className="big">{naira(s.price)}</span> {unitText(s.unit)}
        <span className="muted"> in {month(s.last, true)}</span>
      </p>
      <p>
        {s.item} is at <strong className={`chip ph-${s.phase ?? "none"}`}>{now}</strong>
        {g && <>, {g} for {monthName(s.last)} after inflation</>}.
      </p>
      {end && (
        <p>
          Forecast for {month(end.m, true)}: about {naira(end.p)} in today&apos;s money
          (likely range {naira(end.lo)} to {naira(end.hi)}), {end.ph ? <>{end.ph} level</> : "level unknown"}.
          {s.risk && s.phase !== "Alert" && s.phase !== "Crisis" && <> <strong>Could reach Alert within 3 months.</strong></>}
        </p>
      )}
    </div>
  );
}
