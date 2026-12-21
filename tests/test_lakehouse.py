"""End-to-end tests on a small simulated landing zone: ingestion, dbt models + tests, incremental
loads, corrected re-deliveries, governance rules and the price model."""
import gzip
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from lakehouse.ingest import ingest
from lakehouse.price_model import run as price_model
from lakehouse.run import run
from lakehouse.simulate import write_landing


@pytest.fixture(scope="module")
def lake(tmp_path_factory):
    d = tmp_path_factory.mktemp("lake")
    write_landing(d / "landing", years=(2021, 2022, 2023), per_dep=600, seed=1)
    first = run(d / "lake.duckdb", d / "landing")
    return d, first


def q(db, sql):
    con = duckdb.connect(str(db))
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_first_run_builds_and_all_dbt_tests_pass(lake):
    d, r = lake
    assert r["dbt"]["success"] and not r["dbt"]["tests_failed"]
    assert r["dbt"]["tests_passed"] >= 11
    assert r["silver_sales"] > 0.75 * 0.85 * 600 * 6 * 3      # most sales survive cleaning
    assert ("dvf_mutations", "dvf_sales") in {tuple(e) for e in r["dbt"]["lineage_edges"]}


def test_leading_zero_commune_codes_survive(lake):
    d, _ = lake
    assert q(d / "lake.duckdb", "select count(*) from silver.dvf_sales where code_commune = '06088'")[0][0] > 100


def test_rerun_is_idempotent(lake):
    d, first = lake
    again = run(d / "lake.duckdb", d / "landing")
    assert again["ingest"]["loaded"] == 0 and again["ingest"]["skipped_unchanged"] == 18
    assert again["silver_sales"] == first["silver_sales"] and again["bronze_rows"] == first["bronze_rows"]


def test_new_year_is_added_incrementally(lake):
    d, first = lake
    before = q(d / "lake.duckdb", "select count(*) from silver.dvf_mutations where year(date_mutation) < 2024")[0][0]
    write_landing(d / "landing", years=(2024,), per_dep=600, seed=2)
    r = run(d / "lake.duckdb", d / "landing")
    assert r["ingest"]["loaded"] == 6
    assert q(d / "lake.duckdb", "select count(*) from silver.dvf_mutations where year(date_mutation) < 2024")[0][0] == before
    assert q(d / "lake.duckdb", "select count(*) from silver.dvf_mutations where year(date_mutation) = 2024")[0][0] > 0


def test_corrected_redelivery_updates_silver(lake):
    d, _ = lake
    f = d / "landing" / "2023" / "departements" / "75.csv.gz"
    df = pd.read_csv(f, dtype=str)
    bad = q(d / "lake.duckdb", """select id_mutation from silver.dvf_quarantine
                                  where rejection_reason = 'missing_price' and source_file like '2023%75.csv.gz' limit 1""")[0][0]
    good = q(d / "lake.duckdb", "select id_mutation, price_eur from silver.dvf_sales where source_file like '2023%75.csv.gz' limit 1")[0]
    df.loc[df.id_mutation == bad, "valeur_fonciere"] = "500000"          # the notary fixes a missing price
    df.loc[df.id_mutation == good[0], "valeur_fonciere"] = str(good[1] + 10000)
    with gzip.open(f, "wt") as fh:
        df.to_csv(fh, index=False)
    r = run(d / "lake.duckdb", d / "landing")
    assert r["ingest"]["loaded"] == 1 and r["dbt"]["success"]
    db = d / "lake.duckdb"
    assert q(db, f"select count(*) from silver.dvf_quarantine where id_mutation = '{bad}'")[0][0] == 0
    assert q(db, f"select price_eur from silver.dvf_sales where id_mutation = '{good[0]}'")[0][0] == good[1] + 10000
    assert q(db, "select count(*) - count(distinct id_mutation) from silver.dvf_mutations")[0][0] == 0


def test_governance_no_addresses_and_small_groups_hidden(lake):
    d, _ = lake
    db = d / "lake.duckdb"
    cols = {c[0] for c in q(db, "select column_name from information_schema.columns where table_schema in ('silver','gold')")}
    assert not cols & {"adresse_nom_voie", "adresse_numero", "id_parcelle"}
    assert q(db, "select min(n_sales) from gold.gold_market_monthly")[0][0] >= 5


def test_file_with_wrong_schema_is_rejected_not_loaded(lake, tmp_path):
    d, _ = lake
    bad = tmp_path / "landing" / "bad.csv"
    bad.parent.mkdir()
    bad.write_text("foo,bar\n1,2\n")
    s = ingest(d / "lake.duckdb", bad.parent)
    assert s["rejected"] == 1 and s["loaded"] == 0


def test_price_model_beats_commune_median(lake):
    d, _ = lake
    r = price_model(d / "lake.duckdb")
    assert r["model"]["median_ape_pct"] < r["baseline_commune_median"]["median_ape_pct"]


def test_same_dwelling_listed_twice_is_not_counted_twice(lake):
    """The simulator lists 5% of dwellings on two rows (as real DVF does). They must stay valid sales,
    with the surface counted once; only genuine two-dwelling sales (~2%) are quarantined."""
    d, _ = lake
    db = d / "lake.duckdb"
    dup_rows = q(db, "select count(*) from silver.dvf_sales where property_type = 'Appartement' and n_rows > 1 + n_outbuildings")[0][0]
    multi = q(db, "select count(*) from silver.dvf_quarantine where rejection_reason = 'multiple_dwellings'")[0][0]
    sales = q(db, "select count(*) from silver.dvf_mutations where n_dwellings >= 1")[0][0]
    assert dup_rows > 0
    assert multi / sales < 0.04


def test_report_builds_charts_and_summary(lake, tmp_path):
    from lakehouse.report import main as report
    d, _ = lake
    s = report(d / "lake.duckdb", tmp_path)
    assert s["valid_sales"] > 0 and s["valid_sales_rescued_by_dwelling_dedup"] > 0
    assert (tmp_path / "apartment_price_index.png").exists() and (tmp_path / "quality_funnel.png").exists()
