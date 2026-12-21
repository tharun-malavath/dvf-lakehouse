"""Orchestrate one pipeline run: ingest new landing files -> dbt build (models + tests) -> run log + lineage.

python -m lakehouse.run              # uses data/landing and data/lakehouse.duckdb
Exit code is non-zero if any dbt model or test fails, so a scheduler (cron, Airflow, GitHub Actions)
can alert on it.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from contextlib import chdir
from pathlib import Path

import duckdb

from .ingest import ingest

ROOT = Path(__file__).resolve().parents[2]
DBT_DIR = ROOT / "dbt"


def dbt_build(db_path: Path) -> dict:
    os.environ["DVF_DB_PATH"] = str(db_path.resolve())
    os.environ.setdefault("DO_NOT_TRACK", "1")
    from dbt.cli.main import dbtRunner
    with chdir(DBT_DIR):
        res = dbtRunner().invoke(["build", "--profiles-dir", ".", "--quiet"])
    nodes = [(r.node.resource_type, r.node.name, str(r.status)) for r in (res.result or [])]
    manifest = json.loads((DBT_DIR / "target" / "manifest.json").read_text())
    lineage = sorted({(p.split(".")[-1], n.split(".")[-1]) for n, node in manifest["nodes"].items()
                      if node["resource_type"] == "model" for p in node["depends_on"]["nodes"]})
    return {"success": bool(res.success),
            "models_ok": sum(1 for t, _, s in nodes if t == "model" and s == "success"),
            "tests_passed": sum(1 for t, _, s in nodes if t == "test" and s == "pass"),
            "tests_failed": [n for t, n, s in nodes if t == "test" and s in ("fail", "error")],
            "lineage_edges": lineage}


def run(db_path: Path, landing: Path) -> dict:
    run_id = uuid.uuid4().hex[:12]
    t0 = time.time()
    ing = ingest(db_path, landing, run_id)
    build = dbt_build(db_path)
    con = duckdb.connect(str(db_path))
    counts = dict(con.execute("""select 'silver_sales', count(*) from silver.dvf_sales
                                 union all select 'quarantine', count(*) from silver.dvf_quarantine
                                 union all select 'bronze_rows', count(*) from bronze.dvf_raw""").fetchall())
    con.execute("""create table if not exists ops.pipeline_runs(run_id varchar, finished_at timestamp, seconds double,
                   files_loaded int, files_skipped int, bronze_rows bigint, silver_sales bigint, quarantine bigint,
                   tests_passed int, tests_failed int, success boolean)""")
    con.execute("insert into ops.pipeline_runs values (?, now(), ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [run_id, round(time.time() - t0, 2), ing["loaded"], ing["skipped_unchanged"], counts["bronze_rows"],
                 counts["silver_sales"], counts["quarantine"], build["tests_passed"], len(build["tests_failed"]), build["success"]])
    con.close()
    report = {"run_id": run_id, "ingest": ing, "dbt": build, **counts, "seconds": round(time.time() - t0, 2)}
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / "last_run.json").write_text(json.dumps(report, indent=2))
    return report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "data" / "lakehouse.duckdb"))
    ap.add_argument("--landing", default=str(ROOT / "data" / "landing"))
    a = ap.parse_args(argv)
    r = run(Path(a.db), Path(a.landing))
    print(json.dumps({k: v for k, v in r.items() if k != "dbt"} | {"dbt": {k: v for k, v in r["dbt"].items() if k != "lineage_edges"}}, indent=2))
    sys.exit(0 if r["dbt"]["success"] else 1)


if __name__ == "__main__":
    main()
