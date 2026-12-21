export DO_NOT_TRACK=1
export PYTHONPATH=src
.PHONY: install data run model report demo test docs
install:
	pip install -r requirements.txt
data:            ## national geo-DVF files for 2023-2025 (~300 MB)
	python scripts/get_dvf.py 2023 2024 2025
run:             ## ingest new files -> dbt build (models + tests) -> run log
	python -m lakehouse.run
model:           ## price model: train on earlier years, test on the latest
	python -m lakehouse.price_model
report:          ## charts + summary.json for the README
	python -m lakehouse.report
demo:            ## no download needed: simulated files with the same columns and defects
	python -m lakehouse.simulate 2021 2022 2023
	python -m lakehouse.run
	python -m lakehouse.simulate 2024
	python -m lakehouse.run
	python -m lakehouse.price_model
test:
	pytest -q
docs:
	cd dbt && DVF_DB_PATH=../data/lakehouse.duckdb dbt docs generate --profiles-dir . && dbt docs serve --profiles-dir .
