# AEMO NEM electricity market lakehouse

An end-to-end data engineering project on **Azure Databricks**. It ingests
5-minute prices and demand from Australia's National Electricity Market (NEM),
published free by AEMO on [nemweb](https://nemweb.com.au/Reports/Current/), into a
medallion lakehouse governed by **Unity Catalog**, and puts an **AI agent** on top
that answers questions like *"When did SA prices last spike above $1,000/MWh?"*

```
nemweb (5-min zips) ─▶ landing volume ─▶ bronze ─▶ silver ─▶ gold ─▶ dashboard + AI agent
        Python downloader      Auto Loader     Lakeflow pipelines + expectations
```

## Stack

Azure Databricks · Unity Catalog · Delta Lake · Auto Loader · Lakeflow Declarative
Pipelines · Workflows · Databricks Asset Bundles · GitHub Actions · Genie / Mosaic AI

## Repo layout

| Path | What |
|------|------|
| `src/aemo_lakehouse/` | Plain-Python helpers: nemweb downloader, MMS CSV parser |
| `notebooks/00_setup_unity_catalog.sql` | Catalog, schemas (landing/bronze/silver/gold), volumes |
| `notebooks/01_download_to_landing.py` | Pull new AEMO files into the landing volume |
| `notebooks/02_bronze_autoloader.py` | Auto Loader → `aemo.bronze.dispatchis_raw` |
| `notebooks/03_explore_bronze.sql` | Row counts, completeness check, price/demand preview |
| `scripts/download_local.py` | Same downloader for your laptop (e.g. for Databricks Free Edition) |
| `tests/` | `pytest` unit tests with a real AEMO sample file |
| `docs/week1-guide.md` | Step-by-step setup and build guide for week 1 |

## Plan and status

| Week | Deliverable | Status |
|------|-------------|--------|
| 1 | Azure + Databricks + Unity Catalog setup, AEMO download, Auto Loader bronze | 🚧 in progress |
| 2 | Silver (typed, de-duplicated) and first gold tables | ⏳ |
| 3–4 | Lakeflow Declarative Pipelines with expectations, scheduled Workflows; gold: price spikes, regional demand, renewable share | ⏳ |
| 5 | CI/CD with Asset Bundles + GitHub Actions, tests | ⏳ |
| 6 | AI agent over gold tables (Genie or Mosaic AI tool calling) | ⏳ |
| 7 | Dashboard, architecture diagram, demo video | ⏳ |
| 8 | Databricks Data Engineer Associate certification | ⏳ |

## Run the tests locally

```bash
pip install -r requirements-dev.txt
pytest
```

## Data

Source: AEMO, [Current/DispatchIS_Reports](https://nemweb.com.au/Reports/Current/DispatchIS_Reports/).
AEMO data is public. Check AEMO's copyright terms on aemo.com.au before
redistributing it. This repo commits only a small sample file for tests.
