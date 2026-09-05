"""
i2pro_loader.py

Parser for AiM Race Studio / i2 Pro CSV exports.

These exports are NOT plain tabular CSVs -- they start with a metadata
header block (key,value pairs: Venue, Vehicle, Racer, Session, Sample Rate,
etc.), a blank separator line, then a channel-name row, a units row, and
finally the high-frequency data itself.

This loader:
  1. Auto-detects where the metadata block ends and the channel/units/data
     block begins (it doesn't assume a fixed number of header lines, since
     i2 Pro's metadata block length varies by export settings).
  2. Returns both the session metadata (dict) and the data (DataFrame).
  3. Supports chunked reading for real exports, which commonly run
     100-200MB+ per session at 20-100Hz.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from typing import Iterator

import pandas as pd


@dataclass
class I2ProSession:
    metadata: dict = field(default_factory=dict)
    units: dict = field(default_factory=dict)
    data: pd.DataFrame | None = None


def _find_header_split(lines: list[str]) -> int:
    """Return the index of the channel-name row (the row right before the
    units row and the data). We detect it as the first row after a blank
    line, or the first row whose values are mostly non-numeric labels."""
    for i, line in enumerate(lines):
        if line.strip() == "":
            return i + 1
    # Fallback: no blank separator found -- assume metadata is a fixed
    # 2-column key/value block and stop at the first row with >2 columns.
    reader = csv.reader(lines)
    for i, row in enumerate(reader):
        if len(row) > 2:
            return i
    raise ValueError("Could not locate channel header row in i2 Pro export")


def load_i2pro_csv(path: str) -> I2ProSession:
    """Load a full i2 Pro CSV export into memory. Fine for sample-sized
    files; for real ~200MB exports prefer `iter_i2pro_chunks` below and
    aggregate what you need (e.g. per-lap stats) instead of holding the
    whole file in memory.
    """
    with open(path, "r", newline="") as f:
        raw = f.read()
    lines = raw.splitlines()

    split = _find_header_split(lines)
    meta_lines = lines[:split]
    channel_line = lines[split]
    units_line = lines[split + 1]
    data_lines = lines[split + 2:]

    metadata = {}
    for row in csv.reader(meta_lines):
        if len(row) >= 2 and row[0].strip():
            metadata[row[0].strip()] = row[1].strip()

    channels = next(csv.reader([channel_line]))
    unit_vals = next(csv.reader([units_line]))
    units = dict(zip(channels, unit_vals))

    data_str = "\n".join(data_lines)
    df = pd.read_csv(io.StringIO(data_str), names=channels)
    df = _coerce_numeric(df)

    return I2ProSession(metadata=metadata, units=units, data=df)


def iter_i2pro_chunks(path: str, chunksize: int = 200_000) -> Iterator[pd.DataFrame]:
    """Stream a large i2 Pro export in chunks so a real ~200MB session file
    doesn't need to be held in memory at once. Skips the metadata block
    automatically and yields DataFrames with the real channel names.

    Example:
        totals = []
        for chunk in iter_i2pro_chunks("data/telemetry_raw.csv"):
            totals.append(chunk.groupby("Lap")["GPS_Speed"].max())
        top_speed_per_lap = pd.concat(totals).groupby(level=0).max()
    """
    with open(path, "r", newline="") as f:
        head_lines = []
        while True:
            pos = f.tell()
            line = f.readline()
            if line.strip() == "":
                break
            head_lines.append(line)
        channel_line = f.readline()
        units_line = f.readline()  # noqa: F841 -- consumed, not needed per-chunk
        data_start = f.tell()

    channels = next(csv.reader([channel_line]))

    for chunk in pd.read_csv(path, names=channels, skiprows=_line_count_before(path, data_start),
                              chunksize=chunksize):
        yield _coerce_numeric(chunk)


def _line_count_before(path: str, byte_offset: int) -> int:
    with open(path, "r", newline="") as f:
        count = 0
        total = 0
        for line in f:
            total += len(line.encode("utf-8"))
            count += 1
            if total >= byte_offset:
                break
    return count


def _coerce_numeric(df: pd.DataFrame) -> pd.DataFrame:
    for col in df.columns:
        if col in ("Lap", "Gear"):
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
        elif col != "Time":
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def load_laps_summary(path: str) -> pd.DataFrame:
    """Loads a plain per-lap summary CSV (Lap, Compound, LapTime_s, ...).
    This is a simple tabular file -- no metadata block to strip."""
    return pd.read_csv(path)
