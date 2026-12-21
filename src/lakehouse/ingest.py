"""Bronze ingestion: landing files -> bronze.dvf_raw (append-only, all columns as text) in DuckDB.

* Idempotent: a file whose SHA-256 was already ingested is skipped.
* Corrections: if a file with the same path arrives with a NEW hash (re-delivery), its rows are appended
  with a later _ingested_at; silver keeps the latest version of each mutation.
* Everything is read as VARCHAR: codes like 06088 keep their leading zero; typing happens in dbt staging.
* The CSV dialect is stated explicitly. DuckDB's auto-detection samples the start of a file, and in the
  real 2025 file the first quoted street name ("RTE D'AIGRE , LES CHATELETS") only appears on line 513,264,
  so auto-detection guesses "no quotes" and the load fails halfway.
* Every run is recorded in ops.ingestion_log (lineage: which file, which hash, how many rows, which run).
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from pathlib import Path

import duckdb

REQUIRED = {"id_mutation", "date_mutation", "nature_mutation", "valeur_fonciere", "code_commune", "type_local",
            "surface_reelle_bati", "nombre_pieces_principales", "code_departement"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


CSV = "all_varchar=true, header=true, delim=',', quote='\"', escape='\"'"


def init(con: duckdb.DuckDBPyConnection):
    con.execute("SET enable_progress_bar = false")
    con.execute("CREATE SCHEMA IF NOT EXISTS bronze; CREATE SCHEMA IF NOT EXISTS ops;")
    con.execute("""CREATE TABLE IF NOT EXISTS ops.ingestion_log(run_id VARCHAR, source_file VARCHAR, file_hash VARCHAR,
                   rows BIGINT, status VARCHAR, ingested_at TIMESTAMP)""")


def ingest(db_path: Path, landing: Path, run_id: str | None = None) -> dict:
    run_id = run_id or uuid.uuid4().hex[:12]
    con = duckdb.connect(str(db_path))
    init(con)
    seen = {r[0] for r in con.execute("SELECT file_hash FROM ops.ingestion_log WHERE status = 'loaded'").fetchall()}
    stats = {"run_id": run_id, "loaded": 0, "skipped_unchanged": 0, "rejected": 0, "rows": 0}
    for f in sorted(landing.rglob("*.csv*")):
        h = sha256(f)
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        rel = str(f.relative_to(landing))
        if h in seen:
            stats["skipped_unchanged"] += 1
            continue
        cols = {c[0] for c in con.execute(f"DESCRIBE SELECT * FROM read_csv('{f}', {CSV})").fetchall()}
        if REQUIRED - cols:
            con.execute("INSERT INTO ops.ingestion_log VALUES (?,?,?,?,?,?)", [run_id, rel, h, 0, f"rejected: missing {sorted(REQUIRED - cols)}", now])
            stats["rejected"] += 1
            continue
        tbl_exists = con.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema='bronze' AND table_name='dvf_raw'").fetchone()[0]
        select = f"""SELECT *, '{rel}' AS _source_file, '{h}' AS _file_hash, '{run_id}' AS _run_id,
                     TIMESTAMP '{now:%Y-%m-%d %H:%M:%S.%f}' AS _ingested_at
                     FROM read_csv('{f}', {CSV})"""
        if tbl_exists:
            con.execute(f"INSERT INTO bronze.dvf_raw BY NAME {select}")
        else:
            con.execute(f"CREATE TABLE bronze.dvf_raw AS {select}")
        n = con.execute("SELECT count(*) FROM bronze.dvf_raw WHERE _file_hash = ?", [h]).fetchone()[0]
        con.execute("INSERT INTO ops.ingestion_log VALUES (?,?,?,?,?,?)", [run_id, rel, h, n, "loaded", now])
        stats["loaded"] += 1
        stats["rows"] += n
    con.close()
    return stats
