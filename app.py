import os
import json
import streamlit as st
import pandas as pd
from src.models import ScenarioContext
from src.engine import SimulationEngine

st.set_page_config(page_title="EV Fleet Charging Scheduler", layout="wide")

st.title("⚡ EV Fleet Charging Scheduler")
st.write(
    "A discrete-event scheduling engine designed to resolve vehicle "
    "contention at highway charging bays across the Bengaluru-Kochi mainline."
)

DATA_DIR = "data"
scenario_files = []

if os.path.exists(DATA_DIR):
    scenario_files = [f for f in os.listdir(DATA_DIR) if f.endswith(".json")]
    scenario_files.sort()

if not scenario_files:
    st.error(f"❌ Critical Error: No scenario json files found inside the '{DATA_DIR}/' folder!")
    st.stop()

st.sidebar.header("🕹️ Control Dashboard")
selected_filename = st.sidebar.selectbox(
    "Choose Active Optimization Scenario",
    options=scenario_files,
    format_func=lambda x: x.replace(".json", "").replace("_", " ").title()
)

file_path = os.path.join(DATA_DIR, selected_filename)
with open(file_path, "r") as file:
    raw_json_data = json.load(file)

context = ScenarioContext.from_json_dict(raw_json_data)

st.header("📋 Active Scenario Parameter Configurations")
col1, col2 = st.columns([2, 1])

with col1:
    st.subheader("Scenario Context")
    st.markdown(f"**Name:** {context.scenario_name}")
    st.markdown(f"**Description:** *{context.description}*")

with col2:
    st.subheader("Tuned Soft-Rule Weights")
    st.markdown(f"- **Individual Bus Weight ($W_1$):** `{context.weights.individual}`")
    st.markdown(f"- **Operator Fairness Weight ($W_2$):** `{context.weights.operator}`")
    st.markdown(f"- **Overall Network Weight ($W_3$):** `{context.weights.overall}`")

try:
    engine = SimulationEngine(context=context)
    simulation_results = engine.execute_schedule()
except Exception as err:
    st.error(f"💥 Simulation Engine Interrupted: {str(err)}")
    st.stop()

bus_timelines = simulation_results["bus_timelines"]
station_ledgers = simulation_results["station_ledgers"]

st.markdown("---")
st.header("🚌 Computed Fleet Schedules Output Timelines")
st.write("Expand an individual bus record to trace its physical timeline log from terminal to terminal.")

fwd_col, bwd_col = st.columns(2)

with fwd_col:
    st.subheader("Direction: Bengaluru ➡️ Kochi")
    for bus_id, history_logs in bus_timelines.items():
        if "Bengaluru" in bus_id or "-BK-" in bus_id:
            df_history = pd.DataFrame(history_logs)
            df_display = df_history[["event", "station", "time_str", "battery_km", "wait_minutes"]].copy()
            df_display.columns = ["Milestone Event", "Location", "Timestamp (HH:MM)", "Battery Left (km)", "Wait Time (mins)"]
            
            with st.expander(f"⚙️ {bus_id.upper()} [Operator: {raw_json_data['buses'][0]['operator'].upper() if 'buses' in raw_json_data else 'Fleet'}]"):
                st.dataframe(df_display, use_container_width=True, hide_index=True)

with bwd_col:
    st.subheader("Direction: Kochi ➡️ Bengaluru")
    for bus_id, history_logs in bus_timelines.items():
        if "Kochi" in bus_id or "-KB-" in bus_id:
            df_history = pd.DataFrame(history_logs)
            df_display = df_history[["event", "station", "time_str", "battery_km", "wait_minutes"]].copy()
            df_display.columns = ["Milestone Event", "Location", "Timestamp (HH:MM)", "Battery Left (km)", "Wait Time (mins)"]
            
            with st.expander(f"⚙️ {bus_id.upper()} [Operator: {raw_json_data['buses'][0]['operator'].upper() if 'buses' in raw_json_data else 'Fleet'}]"):
                st.dataframe(df_display, use_container_width=True, hide_index=True)

st.markdown("---")
st.header("🏪 Station Queue Resource Allocation Ledger")
st.write("Detailed arrival timelines, processing windows, and queue backlogs across intermediate infrastructure nodes.")

st_col1, st_col2, st_col3, st_col4 = st.columns(4)
columns_list = [st_col1, st_col2, st_col3, st_col4]
station_names = ["A", "B", "C", "D"]

for column_wrapper, station_id in zip(columns_list, station_names):
    with column_wrapper:
        st.subheader(f"Station Node {station_id}")
        ledger_data = station_ledgers[station_id]
        
        if ledger_data:
            df_ledger = pd.DataFrame(ledger_data)
            st.dataframe(df_ledger, use_container_width=True, hide_index=True)
        else:
            st.info("ℹ️ No charging events recorded at this point.")