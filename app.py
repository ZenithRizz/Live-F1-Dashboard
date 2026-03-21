import streamlit as st
import fastf1
from utils import load_session, get_results, get_drivers

st.title("F1 Telemetry Dashboard")

year = st.number_input("Year", min_value=1950, max_value=2100, value=2023, step=1)

@st.cache_data
def get_schedule(year):
    return fastf1.get_event_schedule(year)

schedule = get_schedule(int(year))
race = st.selectbox("Race", schedule['EventName'])
session_type = st.selectbox("Session", ['R','Q'])

if st.button("Load Data"):
    try:
        with st.spinner("Loading session data..."):
            loaded_session = load_session(int(year), race, session_type)

        st.session_state.session = loaded_session
        st.session_state.drivers = list(get_drivers(loaded_session))
        st.success("Data Loaded!")
    except Exception as e:
        st.session_state.pop("session", None)
        st.session_state.pop("drivers", None)
        st.error(f"Could not load session data. Please try again. Details: {e}")

from utils import (
    plot_lap_times,
    plot_speed_comparison,
    plot_heatmap,
    plot_dominance
)
if "session" in st.session_state:
    session = st.session_state.session
    drivers = st.session_state.drivers

    st.subheader("Race Results")
    st.dataframe(get_results(session))

    default_driver2_index = 1 if len(drivers) > 1 else 0
    driver1 = st.selectbox("Driver 1", drivers, key="driver1")
    driver2 = st.selectbox("Driver 2", drivers, index=default_driver2_index, key="driver2")

    st.subheader("Lap Time Analysis")
    fig1 = plot_lap_times(session, driver1, driver2)
    st.pyplot(fig1)

    st.subheader("Speed Comparison")
    fig2 = plot_speed_comparison(session, driver1, driver2)
    st.pyplot(fig2)

    st.subheader("Track Heatmap")
    fig3 = plot_heatmap(session, driver1, driver2)
    st.pyplot(fig3)

    st.subheader("Track Dominance")
    fig4 = plot_dominance(session, driver1, driver2)
    st.pyplot(fig4)
else:
    st.info("Select event settings and click Load Data to start analysis.")