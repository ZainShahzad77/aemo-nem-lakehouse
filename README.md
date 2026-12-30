# AEMO NEM electricity market lakehouse

An end-to-end data engineering project on **Azure Databricks**. It collects
5-minute electricity prices and demand for Australia's National Electricity
Market (NEM), cleans and summarises them in a medallion lakehouse, and serves
them through a dashboard and a **Databricks Genie agent** that answers questions
in plain English.

The data is real and public. The market operator, AEMO, publishes it on
[nemweb](https://nemweb.com.au/Reports/Current/).

![Average price by hour of day for each NEM region](docs/images/price-by-hour.png)

*Average price by hour of day, 24–29 December 2026, from the project dashboard.*

## How it works

```mermaid
flowchart LR
    A[AEMO nemweb<br/>5-minute zip files] -->|Python downloader| B[Landing volume<br/>CSV files]
    B -->|Auto Loader| C[Bronze<br/>raw lines]
    C -->|SQL| D[Silver<br/>dispatch_price<br/>region_demand]
    D -->|SQL| E[Gold<br/>daily_region_summary]
    D --> F[Dashboard and<br/>Genie agent]
    E --> F
```

| Layer | What it holds | How it loads |
|-------|---------------|--------------|
| Landing | CSV files exactly as AEMO published them | Only files not already there |
| Bronze | One row per line of each file, plus source file and load time | Incremental, with Auto Loader |
| Silver | Typed price and demand tables, one row per region per 5 minutes | Rebuilt in full each run |
| Gold | Daily average, minimum and maximum price, average and peak demand, by region | Rebuilt in full each run |

A Databricks job, `aemo_daily_pipeline`, runs download → bronze → silver → gold
in order (notebooks 01, 02, 04 and 05). Files are stored in Azure Data Lake
Storage Gen2. Unity Catalog governs access and reaches the storage through a
managed identity, so there are no storage keys in the code.

**Stack:** Azure Databricks, ADLS Gen2, Unity Catalog, Delta Lake, Auto Loader,
PySpark, SQL, Python, Databricks Jobs, AI/BI dashboards, Genie, GitHub Actions

## What the data shows

This is a **six-day sample, 24–29 December 2026**. It covers a holiday week, so
it shows what the pipeline can answer, not how the market behaves all year.
Prices are in $/MWh. Hours are in AEMO market time (UTC+10, no daylight saving).

- **Daytime prices went below zero.** South Australia averaged below $0 in every
  hour from 9 am to 4 pm. Victoria and Tasmania also dipped below zero in some
  daytime hours. This is the "duck curve" shape associated with high solar output.
- **Queensland had the sharpest evening peak.** Its most expensive hour was
  6–7 pm, averaging $136.91, compared with about $20 at 7–8 am.
- **Christmas Day was the cheapest day in every region.** Victoria averaged
  -$22.81 for the whole day. Tasmania had the day's lowest single 5-minute price,
  -$179.40.

Average daily price by region:

| Date | NSW | QLD | SA | TAS | VIC |
|------|----:|----:|---:|----:|----:|
| 24 Dec | 64.88 | 65.22 | 20.78 | -8.66 | -12.13 |
| 25 Dec | 45.35 | 33.49 | 3.63 | -20.18 | -22.81 |
| 26 Dec | 48.24 | 44.00 | 29.22 | 22.59 | 15.05 |
| 27 Dec | 64.81 | 57.65 | 59.58 | 57.28 | 59.36 |
| 28 Dec | 98.71 | 101.56 | 77.99 | 82.05 | 89.94 |
| 29 Dec | 99.73 | 137.83 | 19.67 | 49.97 | 35.38 |

![Peak demand by region and day](docs/images/peak-demand.png)

*Peak demand by region. 30 December was still in progress when this was captured,
so its last point is not a full day.*

## Problems worth solving

**One file, several tables.** Each AEMO CSV holds several tables with different
columns, so a normal CSV reader fails. Bronze stores every line as raw text, and
silver picks out the price and demand rows. If the parsing logic changes, silver
can be rebuilt without downloading anything again.

**Missing hours gave wrong averages.** The live feed keeps only about two days of
files, so days that were only partly collected had misleading averages. NSW on
27 December showed about $107 when the full-day figure is $64.81. Notebook 06
filled the gaps on 24, 26 and 27 December with 512 files from AEMO's archive, and
the corrected averages were checked against the source files. Gold keeps an
`intervals` count, so a full day (288 intervals) is easy to tell from a partial one.

**"Lowest price" had two right answers.** The Genie agent was tested with
questions whose answers were already known. Asked which region had the lowest
price on Christmas Day, it first answered Victoria, which had the lowest *daily
average*. Tasmania had the lowest *single 5-minute price*. Adding a definition to
the agent's written instructions fixed this. On retest it answered Tasmania at
-$179.40 and gave the daily average alongside.

## Repo guide

| Path | What it does |
|------|--------------|
| `notebooks/00_setup_unity_catalog.sql` | Creates the catalog, schemas and volumes |
| `notebooks/01_download_to_landing.py` | Downloads new AEMO files |
| `notebooks/02_bronze_autoloader.py` | Loads new files into bronze |
| `notebooks/03_explore_bronze.sql` | Checks row counts and file completeness |
| `notebooks/04_silver_price.ipynb` | Builds the silver price and demand tables |
| `notebooks/05_gold_daily_summary.ipynb` | Builds the gold daily summary |
| `notebooks/06_backfill_archive.ipynb` | Fills gaps from AEMO's archive |
| `src/aemo_lakehouse/` | Python downloader and AEMO file parser |
| `scripts/download_local.py` | Runs the downloader on a laptop |
| `tests/` | Unit tests, run by GitHub Actions on every pull request |
| `docs/week1-guide.md` | Azure and Databricks setup steps |

The job, dashboard and Genie agent were set up in the Databricks workspace, so
their definitions are not in this repo yet.

## Run the tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Next steps

- Run the job on a daily schedule
- Add automated data quality checks, such as flagging days without 288 intervals
- Load silver and gold incrementally as the data grows
- Define the job in code with Databricks Asset Bundles

## Data source

AEMO, [DispatchIS reports](https://nemweb.com.au/Reports/Current/DispatchIS_Reports/).
Check AEMO's copyright terms before redistributing the data. This repo includes
only a small sample file for the tests.
