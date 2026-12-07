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
pip install pandas pyarrow openpyxl numpy statsmodels lightgbm pytest
set PYTHONPATH=src
python -m fpw.etl       # raw downloads -> data/processed/prices_monthly.parquet
python -m fpw.alerts    # -> alps.parquet, alerts.md
python -m fpw.backtest  # -> backtest.md (~30 min)
python -m fpw.shrink    # -> shrink.md, shrink_params.json
python -m fpw.forecast  # -> forecasts.md
python -m fpw.geo       # -> web/data/nigeria-states.json (map outlines)
python -m fpw.site      # -> web/data/site.json (then: cd web && npm run dev)
python -m fpw.stress    # -> stress.md (~10 min)
pytest
```

The raw downloads (~450 MB) are not in the repo. Their sources are listed in PLAN.md §3a and `data/raw/**/_sources.tsv`.

## Data credits

National Bureau of Statistics (Nigeria) · WFP VAM via HDX (CC BY-IGO) · FEWS NET · World Bank LSMS-HFCP ·
Lagos State Ministry of Agriculture and Food Systems price tracker.
