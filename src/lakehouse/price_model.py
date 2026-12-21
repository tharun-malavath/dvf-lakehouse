"""Price-per-m2 model on silver sales, tested on the latest year only (train on the past, predict the future).

Baseline: the median EUR/m2 of the same commune and property type in the training years, which is
roughly what a property website shows.
Model: LightGBM on surface, rooms, outbuildings, new-build flag, location (rounded lat/lon), month,
and the commune / department price levels from the TRAINING years (target encoding, no test data used).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb
import lightgbm as lgb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
FEATS = ["is_house", "surface_m2", "rooms", "n_outbuildings", "is_new_build", "lon_approx", "lat_approx", "month",
         "commune_median_m2", "commune_sales", "dep_median_m2"]


def load(db: Path) -> pd.DataFrame:
    con = duckdb.connect(str(db))
    df = con.execute("""select code_commune, code_departement, property_type, surface_m2, rooms, n_outbuildings,
                               is_new_build, lon_approx, lat_approx, price_per_m2, date_mutation
                        from silver.dvf_sales""").df()
    con.close()
    df["date_mutation"] = pd.to_datetime(df["date_mutation"])
    df["year"] = df.date_mutation.dt.year
    df["month"] = df.date_mutation.dt.month
    df["is_house"] = (df.property_type == "Maison").astype(int)
    df["is_new_build"] = df["is_new_build"].astype(int)
    return df


def encode(train: pd.DataFrame, other: pd.DataFrame) -> pd.DataFrame:
    """Attach price levels learned from the training years only."""
    com = train.groupby(["code_commune", "is_house"]).price_per_m2.agg(commune_median_m2="median", commune_sales="size")
    dep = train.groupby(["code_departement", "is_house"]).price_per_m2.median().rename("dep_median_m2")
    out = other.join(com, on=["code_commune", "is_house"]).join(dep, on=["code_departement", "is_house"])
    out["commune_sales"] = out["commune_sales"].fillna(0)
    return out


def run(db: Path, out: Path | None = None) -> dict:
    df = load(db)
    test_year = int(df.year.max())
    tr, te = df[df.year < test_year], df[df.year == test_year]
    # Target encoding for the training rows uses out-of-fold medians, so the model can't memorise its own target
    folds = np.random.default_rng(0).integers(0, 5, len(tr))
    tr_enc = pd.concat([encode(tr[folds != k], tr[folds == k]) for k in range(5)]).loc[tr.index]
    te_enc = encode(tr, te)
    model = lgb.LGBMRegressor(n_estimators=600, learning_rate=0.05, num_leaves=127, min_child_samples=50,
                              subsample=0.8, subsample_freq=1, colsample_bytree=0.8, verbose=-1, n_jobs=2, random_state=0)
    model.fit(tr_enc[FEATS], np.log(tr_enc.price_per_m2))
    pred = np.exp(model.predict(te_enc[FEATS]))
    base = te_enc["commune_median_m2"].fillna(te_enc["dep_median_m2"]).fillna(tr.price_per_m2.median()).to_numpy()
    y = te.price_per_m2.to_numpy()
    ape = lambda p: np.abs(p - y) / y   # noqa: E731
    imp = pd.Series(model.booster_.feature_importance("gain"), index=FEATS)
    report = {"train_years": sorted(int(v) for v in tr.year.unique()), "test_year": test_year,
              "train_sales": int(len(tr)), "test_sales": int(len(te)),
              "model": {"median_ape_pct": float(np.median(ape(pred)) * 100), "mean_ape_pct": float(np.mean(ape(pred)) * 100),
                        "mae_eur_m2": float(np.mean(np.abs(pred - y))), "within_10pct": float(np.mean(ape(pred) <= 0.10))},
              "baseline_commune_median": {"median_ape_pct": float(np.median(ape(base)) * 100), "mean_ape_pct": float(np.mean(ape(base)) * 100),
                                          "mae_eur_m2": float(np.mean(np.abs(base - y))), "within_10pct": float(np.mean(ape(base) <= 0.10))},
              "feature_gain_share": (imp / imp.sum()).round(3).sort_values(ascending=False).to_dict(),
              "note": "Trained only on earlier years and evaluated on the latest year, so the model must also cope with market movement."}
    if out:
        out.mkdir(parents=True, exist_ok=True)
        (out / "price_model.json").write_text(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "data" / "lakehouse.duckdb"))
    r = run(Path(ap.parse_args().db), ROOT / "reports")
    print(json.dumps({k: r[k] for k in ("test_year", "train_sales", "test_sales", "model", "baseline_commune_median")}, indent=2))
