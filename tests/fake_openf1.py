"""Answers OpenF1 requests using the official feed of an included race.

Replies follow the field names, types and gaps seen in real OpenF1 replies, so
the converted session can be checked against the official one.
"""

import re

import pandas as pd

MESSAGES = [
    ("14:03:09.766", "SessionStatus", None, None, None, "SESSION STARTED"),
    ("14:03:10", "Flag", "GREEN", "Track", None, "GREEN LIGHT - PIT EXIT OPEN"),
    ("14:52:47", "Flag", "YELLOW", "Sector", 6, "YELLOW IN TRACK SECTOR 6"),
    ("14:52:49", "Flag", "DOUBLE YELLOW", "Sector", 6, "DOUBLE YELLOW IN TRACK SECTOR 6"),
    ("14:52:54", "SafetyCar", None, None, None, "VIRTUAL SAFETY CAR DEPLOYED"),
    ("14:53:20", "Flag", "YELLOW", "Sector", 5, "YELLOW IN TRACK SECTOR 5"),
    ("14:54:18", "SafetyCar", None, None, None, "SAFETY CAR DEPLOYED"),
    ("15:04:08", "Flag", "CLEAR", "Sector", 5, "CLEAR IN TRACK SECTOR 5"),
    ("15:04:10", "Flag", "CLEAR", "Sector", 6, "CLEAR IN TRACK SECTOR 6"),
    ("15:05:22", "SafetyCar", None, None, None, "SAFETY CAR IN THIS LAP"),
    ("15:06:52", "Flag", "CLEAR", "Track", None, "TRACK CLEAR"),
    ("15:28:27", "Flag", "CHEQUERED", "Track", None, "CHEQUERED FLAG"),
]


def iso(value):
    return None if pd.isna(value) else f"{pd.Timestamp(value).isoformat()}+00:00"


def number(value):
    return None if pd.isna(value) else float(value)


class FakeOpenF1:
    """Use `download` in place of Client._download."""

    def __init__(self, official):
        self.s, self.asked = official, []

    def download(self, address: str) -> list[dict]:
        endpoint, query = address.removeprefix("https://api.openf1.org/v1/").split("?")
        filters = dict(re.findall(r"([a-z_]+)(?:>=|<=|=)([^&]+)", query))
        dates = dict((sign, value) for sign, value in re.findall(r"date(>=|<=)([^&]+)", query))
        self.asked.append(endpoint)
        return getattr(self, endpoint)(filters, dates)

    def sessions(self, filters, dates):
        base = {"meeting_key": 1214, "circuit_key": 2, "year": 2023, "is_cancelled": False}
        times = {"Qualifying": (9122, "08T14", "08T15"), "Race": (9126, "09T14", "09T16")}
        return [
            base
            | {
                "session_key": key,
                "session_name": name,
                "date_start": f"2023-07-{start}:00:00+00:00",
                "date_end": f"2023-07-{end}:00:00+00:00",
            }
            for name, (key, start, end) in times.items()
        ]

    def drivers(self, filters, dates):
        return [
            {
                "driver_number": int(r.DriverNumber),
                "name_acronym": r.Abbreviation,
                "first_name": r.FirstName,
                "last_name": r.LastName,
                "full_name": f"{r.FirstName} {r.LastName.upper()}",
                "team_name": r.TeamName,
                "team_colour": r.TeamColor,
            }
            for r in self.s.results.itertuples()
        ]

    def laps(self, filters, dates):
        rows = []
        for lap in self.s.laps.itertuples():
            rows.append(
                {
                    "driver_number": int(lap.DriverNumber),
                    "lap_number": int(lap.LapNumber),
                    "date_start": iso(lap.LapStartDate),
                    "lap_duration": number(lap.LapTime.total_seconds()),
                    "duration_sector_1": number(lap.Sector1Time.total_seconds()),
                    "duration_sector_2": number(lap.Sector2Time.total_seconds()),
                    "duration_sector_3": number(lap.Sector3Time.total_seconds()),
                    "is_pit_out_lap": bool(pd.notna(lap.PitOutTime)),
                }
            )
        return rows

    def stints(self, filters, dates):
        rows = []
        for (driver, stint), g in self.s.laps.groupby(["DriverNumber", "Stint"]):
            rows.append(
                {
                    "driver_number": int(driver),
                    "stint_number": int(stint),
                    "lap_start": int(g["LapNumber"].min()),
                    "lap_end": int(g["LapNumber"].max()),
                    "compound": g["Compound"].iloc[0],
                    "tyre_age_at_start": int(g["TyreLife"].iloc[0] - 1),
                }
            )
        return rows

    def pit(self, filters, dates):
        rows, laps = [], self.s.laps
        for lap in laps[laps["PitInTime"].notna()].itertuples():
            after = laps[(laps["Driver"] == lap.Driver) & (laps["LapNumber"] == lap.LapNumber + 1)]
            if after.empty or pd.isna(after["PitOutTime"].iloc[0]):
                continue
            leave = after["PitOutTime"].iloc[0]
            lane = round((leave - lap.PitInTime).total_seconds(), 1)
            rows.append(
                {
                    "driver_number": int(lap.DriverNumber),
                    "lap_number": int(lap.LapNumber),
                    "date": iso(self.s.t0_date + leave),
                    "lane_duration": lane,
                    "pit_duration": lane,
                    "stop_duration": None,
                }
            )
        return rows

    def race_control(self, filters, dates):
        names = ("date", "category", "flag", "scope", "sector", "message")
        rows = [dict(zip(names, row, strict=True)) for row in MESSAGES]
        return [row | {"date": f"2023-07-09T{row['date']}+00:00"} for row in rows]

    def session_result(self, filters, dates):
        rows = []
        for i, r in enumerate(self.s.results.itertuples()):
            time = number(r.Time.total_seconds()) if pd.notna(r.Time) else None
            rows.append(
                {
                    "driver_number": int(r.DriverNumber),
                    "position": None if r.ClassifiedPosition == "R" else int(r.Position),
                    "number_of_laps": int((self.s.laps["Driver"] == r.Abbreviation).sum()),
                    "points": number(r.Points),
                    "dnf": r.Status == "Retired",
                    "dns": False,
                    "dsq": False,
                    "duration": time,
                    "gap_to_leader": 0 if i == 0 else time,
                }
            )
        return rows[::-1]

    def starting_grid(self, filters, dates):
        assert filters["session_key"] == "9122"
        return [
            {"driver_number": int(r.DriverNumber), "position": int(r.GridPosition)}
            for r in self.s.results.itertuples()
        ]

    def weather(self, filters, dates):
        return [
            {
                "date": iso(self.s.t0_date + r.Time),
                "air_temperature": r.AirTemp,
                "track_temperature": r.TrackTemp,
                "rainfall": int(r.Rainfall),
            }
            for r in self.s.weather_data.itertuples()
        ]

    def _during(self, table, dates):
        inside = (table["Date"] >= dates[">="]) & (table["Date"] <= dates["<="])
        return table[inside]

    def car_data(self, filters, dates):
        rows = self._during(self.s.car_data[filters["driver_number"]], dates)
        return [
            {
                "date": iso(r.Date),
                "speed": int(r.Speed),
                "throttle": int(r.Throttle),
                "n_gear": int(r.nGear),
                "brake": 100 if r.Brake else 0,
            }
            for r in rows.itertuples()
        ]

    def location(self, filters, dates):
        rows = self._during(self.s.pos_data[filters["driver_number"]], dates)
        return [
            {"date": iso(r.Date), "x": int(r.X), "y": int(r.Y), "z": int(r.Z)}
            for r in rows.itertuples()
        ]
