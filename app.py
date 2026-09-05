"""
Race Strategy & Telemetry Dashboard
------------------------------------
Two things live here:
  1. A pit-strategy model (tabs 1-3) built on a synthetic multi-lap,
     multi-compound dataset -- a stand-in for a full race session, since
     compound-degradation strategy needs many laps to fit a curve.
  2. A real single-lap analysis (tab 4) built directly on an actual
     Spartan Racing SR16 MoTeC i2 Pro export -- tire IR arrays, GG diagram,
     suspension travel, GPS trace -- including a real sensor-health finding
     (the front tire temp arrays are dead in this session).

Run:
    streamlit run app.py
"""

import os
import sys

import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import streamlit as st

sys.path.append(os.path.join(os.path.dirname(__file__), "src"))

from i2pro_loader import load_i2pro_lap, load_laps_summary  # noqa: E402
from tire_model import fit_compound_degradation, degradation_curve_points  # noqa: E402
from strategy_sim import search_best_strategies  # noqa: E402
import real_lap_analysis as rla  # noqa: E402

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
REAL_LAP_PATH = os.path.join(DATA_DIR, "real_lap_sample.csv")

COMPOUND_COLORS = {"Soft": "#e63946", "Medium": "#f4a300", "Hard": "#457b9d"}

st.set_page_config(
    page_title="Race Strategy & Telemetry Dashboard",
    page_icon="🏁",
    layout="wide",
)

# --- minimal custom styling -------------------------------------------------
st.markdown("""
<style>
    .block-container {padding-top: 1.5rem;}
    div[data-testid="stMetric"] {
        background: rgba(255,255,255,0.03);
        border: 1px solid rgba(255,255,255,0.08);
        border-radius: 10px;
        padding: 12px 16px;
    }
    h1, h2, h3 { letter-spacing: -0.02em; }
</style>
""", unsafe_allow_html=True)


@st.cache_data
def load_strategy_data():
    return load_laps_summary(os.path.join(DATA_DIR, "laps_summary.csv"))


@st.cache_data
def load_real_lap():
    return load_i2pro_lap(REAL_LAP_PATH)


laps = load_strategy_data()
real_session = load_real_lap()

# --- header ------------------------------------------------------------------
st.title("🏁 Race Strategy & Telemetry Dashboard")
st.caption("Spartan Racing SJSU · pit-strategy modeling + real MoTeC i2 Pro telemetry analysis")

tab_overview, tab_deg, tab_strategy, tab_real = st.tabs(
    ["📊 Season Overview (demo)", "🛞 Tire Degradation (demo)",
     "⛽ Pit Strategy Simulator (demo)", "🏎️ Real Lap Analysis (SR16)"]
)

# =============================================================================
# TAB 1: Session Overview
# =============================================================================
with tab_overview:
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total Laps", int(laps["Lap"].max()))
    col2.metric("Best Lap", f"{laps['LapTime_s'].min():.3f} s")
    col3.metric("Avg Lap", f"{laps['LapTime_s'].mean():.3f} s")
    col4.metric("Pit Stops", int(laps["PitInLap"].sum()))

    fig = go.Figure()
    for compound, grp in laps.groupby("Compound"):
        fig.add_trace(go.Scatter(
            x=grp["Lap"], y=grp["LapTime_s"], mode="markers+lines",
            name=compound, marker=dict(color=COMPOUND_COLORS.get(compound)),
            line=dict(color=COMPOUND_COLORS.get(compound)),
        ))
    for lap_no in laps.loc[laps["PitInLap"] == 1, "Lap"]:
        fig.add_vline(x=lap_no - 0.5, line_dash="dash", line_color="gray", opacity=0.5)
    fig.update_layout(
        title="Lap Time by Lap (dashed lines = pit stops)",
        xaxis_title="Lap", yaxis_title="Lap Time (s)",
        template="plotly_dark", height=430, legend_title="Compound",
    )
    st.plotly_chart(fig, use_container_width=True)

    st.subheader("Lap-by-lap data")
    st.dataframe(laps, use_container_width=True, height=300)

# =============================================================================
# TAB 2: Tire Degradation
# =============================================================================
with tab_deg:
    st.subheader("Fuel-corrected degradation by compound")
    st.caption(
        "Lap times are corrected for fuel burn-off so the degradation curve "
        "isn't confounded with the car simply getting lighter over a stint."
    )

    fits = fit_compound_degradation(laps)

    fig2 = go.Figure()
    for compound, grp in laps.groupby("Compound"):
        fig2.add_trace(go.Scatter(
            x=grp["StintLap"], y=grp["LapTime_s"], mode="markers",
            name=f"{compound} (actual)", marker=dict(color=COMPOUND_COLORS.get(compound), size=8),
        ))
    for compound, fit in fits.items():
        curve = degradation_curve_points(fit, max_stint_len=int(laps["StintLap"].max()) + 2)
        fig2.add_trace(go.Scatter(
            x=curve["StintLap"], y=curve["PredictedLapTime_s"], mode="lines",
            name=f"{compound} (fitted)", line=dict(color=COMPOUND_COLORS.get(compound), dash="dash"),
        ))
    fig2.update_layout(
        title="Lap Time vs. Stint Lap, by Compound",
        xaxis_title="Stint Lap", yaxis_title="Lap Time (s)",
        template="plotly_dark", height=450,
    )
    st.plotly_chart(fig2, use_container_width=True)

    cols = st.columns(len(fits))
    for col, (compound, fit) in zip(cols, fits.items()):
        with col:
            st.markdown(f"**{compound}**")
            st.metric("Base pace", f"{fit.base_pace:.2f} s")
            st.metric("Deg rate / lap^exp", f"{fit.deg_rate:.3f}")
            st.metric("Deg exponent", f"{fit.deg_exp:.2f}")
            st.caption(f"Fitted on {fit.n_laps} laps")

# =============================================================================
# TAB 3: Pit Strategy Simulator
# =============================================================================
with tab_strategy:
    st.subheader("What's the fastest way to run this race?")
    st.caption(
        "Using the degradation curves fitted above, this searches every "
        "1-stop and 2-stop compound + timing combination and simulates "
        "total race time -- the same trade-off (fresher tires vs. time "
        "lost in the pits) that drives real pit-wall calls."
    )

    c1, c2, c3 = st.columns(3)
    total_laps = c1.slider("Race distance (laps)", 10, 40, int(laps["Lap"].max()))
    pit_loss = c2.slider("Pit stop time loss (s)", 15.0, 35.0, 22.0, step=0.5)
    max_stops = c3.selectbox("Max stops to consider", [1, 2], index=1)

    fits = fit_compound_degradation(laps)
    best = search_best_strategies(fits, total_laps=total_laps, pit_loss_s=pit_loss,
                                    max_stops=max_stops, top_n=8)

    fastest = best[0]
    st.success(
        f"**Fastest strategy found:** {fastest.description}  "
        f"({fastest.num_stops} stop{'s' if fastest.num_stops != 1 else ''}, "
        f"total time {fastest.total_time_s:,.1f} s)"
    )

    chart_df = pd.DataFrame({
        "Strategy": [s.description for s in best],
        "Total Time (s)": [s.total_time_s for s in best],
        "Delta to fastest (s)": [s.total_time_s - fastest.total_time_s for s in best],
    })
    fig3 = px.bar(
        chart_df.sort_values("Total Time (s)"), x="Delta to fastest (s)", y="Strategy",
        orientation="h", color="Delta to fastest (s)", color_continuous_scale="RdYlGn_r",
        title="Top candidate strategies (time lost vs. the fastest option)",
    )
    fig3.update_layout(template="plotly_dark", height=380, yaxis=dict(autorange="reversed"))
    st.plotly_chart(fig3, use_container_width=True)

    st.dataframe(
        chart_df.assign(**{"Total Time (s)": chart_df["Total Time (s)"].round(1),
                             "Delta to fastest (s)": chart_df["Delta to fastest (s)"].round(1)}),
        use_container_width=True, hide_index=True,
    )

# =============================================================================
# TAB 4: Real Lap Analysis -- built on an actual SR16 MoTeC i2 Pro export
# =============================================================================
with tab_real:
    df = real_session.data
    channels = real_session.channels
    meta = real_session.metadata

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Venue", meta.get("Venue", "n/a"))
    m2.metric("Vehicle", meta.get("Vehicle", "n/a"))
    m3.metric("Driver", meta.get("Driver", "n/a"))
    m4.metric("Range", meta.get("Range", "n/a"))
    m5.metric("Lap Time", meta.get("Duration", "n/a"))
    st.caption(
        f"Original sample rate: {meta.get('Sample Rate', 'n/a')} · "
        "parsed directly from the raw MoTeC CSV shape produced by Spartan Racing's "
        "C185 logger. A full lap at 1000Hz across 500+ channels runs ~200MB — this "
        "repo ships a decimated, curated-channel sample so it's demo-sized; point "
        "`REAL_LAP_PATH` at a full export for full fidelity."
    )

    # --- sensor health check --------------------------------------------
    health = rla.check_tire_sensor_health(df, channels)
    dead = [c for c, h in health.items() if not h.is_live]
    if dead:
        st.warning(
            f"**Sensor health flag:** the IR tire temp array for **{', '.join(dead)}** "
            f"reads flat zero across the whole lap — that's a dead/disconnected "
            f"sensor, not a cold tire. Flagging this instead of silently plotting "
            f"zeros is exactly the kind of check a data system should do before "
            f"anyone makes a setup call off of it."
        )

    st.divider()
    col_left, col_right = st.columns([3, 2])

    with col_left:
        st.subheader("GG diagram")
        if "G Force Lat DAQ" in df.columns and "G Force Long DAQ" in df.columns:
            fig_gg = px.scatter(
                df, x="G Force Lat DAQ", y="G Force Long DAQ",
                color="GPS Speed" if "GPS Speed" in df.columns else None,
                color_continuous_scale="Turbo",
                labels={"G Force Lat DAQ": "Lateral G", "G Force Long DAQ": "Longitudinal G"},
            )
            fig_gg.update_traces(marker=dict(size=4))
            fig_gg.update_layout(template="plotly_dark", height=420, yaxis=dict(scaleanchor="x"))
            st.plotly_chart(fig_gg, use_container_width=True)
        else:
            st.info("G force channels not found in this export.")

    with col_right:
        st.subheader("GPS track")
        if rla.has_gps_trace(df):
            fig_map = px.scatter(
                df, x="GPS Longitude", y="GPS Latitude", color="GPS Speed",
                color_continuous_scale="Turbo", labels={"GPS Speed": "mph"},
            )
            fig_map.update_traces(marker=dict(size=4))
            fig_map.update_layout(template="plotly_dark", height=420, yaxis=dict(scaleanchor="x"))
            st.plotly_chart(fig_map, use_container_width=True)
        else:
            st.info("No usable GPS trace in this export (channel missing or constant).")

    st.divider()
    st.subheader("Tire thermal — 16-point IR array per corner")
    live_corners = [c for c, h in health.items() if h.is_live]
    if live_corners:
        picked_corner = st.selectbox("Corner", live_corners)
        c1, c2 = st.columns(2)
        with c1:
            series = rla.corner_avg_temp_series(df, channels, picked_corner)
            fig_t1 = go.Figure()
            fig_t1.add_trace(go.Scatter(x=df["Distance"], y=series, mode="lines"))
            fig_t1.update_layout(
                title=f"{picked_corner} — average tread temp over the lap",
                xaxis_title="Distance (m)", yaxis_title="°C",
                template="plotly_dark", height=360,
            )
            st.plotly_chart(fig_t1, use_container_width=True)
        with c2:
            max_d = float(df["Distance"].max())
            snap_distance = st.slider("Snapshot distance (m)", 0.0, max_d, max_d / 2)
            profile = rla.tire_profile_at_distance(df, channels, picked_corner, snap_distance)
            fig_t2 = px.bar(profile, x="Point", y="Temp_C",
                              labels={"Point": "Inner (1) → Outer (16)", "Temp_C": "°C"})
            fig_t2.update_layout(
                title=f"{picked_corner} — cross-tire profile @ {snap_distance:.0f} m",
                template="plotly_dark", height=360,
            )
            st.plotly_chart(fig_t2, use_container_width=True)
        st.caption(
            "A tread hotter at one edge than the other is the classic camber/pressure "
            "diagnostic — this is the same kind of read F1 tire engineers take off "
            "thermal camera arrays trackside."
        )
    else:
        st.info("No live tire temp sensors found in this export.")

    st.divider()
    col_susp, col_load = st.columns(2)
    with col_susp:
        st.subheader("Suspension travel")
        susp = rla.suspension_summary(df)
        if not susp.empty:
            st.dataframe(susp.round(1), use_container_width=True, hide_index=True)
            fig_susp = go.Figure()
            for corner, col in [("FL", "Shock Position FL"), ("FR", "Shock Position FR"),
                                  ("RL", "Shock Position RL"), ("RR", "Shock Position RR")]:
                if col in df.columns:
                    fig_susp.add_trace(go.Scatter(x=df["Distance"], y=df[col], mode="lines", name=corner))
            fig_susp.update_layout(xaxis_title="Distance (m)", yaxis_title="mm",
                                     template="plotly_dark", height=320)
            st.plotly_chart(fig_susp, use_container_width=True)
        else:
            st.info("No shock position channels found.")

    with col_load:
        st.subheader("Powertrain")
        pt_channels = [c for c in ["MCM Motor Temperature", "MCM Torque Feedback", "MCM Motor Speed"]
                        if c in df.columns]
        if pt_channels:
            fig_pt = go.Figure()
            for ch in pt_channels:
                fig_pt.add_trace(go.Scatter(x=df["Distance"], y=df[ch], mode="lines", name=ch))
            fig_pt.update_layout(xaxis_title="Distance (m)", template="plotly_dark", height=320,
                                   legend=dict(orientation="h", y=-0.2))
            st.plotly_chart(fig_pt, use_container_width=True)
        else:
            st.info("No powertrain channels found.")

st.divider()
st.caption(
    "Strategy tabs run on a synthetic multi-lap/multi-compound dataset — building "
    "that from many real lap exports (via `summarize_lap()` in `i2pro_loader.py`) "
    "is the natural next step once multiple laps' worth of real data are on hand. "
    "The Real Lap Analysis tab runs on an actual Spartan Racing SR16 export."
)
