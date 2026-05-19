from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd
import requests

DATA_URL = "https://data.ny.gov/resource/ebfx-2m7v.json?$limit=50000"
OUTPUT_DIR = Path("outputs")

COLUMN_ALIASES = {
    "datetime": ["date_time", "datetime", "timestamp", "hour_beginning"],
    "facility": ["facility", "bridge_tunnel", "location"],
    "direction": ["direction"],
    "vehicle_class": ["vehicle_class", "vehicleclass"],
    "payment_method": ["payment_method", "paymentmethod", "payment"],
    "crossings": ["crossings", "traffic_volume", "count", "vehicles"],
}


def _find_col(df: pd.DataFrame, logical_name: str) -> Optional[str]:
    for candidate in COLUMN_ALIASES[logical_name]:
        if candidate in df.columns:
            return candidate
    return None


def fetch_data() -> pd.DataFrame:
    response = requests.get(DATA_URL, timeout=60)
    response.raise_for_status()
    rows = response.json()
    if not rows:
        raise ValueError("No rows returned from source endpoint.")
    return pd.DataFrame(rows)


def clean_data(raw: pd.DataFrame) -> pd.DataFrame:
    dt_col = _find_col(raw, "datetime")
    facility_col = _find_col(raw, "facility")
    direction_col = _find_col(raw, "direction")
    vehicle_col = _find_col(raw, "vehicle_class")
    payment_col = _find_col(raw, "payment_method")
    crossings_col = _find_col(raw, "crossings")

    required = {
        "datetime": dt_col,
        "facility": facility_col,
        "direction": direction_col,
        "vehicle_class": vehicle_col,
        "payment_method": payment_col,
        "crossings": crossings_col,
    }

    missing = [k for k, v in required.items() if v is None]
    if missing:
        raise ValueError(f"Missing required columns in source data: {missing}")

    df = raw[[dt_col, facility_col, direction_col, vehicle_col, payment_col, crossings_col]].copy()
    df.columns = ["hour_ts", "facility", "direction", "vehicle_class", "payment_method", "crossings"]

    df["hour_ts"] = pd.to_datetime(df["hour_ts"], errors="coerce", utc=True).dt.floor("h")
    df["crossings"] = pd.to_numeric(df["crossings"], errors="coerce")

    df = df.dropna(subset=["hour_ts", "facility", "direction", "vehicle_class", "payment_method", "crossings"])
    df = df[df["crossings"] >= 0]

    for col in ["facility", "direction", "vehicle_class", "payment_method"]:
        df[col] = df[col].astype(str).str.strip()

    df = df.sort_values("hour_ts").reset_index(drop=True)
    return df


def build_baseline(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["hour_of_week"] = out["hour_ts"].dt.dayofweek * 24 + out["hour_ts"].dt.hour

    keys = ["facility", "direction", "vehicle_class", "payment_method", "hour_of_week"]
    out["expected"] = (
        out.groupby(keys)["crossings"]
        .transform(lambda s: s.shift(1).rolling(4, min_periods=4).mean())
    )

    return out


def detect_anomalies(df: pd.DataFrame) -> pd.DataFrame:
    work = df.dropna(subset=["expected"]).copy()
    if work.empty:
        return work

    work["abs_diff"] = (work["crossings"] - work["expected"]).abs()
    work["deviation_pct"] = (work["crossings"] - work["expected"]) / work["expected"].clip(lower=1)

    is_anomaly = (work["deviation_pct"].abs() > 0.40) & (work["abs_diff"] > 50)
    anom = work[is_anomaly].copy()
    if anom.empty:
        return anom

    group_cols = ["facility", "direction", "vehicle_class", "payment_method"]
    anom = anom.sort_values(group_cols + ["hour_ts"])

    zero_mask = anom["crossings"] == 0
    zero_streak = (
        zero_mask.groupby([anom[c] for c in group_cols])
        .rolling(3, min_periods=3)
        .sum()
        .reset_index(level=list(range(len(group_cols))), drop=True)
    )
    anom["zero_streak_3h"] = zero_streak.fillna(0) >= 3

    hour_facility_moves = (
        anom.groupby(["hour_ts", "facility"]).size().reset_index(name="facility_flag_count")
    )
    multi_facility_hours = hour_facility_moves.groupby("hour_ts")["facility"].nunique() >= 3

    anom = anom.merge(
        multi_facility_hours.rename("multi_facility_shift").reset_index(),
        on="hour_ts",
        how="left",
    )
    anom["multi_facility_shift"] = anom["multi_facility_shift"].fillna(False)

    anom["label"] = "review_needed"
    anom.loc[anom["zero_streak_3h"], "label"] = "possible_equipment_or_data_issue"
    anom.loc[(~anom["zero_streak_3h"]) & (anom["multi_facility_shift"]), "label"] = "possible_real_traffic_change"

    keep = [
        "hour_ts",
        "facility",
        "direction",
        "vehicle_class",
        "payment_method",
        "crossings",
        "expected",
        "abs_diff",
        "deviation_pct",
        "label",
    ]
    return anom[keep].sort_values(["hour_ts", "facility"])


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    raw = fetch_data()
    clean = clean_data(raw)
    scored = build_baseline(clean)
    anomalies = detect_anomalies(scored)

    clean.to_csv(OUTPUT_DIR / "crossings_clean.csv", index=False)
    anomalies.to_csv(OUTPUT_DIR / "anomalies_latest.csv", index=False)

    print(f"Rows fetched: {len(raw):,}")
    print(f"Rows after cleaning: {len(clean):,}")
    print(f"Anomalies found: {len(anomalies):,}")
    print(f"Saved: {OUTPUT_DIR / 'crossings_clean.csv'}")
    print(f"Saved: {OUTPUT_DIR / 'anomalies_latest.csv'}")


if __name__ == "__main__":
    main()
