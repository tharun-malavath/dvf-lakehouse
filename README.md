# French Property Sales Lakehouse (DVF): DuckDB + dbt

Every property sale in France is recorded by the tax administration and published as open data (*Demandes de valeurs foncières*, DVF). The raw files are messy:
- one sale is spread over several rows (flat, parking space, land), with the price repeated on each;
- exchanges and expropriations are mixed in with sales;
- some sales list the same flat twice;
- every update re-delivers five years of history with corrections.

This project turns **three years of national data, 11 million raw rows**, into clean, tested, privacy-safe tables in a bronze → silver → gold lakehouse, and reloads them correctly when files change.

![apartment price index](reports/apartment_price_index.png)

```mermaid
flowchart LR
  L[landing/YEAR/full.csv.gz<br/>national geo-DVF files] -->|ingest.py: SHA-256 idempotent,<br/>all text, explicit CSV dialect, run log| B[(bronze.dvf_raw<br/>11.0M rows)]
  B --> S1[stg_dvf__rows<br/>typed, address hashed,<br/>coords rounded]
  S1 --> M[silver.dvf_mutations<br/>incremental, 1 row per sale,<br/>dwellings de-duplicated, contract]
  M --> V[silver.dvf_sales<br/>2.30M valid sales]
  M --> Q[silver.dvf_quarantine<br/>1.61M, each with a reason]
  M --> QF[gold_quality_by_file]
  V --> G1[gold_market_monthly<br/>commune x month, groups < 5 hidden]
  V --> G2[gold_department_yearly<br/>median and year-on-year change]
  V --> P[price model<br/>train 2023-24, test 2025]
```

## Results on the real data (2023, 2024 and 2025, all of France)

### The pipeline

| Run | What happened | Time |
|---|---|---|
| 1 | Loaded 2023 and 2024: 7.3M raw rows → 1.50M valid sales | 34 s |
| 2 | 2025 arrived: loaded 1 new file (3.7M rows), skipped the 2 it already had, merged into silver | 23 s |
| 3 | Nothing new: all 3 files skipped by hash | 4 s |

Every run built 7 dbt models and passed all **11 data tests**: uniqueness, contracts, accepted values, price range, 5-character commune codes, and no addresses outside staging.

### What happens to 3.9 million recorded transactions
![quality funnel](reports/quality_funnel.png)

| Outcome | Mutations |
|---|---|
| **Valid residential sale** (one flat or house) | **2,296,067** |
| No dwelling (land, parking, commercial premises only) | 1,298,195 |
| Several dwellings in one deed (price can't be split) | 139,776 |
| Price/m² below €500 or above €30,000 | 61,329 |
| Not a sale (exchange, auction, expropriation, building land) | 60,641 |
| Dwelling sold together with commercial premises | 46,102 |
| Surface or price missing / unusable | 2,767 |

Nothing is dropped silently. Each rejected sale stays in `silver.dvf_quarantine` with its reason, and `gold_quality_by_file` scores every delivered file: 58% valid in 2023 and 2024, 61% in 2025.

### Two real-data traps this pipeline handles
1. **The same flat listed twice.** A sale touching two parcels can repeat the dwelling on two rows. Counting rows, **219,285 good sales (9.5% of all valid sales)** would have been rejected as "multiple dwellings", or had their surface doubled. Dwellings are de-duplicated on type, surface, rooms and lot before counting.
2. **CSV auto-detection that fails at row 513,264.** DuckDB guesses the CSV format from the first rows. In the 2025 file, the first street name with a comma in quotes only appears on line 513,264, so the guess is "no quotes" and the load crashes halfway. The dialect is now stated explicitly.

### The market, from the gold tables

| Median price per m² (France) | 2023 | 2024 | 2025 |
|---|---|---|---|
| Apartments | €3,438 | €3,318 | €3,361 |
| Houses | €2,230 | €2,163 | €2,208 |

| Apartments | 2024 vs 2023 | 2025 vs 2024 |
|---|---|---|
| Paris | −5.7% (€10,176 → €9,594) | +1.3% (€9,714) |
| Rhône (Lyon) | −7.3% | −0.2% |
| Gironde (Bordeaux) | −5.2% | −1.3% |
| Alpes-Maritimes (Nice) | +1.5% | +2.2% |

### Price model (trained on 2023–24, tested on all 798,133 sales of 2025)

| | Median error | Mean error | Within 10% |
|---|---|---|---|
| Commune × type median (what a listing site shows) | 19.7% | 30.9% | 27.5% |
| LightGBM (size, rooms, new build, location, price levels from training years only) | **17.8%** | **27.2%** | **29.7%** |

**An honest reading:** the model helps, but not hugely. DVF has no information on a property's condition, floor, view or energy rating, and those drive much of the price. A ~18% median error is roughly the floor you can reach with this data alone.

## Governance
- **Personal data:** DVF is public, but its reuse terms forbid making it searchable by search engines and re-identifying people.
  - Street addresses never leave the staging view: they become a salted SHA-256 key.
  - Coordinates are rounded to about 100 m.
  - Gold tables hide any commune × month group with fewer than 5 sales. That leaves 97,168 rows, the smallest with 5 sales.
- **Contracts:** column names and types of the silver table are enforced by dbt, and the build fails on any schema change.
- **Lineage and observability:** `ops.ingestion_log` records every file (path, hash, rows, run) and `ops.pipeline_runs` every run. Lineage edges come from the dbt manifest.

## Run it
```bash
pip install -r requirements.txt
python scripts/get_dvf.py 2023 2024 2025   # ~300 MB from data.gouv.fr
make run       # ingest + dbt build + tests (~1 min for 11M rows)
make model     # price model (~1 min)
make report    # charts and reports/summary.json
make test      # 10 end-to-end tests on simulated files (idempotency, increments, corrections, governance, dedup)
make demo      # same pipeline on simulated files, no download
make docs      # dbt docs with the lineage graph at http://localhost:8080
```

## Structure
```
src/lakehouse/
  ingest.py        bronze: idempotent by file hash, all-text, explicit CSV dialect, schema check, ingestion log
  run.py           ingest -> dbt build -> run log -> lineage (non-zero exit code on failure, for schedulers)
  price_model.py   EUR/m2 model, time-based test, out-of-fold target encoding
  report.py        charts + summary.json from gold/silver
  simulate.py      geo-DVF-shaped files with the same defects, for tests and CI
dbt/models/        staging (typing + privacy) -> silver (incremental, contract, quarantine) -> gold
dbt/tests/         5-character commune codes, no addresses in silver/gold
scripts/get_dvf.py national files from data.gouv.fr
```

## Moving it to Databricks
- **Storage:** DuckDB tables become Delta tables.
- **Ingestion:** `ingest.py` becomes Auto Loader.
- **Transformations:** the dbt project runs with `dbt-databricks`, with `merge` replacing `delete+insert`.
- **Governance:** address masking moves to Unity Catalog column masks.
- **Orchestration:** `run.py` becomes a Databricks Job.

## Limitations
- **Data coverage:** DVF excludes Alsace-Moselle and Mayotte, which use a different land registry.
- **Scheduling:** there's no automatic schedule yet. A monthly cron or Airflow job calling `make run` would pick up each April and October update.
- **Price limits:** the €500–30,000/m² bounds are fixed. A per-department range (for example, percentiles) would quarantine fewer genuine luxury sales in Paris.
