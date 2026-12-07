# Food Price Early Warning — Nigeria

**Status:** ETL built (6 Dec 2026). Run with `PYTHONPATH=src .venv/Scripts/python -m fpw.etl`, which writes `data/processed/prices_monthly.parquet`, `prices_weekly.parquet` and `coverage.md`. Tests: `.venv/Scripts/python -m pytest`. **Alerts (M2) built the same day:** `PYTHONPATH=src .venv/Scripts/python -m fpw.alerts` writes `alps.parquet`, `alps_series.parquet`, `cpi.parquet`, `fx.parquet` and `alerts.md` (event check and current status). **Forecasting (M3/M4) built:** `python -m fpw.backtest` (≈30 min) writes `backtest.md`; `python -m fpw.forecast` writes `forecasts.md` / `forecasts.parquet` (current outlook). See §5.5a for results. **Dashboard (M5) built 7 Dec 2026:** a Next.js app in `web/`, deployed on Vercel with root directory `web`. `python -m fpw.site` writes `web/data/site.json`. See §5.5c.

**Alert method as built (changes to WFP's ALPS, each tested in `tests/test_alps.py`):**
- Log real prices: naira ÷ NBS headline CPI, with the Nov 2009 base chained onto the 2024 base over their 2023–24 overlap. Inflation rates match NBS's published figures (34.8% y/y, Dec 2024).
- Real-time baseline: month t is scored against a fit on months before t only. In-sample WFP scores are kept for comparison.
- **Scores use the forecast's prediction SE**, s·√(1 + x′(X′X)⁻¹x), not the residual SD. On simulated calm series the residual SD gave about 2× too many Crises; with the prediction SE, 16% reach Alert and 2.4% Crisis, as a normal distribution predicts.
- Break dummies (Jun 2016, Jun 2023, Feb 2024) start 12 months after each break, so a shock is flagged while it happens and then becomes the new normal. Visible in North-East maize: the "normal" price steps from ₦351 to ₦632 in Jun 2024.
- 2,895 eligible series (≥36 months, ≥60% complete). Lagos (27 months) becomes eligible in Sep 2027. Real-time scoring starts in 2019 for NBS (data from 2016), so the 2016 crisis can only be checked on older WFP series. Every number in this plan comes from the real data, downloaded and profiled on 5–6 Dec 2026.

**What the ETL found and how it handles it:**
- NBS state sheets' month labels drift (built by adding 30 days per column: EDO's "2022-05-30" is June). Months are assigned by column position, with a check that fails if a label is more than 2 months off.
- The NBS Jan 2025 food-list change needs no rescaling for staples: NBS restated Dec 2024 with the same values (link factor 1.0). Oils get 1.33 because the old "1 litre" label was really the 75 cl bottle.
- The World Bank crowdsourced prices run about 14% below NBS for the same zone and month (median ratio 0.86). Yam is far apart (0.54), while NBS, WFP and FEWS NET agree with each other on yam, so the crowdsourced yam series is treated with caution.
- Outliers use a Hampel filter (5 robust SDs and ≥25% from the 5-month median): 1.2% of rows are flagged, never deleted.

---

## 1. What we're building, in one paragraph

A system that runs every month. It pulls the World Food Programme's (WFP) market price data for Nigeria and flags each market/food pair as **Normal, Stress, Alert or Crisis**, using WFP's own *Alert for Price Spikes* (ALPS) method. It then **forecasts the next 1–3 months of prices** and turns each forecast into a *projected* alert level, so users see a spike coming instead of reading about it afterwards. The output is a mobile-first web dashboard: a map of markets coloured by alert level, a price chart per market with its "normal" seasonal band, a forecast, and a plain-language summary ("Millet in Maiduguri is 34% above its seasonal normal; projected Crisis by February").

## 2. Who it is for and what they'd do with it

| User | Decision it supports |
|---|---|
| NGOs / cash-transfer programmes (WFP, ICRC, Mercy Corps in the North-East) | When to raise cash-transfer amounts; where to pre-position food |
| State agriculture and emergency agencies | Where to release strategic grain reserves |
| Researchers / journalists | Evidence on how shocks (devaluation, fuel subsidy removal, conflict, floods) spread through markets |
| Traders and households | When and where staples are cheapest |

ALPS is a method WFP actually uses (Technical Guidance Note, April 2014, developed with the French research centre CERDI). Our project re-implements it openly and adds forecasting, which turns monitoring into early warning.

---

## 3. What the data really looks like (profiled, not assumed)

**Main source:** [HDX — Nigeria Food Prices (WFP)](https://data.humdata.org/dataset/wfp-food-prices-for-nigeria). CSV, free, no key, licence **CC BY-IGO** (attribution required). Last updated **29 Nov 2026**.

- 91,216 rows · Jan 2002 → Nov 2026 · monthly (every date is the 15th) · prices in NGN, plus a `usdprice` column
- 68 markets in 14 states · 43 commodities · retail and wholesale
- Columns: `date, admin1, admin2, market, market_id, latitude, longitude, category, commodity, commodity_id, unit, priceflag, pricetype, currency, price, usdprice`

**What changes the plan:**

1. **Recent coverage is the North-East, not all of Nigeria.** In the last 3 months, only 25 of 68 markets reported, all of them in **Borno (16) and Yobe (8)**. Markets per month during 2025–26 swings between 14 and 38. The other states (Kano, Katsina, Lagos, Oyo, Abia, etc.) are history only.
2. **Wholesale and many national series stopped in Jan 2023.** Retail series in local units continue to Nov 2026.
3. **Units change over time.** For example, millet is quoted per KG wholesale (2002–17), per 100 KG wholesale (2003–23) and per 2.6 KG retail, a local measure (2014–26). Everything has to be converted to **NGN per kg** and series of different types must never be mixed.
4. **Prices aren't stable over time.** The naira went from about ₦445/$ (Dec 2022) to about ₦1,611/$ (Mar 2024), and the 2023 fuel subsidy removal pushed costs up across the board. WFP's guidance requires a stationary series (one whose average level doesn't keep shifting) and warns that devaluation creates "structural breaks". **Running ALPS on raw naira prices would show Crisis everywhere since 2023 and tell us nothing.** We handle this in §5.2.
5. **The data already contains the exchange rate.** `price / usdprice` gives the official rate WFP used each month, so we don't need to scrape the Central Bank of Nigeria (CBN) site.
6. **Usable series.** Since 2019 there are 1,797 market/food/type series. Only **94 are ≥80% complete** and 515 are ≥50% complete. ALPS needs **at least 36 months** (WFP's minimum), so we filter strictly.
7. `priceflag` = `actual` (collected on the ground) vs `aggregate` (combined by WFP from more frequent readings). We keep both and record which is which.

**Staples with the best recent coverage** (2023+, retail): local rice, imported rice, millet, sorghum, maize flour, white beans, red beans, cowpeas, yam, palm oil, vegetable oil, groundnuts. Plus onions, tomatoes, eggs and fish for the wider food basket.

### Supporting data (all checked to respond today)

| Data | Source | Access | Use |
|---|---|---|---|
| Exchange rate | Derived: `price / usdprice` | already in the file | forecast input; also lets us check results in USD |
| Rainfall per market (monthly, 1981–now) | [NASA POWER API](https://power.larc.nasa.gov/docs/services/api/temporal/daily/) `PRECTOTCORR` | free, no key, tested on Maiduguri | forecast input; poor rains lead to price rises |
| Petrol price | in the WFP file (`Fuel (petrol-gasoline)`) | short series (13 months) | input where available |
| CPI (inflation index) for deflating | NBS headline CPI (or IMF monthly CPI) | **to confirm** — NBS rebased its CPI, so the old and new series must be joined | turning naira prices into real prices (§5.2) |
| More markets (v2) | [World Bank Real-Time Food Prices, Nigeria](https://microdata.worldbank.org/index.php/catalog/4503) — 73 markets, 2007–2026 | catalog page responds; **confirm download terms** | wider coverage. Note: partly *model-estimated*, not raw readings |
| All 36 states + FCT (v2) | [NBS Selected Food Prices Watch](https://microdata.nigerianstat.gov.ng/index.php/catalog/162) — monthly Excel files | **portal shows a login; confirm** | national coverage for the dashboard |
| Conflict events (v2, optional) | ACLED | free account required | conflict around Borno/Yobe drives prices |
| **People facing food crisis** | [Cadre Harmonisé on HDX](https://data.humdata.org/dataset/cadre-harmonise) — Nigeria 2015–2026, by LGA (local government area), twice a year: population in phases 1–5 | free, CC BY, **downloaded and checked** | links prices to *people* (§3b) |

---

## 3a. Is there a source that covers the whole country? (checked 5 Dec 2026)

Each source below was downloaded or tested directly, not taken from its description.

| Source | States | Level | Latest | Access | Verdict |
|---|---|---|---|---|---|
| **NBS Selected Food Prices Watch** | **all 36 + FCT** | state average, monthly, ~40 items | May 2026 release listed | **free account required** (catalog 162 says "login to access data") | **the only full-country source** |
| **FEWS NET** (fdw.fews.net API, no key) | 15 historically; **9 in 2026** (Adamawa, Borno, Yobe, Kano, Jigawa, Katsina, Sokoto, Zamfara, Oyo) | 15 key markets, weekly, retail + wholesale, 8 staples | **28 Oct 2026** | open, CC BY | big trading hubs (Kano Dawanau, Ibadan Bodija); gap during the 2025 pause; Lagos, Rivers and Abia stopped in 2025 |
| WFP (HDX) | 14 historically; 2 now (Borno, Yobe) | market, monthly | Nov 2026 | open | NE depth |
| World Bank RTFP (HDX) | the same 14 as WFP (built on WFP data) | market, monthly | Aug 2026 | open, CC BY | fills gaps with **model estimates** (recent coverage ≈27% real readings); use to compare, not as ground truth |
| FAOSTAT food prices | national only | annual producer prices | 2025 | open | not per state |
| HDX HAPI | repackages WFP | — | — | open | adds nothing |

**Conclusions**
1. **No open, no-login source covers all of Nigeria.** Only **NBS** does (36 states + FCT, monthly), behind a free account.
2. Open sources together reach about **15 states in 5 of the 6 geopolitical zones**: North-East, North-West, South-West, plus Abia (South-East) and Rivers (South-South) historically. **North-Central** (Benue, Plateau, Niger, Kwara, Kogi, Nasarawa, FCT) has **no open price data at all**.
3. **Working state by state is possible, using NBS**: one series per state × item, with ALPS and forecasts for each state. The trade-off is that state averages hide differences between markets (Maiduguri ≠ Biu), so WFP and FEWS NET stay as market-level detail where they exist.
4. **Three layers:**
   - **NBS** gives breadth: every state, monthly, for the national map, H1 after 2023, and joining with Cadre Harmonisé.
   - **FEWS NET** gives timeliness at major hubs: weekly prices, so alerts can come mid-month.
   - **WFP** gives NE depth: market-level detail where the crisis is worst.

### NBS coverage in detail (downloaded 6 Dec 2026)

The eLibrary has 93 monthly "Selected Food Prices Watch" releases, **Feb 2017 to Oct 2024, every month present**, saved in `data/raw/nbs/elibrary/` (210 MB; `_sources.tsv` records each file's source URL). The **level of detail varies by period**:

| Period | Level | Where |
|---|---|---|
| Jan 2016 – Jan 2023 | **every state, about 43 items** | one sheet per state; files from late 2019 on hold the whole history (`nbs_food_2023-01.xlsx` covers 2017-01 to 2023-01; `nbs_food_2017-12.xlsx` adds 2016) |
| Feb – Aug 2023 (not Jun) | every state | a `STATE(S)` sheet with states as columns |
| Jun 2023, Sep 2023 – Oct 2024 | **national + 6 zones only**, plus the highest/lowest state for each item | — |
| Nov 2024 – May 2026 | **national + 6 zones only**, plus highest/lowest state | microdata catalog 162 "related materials", public with no login; saved in `data/raw/nbs/microdata/` (xlsx + ZIPs, each holding an xlsx and a PDF) |

The PDF reports' image pages are national and zone infographics, not state tables. **NBS has published no state-level food prices since Aug 2023.**

**Basket change in Jan 2025:** 43 → 42 items, renamed and some redefined (bread 500 g → 450 g, milk 170 g → 150/160 g; carrots, ginger, watermelon, semovita and crayfish added; ofada rice, mudfish, iced sardine and others dropped). Core staples carry over: beans, garri, local rice, white maize, yam, tomato, onion, palm oil, groundnut oil. The Jan 2025 file restates Dec 2024 under the new definitions, so that overlap month can link the old and new series. (The Mar and Apr 2025 sheets are named "Dec 2024", but their contents are correct.)

So **state-level history runs about 7½ years (2016 to Aug 2023)**, followed by a **state gap through May 2026** that only zone data covers.

### Extra sources that fill gaps (downloaded 6 Dec 2026)

- **World Bank + NBS High Frequency Crowdsourced Prices (HFCP)**, microdata.worldbank.org catalog 8197. **All 36 states + FCT, 591 LGAs, Dec 2024 – Jun 2025**, daily submissions with GPS, 10 staples (yam, white/yellow maize, white/brown beans, local/imported rice, garri, sorghum, soybean); about 200k rows per food; retail, wholesale and farmgate prices. Open licence with attribution (terms accepted on the user's instruction). Saved in `data/raw/worldbank_hfcp/` (CSV zip, 86 MB). Crowdsourced, so it still needs outlier cleaning. **Use:** the only state-level prices inside the NBS state gap; validates state alerts against zone signals.
- **Lagos State Ministry of Agriculture and Food Systems, Price Tracker** (lagosagric.com/price-tracker). **10 Lagos markets** (Mushin, Mile 12, Sabo, Ile-Epo, Iddo-Oyingbo, Agege, Ajah, Agbalata, Fresh Food Hub Mushin, Epe), **about 65 items, weekly**. The page shows only the current month, but the site's media library keeps 37 earlier uploads, and the workbooks build up over time: `2026-01-09_1__Price_Tracker_2025-new-6.xlsx` holds **Sep 2024 → Dec 2025** weekly, and `2026-11-11_...-Nov.xlsx` plus the Nov 2026 files hold **Jan → Nov 2026**. That makes **Sep 2024 → Nov 2026 weekly, unbroken** (9–10 markets). Saved in `data/raw/lagos/` (`archive/_sources.tsv` lists the files). Cells are formulas linking market sheets, so read the market sheets' raw values. Pack sizes are traders' units (50 kg bag, "paint" bucket), so they need converting to per-kg. **Use:** market-level depth in the South-West, which WFP and FEWS NET no longer cover. Options for the gap: model at zone level there, use FEWS NET/WFP for the states they cover, or leave it as a marked gap. Also: `nbs_food_2018-04` is old `.xls` format, and some 2023 sheets hold formulas (`=AVERAGE(...)`) rather than values, so read them with formula evaluation or recompute.

---

## 3b. Research question: does the North-East tell us about all of Nigeria?

We want to connect North-East (NE) prices to food scarcity for the general population. I ran first checks on the real data (5 Dec 2026) before planning this part.

**Check 1: do NE prices move with the rest of Nigeria?** (WFP retail, 2016–Jan 2023, the only years with both regions. I compared each region's median monthly price change.)

| Food | Month-to-month correlation, NE vs rest | NE price vs rest |
|---|---|---|
| Petrol | **0.84** | +1% |
| Cowpeas (white) | **0.78** | −9% |
| Sorghum (white / brown) | **0.59 / 0.50** | −10% |
| Cowpeas (brown) | **0.59** | −13% |
| Maize (white) | **0.54** | −4% |
| Gari (white) | 0.27 | **+32%** |
| Palm oil | 0.22 | +11% |
| Yam, local rice | ≈ 0 | +3–5% |

- **Grains and pulses** (traded across the country) move together, so NE grain prices reflect a national market. The NE is actually *cheaper* for these, because it grows them.
- **Foods brought in from the South** (gari, palm oil, yam) don't move with the rest of the country and cost more in the NE. That points to transport and conflict-related supply costs.
- The strongest links are in the **same month** (lag 0). So the NE moves *with* the nation but doesn't **lead** it; it isn't an early indicator for the country.
- For a basket of foods, 12-month inflation correlates only **0.37**. The NE also has its own shocks (conflict, displacement).

**Check 2: people in food crisis (Cadre Harmonisé phase 3–5, share of the population analysed)**

| Period | NE | Rest of analysed states | National (millions in phase 3+) |
|---|---|---|---|
| 2015–2017 | 15–30% | 1–5% | 3–8 M (8–17 states) |
| 2018–2019 | 5–16% | ~1% | 2–4 M |
| 2020–2023 | 13–24% | 5–8% | 9–19 M |
| 2024–2025 | **20–25%** | **11%** | **25–27 M** (27–28 states, ~210 M people) |

- **Before 2020:** NE hunger was driven by conflict and was **separate** from the rest of the country.
- **Since 2020** (COVID, then the 2023 subsidy removal and 2024 devaluation): **national** shocks dominate. The rest of the country went from about 1% to 11% in crisis, and both regions jumped together in 2024.
- Correlation across 22 rounds is 0.32. That's weak, and it's muddied because the number of states analysed grew from 8 to 28.

**What we can honestly claim:** the NE can't stand in for Nigeria. But the data supports three testable links, which become part of the project:

- **H1 — Price transmission:** national shocks (exchange rate, fuel) pass into NE grain prices within the same month, while southern-sourced foods carry a widening NE premium. *Test:* error-correction / cointegration models for each food, NE vs rest. Before 2023 we use WFP; after 2023 we need NBS state prices or the World Bank RTFP data (access to be confirmed). *Output:* "how much of a national price shock reaches Maiduguri, and how fast".
- **H2 — Prices → people:** price alerts (ALPS) in one period predict the share of people in phase 3+ in the next Cadre Harmonisé round, at state or LGA level. *Test:* panel regression of next-round phase 3+ share on recent ALPS, controlling for conflict and rainfall, with leave-one-state-out validation. *Output:* "a Crisis-level millet price is associated with X more points of the population in crisis".
- **H3 — Shared national shocks:** separate national shocks from local ones by splitting each price series into a common component (shared by all markets) and a local one, using a dynamic factor model or PCA. *Output:* each month's dashboard can say whether a spike is "national (affects everyone)" or "local (NE-specific)". That tells responders whether the right response is a national policy or local aid.

**Main limit:** after Jan 2023 the WFP file has no non-NE markets. Testing H1 for 2023–26 depends on NBS or World Bank data. H2 and H3 can run on what we already have.

---

## 4. Scope

**v1 (the build we commit to):**
- Region: **North-East — Borno and Yobe** (current data), plus Adamawa and Gombe where history allows. This is the region with Nigeria's largest humanitarian operation, so the focus is a strength, not a gap.
- **Retail** prices, converted to NGN/kg, for the ~12 staples above.
- **Historical** markets in the North-West and South are used to *train and backtest* models, but don't appear on the "current alerts" map.
- ALPS now + 1–3 month forecasts + projected ALPS.
- Static dashboard, refreshed automatically every month.

**v2 (later):** World Bank RTFP and NBS state data for nationwide coverage · ACLED conflict data · email or Telegram alerts · a regional Sahel version (the same WFP format exists for Niger, Chad and Mali).

**Out of scope:** daily prices, buy/sell advice, any claim to predict famine directly.

---

## 5. How we'll implement it

### 5.0 ETL across all six sources (revised 6 Dec 2026, replaces the WFP-only pipeline below)

**Extract** (one reader per source layout, in `src/fpw/extract/`):

| Source | Reader handles |
|---|---|
| NBS eLibrary 2016 – Jan 2023 | one sheet per state, months as columns (use the cumulative `2023-01` file, plus `2017-12` for 2016) |
| NBS eLibrary Feb – Aug 2023 | `STATE(S)` sheet, states as columns under zone headers; skip `AVERAGE` formula columns |
| NBS zone files Jun 2023 – May 2026 | `ZONE all item` sheet (national from sheet 1); the 2025–26 ones sit inside ZIPs |
| World Bank HFCP | 10 CSVs, daily submissions with GPS |
| Lagos tracker | market sheets (raw values, not the formula summaries), week columns grouped under month headers |
| FEWS NET / WFP | re-download through their APIs (deleted earlier to save disk space) |

**Transform:**
1. **Month grain.** Everything becomes monthly, using the **median** of weekly/daily readings in the month (robust to the odd typo). Weekly Lagos and FEWS NET also go in a second weekly table.
2. **Price type.** Retail only for v1. Wholesale and farmgate are kept but never mixed with retail.
3. **Items.** Map every source's item name to a **standard item** list (~15 staples), e.g. `Beans brown,sold loose` / `Beans Brown` / `brown_beans` → `beans_brown`. Items not on the list keep their source name with `item_std = null`.
4. **Units.** ALPS and forecasts run **within one series on log prices**, so units don't affect them. Per-kg conversion only matters when comparing sources, so it's done **only where the conversion is reliable**: 50 kg bag → /50, "500 G" → 0.5 kg. Uncertain ones (Lagos "paint" bucket of garri) keep their native unit, `price_per_kg = null`, and get flagged.
5. **NBS basket change (Jan 2025).** Link the old and new series with the **Dec 2024 overlap**: the Jan 2025 file restates Dec 2024, so `ratio = new_def_Dec24 / old_def_Dec24` rescales the pre-2025 history. Recorded as `link_factor`.
6. **HFCP cleaning.** Drop records outside each item's 1st–99th percentile per state-month, then take medians per state × month and per LGA × month. A cell needs **≥ 10 submissions**, otherwise it's left empty.
7. **Places.** Standardise names to the 36 states + FCT (`ABUJA`/`FCT`/`Federal Capital Territory` → `FCT`; `Nassarawa` → `Nasarawa`) and attach the zone.
8. **Never invent data.** Missing months stay missing. Outliers are flagged, not deleted.

**Load:** `data/processed/prices_monthly.parquet` (plus `prices_weekly.parquet`), one long table:

`date · source · level (national/zone/state/lga/market) · zone · state · lga · market · lat · lon · item_raw · item_std · price_type · unit_raw · qty_kg · price_ngn · price_ngn_per_kg · n_obs · flags`

**Checks run on every load:** row counts per source × year, no duplicate keys, every state name valid, prices > 0, and a **cross-source sanity check**. Example: NBS North-East garri versus the HFCP North-East median for the same month should be within about ±30%, and anything further off gets reported.

### 5.1 Data pipeline (original WFP-only design)

```
HDX CSV ──► ingest ──► clean & harmonise ──► series table ──► ALPS ──► forecast ──► projected ALPS ──► JSON ──► dashboard
NASA POWER ┘           (units→NGN/kg,         (market × food       │
FX (derived) ┘          dedupe, flags,         × type, monthly,   backtest & metrics
                        outlier check)         gaps marked)
```

1. **Ingest:** download the CSV through the HDX API. Save a dated copy (`data/raw/wfp_nga_YYYY-MM-DD.csv`) so every run can be reproduced. Skip the run if `metadata_modified` hasn't changed since last time.
2. **Clean and harmonise:**
   - Turn the unit text into kg (`"2.7 KG"`→2.7, `"100 KG"`→100, `"500 G"`→0.5). Items sold by count or volume (eggs, litres, tubers) keep their own unit.
   - A series = `market_id × commodity × pricetype × unit-family`. Retail and wholesale are never mixed.
   - Flag outliers per series with a robust z-score on log month-to-month change (|z| > 5). Mark them, don't delete them silently.
   - Mark missing months; never invent observed values.
3. **Series filter:** ≥36 observations (WFP's minimum) and ≥60% complete over the window used. Gaps of ≤2 months may be filled by linear interpolation for model fitting only.

### 5.2 ALPS (WFP method + a fix for Nigerian inflation)

WFP's four steps, taken from the guidance note:
1. Fit the seasonal trend with ordinary least-squares regression: `Price_t = α·T_t + Σ_m β_m·D_m,t + ε_t`. Here T is a linear time trend and the 12 monthly dummies (one per calendar month) capture the harvest/lean-season cycle; no constant term.
2. Residual = observed price − fitted price; only positive gaps count.
3. ALPS = residual ÷ standard deviation of all residuals.
4. Thresholds: **Normal < 0.25 ≤ Stress < 1 ≤ Alert < 2 ≤ Crisis**.

**Our changes (each one written down in the README):**
- Model **log real prices** (naira prices deflated by CPI), so a 10% gap reads the same at ₦500 and ₦5,000, and general inflation doesn't swamp food-specific spikes.
- Add **break dummies** for the known shocks (June 2023 currency unification, mid-2023 subsidy removal, early-2024 devaluation), as WFP recommends for known breaks.
- Run an **Augmented Dickey-Fuller test** per series (WFP's stationarity check). Series that fail even after deflating are marked "trend unreliable" on the dashboard.
- **Avoid hiding a crisis:** WFP warns that refitting the trend during a crisis raises the trend and suppresses alerts. We fit the trend on data up to *t−1* and score month *t* against it, so a new spike can't drag its own baseline up.
- **Fallback:** if CPI can't be obtained reliably, deflate by the market's own food basket, or run ALPS on USD prices. We'll pick whichever backtests best (§5.4).

### 5.3 Forecasting (1, 2 and 3 months ahead)

Models of increasing complexity. Each must beat the simpler one to earn a place:

| Tier | Model | Why |
|---|---|---|
| Baseline | Naive (next month = this month) and seasonal-naive | anything worse than these is useless |
| Statistical | SARIMA (or ETS) per series, on log real price | standard, explainable |
| Machine learning | **One global LightGBM** trained across all series | learns patterns shared across markets; handles short series |

LightGBM inputs: price lags (1, 2, 3, 6, 12 months), rolling averages, month of year, market and food type (categorical), price gap to the regional median, exchange-rate change, rainfall anomaly over the last 3 and 6 months (from NASA POWER), petrol price where present, and lags of the current ALPS level.

Output: a point forecast plus a **prediction interval** (quantile regression at 10/50/90%). The forecast goes back through the fitted trend to give a **projected ALPS level**. If the 90th percentile crosses Alert, the dashboard shows "risk of Alert".

### 5.4 Testing it honestly

- **Rolling-origin backtest:** for each month from 2019 to 2026, train only on data before that month and forecast 1–3 months ahead. No look-ahead.
- **Forecast metrics:** MASE (error scaled against seasonal-naive), sMAPE, and prediction-interval coverage (does the 80% interval contain the truth about 80% of the time?).
- **Early-warning metrics** (the ones that matter): for "will this market be in Alert or worse 2 months from now?" → precision, recall, F1, and **average lead time** before the observed Alert.
- **Real events to check against:** the 2016 devaluation spike, 2020 COVID, 2022 global price shock, 2023–24 subsidy removal and devaluation. The system should have flagged these early.
- **Error breakdowns** by market, food and season, plus a list of the cases where it failed, published with the results.

### 5.5a What the backtest found (built 6 Dec 2026)

**As built:** features as listed in §5.3 except rainfall and petrol (not yet downloaded). Added: last year's price move over the same months, the ALPS baseline gap, and same-month median moves of the same food and of all foods. One global LightGBM per horizon, with quantiles 10/50/90. Rolling origin retrains every January from 2019; the holdout trains once on data before Jan 2023. The 80% bands are calibrated by a widening factor learned only from earlier years' errors (1.1×, 1.3× and 1.35× at h = 1, 2, 3).

**Data fixes the backtest forced:** a >4× price move that persists now starts a new series segment (unit or pack changes, e.g. WFP milk powder jumping 25×). An unconfirmed >4× jump is flagged as an outlier. Next to gaps the Hampel filter missed these.

**Results (rolling origin, 439k forecasts):**
- **Price accuracy.** LightGBM's MAE is 5.1 / 7.8 / 10.0% at 1 / 2 / 3 months. Seasonal naive is far worse (0.25–0.49×), so the M4 target "MASE < 1 vs seasonal naive" is met. Against the **naive** forecast (no change) it is only a tie: 0.99 / 1.02 / 1.04. On the 2023+ holdout it beats naive by 2–5%. Real food prices month to month are close to a random walk, which is normal for price data.
- **Early warning is where the model earns its place.** At h = 1/2/3 the median forecast reaches F1 0.88 / 0.81 / 0.76, against 0.84 / 0.77 / 0.72 for persistence. It catches 37–44% of *new* alerts, versus 0–29% for persistence. The risk-of-Alert rule (raw 90th percentile) catches 79–81% of new alerts at precision 0.56–0.69. 92% of new alerts were flagged at least 1 month ahead, with a mean lead of 2.5 months; in the 2022 shock, 87% were flagged 3 months ahead.
- **Interval coverage.** The calibrated bands cover 78–80%; the raw bands covered 69–78%. The frozen holdout reaches only 71–78%, because the 2023–24 shocks were bigger than anything in its training data.
- **Biggest misses** are one-month swings in WFP perishables (bananas, spinach, onions), which no model foresaw.

**Known leak, small:** the ETL's Hampel outlier filter uses a centred window (months t+1 and t+2). That only affects which months are excluded from training and scoring, not any feature value.

### 5.5b Stress tests (`python -m fpw.stress` → `stress.md`)

- **Not significantly better than "no change" on price levels.** The Diebold–Mariano t-statistic is 0.79 / −0.27 / −0.57 at h = 1 / 2 / 3. Both are within 10% of the real price 86% of the time at 1 month ahead.
- **Too jumpy in calm months, slightly better in moving ones.** When prices barely move (71% of months at h = 1), the model's error is 1.1–1.7× that of no change. When they move more than 5%, it is 0.91–0.95×. It leans the right way on 61–63% of big moves, but rarely by enough.
- **Coverage is average, not conditional.** The 80% bands cover 94% of calm months but only 11–25% of shocks above 30%.
- **Robust to damaged inputs.** Losing the FX/CPI data, the last-year data or the ALPS inputs costs at most 3%. A stale model trained only to 2020 loses 1–2%. Under ±5% noise in reported prices it degrades less than no change does.
- **No leak found.** A model trained on shuffled targets scores the same as no change (6.6%).
- **Calm-month fix applied** (`python -m fpw.shrink` → `shrink.md`). The model's forecast change is multiplied by 0.50 / 0.40 / 0.40 at h = 1 / 2 / 3. Each year's factor is fitted only on earlier years. Plain scaling was picked on 2020–22, ahead of a dead-zone threshold and a phase × band-width version.
  - **Untouched 2023+ test:** the fixed forecast is now significantly better than no change at all three horizons (DM t 2.61 / 2.54 / 2.14 rolling, 2.22 / 3.06 / 2.34 frozen holdout; figures after the 7 Dec outlier fixes).
  - **Size of the gain:** small, 0.1–0.3 percentage points of MAE.
  - **Calm months:** the error now matches no change at h = 1 (1.8%), against 2.0% before.
  - **Early warning:** unchanged or slightly better (F1 0.89 / 0.82 / 0.78).
  - **Over 2020–22 at h = 3:** even the fixed model is worse than no change, so the 3-month price forecast is the weakest output.
  - **Headline:** report early warning, not price accuracy.

### 5.5c Dashboard as built, and the data fixes it forced (7 Dec 2026)

**Stack:** Next.js (App Router), with every page prebuilt from `web/data/site.json` and hosted on Vercel (root directory `web`). There are no runtime servers or APIs, and the charts are hand-drawn SVG. Pages: home (headline sentence, level bar, market map, ranked list), market, food index, food, and how it works.

**Design:** adire indigo on chalk, with alert colours leaf / millet gold / saffron / kola red, and one typeface (Atkinson Hyperlegible Next, chosen for cheap screens in sunlight). The signature element is the price stripe: 24 monthly cells, then 3 hatched forecast cells.

**Data fixes found while building it:**
- **Outliers set the level:** months already flagged as outliers no longer set the level or trigger a series split. Previously, a return to normal after WFP's bad sugar batch (about ₦5,000 per 500 g in most markets, Aug–Sep 2026) split the series. That made the outlier month look like the latest price.
- **Forecast start:** forecasts now start from each series' latest non-outlier month.
- **Bad batches:** each food and unit's cross-market median is compared with its median over the surrounding 25 months. A month more than 3× off is a bad batch, and matching prices in every market are flagged. This catches 204 WFP rows: sugar Oct–Nov 2024 and Jul–Sep 2026, milk powder May 2022, and fruit and vegetables in May 2021 and 2016–17.
- **Site display:** the site never shows an outlier month as a price or a level.

**Map:** state outlines come from geoBoundaries NGA ADM1 (CC BY 4.0, from GRID3), simplified by `python -m fpw.geo` to 37 KB (`web/data/nigeria-states.json`).

**Still to do:** an automated monthly refresh (§5.6).

### 5.5 Dashboard (mobile-first)

A static site built from JSON files, so hosting is free and it loads fast on a 3G phone in Maiduguri.

- **Home:** a map of markets coloured by current ALPS (Normal green → Crisis red), plus a strip of counts ("9 markets in Alert, 3 in Crisis").
- **Market page:** price history with the shaded "normal" seasonal band, forecast cone, ALPS history bar, and a one-line plain-English summary.
- **Food page:** one staple across all markets (where is millet cheapest or most stressed?).
- **Method page:** a short explanation of ALPS, data sources with dates, CC BY-IGO credit to WFP, and the honest coverage notes from §3.
- Each page shows "data as of <month>" so stale data is obvious.

### 5.6 Automation (built 7 Dec 2026)

Hosting moved from GitHub Pages to **Vercel** (project `nigeria-food-price-warning`, root directory `web`,
connected to this repo, so every push to `main` deploys).

A **GitHub Actions** job runs weekly (Mondays 06:00 UTC) and on demand: tests → `python -m fpw.refresh`
(download WFP and FEWS NET → ETL → CPI check → alerts → forecasts → site data) → commit `web/data/site.json`
and the reports only if the site data changed → push → Vercel redeploys. A manual "full" run also reruns
the backtest, calm-month fix and stress tests (do this quarterly). The forecast model refits on every run.

The runner has no raw data, so NBS food prices, NBS CPI, HFCP and the Lagos tracker live in
`data/snapshot/` (built once by `python -m fpw.snapshot`) and are read from there when `data/raw/` has no
downloads. `python -m fpw.update` keeps them current each week: it reads NBS microdata catalogs 154 (CPI)
and 162 (food prices) and the Lagos media library, folds in any release not yet in
`data/snapshot/sources.json`, and checks new prices against stored ones (a 3x jump is rejected as a
misread). A new CPI table replaces the stored values from Jan 2023 on, after checking earlier months
agree within 2% (a bigger gap means NBS rebased, which needs a person). Tested by rolling back the
newest release of each source and confirming the update rebuilt the snapshots exactly.

Each source fails softly (a warning, then the stored data). CPI is projected at most 2 months past its
latest release; if WFP/FEWS run further ahead, the job stops rather than publish prices it can't
adjust for inflation. HFCP needs a World Bank login, so the job only warns when a new version appears.

---

### 5.7 Email alerts (built 7 Dec 2026)

Site moved to **foodalerts.byclaystudio.com** (DNS on Cloudflare, mail on Zoho, untouched). Sign-up at
`/alerts` lets people pick places and foods. Each Monday they get the *new* early warnings for those: foods
at Normal or Stress whose forecast could reach Alert within 3 months, in a month not yet past. Foods already
in Alert aren't emailed: they're on the site, but they aren't about to rise. Emails say plainly that about 1
in 3 warnings doesn't end in an Alert.

Built without a database: Resend stores contacts (properties `markets`, `foods`, `last_sent`), sign-up uses
a signed confirmation link (3 days), unsubscribe links are signed too. Tested end to end against a mock
Resend: confirm, filtered send (4 of 7 warnings matched), no repeat send, one-click unsubscribe,
tampered link refused.

## 6. Tech stack

- **Python 3.12:** pandas, numpy, statsmodels (OLS, ADF, SARIMA), lightgbm, scikit-learn, requests, pyarrow
- **Storage:** Parquet files in the repo (`data/processed/`). The data is about 11 MB, so no database is needed.
- **Analysis:** Jupyter notebooks for exploration; all production logic lives in `src/` with tests
- **Dashboard:** plain HTML/CSS/JS + a lightweight chart library + Leaflet with OpenStreetMap tiles (same style as soil-crop-matcher)
- **Quality:** pytest, ruff, a schema check on the incoming CSV (fail loudly if WFP renames a column)

## 7. Repository layout

```
food-price-warning/
├── PLAN.md                 ← this file
├── README.md               ← what it is, how to run, results, limits
├── pyproject.toml
├── data/
│   ├── raw/                ← dated HDX snapshots (git-ignored except latest)
│   ├── external/           ← NASA POWER rainfall, CPI
│   └── processed/          ← series.parquet, alps.parquet, forecasts.parquet
├── notebooks/
│   ├── 01_eda.ipynb        ← coverage, units, gaps, shocks
│   ├── 02_alps.ipynb       ← ALPS validation against known events
│   └── 03_forecast_backtest.ipynb
├── src/fpw/
│   ├── ingest.py           ← HDX + NASA POWER downloaders
│   ├── clean.py            ← unit parsing, series building, outliers
│   ├── deflate.py          ← CPI / FX handling
│   ├── alps.py             ← WFP ALPS + our changes
│   ├── features.py
│   ├── models.py           ← baselines, SARIMA, LightGBM
│   ├── backtest.py
│   └── export.py           ← JSON for the site
├── tests/
├── site/                   ← static dashboard (GitHub Pages)
└── .github/workflows/monthly.yml
```

## 8. Milestones

| # | Milestone | Done when |
|---|---|---|
| M1 | Ingest + clean | `series.parquet` built; units harmonised; tests pass; EDA notebook shows coverage |
| M2 | ALPS | ALPS for every eligible series; matches WFP's formula; flags the 2016 and 2023–24 spikes in a sanity check |
| M2b | National link (§3b) | H3 national/local split on WFP data; H2 prices → Cadre Harmonisé panel; H1 pre-2023 transmission; written up in `04_national_link.ipynb` |
| M3 | Baselines + backtest harness | rolling-origin backtest runs end to end with naive/seasonal-naive |
| M4 | SARIMA + LightGBM | beats seasonal-naive (MASE < 1) at 1–3 month horizons; early-warning F1 reported |
| M5 | Dashboard | map, market and food pages working on a phone, fed by the JSON export |
| M6 | Automation + README | monthly GitHub Action publishes the site; README has results, limits and credits |

## 9. Risks and how we handle them

| Risk | Mitigation |
|---|---|
| WFP coverage shrinks further (only 14 markets in Nov 2026) | v1 is honest about its region; v2 adds World Bank/NBS sources; the dashboard shows coverage per month |
| Inflation and devaluation break the ALPS trend | log real prices + break dummies + ADF check (§5.2); "trend unreliable" badge |
| Very short or patchy series | 36-month minimum; one global model across all series; never forecast below the completeness threshold |
| Raising false alarms has real costs | report precision as well as recall; show prediction intervals; say "risk of", not "will" |
| HDX file format changes | schema check fails the job loudly instead of publishing junk |
| Licence | CC BY-IGO: credit WFP/HDX on every page and in the README |

## 10. Decisions needed before building

1. **Region for v1** (revised after §3a): **nationwide at state level with NBS + FEWS NET hubs + WFP NE depth** — **recommended**. Needs the user to create a free NBS account and download the monthly ZIPs; Claude can't create accounts. Fallback if NBS isn't available: the 9–15 open states (no North-Central).
2. **Deflator:** NBS CPI (most correct; needs the rebased series joined) vs. USD prices (simplest; data already has it). **Recommended:** try both in M2 and keep the one that backtests best.
3. **Dashboard:** static site on GitHub Pages — **recommended**, mobile-first, free, matches soil-crop-matcher — vs. a Streamlit app (faster to build, heavier on phones, needs a server).
4. **National link (§3b):** include H1–H3 as a core part of v1 — **recommended**, it's the most original part and H2/H3 need no new data — or leave them for v2.
5. **Repo:** inside `data-science-portfolio` (one repo, many projects) or its own GitHub repo (cleaner for GitHub Pages and the monthly Action). **Recommended:** its own repo.
