"""
real_lap_analysis.py

Analysis helpers built around what a real MoTeC i2 Pro lap export actually
contains: 16-point IR tire temperature arrays per corner, GPS trace,
G-G accelerations, shock travel, and load cells. Written against a real
Spartan Racing SR16 export -- including handling the reality that not
every channel is trustworthy (a sensor can be dead for a whole session).
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

CORNERS = ["FL", "FR", "RL", "RR"]


def tire_array_columns(channels: list[str], corner: str) -> list[str]:
    prefix = f"Tire Temp {corner} "
    return sorted([c for c in channels if c.startswith(prefix)],
                  key=lambda c: int(c.rsplit(" ", 1)[-1]))


@dataclass
class TireSensorHealth:
    corner: str
    is_live: bool
    mean_c: float | None
    spread_c: float | None  # max point mean - min point mean, i.e. cross-tire gradient


def check_tire_sensor_health(df: pd.DataFrame, channels: list[str],
                               dead_threshold_c: float = 1.0) -> dict[str, TireSensorHealth]:
    """Flags a corner's IR array as dead if every point reads ~0 (a
    disconnected sensor reads 0, not NaN, so a naive mean would silently
    understate real tire temps instead of surfacing the fault)."""
    health = {}
    for corner in CORNERS:
        cols = tire_array_columns(channels, corner)
        cols = [c for c in cols if c in df.columns]
        if not cols:
            health[corner] = TireSensorHealth(corner, False, None, None)
            continue
        point_means = df[cols].mean()
        is_live = point_means.max() > dead_threshold_c
        health[corner] = TireSensorHealth(
            corner=corner,
            is_live=is_live,
            mean_c=float(point_means.mean()) if is_live else None,
            spread_c=float(point_means.max() - point_means.min()) if is_live else None,
        )
    return health


def tire_profile_at_distance(df: pd.DataFrame, channels: list[str], corner: str,
                               distance: float, distance_col: str = "Distance") -> pd.DataFrame:
    """Cross-tire temperature profile (inner->outer, 16 points) at the
    sample closest to the given distance -- the classic 'is this tire
    over-worked on one edge' snapshot."""
    cols = tire_array_columns(channels, corner)
    cols = [c for c in cols if c in df.columns]
    idx = (df[distance_col] - distance).abs().idxmin()
    row = df.loc[idx, cols]
    return pd.DataFrame({
        "Point": list(range(1, len(cols) + 1)),
        "Temp_C": row.values,
    })


def corner_avg_temp_series(df: pd.DataFrame, channels: list[str], corner: str) -> pd.Series:
    cols = tire_array_columns(channels, corner)
    cols = [c for c in cols if c in df.columns]
    return df[cols].mean(axis=1)


def suspension_summary(df: pd.DataFrame) -> pd.DataFrame:
    cols = {"FL": "Shock Position FL", "FR": "Shock Position FR",
            "RL": "Shock Position RL", "RR": "Shock Position RR"}
    rows = []
    for corner, col in cols.items():
        if col in df.columns:
            rows.append({"Corner": corner, "Min_mm": df[col].min(), "Max_mm": df[col].max(),
                          "Travel_mm": df[col].max() - df[col].min(), "Mean_mm": df[col].mean()})
    return pd.DataFrame(rows)


def load_cell_summary(df: pd.DataFrame) -> pd.DataFrame:
    cols = {"FL": "FL Load Cell", "FR": "FR Load Cell",
            "RL": "RL Load Cell", "RR": "RR Load Cell"}
    rows = []
    for corner, col in cols.items():
        if col in df.columns:
            rows.append({"Corner": corner, "Mean_N": df[col].mean(), "Max_N": df[col].max()})
    return pd.DataFrame(rows)


def has_gps_trace(df: pd.DataFrame) -> bool:
    return ("GPS Latitude" in df.columns and "GPS Longitude" in df.columns
            and df["GPS Latitude"].nunique() > 5)
