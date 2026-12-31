"""Calculations on session data. Nothing here draws or touches the network."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.interpolate import CubicSpline

from . import data
from .data import optional

GRID_POINTS = 1000
MINI_SECTORS = 25
QUICK_LAP = 1.07  # of the fastest lap of the session

# FastF1 track status codes
SAFETY_CAR = "4"
RED_FLAG = "5"
VIRTUAL_SAFETY_CAR = ("6", "7")


class NoLapError(ValueError):
    """A driver has no timed lap, or no telemetry for it."""


# --- formatting -------------------------------------------------------------


def format_lap_time(value) -> str:
    """90.275 or the equivalent Timedelta -> '1:30.275'."""
    if value is None or pd.isna(value):
        return "–"
    seconds = value.total_seconds() if isinstance(value, pd.Timedelta) else float(value)
    total_ms = round(seconds * 1000)
    minutes, ms = divmod(total_ms, 60_000)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{ms / 1000:06.3f}"
    if minutes:
        return f"{minutes}:{ms / 1000:06.3f}"
    return f"{ms / 1000:.3f}"


# --- one lap against another ------------------------------------------------


@dataclass(frozen=True)
class LapComparison:
    """Two fastest laps resampled onto the same points around the circuit."""

    driver_a: str
    driver_b: str
    lap_a: pd.Series
    lap_b: pd.Series
    distance: np.ndarray
    a: pd.DataFrame
    b: pd.DataFrame
    delta: np.ndarray  # seconds; positive means B is behind A

    @property
    def gap(self) -> float:
        """B's lap time minus A's, in seconds."""
        return (self.lap_b["LapTime"] - self.lap_a["LapTime"]).total_seconds()


def driver_laps(session, driver: str) -> pd.DataFrame:
    return session.laps[session.laps["Driver"] == driver]


def fastest_lap(session, driver: str) -> pd.Series:
    lap = data.fastest_lap(driver_laps(session, driver))
    if lap is None:
        raise NoLapError(f"{driver} did not set a timed lap in this session.")
    return lap


def resample(telemetry: pd.DataFrame, points: int = GRID_POINTS) -> pd.DataFrame:
    """Resample telemetry to evenly spaced fractions of the lap.

    Distance is integrated from speed, so two cars covering the same lap end up
    a few metres apart. Working in fractions of the lap keeps corners aligned.
    """
    if len(telemetry) < 2 or not telemetry["Distance"].max() > 0:
        raise NoLapError("There is no telemetry for this lap.")
    fraction = (telemetry["Distance"] / telemetry["Distance"].max()).to_numpy()
    grid = np.linspace(0, 1, points)
    out = {
        name: np.interp(grid, fraction, telemetry[name].astype(float))
        for name in ("Speed", "Throttle")
    }
    out["X"], out["Y"] = smooth_path(telemetry, fraction, grid)
    out["Seconds"] = np.interp(grid, fraction, telemetry["Time"].dt.total_seconds())
    # Gear and brake are states, so take the nearest sample rather than blending.
    nearest = np.abs(np.subtract.outer(grid, fraction)).argmin(axis=1)
    out["Gear"] = telemetry["nGear"].to_numpy()[nearest]
    out["Brake"] = telemetry["Brake"].to_numpy()[nearest].astype(int)
    return pd.DataFrame(out)


def smooth_path(telemetry, fraction, grid, columns=("X", "Y")) -> tuple[np.ndarray, ...]:
    """Curve through the measured positions.

    FastF1 fills the rows between position samples in straight lines, which
    turns corners into polygons. Fit only the rows that were really measured.
    """
    measured = np.ones(len(telemetry), dtype=bool)
    if "Source" in telemetry:
        measured = (telemetry["Source"] == "pos").to_numpy()
    at, first = np.unique(fraction[measured], return_index=True)
    if len(at) < 10:
        return tuple(np.interp(grid, fraction, telemetry[c].astype(float)) for c in columns)
    # Don't extrapolate past the first and last sample.
    inside = np.clip(grid, at[0], at[-1])
    values = (telemetry[c].to_numpy(dtype=float)[measured][first] for c in columns)
    return tuple(CubicSpline(at, v)(inside) for v in values)


def compare_fastest_laps(session, driver_a: str, driver_b: str) -> LapComparison:
    lap_a, lap_b = fastest_lap(session, driver_a), fastest_lap(session, driver_b)
    tel_a, tel_b = data.lap_telemetry(session, lap_a), data.lap_telemetry(session, lap_b)
    a, b = resample(tel_a), resample(tel_b)
    length = (tel_a["Distance"].max() + tel_b["Distance"].max()) / 2
    return LapComparison(
        driver_a=driver_a,
        driver_b=driver_b,
        # A FastF1 lap holds on to its whole session. Copy the values only, or every
        # cached comparison would keep hundreds of megabytes in memory.
        lap_a=pd.Series(lap_a.to_dict()),
        lap_b=pd.Series(lap_b.to_dict()),
        distance=np.linspace(0, length, GRID_POINTS),
        a=a,
        b=b,
        delta=(b["Seconds"] - a["Seconds"]).to_numpy(),
    )


def mini_sectors(comparison: LapComparison, count: int = MINI_SECTORS) -> pd.DataFrame:
    """Who took less time through each of `count` equal stretches of track.

    `gain_a` is the time A gained on B in that stretch (negative if A lost time).
    """
    edges = np.linspace(0, len(comparison.delta) - 1, count + 1).round().astype(int)
    gain_a = np.diff(comparison.delta[edges])
    return pd.DataFrame(
        {
            "start": edges[:-1],
            "end": edges[1:],
            "gain_a": gain_a,
            "winner": np.where(gain_a >= 0, comparison.driver_a, comparison.driver_b),
        }
    )


def sector_table(comparison: LapComparison) -> pd.DataFrame:
    rows = []
    for number in (1, 2, 3):
        a, b = (lap[f"Sector{number}Time"] for lap in (comparison.lap_a, comparison.lap_b))
        gap = (b - a).total_seconds() if pd.notna(a) and pd.notna(b) else np.nan
        rows.append({"label": f"Sector {number}", "a": a, "b": b, "gap": gap})
    rows.append(
        {
            "label": "Lap",
            "a": comparison.lap_a["LapTime"],
            "b": comparison.lap_b["LapTime"],
            "gap": comparison.gap,
        }
    )
    return pd.DataFrame(rows)


# --- the whole session ------------------------------------------------------


def quick_laps(session, laps):
    """Laps within 107% of the session's fastest, so every driver has the same limit."""
    return laps[laps["LapTime"] < session.laps["LapTime"].min() * QUICK_LAP]


def lap_times(session, driver: str, include_slow: bool = False) -> pd.DataFrame:
    """Lap times with one row per lap, blank where a lap was left out.

    The blanks make line charts break instead of drawing across missing laps.
    """
    laps = driver_laps(session, driver)
    if laps.empty:
        return pd.DataFrame(columns=["LapNumber", "Seconds", "Compound", "Stint", "TyreLife"])
    kept = laps if include_slow else quick_laps(session, laps)
    out = pd.DataFrame(kept[["LapNumber", "Compound", "Stint", "TyreLife"]])
    out["Seconds"] = kept["LapTime"].dt.total_seconds()
    every_lap = np.arange(1, int(laps["LapNumber"].max()) + 1)
    return out.set_index("LapNumber").reindex(every_lap).rename_axis("LapNumber").reset_index()


def stints(session, driver: str | None = None) -> pd.DataFrame:
    """One row per stint: tyre, laps covered, median pace and pace trend."""
    laps = session.laps if driver is None else driver_laps(session, driver)
    quick = set(quick_laps(session, laps).index)
    rows = []
    for (code, stint), group in laps.groupby(["Driver", "Stint"], sort=False):
        clean = group[group.index.isin(quick)]
        seconds = clean["LapTime"].dt.total_seconds()
        trend = np.nan
        if len(clean) >= 5:
            trend = np.polyfit(clean["LapNumber"].astype(float), seconds, 1)[0]
        compound = group["Compound"].iloc[0]
        rows.append(
            {
                "Driver": code,
                "Stint": int(stint),
                "Compound": compound if isinstance(compound, str) and compound else "UNKNOWN",
                "First": int(group["LapNumber"].min()),
                "Last": int(group["LapNumber"].max()),
                "Laps": len(group),
                "Median": seconds.median(),
                "Trend": trend,
            }
        )
    columns = ["Driver", "Stint", "Compound", "First", "Last", "Laps", "Median", "Trend"]
    return pd.DataFrame(rows, columns=columns)


def neutralised_periods(session) -> list[tuple[int, int, str]]:
    """Runs of laps under a safety car, virtual safety car or red flag.

    Back-to-back periods are joined, so a virtual safety car that becomes a full
    one is reported once, as a safety car.
    """
    labels: dict[int, str] = {}
    for number, status in session.laps.groupby("LapNumber")["TrackStatus"]:
        codes = "".join(status.dropna().astype(str))
        # A lapped car can be on lap N long after the leader, so ask for
        # most of the field to have seen the status on this lap.
        share = {c: status.astype(str).str.contains(c).mean() for c in set(codes)}
        if share.get(RED_FLAG, 0) > 0.5:
            labels[int(number)] = "Red flag"
        elif share.get(SAFETY_CAR, 0) > 0.5:
            labels[int(number)] = "Safety car"
        elif max(share.get(c, 0) for c in VIRTUAL_SAFETY_CAR) > 0.5:
            labels[int(number)] = "Virtual safety car"
    severity = ["Virtual safety car", "Safety car", "Red flag"]
    periods: list[tuple[int, int, str]] = []
    for number in sorted(labels):
        if periods and periods[-1][1] == number - 1:
            first, _, label = periods[-1]
            periods[-1] = (first, number, max(label, labels[number], key=severity.index))
        else:
            periods.append((number, number, labels[number]))
    return periods


def positions(session) -> pd.DataFrame:
    """Position at the end of each lap, one column per driver, grid as lap 0."""
    table = session.laps.pivot_table(
        index="LapNumber", columns="Driver", values="Position", aggfunc="last"
    )
    grid = session.results.set_index("Abbreviation")["GridPosition"].reindex(table.columns)
    table.loc[0] = grid.where(grid > 0)  # 0 means a pit lane start
    return table.sort_index()


def is_race(session) -> bool:
    # "Sprint" was the name of the 2021-22 sprint races and is again from 2024.
    return session.name in ("Race", "Sprint")


def is_qualifying(session) -> bool:
    return session.name in ("Qualifying", "Sprint Qualifying", "Sprint Shootout")


def driver_order(session) -> list[str]:
    """Drivers who ran, best result first."""
    ran = set(session.laps["Driver"].dropna())
    ordered = [code for code in session.results["Abbreviation"] if code in ran]
    if session.results["Position"].isna().all():
        best = session.laps.groupby("Driver")["LapTime"].min()
        ordered = list(best.sort_values(na_position="last").index)
    return ordered + sorted(ran - set(ordered))


def classification(session) -> pd.DataFrame:
    """Results as display text, with columns that suit the session type."""
    results = session.results
    best = session.laps.groupby("Driver")["LapTime"].min()
    out = pd.DataFrame(
        {
            "Code": results["Abbreviation"],
            "Driver": results["FullName"],
            "Team": results["TeamName"],
            "Colour": results["TeamColor"],
        }
    ).reset_index(drop=True)
    results = results.reset_index(drop=True)
    best_lap = results["Abbreviation"].map(best)

    if is_race(session):
        out.insert(0, "Pos", [_place(p) for p in results["ClassifiedPosition"]])
        out["Grid"] = [
            "Pit lane" if g == 0 else "–" if pd.isna(g) else str(int(g))
            for g in results["GridPosition"]
        ]
        out["Time"] = _race_times(results)
        out["Best lap"] = best_lap.map(format_lap_time)
        out["Points"] = [f"{p:g}" if pd.notna(p) else "–" for p in results["Points"]]
    elif is_qualifying(session) and results["Position"].notna().any():
        out.insert(0, "Pos", [_place(p) for p in results["Position"]])
        for part in ("Q1", "Q2", "Q3"):
            out[part] = results[part].map(format_lap_time)
    else:
        out["Best lap"] = best_lap.map(format_lap_time)
        gap = (best_lap - best_lap.min()).dt.total_seconds()
        out["Gap"] = ["–" if pd.isna(g) or g == 0 else f"+{g:.3f}" for g in gap]
        out = out.loc[best_lap.sort_values(na_position="last").index].reset_index(drop=True)
        out.insert(0, "Pos", [str(i + 1) for i in range(len(out))])
    return out


def _place(value) -> str:
    names = {"R": "Ret", "D": "DSQ", "E": "Excl", "W": "DNS", "F": "DNQ", "N": "NC"}
    if value is None or pd.isna(value) or value == "":
        return "–"
    try:
        return str(int(float(value)))
    except ValueError:
        return names.get(str(value), str(value))


def _race_times(results: pd.DataFrame) -> list[str]:
    out = []
    for i, (time, status) in enumerate(zip(results["Time"], results["Status"], strict=True)):
        if pd.isna(time):
            out.append(str(status) if pd.notna(status) and status else "–")
        elif i == 0:
            out.append(format_lap_time(time))
        else:
            out.append(f"+{format_lap_time(time)}")
    return out


def conditions(session) -> str:
    """'Air 19 °C, track 29 °C, dry' or an empty string without weather data."""
    weather = optional(session, "weather_data")
    if weather is None or weather.empty:
        return ""
    rain = "some rain" if weather["Rainfall"].any() else "dry"
    return (
        f"Air {weather['AirTemp'].mean():.0f} °C, "
        f"track {weather['TrackTemp'].mean():.0f} °C, {rain}"
    )


def rotate(x, y, degrees: float) -> tuple[np.ndarray, np.ndarray]:
    angle = np.deg2rad(degrees)
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    return x * np.cos(angle) - y * np.sin(angle), x * np.sin(angle) + y * np.cos(angle)
