# Nigeria food price and scarcity early warning

Flags food price spikes across Nigeria early: by state, geopolitical zone and market. It uses seven years and more of
official and humanitarian price data.

**Status:** data pipeline ✅ · price-spike alerts (ALPS) ✅ · forecasting 🚧 · dashboard ⏳

## What it does

1. **ETL**: gathers food prices from six sources into one clean monthly table (373k rows, 2002–2026):
   NBS Selected Food Prices (states and zones), WFP VAM markets, FEWS NET markets, the World Bank HFCP survey (408 LGAs)
   and the Lagos State market price tracker.
2. **Alerts**: WFP's Alert for Price Spikes (ALPS) method on inflation-adjusted prices. Each month is compared with a
   baseline fitted only on earlier months, so a crisis can't hide itself. Every series-month gets a
   Normal / Stress / Alert / Crisis rating. See [`data/processed/alerts.md`](data/processed/alerts.md).
3. **Forecasts**: prices 1–3 months ahead, with projected alert levels and a backtest that trains on the past and
   checks against what really happened.

The full design, data notes and decisions are in [`PLAN.md`](PLAN.md).

## Run it

```
python -m venv .venv && .venv\Scripts\activate
pip install pandas pyarrow openpyxl numpy statsmodels lightgbm pytest
python -m fpw.etl       # raw downloads -> data/processed/prices_monthly.parquet
python -m fpw.alerts    # -> alps.parquet, alerts.md
pytest
```

The raw downloads (~450 MB) are not in the repo. Their sources are listed in PLAN.md §3a and `data/raw/**/_sources.tsv`.

## Data credits

National Bureau of Statistics (Nigeria) · WFP VAM via HDX (CC BY-IGO) · FEWS NET · World Bank LSMS-HFCP ·
Lagos State Ministry of Agriculture and Food Systems price tracker.
