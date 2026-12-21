`landing/<year>/full.csv.gz`: national geo-DVF files (`python scripts/get_dvf.py 2023 2024 2025`, about 100 MB each),
or simulated files from `make demo`. `lakehouse.duckdb` is built by the pipeline (about 1 GB for 2023-2025).
None of this is in Git: the files are large, and DVF contains personal data whose reuse terms forbid
making it indexable by search engines.
