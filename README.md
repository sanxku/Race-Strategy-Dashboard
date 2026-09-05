# 🏁 Race Strategy & Telemetry Dashboard

An interactive dashboard for analyzing historical telemetry and race data such as
lap times, tire degradation, and pit stop windows. Built to parse raw
**MoTeC i2 Pro** CSV exports and turn them into strategy decisions a
non-technical viewer (driver, team principal, sponsor) can read at a glance.

Built against real telemetry from **Spartan Racing SJSU**'s SR16, an
electric Formula SAE car — the real-lap tab runs on an actual export from
the car's C185 logger, not a mockup.

## What it does

- **Parses raw MoTeC i2 Pro exports** — these are not plain tabular CSVs:
  a multi-pair metadata header block, blank-line-delimited channel-name and
  units rows, then distance-indexed high-frequency data across 500+
  channels. `i2pro_loader.py` was built and verified directly against a
  real ~200MB single-lap export (1000Hz, 521 channels), including a chunked
  path so a full export doesn't need to fit in memory at once.
- **Flags dead sensors instead of silently plotting them** — the real
  session used to build this had a disconnected front-axle tire-temp IR
  array (reads flat 0°C all lap). The dashboard detects and calls this out
  rather than reporting a fake "ice-cold tire."
- **Reads the 16-point IR tire temp array per corner** — cross-tire thermal
  profile (inner→outer) at any point in the lap, the same read F1 tire
  engineers take off trackside thermal cameras.
- **GG diagram, GPS trace, suspension travel, and powertrain channels**
  straight from the real export.
- **Models tire degradation and simulates pit strategy** on a synthetic
  multi-lap/multi-compound dataset — real single-lap exports don't carry
  compound or multi-stint info on their own, so this half of the dashboard
  is a strategy-modeling demo, clearly labeled as such, ready to run on
  real multi-lap summaries the moment they exist (see below).

## Screenshots

*(add screenshots here after your first `streamlit run` — the Real Lap
Analysis tab and the Pit Strategy Simulator are the two worth capturing)*

## Project structure

```
├── app.py                       # Streamlit dashboard (4 tabs)
├── src/
│   ├── i2pro_loader.py          # Real MoTeC i2 Pro CSV parser (+ chunked reads)
│   ├── real_lap_analysis.py     # Tire IR arrays, sensor health, GG diagram, suspension
│   ├── tire_model.py            # Fuel-corrected degradation curve fitting (demo dataset)
│   ├── strategy_sim.py          # Pit strategy grid search / simulation (demo dataset)
│   ├── generate_sample_data.py  # Builds the synthetic multi-lap demo dataset
│   └── make_real_lap_sample.py  # Shrinks a real export to a repo-sized authentic sample
├── data/
│   ├── real_lap_sample.csv      # Real SR16 data: curated channels, decimated to 100Hz
│   ├── telemetry_raw.csv        # Synthetic multi-lap demo telemetry
│   └── laps_summary.csv         # Synthetic per-lap demo summary
├── requirements.txt
└── README.md
```

## Running it

```bash
git clone https://github.com/<your-username>/race-strategy-dashboard.git
cd race-strategy-dashboard
python -m venv .venv && source .venv/bin/activate   # optional but recommended
pip install -r requirements.txt
streamlit run app.py
```

Opens at `http://localhost:8501`.

## Using your own real i2 Pro exports

`data/real_lap_sample.csv` is a real SR16 lap — curated to ~80 channels and
decimated to 100Hz so it's repo-sized, but its header is byte-for-byte the
same MoTeC shape as the original ~200MB, 521-channel, 1000Hz export.
`REAL_LAP_PATH` at the top of `app.py` points at it.

To point the Real Lap Analysis tab at a full-resolution export instead:

1. Export a lap (or session) as CSV from i2 Pro.
2. Drop it in `data/real_sessions/` (gitignored — full exports are too big
   to commit).
3. Update `REAL_LAP_PATH` in `app.py` to point at it.
4. `load_i2pro_lap()` accepts a `usecols` list if you want to skip loading
   all 500+ channels — pass only what a given view needs (see how
   `make_real_lap_sample.py` uses `CURATED_CHANNELS` for an example).
5. For files too large to load at once, use `iter_i2pro_chunks()` or
   `summarize_lap()` in `i2pro_loader.py` to stream and aggregate instead.

### Turning multiple real laps into a real strategy model

`summarize_lap()` computes lap time (from the header `Duration` field), top
speed, peak lateral G, and average tire temps per corner from one lap file
via chunked reading — no need to load the whole file. Once you have
several real lap exports (one CSV per lap, as i2 Pro produces them), run
`summarize_lap()` across all of them and assemble the results into a table
shaped like `data/laps_summary.csv`. Feed that into `tire_model.py` and
`strategy_sim.py` in place of the synthetic demo data, and the "demo"
labels on tabs 1–3 come off — same code, real degradation curves.

## Why fuel-corrected degradation

Raw lap times get faster over a stint for two reasons that pull in opposite
directions: the car gets lighter (faster) as fuel burns, while the tires
degrade (slower). Fitting degradation on raw lap times conflates the two and
under-states how much grip is actually being lost. `tire_model.py` backs out
the estimated fuel effect (~0.035s/kg, tunable) before fitting each
compound's degradation curve.

## Strategy simulation approach

Rather than a black-box optimizer, `strategy_sim.py` does an exhaustive grid
search over compound sequences and stint-length partitions for 1- and
2-stop strategies, then ranks every candidate by simulated total race time.
It's more compute than a gradient-based method needs, but it means every
strategy on the leaderboard is inspectable — you can see exactly which
stint lengths and compound choices produced the result, which matters when
you're explaining a call to someone who isn't going to trust a black box.

## Tech stack

Python · Streamlit · Plotly · pandas · NumPy

## Background

Built while preparing for the McLaren Racing NEXT programme, alongside
strategy/data work with Spartan Racing SJSU's Formula SAE Electric team.
