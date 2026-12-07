# Nigeria food price and scarcity early warning

Flags food price spikes across Nigeria early: by state, geopolitical zone and market. It uses seven years and more of
official and humanitarian price data.

**Status:** data pipeline ✅ · price-spike alerts (ALPS) ✅ · forecasting + backtest ✅ · dashboard ✅ (Next.js on Vercel, in `web/`)

## What it does

1. **ETL**: gathers food prices from six sources into one clean monthly table (373k rows, 2002–2026):
   NBS Selected Food Prices (states and zones), WFP VAM markets, FEWS NET markets, the World Bank HFCP survey (408 LGAs)
   and the Lagos State market price tracker.
2. **Alerts**: WFP's Alert for Price Spikes (ALPS) method on inflation-adjusted prices. Each month is compared with a
   baseline fitted only on earlier months, so a crisis can't hide itself. Every series-month gets a
   Normal / Stress / Alert / Crisis rating. See [`data/processed/alerts.md`](data/processed/alerts.md).
3. **Forecasts**: one global LightGBM model gives prices 1–3 months ahead with calibrated 80% ranges, turned into
   projected alert levels ([`forecasts.md`](data/processed/forecasts.md)).
4. **Backtest**: train on the past, forecast what came next and compare with what happened. This covers 439k forecasts
   since 2019, plus a model frozen at Jan 2023 and tested on the 2023–24 shocks
   ([`backtest.md`](data/processed/backtest.md)).
   - **New alerts:** 92% were flagged at least a month ahead (mean lead 2.5 months).
   - **Early warning:** the median forecast beats "today's alert persists" at every horizon (F1 0.88 vs 0.84 at one
     month ahead).
   - **Plain price accuracy:** the model only ties "no change" in the rolling test. It beats it by 2–5% in the 2023–24
     holdout.
5. **Stress tests** ([`stress.md`](data/processed/stress.md)):
   - **Price levels:** no statistically significant gain over "no change". Both are within 10% of the real price
     86% of the time, one month ahead.
   - **Robustness:** holds up with missing inputs, noisy prices and a stale model.
   - **Leak check:** a model trained on shuffled targets does no better than chance.
6. **Calm-month fix** ([`shrink.md`](data/processed/shrink.md)): forecasts are pulled toward "no change" by a factor
   learned only from earlier years.
   - **2023–26 test:** the price forecast is now significantly better than "no change" at 1–3 months ahead. The gain
     is small, about 0.1–0.4 points of error.

7. **Dashboard**: a mobile-first Next.js site in [`web/`](web/README.md) shows which markets are at each level now
   and where prices are heading, with price stripes, a market map and per-market charts. Each page is prebuilt from
   `web/data/site.json`.

The full design, data notes and decisions are in [`PLAN.md`](PLAN.md).

## Run it

```
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
set PYTHONPATH=src
python -m fpw.refresh          # download WFP + FEWS NET, rebuild, alerts, forecasts, site data
python -m fpw.refresh --full   # also rerun backtest, calm-month fix and stress tests (~30 min)
pytest
```

The steps can also run one at a time: `fpw.fetch`, `fpw.etl`, `fpw.alerts`, `fpw.backtest`,
`fpw.shrink`, `fpw.stress`, `fpw.forecast`, `fpw.geo`, `fpw.site`. Then `cd web && npm run dev`.

## Automatic refresh

- **Weekly** (Mondays 06:00 UTC), GitHub Actions (`.github/workflows/refresh.yml`) runs the tests,
  then `python -m fpw.refresh`. If the site data or stored sources changed, it commits them and pushes;
  Vercel redeploys the site from that push. It can also be started by hand from the Actions tab,
  with a "full" box for the quarterly backtest rerun.
- **What it downloads, all without keys:**
  - WFP prices (HDX) and FEWS NET prices (open API), in full each week.
  - New NBS CPI and Selected Food Prices releases, from NBS's microdata catalogs 154 and 162, and new
    Lagos price tracker uploads, from lagosagric.com (`python -m fpw.update`). These are added to the
    small files in `data/snapshot/`; `data/snapshot/sources.json` lists every release already added.
    New prices are checked against the stored ones before they're kept.
- **If a source breaks** (a page or file layout changes), that source is skipped with a warning on the
  run page and the site still updates from the rest. Only if CPI ends up more than 2 months behind the
  newest prices does the job fail (GitHub emails you), because those prices can't be adjusted for inflation.
- **The one manual source:** the World Bank HFCP survey needs a login to download. The job warns when a
  new version appears; then put it in `data/raw/worldbank_hfcp/` and run `python -m fpw.snapshot`.
- **Optional:** if Vercel ever stops deploying the bot's commits, add the project's deploy hook URL
  as a repository secret named `VERCEL_DEPLOY_HOOK`; the job calls it after pushing.

## Email alerts

People sign up at `/alerts` for the places and foods they care about. They get at most one email a week,
only when a food there newly **could reach Alert** in the next 3 months while it's still Normal or Stress.

- `python -m fpw.notices` (last step of the refresh) writes `web/data/alerts.json`: every current early
  warning, and which are new since the previous refresh. Warnings for months already past are left out.
- Subscribers are Resend contacts, so there's no database of our own. The sign-up form emails a signed
  confirmation link and nothing is stored until it's clicked. Every email has an unsubscribe link and the
  one-click unsubscribe header.
- A Vercel cron job (`web/vercel.json`, Mondays 10:00 UTC, after the refresh) calls `/api/notify`. It
  emails each subscriber the new warnings matching their choices and marks them with that alerts id, so
  nothing is sent twice.
- Vercel settings: `RESEND_API_KEY` (full access, set by the owner), `ALERTS_SECRET` (signs links),
  `CRON_SECRET` (lets only the cron call `/api/notify`). Sender: `alerts@byclaystudio.com`, with the
  domain verified in Resend.

The raw downloads (~450 MB) are not in the repo. Their sources are listed in PLAN.md §3a and `data/raw/**/_sources.tsv`.

## Data credits

National Bureau of Statistics (Nigeria) · WFP VAM via HDX (CC BY-IGO) · FEWS NET · World Bank LSMS-HFCP ·
Lagos State Ministry of Agriculture and Food Systems price tracker.
