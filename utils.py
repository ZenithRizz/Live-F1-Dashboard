import fastf1
import os
os.makedirs('cache', exist_ok=True)
fastf1.Cache.enable_cache('cache')

def load_session(year, race, session_type):
    session = fastf1.get_session(year, race, session_type)
    session.load()
    return session

def get_results(session):
    return session.results[['Position','Abbreviation','TeamName']]

def get_drivers(session):
    return session.laps['Driver'].unique()

import matplotlib.pyplot as plt
import numpy as np


def plot_lap_times(session, d1, d2):
    laps = session.laps.copy()
    laps['LapTimeSeconds'] = laps['LapTime'].dt.total_seconds()    
    driver1_laps = laps.pick_drivers(d1).pick_quicklaps()
    driver2_laps = laps.pick_drivers(d2).pick_quicklaps()

    fig, ax = plt.subplots(figsize=(10,5))
    ax.plot(driver1_laps['LapNumber'], driver1_laps['LapTimeSeconds'], marker='o', label=d1)
    ax.plot(driver2_laps['LapNumber'], driver2_laps['LapTimeSeconds'], marker='o', label=d2)

    ax.set_xlabel("Lap Number")
    ax.set_ylabel("Lap Time (s)")
    ax.set_title(f"{d1} vs {d2} Lap Times")
    ax.legend()
    ax.grid()

    return fig

def plot_speed_comparison(session, d1, d2):
    lap1 = session.laps.pick_drivers(d1).pick_fastest()
    lap2 = session.laps.pick_drivers(d2).pick_fastest()
    
    if lap1 is None or lap2 is None:
        raise ValueError(f"No valid laps found for one or both drivers: {d1}, {d2}")

    tel1 = lap1.get_car_data().add_distance()
    tel2 = lap2.get_car_data().add_distance()    
    fig, ax = plt.subplots(figsize=(10,5))

    ax.plot(tel1['Distance'], tel1['Speed'], label=d1)
    ax.plot(tel2['Distance'], tel2['Speed'], label=d2)

    ax.set_xlabel("Distance")
    ax.set_ylabel("Speed")
    ax.set_title("Speed Comparison")
    ax.legend()
    ax.grid()

    return fig

def plot_heatmap(session, d1, d2):
    lap1 = session.laps.pick_drivers(d1).pick_fastest()
    lap2 = session.laps.pick_drivers(d2).pick_fastest()
    
    if lap1 is None or lap2 is None:
        raise ValueError(f"No valid laps found for one or both drivers: {d1}, {d2}")

    tel1 = lap1.get_telemetry()
    tel2 = lap2.get_telemetry()
    fig, axes = plt.subplots(1, 2, figsize=(12,6))

    sc1 = axes[0].scatter(tel1['X'], tel1['Y'], c=tel1['Speed'], cmap='coolwarm')
    plt.colorbar(sc1, ax=axes[0], label="Speed")
    axes[0].set_title(f"{d1} Track Heatmap")
    axes[0].axis('equal')

    sc2 = axes[1].scatter(tel2['X'], tel2['Y'], c=tel2['Speed'], cmap='coolwarm')
    plt.colorbar(sc2, ax=axes[1], label="Speed")
    axes[1].set_title(f"{d2} Track Heatmap")
    axes[1].axis('equal')

    fig.tight_layout()
    return fig


def plot_dominance(session, d1, d2):
    lap1 = session.laps.pick_drivers(d1).pick_fastest()
    lap2 = session.laps.pick_drivers(d2).pick_fastest()
    
    if lap1 is None or lap2 is None:
        raise ValueError(f"No valid laps found for one or both drivers: {d1}, {d2}")

    tel1 = lap1.get_telemetry().add_distance()
    tel2 = lap2.get_telemetry().add_distance()

    common_distance = np.linspace(0, max(tel1['Distance'].max(), tel2['Distance'].max()), 500)

    speed1 = np.interp(common_distance, tel1['Distance'], tel1['Speed'])
    speed2 = np.interp(common_distance, tel2['Distance'], tel2['Speed'])

    x = np.interp(common_distance, tel1['Distance'], tel1['X'])
    y = np.interp(common_distance, tel1['Distance'], tel1['Y'])

    delta = speed1 - speed2

    fig, ax = plt.subplots(figsize=(6,6))

    for i in range(len(x)-1):
        color = 'red' if delta[i] > 0 else 'blue'
        ax.plot(x[i:i+2], y[i:i+2], color=color)

    ax.set_title(f"{d1} vs {d2} Track Dominance")
    ax.axis('equal')

    return fig