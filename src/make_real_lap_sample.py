"""
make_real_lap_sample.py

Takes a real MoTeC i2 Pro lap export (curated channels, decimated sample
rate) and writes a small file that preserves the *exact* real header
format (metadata block, blank-line separators, channel/units rows) so the
loader is demoed against authentic structure -- without shipping a
~200MB file in the repo.

Usage:
    python src/make_real_lap_sample.py <path-to-real-export.csv> data/real_lap_sample.csv
"""

import csv
import sys

sys.path.append(__file__.rsplit("/", 1)[0])
from i2pro_loader import _locate_sections, load_i2pro_lap  # noqa: E402

CURATED_CHANNELS = (
    ["Distance", "GPS Speed", "GPS Latitude", "GPS Longitude",
     "G Force Lat DAQ", "G Force Long DAQ", "Steering Wheel Angle",
     "MCM Motor Temperature", "MCM Torque Feedback", "MCM Motor Speed",
     "TPS0ThrottlePercent0FF",
     "Shock Position FL", "Shock Position FR", "Shock Position RL", "Shock Position RR",
     "FL Load Cell", "FR Load Cell", "RL Load Cell", "RR Load Cell"]
    + [f"Tire Temp {c} {n:02d}" for c in ["FL", "FR", "RL", "RR"] for n in range(1, 17)]
)

DECIMATE = 10  # keep every Nth row (1000Hz -> 100Hz here)


def main(src_path: str, dst_path: str):
    metadata, channels, units, _ = _locate_sections(src_path)
    usecols = [c for c in CURATED_CHANNELS if c in channels]
    session = load_i2pro_lap(src_path, usecols=usecols)
    df = session.data.iloc[::DECIMATE].reset_index(drop=True)

    with open(dst_path, "w", newline="") as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL)
        for key, value in metadata.items():
            w.writerow([key, value])
        w.writerow(["Sampled Rate Note", f"decimated x{DECIMATE} from original for repo size"])
        w.writerow([])
        w.writerow([])
        w.writerow(usecols)
        w.writerow([units.get(c, "") for c in usecols])
        w.writerow([])
        w.writerow([])
        for _, row in df[usecols].iterrows():
            w.writerow(row.tolist())

    print(f"Wrote {dst_path} ({len(df)} rows, {len(usecols)} channels)")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
