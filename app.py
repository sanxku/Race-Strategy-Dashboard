"""
Race Strategy & Telemetry Dashboard
------------------------------------
Interactive analysis of historical telemetry + lap data (lap times, tire
degradation, pit stop windows), with a pit-strategy simulator that turns
degradation curves into a recommended stop plan.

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

from i2pro_loader import load_i2pro_csv, load_laps_summary  # noqa: E402
from tire_model import fit_compound_degradation, degradation_curve_points  # noqa: E402
from strategy_sim import search_best_strategies  # noqa: E402

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")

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
def load_data():
    laps = load_laps_summary(os.path.join(DATA_DIR, "laps_summary.csv"))
    session = load_i2pro_csv(os.path.join(DATA_DIR, "telemetry_raw.csv"))
    return laps, session


laps, session = load_data()

# --- header ------------------------------------------------------------------
st.title("🏁 Race Strategy & Telemetry Dashboard")
st.caption(
    f"{session.metadata.get('Venue', 'Unknown Venue')} · "
    f"{session.metadata.get('Vehicle', '')} · "
    f"{session.metadata.get('Session', '')} · "
    f"Sample rate: {session.metadata.get('Sample Rate', 'n/a')}"
)

tab_overview, tab_deg, tab_strategy, tab_telemetry = st.tabs(
    ["📊 Session Overview", "🛞 Tire Degradation", "⛽ Pit Strategy Simulator", "📈 Telemetry Explorer"]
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
# TAB 4: Telemetry Explorer
# =============================================================================
with tab_telemetry:
    st.subheader("Lap-by-lap channel traces")
    lap_choice = st.selectbox("Select a lap", sorted(session.data["Lap"].dropna().unique().astype(int)))
    lap_df = session.data[session.data["Lap"] == lap_choice]

    channel_options = ["GPS_Speed", "Throttle_Pos", "Brake_Pos", "RPM", "Lat_Acc", "Lon_Acc"]
    chosen = st.multiselect("Channels", channel_options, default=["GPS_Speed", "Throttle_Pos", "Brake_Pos"])

    fig4 = go.Figure()
    for ch in chosen:
        fig4.add_trace(go.Scatter(x=lap_df["Distance"], y=lap_df[ch], mode="lines", name=ch))
    fig4.update_layout(
        title=f"Lap {lap_choice} — channel traces vs. distance",
        xaxis_title="Distance (m)", template="plotly_dark", height=450,
    )
    st.plotly_chart(fig4, use_container_width=True)

    tire_cols = ["Tire_Temp_FL", "Tire_Temp_FR", "Tire_Temp_RL", "Tire_Temp_RR"]
    fig5 = go.Figure()
    for tc in tire_cols:
        fig5.add_trace(go.Scatter(x=lap_df["Distance"], y=lap_df[tc], mode="lines", name=tc))
    fig5.update_layout(
        title=f"Lap {lap_choice} — tire temperatures", xaxis_title="Distance (m)",
        yaxis_title="°C", template="plotly_dark", height=350,
    )
    st.plotly_chart(fig5, use_container_width=True)

st.divider()
st.caption(
    "Built to parse AiM i2 Pro telemetry exports (metadata header + units row + "
    "high-frequency channel data). Sample data included is synthetic; see README "
    "for how to point this at real session CSVs."
)
