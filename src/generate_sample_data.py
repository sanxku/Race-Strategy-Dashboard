"""
generate_sample_data.py

Generates synthetic telemetry + lap-summary CSVs that mimic the structure
AiM Race Studio 3 / i2 Pro produces on export:

  telemetry_raw.csv   -> metadata header block + units row + high-frequency
                         channel data (GPS speed, RPM, throttle, brake,
                         accel, tire temps, etc.)
  laps_summary.csv    -> one row per lap with lap time, sector splits,
                         top speed, avg tire temps, fuel remaining, compound

This exists so the dashboard can be demoed/tested without needing the real
~200MB i2 Pro exports. `src/i2pro_loader.py` is written to parse this same
header+units+data shape, so swapping in real AiM exports is a drop-in
replacement -- see README for the exact steps.
"""

import csv
import datetime as dt
import math
import os
import random

random.seed(42)

OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
os.makedirs(OUT_DIR, exist_ok=True)

# --- Session / track configuration -----------------------------------------
SAMPLE_RATE_HZ = 20
LAP_DISTANCE_M = 1600.0          # ~ Formula SAE endurance layout
NUM_LAPS = 24
PIT_LOSS_TIME_S = 22.0           # time lost entering/exiting pits
COMPOUNDS = ["Soft", "Medium", "Hard"]

# Degradation model per compound: lap_time_penalty = deg_rate * stint_lap^deg_exp
COMPOUND_PARAMS = {
    "Soft":   {"base_pace": 46.8, "deg_rate": 0.045, "deg_exp": 1.35, "grip": 1.00},
    "Medium": {"base_pace": 47.6, "deg_rate": 0.022, "deg_exp": 1.15, "grip": 0.97},
    "Hard":   {"base_pace": 48.3, "deg_rate": 0.011, "deg_exp": 1.05, "grip": 0.94},
}

# Pre-planned stint plan for the synthetic session (used to generate data)
STINT_PLAN = [
    {"compound": "Soft", "laps": 8},
    {"compound": "Medium", "laps": 9},
    {"compound": "Hard", "laps": 7},
]


def lap_time_for(compound, stint_lap, fuel_kg):
    p = COMPOUND_PARAMS[compound]
    deg = p["deg_rate"] * (stint_lap ** p["deg_exp"])
    fuel_effect = fuel_kg * 0.035          # ~0.035s per kg of fuel carried
    noise = random.gauss(0, 0.12)
    return p["base_pace"] + deg + fuel_effect + noise


def build_lap_plan():
    """Expand STINT_PLAN into per-lap compound/stint-lap/fuel/laptime."""
    laps = []
    lap_no = 1
    fuel_kg = 12.0
    fuel_burn_per_lap = fuel_kg / NUM_LAPS
    for stint in STINT_PLAN:
        for stint_lap in range(1, stint["laps"] + 1):
            lt = lap_time_for(stint["compound"], stint_lap, fuel_kg)
            laps.append({
                "lap": lap_no,
                "compound": stint["compound"],
                "stint_lap": stint_lap,
                "fuel_kg": round(fuel_kg, 2),
                "lap_time_s": round(lt, 3),
                "pit_out": stint_lap == 1 and lap_no != 1,
            })
            fuel_kg = max(0.0, fuel_kg - fuel_burn_per_lap)
            lap_no += 1
    return laps


def write_laps_summary(laps):
    path = os.path.join(OUT_DIR, "laps_summary.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "Lap", "Compound", "StintLap", "LapTime_s", "Sector1_s",
            "Sector2_s", "Sector3_s", "TopSpeed_kmh", "AvgTireTemp_FL_C",
            "AvgTireTemp_FR_C", "AvgTireTemp_RL_C", "AvgTireTemp_RR_C",
            "Fuel_kg", "PitInLap",
        ])
        for row in laps:
            lt = row["lap_time_s"]
            s1 = round(lt * 0.32 + random.gauss(0, 0.05), 3)
            s2 = round(lt * 0.41 + random.gauss(0, 0.05), 3)
            s3 = round(lt - s1 - s2, 3)
            top_speed = round(118 + (6 if row["compound"] == "Soft" else 2)
                               - row["stint_lap"] * 0.35
                               + random.gauss(0, 1.2), 1)
            base_temp = {"Soft": 92, "Medium": 86, "Hard": 80}[row["compound"]]
            temps = [round(base_temp + row["stint_lap"] * 0.6 + random.gauss(0, 1.5), 1)
                     for _ in range(4)]
            w.writerow([
                row["lap"], row["compound"], row["stint_lap"], lt, s1, s2, s3,
                top_speed, *temps, row["fuel_kg"],
                1 if row["pit_out"] else 0,
            ])
    return path


def write_telemetry_raw(laps):
    """Write a header-metadata + units-row + high-frequency data CSV in the
    general shape of an AiM i2 Pro export."""
    path = os.path.join(OUT_DIR, "telemetry_raw.csv")
    start_time = dt.datetime(2026, 4, 18, 10, 32, 0)

    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        # --- metadata header block (key,value pairs), as i2 Pro exports ---
        w.writerow(["Format", "AiM_i2Pro_CSV_v3-like (synthetic sample)"])
        w.writerow(["Venue", "Spartan Racing Test Track"])
        w.writerow(["Vehicle", "SR-25"])
        w.writerow(["Racer", "Spartan Racing SJSU"])
        w.writerow(["Championship", "Formula SAE Endurance"])
        w.writerow(["Session", "Endurance Run - Sample"])
        w.writerow(["Date", start_time.strftime("%d/%m/%Y")])
        w.writerow(["Time", start_time.strftime("%H:%M:%S")])
        w.writerow(["Sample Rate", f"{SAMPLE_RATE_HZ}Hz"])
        w.writerow([])  # blank separator line, as in real exports

        # --- channel name row + units row ---
        channels = ["Time", "Lap", "Distance", "GPS_Speed", "RPM",
                    "Throttle_Pos", "Brake_Pos", "Steering_Angle",
                    "Lat_Acc", "Lon_Acc", "Gear", "Tire_Temp_FL",
                    "Tire_Temp_FR", "Tire_Temp_RL", "Tire_Temp_RR",
                    "Fuel_Level", "Water_Temp"]
        units = ["s", "", "m", "km/h", "rpm", "%", "%", "deg", "g", "g",
                  "", "C", "C", "C", "C", "%", "C"]
        w.writerow(channels)
        w.writerow(units)

        t = 0.0
        dt_step = 1.0 / SAMPLE_RATE_HZ
        for row in laps:
            lap_time = row["lap_time_s"]
            n_samples = int(lap_time * SAMPLE_RATE_HZ)
            base_temp = {"Soft": 92, "Medium": 86, "Hard": 80}[row["compound"]]
            for i in range(n_samples):
                frac = i / n_samples
                distance = frac * LAP_DISTANCE_M
                # crude speed profile: two corners + two straights per lap
                corner_factor = 0.55 + 0.45 * abs(math.sin(frac * 2 * math.pi * 2))
                speed = (40 + 75 * corner_factor) * COMPOUND_PARAMS[row["compound"]]["grip"]
                speed += random.gauss(0, 1.5)
                throttle = max(0, min(100, 60 + 40 * math.sin(frac * 2 * math.pi * 2) + random.gauss(0, 5)))
                brake = max(0, min(100, 30 - 30 * math.sin(frac * 2 * math.pi * 2) + random.gauss(0, 4)))
                lat_acc = round(1.4 * math.sin(frac * 2 * math.pi * 2) + random.gauss(0, 0.05), 3)
                lon_acc = round(0.6 * math.cos(frac * 2 * math.pi * 2) + random.gauss(0, 0.05), 3)
                gear = max(1, min(5, round(2 + 3 * corner_factor)))
                temp_drift = row["stint_lap"] * 0.6
                w.writerow([
                    round(t, 3), row["lap"], round(distance, 1),
                    round(speed, 1), round(4000 + speed * 70), round(throttle, 1),
                    round(brake, 1), round(25 * math.sin(frac * 2 * math.pi * 2), 2),
                    lat_acc, lon_acc, gear,
                    round(base_temp + temp_drift + random.gauss(0, 1.0), 1),
                    round(base_temp + temp_drift + random.gauss(0, 1.0), 1),
                    round(base_temp - 3 + temp_drift + random.gauss(0, 1.0), 1),
                    round(base_temp - 3 + temp_drift + random.gauss(0, 1.0), 1),
                    round(max(0, row["fuel_kg"] / 12.0 * 100), 1),
                    round(78 + random.gauss(0, 1.5), 1),
                ])
                t += dt_step
    return path


if __name__ == "__main__":
    laps = build_lap_plan()
    laps_path = write_laps_summary(laps)
    tel_path = write_telemetry_raw(laps)
    print(f"Wrote {laps_path}")
    print(f"Wrote {tel_path}")
