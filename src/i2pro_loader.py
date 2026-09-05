"""
i2pro_loader.py

Parser for real MoTeC i2 Pro CSV exports (what Spartan Racing's C185
logger actually produces -- confirmed against a real export, not a guess).

Real export shape, top to bottom:
  1. A metadata block with NO blank lines between rows. Each row can hold
     ONE OR TWO key/value(/unit) groups, e.g.:
         "Format","MoTeC CSV File",,,"Workbook",""
         "Sample Rate","1000.000","Hz",,"End Time","1604.115","s"
     The empty fields between groups are unquoted (not "") so they vanish
     entirely when you pull quoted tokens out with regex -- that's what
     `_parse_metadata_line` relies on.
  2. Two blank lines.
  3. A channel-name row (500+ channels is normal -- this logger exports
     everything wired to the C185, not just a curated subset).
  4. A units row, aligned to the channel row.
  5. Two more blank lines.
  6. The data itself, index by **Distance** (meters), not Time -- i2 Pro
     exports a selected Range (e.g. "Lap 14 (selection)") as one CSV per
     lap, sampled at a fixed rate (commonly 1000Hz), which is how a single
     lap turns into a ~200MB file.

This loader auto-detects the header/units/data boundaries by blank-line
runs rather than hardcoding line numbers, since the metadata block's
length varies with what the logger config records.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterator

import pandas as pd

_UNIT_TOKEN_RE = re.compile(r"^[A-Za-z%]{1,4}$")
_NUMERIC_RE = re.compile(r"^-?\d+(\.\d+)?$")


@dataclass
class I2ProSession:
    metadata: dict = field(default_factory=dict)
    channels: list = field(default_factory=list)
    units: dict = field(default_factory=dict)
    data: pd.DataFrame | None = None

    @property
    def sample_rate_hz(self) -> float | None:
        raw = self.metadata.get("Sample Rate", "")
        m = re.search(r"[\d.]+", raw)
        return float(m.group()) if m else None


def _parse_metadata_line(line: str) -> dict:
    """Extract key/value(/unit) groups from one metadata row. See module
    docstring for why regex-on-quoted-tokens is enough here: unquoted
    empty separator fields disappear on their own, leaving a clean
    alternating [key, value, (unit), key, value, (unit), ...] token list.
    """
    tokens = re.findall(r'"([^"]*)"', line)
    result = {}
    i = 0
    while i < len(tokens):
        key = tokens[i].strip()
        if not key or i + 1 >= len(tokens):
            i += 1
            continue
        value = tokens[i + 1].strip()
        consumed = 2
        if (i + 2 < len(tokens) and _UNIT_TOKEN_RE.match(tokens[i + 2])
                and _NUMERIC_RE.match(value)):
            value = f"{value} {tokens[i + 2]}"
            consumed = 3
        if value:
            result[key] = value
        i += consumed
    return result


def _locate_sections(path: str):
    """Walk the file once to find: metadata lines, channel names, units,
    and the byte offset where the data block starts. Returns
    (metadata: dict, channels: list[str], units: dict, data_offset: int).
    """
    import csv

    metadata: dict = {}
    with open(path, "r", newline="") as f:
        # 1. metadata block: consecutive non-blank lines
        while True:
            pos = f.tell()
            line = f.readline()
            if line.strip() == "":
                break
            metadata.update(_parse_metadata_line(line))

        # 2. skip blank-line run
        while True:
            pos = f.tell()
            line = f.readline()
            if line.strip() != "":
                break
        channel_line = line

        # 3. units row (assumed to immediately follow, no blank between)
        units_line = f.readline()

        # 4. skip blank-line run before data
        while True:
            pos = f.tell()
            line = f.readline()
            if line.strip() != "":
                break
        data_offset = pos

    channels = next(csv.reader([channel_line]))
    unit_vals = next(csv.reader([units_line]))
    units = dict(zip(channels, unit_vals))
    return metadata, channels, units, data_offset


def load_i2pro_lap(path: str, usecols: list[str] | None = None) -> I2ProSession:
    """Load one lap's full telemetry into memory. A real export at
    1000Hz/500+ channels is ~200MB/lap -- pass `usecols` (a subset of
    channel names) to load only what you need, which is dramatically
    faster and lighter than loading all 500+ columns.
    """
    metadata, channels, units, data_offset = _locate_sections(path)

    with open(path, "r", newline="") as f:
        f.seek(data_offset)
        df = pd.read_csv(f, header=None, names=channels, usecols=usecols)

    df = _coerce_numeric(df)
    if metadata.get("Sample Rate"):
        rate = float(re.search(r"[\d.]+", metadata["Sample Rate"]).group())
        df["Time_s"] = df.index / rate

    return I2ProSession(metadata=metadata, channels=channels, units=units, data=df)


def iter_i2pro_chunks(path: str, usecols: list[str] | None = None,
                        chunksize: int = 100_000) -> Iterator[pd.DataFrame]:
    """Stream a real ~200MB lap export in chunks instead of loading it
    whole -- use this to compute aggregates (max speed, avg tire temp,
    etc.) across many lap files without holding each one fully in memory.
    """
    _, channels, _, data_offset = _locate_sections(path)
    with open(path, "r", newline="") as f:
        f.seek(data_offset)
        for chunk in pd.read_csv(f, header=None, names=channels, usecols=usecols,
                                   chunksize=chunksize):
            yield _coerce_numeric(chunk)


def summarize_lap(path: str, tire_corner_prefixes: dict[str, str] | None = None) -> dict:
    """Compute lightweight per-lap aggregates (lap time from the header,
    top speed, avg tire temps per corner, peak lateral G, etc.) by
    streaming the file rather than loading it whole. Meant to be called
    once per lap file so results can be assembled into a laps_summary
    table across a real multi-lap session -- see README.
    """
    metadata, channels, _, data_offset = _locate_sections(path)
    tire_corner_prefixes = tire_corner_prefixes or {
        "FL": "Tire Temp FL", "FR": "Tire Temp FR",
        "RL": "Tire Temp RL", "RR": "Tire Temp RR",
    }

    wanted = ["GPS Speed", "G Force Lat DAQ"]
    for prefix in tire_corner_prefixes.values():
        wanted += [c for c in channels if c.startswith(prefix)]
    wanted = [c for c in wanted if c in channels]

    max_speed = float("-inf")
    max_lat_g = float("-inf")
    tire_sums: dict[str, float] = {}
    tire_counts: dict[str, int] = {}

    for chunk in iter_i2pro_chunks(path, usecols=wanted):
        if "GPS Speed" in chunk:
            max_speed = max(max_speed, chunk["GPS Speed"].max())
        if "G Force Lat DAQ" in chunk:
            max_lat_g = max(max_lat_g, chunk["G Force Lat DAQ"].abs().max())
        for corner, prefix in tire_corner_prefixes.items():
            cols = [c for c in chunk.columns if c.startswith(prefix)]
            if cols:
                tire_sums[corner] = tire_sums.get(corner, 0.0) + chunk[cols].sum().sum()
                tire_counts[corner] = tire_counts.get(corner, 0) + chunk[cols].size

    avg_tire_temp = {c: (tire_sums[c] / tire_counts[c] if tire_counts.get(c) else None)
                       for c in tire_corner_prefixes}

    duration_match = re.search(r"[\d.]+", metadata.get("Duration", ""))
    return {
        "range": metadata.get("Range"),
        "vehicle": metadata.get("Vehicle"),
        "driver": metadata.get("Driver"),
        "lap_time_s": float(duration_match.group()) if duration_match else None,
        "top_speed": max_speed if max_speed != float("-inf") else None,
        "max_lateral_g": max_lat_g if max_lat_g != float("-inf") else None,
        "avg_tire_temp_c": avg_tire_temp,
    }


def _coerce_numeric(df: pd.DataFrame) -> pd.DataFrame:
    for col in df.columns:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def load_laps_summary(path: str) -> pd.DataFrame:
    """Loads a plain per-lap summary CSV (Lap, Compound, LapTime_s, ...) --
    the synthetic multi-lap demo shape, not a raw i2 Pro export. No
    metadata block to strip."""
    return pd.read_csv(path)
