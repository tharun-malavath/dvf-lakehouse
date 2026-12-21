"""Download the national geo-DVF files (one per year, ~100 MB each) into data/landing/<year>/full.csv.gz.

Source: Etalab "Demandes de valeurs foncières géolocalisées" on data.gouv.fr (Licence Ouverte 2.0),
derived from the DGFiP's DVF. Updated every April and October; each update re-delivers the
previous years with corrections, which the pipeline handles as re-deliveries.

    python scripts/get_dvf.py 2023 2024 2025
"""
import sys
import urllib.request
from pathlib import Path

BASE = "https://files.data.gouv.fr/geo-dvf/latest/csv/{year}/full.csv.gz"
LANDING = Path(__file__).resolve().parents[1] / "data" / "landing"


def main(years):
    for y in years:
        dst = LANDING / str(y) / "full.csv.gz"
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            print("already there:", dst)
            continue
        print("downloading", BASE.format(year=y))
        urllib.request.urlretrieve(BASE.format(year=y), dst)
    print("done; now run: python -m lakehouse.run")


if __name__ == "__main__":
    main(sys.argv[1:] or ["2023", "2024", "2025"])
