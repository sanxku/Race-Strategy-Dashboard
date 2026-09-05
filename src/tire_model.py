"""
tire_model.py

Fits a tire degradation curve per compound from lap data, and produces
fuel-corrected pace so degradation isn't confounded with the car simply
getting lighter over a stint.

Model: lap_time = base_pace + deg_rate * stint_lap ** deg_exp + fuel_coef * fuel_kg + noise

We fit (base_pace, deg_rate, deg_exp) per compound via a simple bounded
least-squares search (kept dependency-light -- no scipy requirement),
after removing the estimated fuel effect.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


DEFAULT_FUEL_COEF_S_PER_KG = 0.035  # seconds of laptime per kg of fuel carried


@dataclass
class CompoundFit:
    compound: str
    base_pace: float
    deg_rate: float
    deg_exp: float
    n_laps: int

    def predicted_laptime(self, stint_lap: int, fuel_kg: float = 0.0,
                            fuel_coef: float = DEFAULT_FUEL_COEF_S_PER_KG) -> float:
        return (self.base_pace
                + self.deg_rate * (stint_lap ** self.deg_exp)
                + fuel_coef * fuel_kg)


def fuel_correct(laps: pd.DataFrame, fuel_coef: float = DEFAULT_FUEL_COEF_S_PER_KG,
                   laptime_col: str = "LapTime_s", fuel_col: str = "Fuel_kg") -> pd.Series:
    """Return lap times with the fuel-weight effect removed, i.e. what the
    lap time would have been at a reference (zero) fuel load."""
    return laps[laptime_col] - fuel_coef * laps[fuel_col]


def fit_compound_degradation(laps: pd.DataFrame,
                               compound_col: str = "Compound",
                               stint_lap_col: str = "StintLap",
                               laptime_col: str = "LapTime_s",
                               fuel_col: str = "Fuel_kg",
                               fuel_coef: float = DEFAULT_FUEL_COEF_S_PER_KG) -> dict[str, CompoundFit]:
    """Fit a degradation curve per compound using fuel-corrected lap times.

    Uses a coarse grid search over deg_exp (1.0-1.6) and a linear regression
    for base_pace/deg_rate at each candidate exponent, keeping the best
    R^2 fit. This avoids a scipy dependency while still capturing the
    typically-superlinear tire falloff seen in real data.
    """
    fits: dict[str, CompoundFit] = {}
    corrected = laps.copy()
    corrected["_corrected_lt"] = fuel_correct(laps, fuel_coef, laptime_col, fuel_col)

    for compound, group in corrected.groupby(compound_col):
        x_lap = group[stint_lap_col].to_numpy(dtype=float)
        y = group["_corrected_lt"].to_numpy(dtype=float)

        best = None
        for deg_exp in np.arange(1.0, 1.61, 0.05):
            x_feat = x_lap ** deg_exp
            A = np.vstack([np.ones_like(x_feat), x_feat]).T
            coef, *_ = np.linalg.lstsq(A, y, rcond=None)
            pred = A @ coef
            ss_res = np.sum((y - pred) ** 2)
            ss_tot = np.sum((y - y.mean()) ** 2) or 1e-9
            r2 = 1 - ss_res / ss_tot
            if best is None or r2 > best[0]:
                best = (r2, deg_exp, coef[0], coef[1])

        _, deg_exp, base_pace, deg_rate = best
        fits[compound] = CompoundFit(
            compound=compound,
            base_pace=float(base_pace),
            deg_rate=float(max(deg_rate, 0.0)),
            deg_exp=float(deg_exp),
            n_laps=len(group),
        )
    return fits


def degradation_curve_points(fit: CompoundFit, max_stint_len: int = 15) -> pd.DataFrame:
    stint_laps = np.arange(1, max_stint_len + 1)
    laptimes = [fit.predicted_laptime(sl) for sl in stint_laps]
    return pd.DataFrame({"StintLap": stint_laps, "PredictedLapTime_s": laptimes})
