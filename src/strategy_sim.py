"""
strategy_sim.py

Given fitted per-compound degradation curves, simulate total race time for
a candidate pit strategy (a sequence of compounds + the lap on which each
stop happens), and search across strategies to find the fastest.

Kept intentionally simple/transparent (full grid search over 1-stop and
2-stop strategies) rather than a black-box optimizer, since the dashboard's
job is to make the trade-offs *legible* to a non-technical viewer -- you
should be able to see exactly why one strategy beats another.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass

from tire_model import CompoundFit


@dataclass
class Strategy:
    stints: list[tuple[str, int]]  # [(compound, stint_length), ...]
    pit_loss_s: float
    total_time_s: float

    @property
    def num_stops(self) -> int:
        return len(self.stints) - 1

    @property
    def description(self) -> str:
        parts = [f"{c} x{n}" for c, n in self.stints]
        return " -> ".join(parts)


def simulate_strategy(stints: list[tuple[str, int]], fits: dict[str, CompoundFit],
                        pit_loss_s: float, fuel_coef_per_lap_kg: float = 0.0) -> Strategy:
    """stints: list of (compound, number_of_laps_on_that_compound)."""
    total = 0.0
    for compound, n_laps in stints:
        fit = fits[compound]
        for stint_lap in range(1, n_laps + 1):
            total += fit.predicted_laptime(stint_lap)
    total += pit_loss_s * (len(stints) - 1)
    return Strategy(stints=stints, pit_loss_s=pit_loss_s, total_time_s=total)


def _partitions(total_laps: int, num_stints: int, min_stint: int = 3):
    """Yield all ways to split total_laps into num_stints positive integer
    stint lengths, each >= min_stint."""
    if num_stints == 1:
        if total_laps >= min_stint:
            yield (total_laps,)
        return
    for first in range(min_stint, total_laps - min_stint * (num_stints - 1) + 1):
        for rest in _partitions(total_laps - first, num_stints - 1, min_stint):
            yield (first,) + rest


def search_best_strategies(fits: dict[str, CompoundFit], total_laps: int,
                             pit_loss_s: float, max_stops: int = 2,
                             min_stint_len: int = 3, top_n: int = 5) -> list[Strategy]:
    """Grid search over 1-stop and 2-stop strategies (compound order +
    stint lengths) and return the top_n fastest by total simulated race
    time. Exhaustive but cheap: compound choices are few and stint-length
    partitions are bounded by total_laps.
    """
    compounds = list(fits.keys())
    results: list[Strategy] = []

    for num_stints in range(2, max_stops + 2):  # num_stops = num_stints - 1
        for compound_seq in itertools.product(compounds, repeat=num_stints):
            # skip immediately-repeated compound in adjacent stints -- no
            # strategic reason to pit onto the exact same compound/age-0 tire
            if any(compound_seq[i] == compound_seq[i + 1] for i in range(num_stints - 1)):
                continue
            for stint_lengths in _partitions(total_laps, num_stints, min_stint_len):
                stints = list(zip(compound_seq, stint_lengths))
                strat = simulate_strategy(stints, fits, pit_loss_s)
                results.append(strat)

    results.sort(key=lambda s: s.total_time_s)
    return results[:top_n]
