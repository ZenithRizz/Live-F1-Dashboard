"""Track replay: packs a session's car positions for the player in replay.html."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import theme
from .analysis import is_race, smooth_path
from .data import Circuit, car_positions, fastest_lap, lap_telemetry, optional

HEIGHT = 700
SAMPLES_PER_SECOND = 2
TRACK_POINTS = 700
MISSING = -32768  # marks "no position" in the packed samples
LONGEST_GAP = 5.0  # seconds without data before a car is hidden
LONGEST_LAST_LAP = 150  # seconds a car can keep going after its last timed lap

FLAGS = {
    "2": "Yellow flag",
    "4": "Safety car",
    "5": "Red flag",
    "6": "Virtual safety car",
    "7": "Virtual safety car",
}

TEMPLATE = Path(__file__).with_name("replay.html")


def _seconds(values) -> np.ndarray:
    return pd.to_timedelta(pd.Series(values)).dt.total_seconds().to_numpy(dtype=float)


def resample_positions(position: pd.DataFrame, times: np.ndarray) -> np.ndarray:
    """X and Y in metres at each time, NaN where the feed had nothing."""
    # The feed reports exactly (0, 0, 0) when it has no fix on a car.
    known = position[(position[["X", "Y", "Z"]] != 0).any(axis=1) & position["X"].notna()]
    if len(known) < 2:
        return np.full((len(times), 2), np.nan)
    at = _seconds(known["SessionTime"])
    out = np.column_stack([np.interp(times, at, known[c].astype(float) / 10) for c in ("X", "Y")])
    after = np.clip(np.searchsorted(at, times), 1, len(at) - 1)
    hidden = (at[after] - at[after - 1] > LONGEST_GAP) | (times < at[0]) | (times > at[-1])
    out[hidden] = np.nan
    return out


def pack(xy: np.ndarray) -> str:
    """Base64 of little-endian int16 pairs, in steps of 20 cm (enough for 6.5 km each way)."""
    scaled = np.where(np.isnan(xy), MISSING, np.round(xy * 5))
    return base64.b64encode(scaled.astype("<i2").tobytes()).decode()


def reference_track(session) -> np.ndarray:
    """The circuit as X, Y, Z in metres, from the fastest lap of the session."""
    telemetry = lap_telemetry(session, fastest_lap(session.laps))
    fraction = (telemetry["Distance"] / telemetry["Distance"].max()).to_numpy()
    grid = np.linspace(0, 1, TRACK_POINTS, endpoint=False)
    track = np.column_stack(smooth_path(telemetry, fraction, grid, ("X", "Y", "Z"))) / 10
    track[:, 2] -= track[:, 2].min()
    return track


def view_angle(track: np.ndarray, circuit: Circuit) -> float:
    """Compass direction the camera faces, in radians."""
    if circuit.rotation:
        return np.pi / 2 - np.deg2rad(circuit.rotation)
    # No official orientation: lay the longest side of the circuit across the screen.
    flat = track[:, :2] - track[:, :2].mean(axis=0)
    long_side = np.linalg.eigh(flat.T @ flat)[1][:, -1]
    return float(np.arctan2(long_side[1], long_side[0]) + np.pi / 2)


def flag_periods(track_status: pd.DataFrame, start: float, end: float) -> list[list]:
    """[from, to, label] in replay seconds for everything but a clear track."""
    if track_status is None or track_status.empty:
        return []
    times = list(_seconds(track_status["Time"])) + [end]
    periods: list[list] = []
    for code, begin, finish in zip(track_status["Status"], times, times[1:], strict=False):
        label = FLAGS.get(str(code))
        begin, finish = max(begin, start) - start, min(finish, end) - start
        if not label or finish <= begin:
            continue
        if periods and periods[-1][2] == label and begin - periods[-1][1] < 0.5:
            periods[-1][1] = finish
        else:
            periods.append([begin, finish, label])
    return periods


def _pit_lane(session, positions: dict[str, np.ndarray], start: float) -> list:
    """The path of one ordinary stop, or nothing if there wasn't one."""
    laps = session.laps
    for _, lap in laps[laps["PitInTime"].notna()].iterrows():
        following = laps[
            (laps["Driver"] == lap["Driver"]) & (laps["LapNumber"] == lap["LapNumber"] + 1)
        ]
        if following.empty or pd.isna(following["PitOutTime"].iloc[0]):
            continue
        begin = lap["PitInTime"].total_seconds() - start
        finish = following["PitOutTime"].iloc[0].total_seconds() - start
        path = positions.get(lap["Driver"])
        if path is None or not 10 < finish - begin < 45:
            continue
        # The timing lines sit inside the pit lane, so include the way in and out.
        begin, finish = max(begin - 5, 0), finish + 5
        part = path[int(begin * SAMPLES_PER_SECOND) : int(finish * SAMPLES_PER_SECOND) + 1]
        if len(part) and not np.isnan(part).any():
            return part.round(1).tolist()
    return []


def _stopped_at(path: np.ndarray, last_lap: float) -> float:
    """When a retired car came to rest, in replay seconds.

    Looks only a little past its last timed lap, since a car on a recovery truck
    moves too.
    """
    first = int(max(last_lap, 0) * SAMPLES_PER_SECOND)
    part = path[first : first + LONGEST_LAST_LAP * SAMPLES_PER_SECOND]
    moving = np.flatnonzero(np.hypot(*np.diff(part, axis=0).T) > 1)
    return last_lap if not len(moving) else (first + moving[-1] + 1) / SAMPLES_PER_SECOND


def _start(session) -> float:
    status = optional(session, "session_status")
    if status is not None and not status.empty:
        started = status.loc[status["Status"] == "Started", "Time"]
        if not started.empty:
            return float(started.iloc[0].total_seconds())
    return float(session.laps["LapStartTime"].min().total_seconds())


def build(session, circuit: Circuit) -> dict:
    """Everything the player needs, as plain JSON-ready values."""
    laps, race = session.laps, is_race(session)
    start = _start(session)
    end = float(laps["Time"].max().total_seconds()) + 15
    times = np.arange(start, end, 1 / SAMPLES_PER_SECOND)
    winner_finish = laps.loc[laps["LapNumber"] == laps["LapNumber"].max(), "Time"].min()

    feeds = car_positions(session, [str(n) for n in laps["DriverNumber"].unique()])
    drivers, paths = [], {}
    for result in session.results.itertuples():
        own = laps[laps["Driver"] == result.Abbreviation]
        feed = feeds.get(str(result.DriverNumber))
        if own.empty or feed is None:
            continue
        path = resample_positions(feed, times)
        paths[result.Abbreviation] = path
        timed = own[own["Time"].notna()].sort_values("LapNumber")
        last = timed["Time"].max()
        # No timed lap at all means the car stopped on the first one.
        last_lap = last.total_seconds() - start if pd.notna(last) else 0.0
        retired = race and last_lap < winner_finish.total_seconds() - start - 1
        colour = str(result.TeamColor)
        grid = result.GridPosition
        drivers.append(
            {
                "code": result.Abbreviation,
                "name": str(result.FullName),
                "team": str(result.TeamName) if pd.notna(result.TeamName) else "Unknown team",
                "colour": f"#{colour}"
                if len(colour) == 6 and colour.isalnum()
                else theme.LIGHT.faint,
                "grid": int(grid) if pd.notna(grid) and grid > 0 else 99,
                "xy": pack(path),
                # lap number, time it ended, lap time, tyre
                "laps": [
                    [
                        int(lap.LapNumber),
                        round(lap.Time.total_seconds() - start, 3),
                        round(lap.LapTime.total_seconds(), 3) if pd.notna(lap.LapTime) else None,
                        theme.compound(lap.Compound)[0],
                    ]
                    for lap in timed.itertuples()
                ],
                "pitIn": [round(t - start, 1) for t in _seconds(own["PitInTime"].dropna())],
                "pitOut": [round(t - start, 1) for t in _seconds(own["PitOutTime"].dropna())],
                "out": round(_stopped_at(path, last_lap), 1) if retired else None,
            }
        )
    if not drivers:
        raise ValueError("No car positions in this session.")

    track = reference_track(session)
    corners = []
    if not circuit.corners.empty:
        corners = [
            [f"{int(c.Number)}{c.Letter or ''}", round(c.X / 10, 1), round(c.Y / 10, 1)]
            for c in circuit.corners.itertuples()
        ]
    return {
        "race": race,
        "rate": SAMPLES_PER_SECOND,
        "samples": len(times),
        "duration": round((len(times) - 1) / SAMPLES_PER_SECOND, 1),
        "totalLaps": int(laps["LapNumber"].max()),
        "track": track.round(1).tolist(),
        "angle": round(view_angle(track, circuit), 4),
        "corners": corners,
        "pitLane": _pit_lane(session, paths, start),
        "flags": flag_periods(optional(session, "track_status"), start, end),
        "tyres": dict(theme.COMPOUNDS.values()),
        "drivers": drivers,
    }


def render(payload: dict, key: str, driver_a: str, driver_b: str, dark: bool = False) -> str:
    """The player page. `key` lets it resume when the chosen drivers change."""
    # Escaping "<" keeps names from the feed from ever closing the script tag.
    extra = {"key": key, "chosen": [driver_a, driver_b], "dark": dark}
    text = json.dumps(payload | extra, allow_nan=False)
    return TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", text.replace("<", "\\u003c"))
