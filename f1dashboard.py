import fastf1
import pandas as pd
import matplotlib.pyplot as plt

import os
CACHE_DIR = os.environ.get('FASTF1_CACHE', './cache')
os.makedirs(CACHE_DIR, exist_ok=True)
fastf1.Cache.enable_cache(CACHE_DIR)
# Enable caching since FastF1 downloads large telemetry data
year = int(input("Enter season year: "))
schedule = fastf1.get_event_schedule(year)
events = schedule[['RoundNumber','EventName']]

#display all the races in the sequential order
for i, row in events.iterrows():
    print(f"{row['RoundNumber']}: {row['EventName']}")

round_number = int(input("Select race round number: "))
matching = events.loc[events['RoundNumber'] == round_number, 'EventName']
if matching.empty:
    raise ValueError(f"Round {round_number} not found in the {year} schedule")
race_name = matching.values[0]
print("Selected Race:", race_name)

session_type = input("Session (R = Race, Q = Qualifying, FP1/FP2/FP3): ")

session = fastf1.get_session(year, race_name, session_type)
session.load()

#session.laps.head() #verify data loaded

results = session.results
results[['Position','DriverNumber','Abbreviation','TeamName']]

fastest_lap = session.laps.pick_fastest()
print("Fastest Lap Driver:", fastest_lap['Driver'])
print("Lap Time:", fastest_lap['LapTime'])

#fastest laps of each drivers
driver_fastest_laps = session.laps.groupby('Driver')['LapTime'].min().sort_values()
lap_table = driver_fastest_laps.reset_index()
lap_table.columns = ['Driver','FastestLapTime']
lap_table

laps = session.laps
laps.head()
laps['LapTimeSeconds'] = laps['LapTime'].dt.total_seconds()

driver = input("Enter driver code (eg: VER, HAM, NOR):")

driver_laps = laps.pick_drivers(driver).pick_quicklaps()  #cleans invalid laps
driver_laps.head()

plt.figure(figsize=(12,6))
plt.plot(driver_laps['LapNumber'], driver_laps['LapTimeSeconds'], marker='o')

plt.xlabel("Lap Number")
plt.ylabel("Lap Time (seconds)")
plt.title(f"{driver} Clean Lap Time Progression in {race_name}")

plt.grid()

plt.show()

compounds = driver_laps['Compound']

plt.figure(figsize=(12,6))

for compound in compounds.unique():
    subset = driver_laps[driver_laps['Compound'] == compound]
    plt.scatter(subset['LapNumber'], subset['LapTimeSeconds'], label=compound)

plt.xlabel("Lap Number")
plt.ylabel("Lap Time (seconds)")
plt.title(f"{driver} Lap Times by Tyre Compound in {race_name}")

plt.legend()
plt.grid()

plt.show()

driver1 = input("Enter Driver 1 (e.g. VER): ")
driver2 = input("Enter Driver 2 (e.g. HAM): ")
driver1 = driver1.strip().upper()
driver2 = driver2.strip().upper()
lap1 = session.laps.pick_drivers(driver1).pick_fastest()
lap2 = session.laps.pick_drivers(driver2).pick_fastest()
if lap1 is None or lap2 is None:
    raise ValueError(f"Could not find fastest lap for one of the drivers")
tel1 = lap1.get_car_data().add_distance() #extracting telemetry of drivers we are gonna compare
tel2 = lap2.get_car_data().add_distance()
import matplotlib.pyplot as plt

plt.figure(figsize=(12,6))

plt.plot(tel1['Distance'], tel1['Speed'], label=driver1)
plt.plot(tel2['Distance'], tel2['Speed'], label=driver2)

plt.xlabel("Distance")
plt.ylabel("Speed")
plt.title(f"{driver1} vs {driver2} Speed Comparison")

plt.legend()
plt.grid()

plt.show()

lap = session.laps.pick_drivers(driver1).pick_fastest()
telemetry = lap.get_telemetry()
import matplotlib.pyplot as plt

plt.figure(figsize=(6,6))

plt.plot(telemetry['X'], telemetry['Y'])

plt.title(f"Track Layout of {race_name}")
plt.axis('equal')
plt.show()

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

plt.figure(figsize=(8,8))

sc = plt.scatter(
    telemetry['X'],
    telemetry['Y'],
    c=telemetry['Speed'],
    cmap='coolwarm'
)

# Colorbar (continuous speed scale)
cbar = plt.colorbar(sc)
cbar.set_label("Speed")

# Custom legend for interpretation
legend_elements = [
    Line2D([0], [0], marker='o', color='w', label='Slow corners',
           markerfacecolor='blue', markersize=10),
    Line2D([0], [0], marker='o', color='w', label='Medium speed',
           markerfacecolor='white', markersize=10, markeredgecolor='gray'),
    Line2D([0], [0], marker='o', color='w', label='High-speed straights',
           markerfacecolor='red', markersize=10)
]
plt.legend(handles=legend_elements, loc='upper right')

plt.title(f"{driver1} {race_name} Speed Heatmap")

plt.axis('equal')
plt.show()

