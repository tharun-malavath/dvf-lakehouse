"""Write geo-DVF-shaped files: data/landing/<year>/departements/<dep>.csv.gz

Real data: https://files.data.gouv.fr/geo-dvf/latest/csv/<year>/departements/<dep>.csv.gz
(same columns; download a few departments and drop them in the same folder layout).

The simulator reproduces the things that make DVF hard to clean:
* one sale (id_mutation) = several rows (apartment + parking "Dépendance", land parcels), price repeated on each row
* non-sale mutations (exchanges, expropriations), missing prices, price typos, zero surfaces
* multi-dwelling sales (price can't be split per dwelling), and the same dwelling listed on two rows
* commune codes with a leading zero (Nice = 06088) that break naive CSV parsing
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

# code_commune: (name, dep, apt EUR/m2 2021, house EUR/m2 2021, weight)
COMMUNES = {
    **{f"751{a:02d}": (f"Paris {a}e Arrondissement", "75", p, p * 0.95, 3) for a, p in
       zip(range(1, 21), [13500, 12800, 12500, 12900, 12700, 14800, 14200, 12400, 11300, 10200,
                          10700, 9900, 9300, 10500, 10600, 11800, 10900, 10000, 9500, 9100])},
    **{f"6938{a}": (f"Lyon {a}e Arrondissement", "69", p, p * 0.9, 3) for a, p in
       zip(range(1, 10), [5900, 5800, 5100, 5400, 4700, 6300, 4900, 4200, 4300])},
    "69266": ("Villeurbanne", "69", 4100, 3800, 4), "69259": ("Vénissieux", "69", 2600, 2900, 2),
    **{f"132{a:02d}": (f"Marseille {a}e Arrondissement", "13", p, p * 1.05, 2) for a, p in
       zip(range(1, 17), [2800, 2900, 2500, 3600, 3300, 3900, 4300, 4600, 4000, 3200, 3000, 3300, 2400, 2000, 1900, 2800])},
    "13001": ("Aix-en-Provence", "13", 5300, 5400, 4),
    "33063": ("Bordeaux", "33", 4800, 4600, 8), "33281": ("Mérignac", "33", 3900, 4200, 3),
    "59350": ("Lille", "59", 3700, 3300, 8), "59512": ("Roubaix", "59", 1500, 1600, 3),
    "06088": ("Nice", "06", 5000, 5800, 8), "06029": ("Cannes", "06", 6000, 7500, 3), "06004": ("Antibes", "06", 5200, 6200, 3),
}
TREND = {2021: 1.00, 2022: 1.05, 2023: 1.01, 2024: 0.97}
COLUMNS = ["id_mutation", "date_mutation", "numero_disposition", "nature_mutation", "valeur_fonciere", "adresse_numero",
           "adresse_nom_voie", "code_postal", "code_commune", "nom_commune", "code_departement", "id_parcelle",
           "lot1_numero", "lot1_surface_carrez", "nombre_lots", "code_type_local", "type_local", "surface_reelle_bati",
           "nombre_pieces_principales", "nature_culture", "surface_terrain", "longitude", "latitude"]
STREETS = ["Rue de la République", "Avenue Jean Jaurès", "Boulevard Victor Hugo", "Rue Pasteur", "Rue des Lilas",
           "Avenue de la Gare", "Rue du Moulin", "Place de l'Église", "Rue Gambetta", "Chemin des Vignes"]
CENTER = {"75": (2.35, 48.86), "69": (4.84, 45.76), "13": (5.40, 43.30), "33": (-0.58, 44.84), "59": (3.06, 50.63), "06": (7.26, 43.70)}


def _year(year: int, rng, per_dep: int = 5000) -> pd.DataFrame:
    codes = list(COMMUNES)
    rows = []
    for dep in sorted({v[1] for v in COMMUNES.values()}):
        dep_codes = [c for c in codes if COMMUNES[c][1] == dep]
        w = np.array([COMMUNES[c][4] for c in dep_codes], float)
        for k in range(per_dep):
            code = dep_codes[rng.choice(len(dep_codes), p=w / w.sum())]
            name, _, apt, house, _ = COMMUNES[code]
            mid = f"{year}-{int(dep):02d}{k:06d}" if dep.isdigit() else f"{year}-{dep}{k:06d}"
            day = pd.Timestamp(f"{year}-01-01") + pd.Timedelta(days=int(rng.integers(0, 365)))
            is_house = rng.random() < (0.08 if dep == "75" else 0.35)
            surf = float(np.clip(rng.lognormal(np.log(100 if is_house else 52), 0.4), 9, 400))
            base = (house if is_house else apt) * TREND[year]                       # yearly market trend
            season = 1 + 0.02 * np.sin(2 * np.pi * day.dayofyear / 365)
            size_eff = (surf / 50) ** -0.12                                  # small flats cost more per m2
            lon, lat = CENTER[dep]
            dlon, dlat = rng.normal(0, 0.03), rng.normal(0, 0.02)
            centrality = 1.2 - 0.4 * min(np.hypot(dlon / 0.03, dlat / 0.02) / 2.5, 1.0)   # central = pricier
            ppm2 = base * season * size_eff * centrality * rng.lognormal(0, 0.12)
            price = round(ppm2 * surf, -2)
            nature = "Vente" if rng.random() > 0.04 else rng.choice(["Echange", "Adjudication", "Expropriation"])
            if rng.random() < 0.03:
                nature = "Vente en l'état futur d'achèvement"
            if rng.random() < 0.02:
                price = np.nan
            elif rng.random() < 0.008:
                price = price * rng.choice([100, 0.01])                    # typo in the deed
            common = dict(id_mutation=mid, date_mutation=day.date().isoformat(), numero_disposition=1, nature_mutation=nature,
                          valeur_fonciere=price, adresse_numero=int(rng.integers(1, 200)), adresse_nom_voie=rng.choice(STREETS),
                          code_postal=f"{dep}{rng.integers(0, 999):03d}", code_commune=code, nom_commune=name, code_departement=dep,
                          longitude=round(lon + dlon, 6), latitude=round(lat + dlat, 6))
            parcel = f"{code}000AB{rng.integers(1, 9999):04d}"
            rooms = int(max(1, round(surf / 22 + rng.normal(0, 0.6))))
            if rng.random() < 0.07:                                         # land-only sale
                rows.append({**common, "id_parcelle": parcel, "nature_culture": "terrains a bâtir",
                             "surface_terrain": int(rng.integers(200, 2000))})
                continue
            local = {"code_type_local": 1 if is_house else 2, "type_local": "Maison" if is_house else "Appartement",
                     "surface_reelle_bati": round(surf) if rng.random() > 0.01 else 0, "nombre_pieces_principales": rooms,
                     "lot1_numero": None if is_house else str(int(rng.integers(1, 400))),
                     "lot1_surface_carrez": None if is_house else round(surf * 0.97, 2), "nombre_lots": 0 if is_house else 1}
            rows.append({**common, "id_parcelle": parcel, **local})
            if not is_house and rng.random() < 0.3:                         # parking / cellar in the same sale
                rows.append({**common, "id_parcelle": parcel, "code_type_local": 3, "type_local": "Dépendance", "nombre_lots": 1})
            if is_house:
                rows.append({**common, "id_parcelle": parcel, "nature_culture": "sols", "surface_terrain": int(rng.integers(100, 1500))})
            if rng.random() < 0.05:                                         # same dwelling listed twice (second parcel)
                rows.append({**common, "id_parcelle": parcel[:-4] + "9999", **local})
            elif rng.random() < 0.02:                                       # two dwellings sold together
                rows.append({**common, "id_parcelle": parcel, **local, "surface_reelle_bati": round(surf * 0.8)})
    df = pd.DataFrame(rows)
    for c in COLUMNS:
        if c not in df:
            df[c] = None
    return df[COLUMNS]


def write_landing(root: Path, years=(2021, 2022, 2023, 2024), per_dep: int = 5000, seed: int = 0) -> list[Path]:
    rng = np.random.default_rng(seed)
    paths = []
    for y in years:
        df = _year(y, rng, per_dep)
        for dep, g in df.groupby("code_departement"):
            p = root / str(y) / "departements" / f"{dep}.csv.gz"
            p.parent.mkdir(parents=True, exist_ok=True)
            g.to_csv(p, index=False, compression={"method": "gzip", "mtime": 0})
            paths.append(p)
    return paths


if __name__ == "__main__":
    import sys
    root = Path(__file__).resolve().parents[2] / "data" / "landing"
    years = tuple(int(y) for y in sys.argv[1:]) or (2021, 2022, 2023)
    print(f"wrote {len(write_landing(root, years))} files for {years} to {root}")
