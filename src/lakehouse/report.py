"""Charts and a summary for the README, read straight from the gold and silver tables.

python -m lakehouse.report
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CITIES = {"75": "Paris", "69": "Rhône (Lyon)", "13": "Bouches-du-Rhône (Marseille)", "06": "Alpes-Maritimes (Nice)",
          "31": "Haute-Garonne (Toulouse)", "33": "Gironde (Bordeaux)", "44": "Loire-Atlantique (Nantes)", "59": "Nord (Lille)"}
COLORS = ["#2a6fdb", "#e0703a", "#3aa76d", "#8a5cc2", "#c9a227", "#d94f70", "#4bb3c4", "#777777"]


def main(db: Path, out: Path) -> dict:
    con = duckdb.connect(str(db))
    con.execute("SET enable_progress_bar = false")
    q = lambda s: con.execute(s).fetchall()  # noqa: E731
    years = [r[0] for r in q("select distinct year from gold.gold_department_yearly order by 1")]
    trend = q(f"""select code_departement, year, median_price_m2 from gold.gold_department_yearly
                  where property_type = 'Appartement' and code_departement in ({','.join(repr(c) for c in CITIES)})""")
    fig, ax = plt.subplots(figsize=(7.8, 4.2))
    for i, (dep, name) in enumerate(CITIES.items()):
        pts = sorted((y, v) for d, y, v in trend if d == dep)
        if pts:
            base = pts[0][1]
            ax.plot([p[0] for p in pts], [100 * p[1] / base for p in pts], marker="o", color=COLORS[i], label=name)
    ax.axhline(100, color="#bbbbbb", lw=0.8)
    ax.set_xticks(years)
    ax.set_ylabel(f"median EUR/m2, {years[0]} = 100")
    ax.set_title("Apartment prices: most big markets fell in 2024, and only some recovered in 2025", fontsize=10)
    ax.legend(frameon=False, fontsize=7, ncol=2)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out / "apartment_price_index.png", dpi=140)
    plt.close(fig)

    reasons = q("""select coalesce(rejection_reason, 'valid residential sale'), count(*) from silver.dvf_mutations
                   group by 1 order by 2""")
    fig, ax = plt.subplots(figsize=(7.8, 3.6))
    labels = [r[0].replace("_", " ") for r in reasons]
    vals = [r[1] / 1e3 for r in reasons]
    ax.barh(labels, vals, color=["#2a6fdb" if lab == "valid residential sale" else "#c9c9c9" for lab in labels])
    for i, v in enumerate(vals):
        ax.text(v + 15, i, f"{v:,.0f}k", va="center", fontsize=8)
    ax.set_xlabel("mutations (thousands)")
    ax.set_title("Where 3.9M recorded property mutations end up (nothing is silently dropped)", fontsize=10)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out / "quality_funnel.png", dpi=140)
    plt.close(fig)

    summary = {
        "bronze_rows": q("select count(*) from bronze.dvf_raw")[0][0],
        "mutations": q("select count(*) from silver.dvf_mutations")[0][0],
        "valid_sales": q("select count(*) from silver.dvf_sales")[0][0],
        "rejections": {r[0]: r[1] for r in reasons},
        "valid_sales_rescued_by_dwelling_dedup": q("""
            select count(*) from (select id_mutation from staging.stg_dvf__rows
                                  where type_local in ('Appartement', 'Maison') group by 1 having count(*) > 1) m
            join silver.dvf_sales s using (id_mutation)""")[0][0],
        "gold_market_monthly_rows": q("select count(*) from gold.gold_market_monthly")[0][0],
        "department_yearly_apartments": [dict(zip(["dep", "year", "n_sales", "median_m2", "yoy_pct"], r)) for r in q(f"""
            select code_departement, year, n_sales, median_price_m2, yoy_change_pct from gold.gold_department_yearly
            where property_type = 'Appartement' and code_departement in ({','.join(repr(c) for c in CITIES)}) order by 1, 2""")],
        "france_median_m2": [dict(zip(["type", "year", "sales", "median_m2"], r)) for r in q("""
            select property_type, year(date_mutation), count(*), round(median(price_per_m2)) from silver.dvf_sales
            group by all order by 1, 2""")],
        "runs": [dict(zip(["run_id", "seconds", "files_loaded", "files_skipped", "bronze_rows", "silver_sales", "tests_passed",
                           "tests_failed", "success"], r)) for r in q("""
            select run_id, seconds, files_loaded, files_skipped, bronze_rows, silver_sales, tests_passed, tests_failed, success
            from ops.pipeline_runs order by finished_at""")],
    }
    con.close()
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "data" / "lakehouse.duckdb"))
    s = main(Path(ap.parse_args().db), ROOT / "reports")
    print(json.dumps({k: s[k] for k in ("bronze_rows", "mutations", "valid_sales", "valid_sales_rescued_by_dwelling_dedup")}, indent=2))
