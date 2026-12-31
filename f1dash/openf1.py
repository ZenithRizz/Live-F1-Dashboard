"""Sessions from OpenF1 (openf1.org), which is free and needs no login.

It covers 2023 onwards. A session here offers the same attributes as a FastF1
one, so the rest of the app doesn't need to know which source it came from.
Lap data arrives up front. Telemetry and car positions are much bigger, so they
are only fetched when something on the page asks for them.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import re
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import requests

log = logging.getLogger(__name__)

URL = "https://api.openf1.org/v1/"
FIRST_SEASON = 2023

# The free limits are 3 requests a second and 30 a minute.
LIMITS = ((3, 1.0), (30, 60.0))
TIMEOUT = (10, 60)  # seconds to connect, seconds between bytes
ATTEMPTS = 4

# Results are often corrected in the hours after a session, so keep nothing on
# disk until they have settled.
SETTLED_AFTER = timedelta(hours=12)


class OpenF1Error(RuntimeError):
    """Something went wrong that the message explains to the reader."""


# --- requests ---------------------------------------------------------------


class RateLimiter:
    """Holds callers back until they fit within every (count, seconds) limit."""

    def __init__(self, limits=LIMITS, clock=time.monotonic, sleep=time.sleep):
        self._limits, self._clock, self._sleep = limits, clock, sleep
        self._sent: deque[float] = deque(maxlen=max(count for count, _ in limits))
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now, ready = self._clock(), 0.0
            for count, seconds in self._limits:
                if len(self._sent) >= count:
                    ready = max(ready, self._sent[-count] + seconds)
            if ready > now:
                self._sleep(ready - now)
            self._sent.append(max(now, ready))


class Client:
    def __init__(self, cache_dir: Path | None = None):
        self._cache_dir = cache_dir
        self._limiter = RateLimiter()

    def get(self, endpoint: str, keep: bool = False, **filters) -> list[dict]:
        """Rows from an endpoint. `keep` stores them on disk for next time.

        End a filter's name with `_from` or `_to` for a range.
        """
        parts = []
        for name, value in filters.items():
            field, sign = name, "="
            if name.endswith("_from"):
                field, sign = name.removesuffix("_from"), ">="
            elif name.endswith("_to"):
                field, sign = name.removesuffix("_to"), "<="
            parts.append(f"{field}{sign}{value}")
        address = f"{URL}{endpoint}?{'&'.join(parts)}"

        path = None
        if keep and self._cache_dir is not None:
            name = hashlib.sha256(address.encode()).hexdigest()[:24]
            path = self._cache_dir / f"{endpoint}-{name}.json.gz"
            try:
                return json.loads(gzip.decompress(path.read_bytes()))
            except FileNotFoundError:
                pass
            except (OSError, EOFError, ValueError):
                log.warning("Ignoring a damaged file in the cache: %s", path)

        rows = self._download(address)
        if path is not None and rows:
            path.parent.mkdir(parents=True, exist_ok=True)
            # Write to one side first, so a crash can't leave half a file.
            part = path.with_suffix(f".{threading.get_ident()}.part")
            part.write_bytes(gzip.compress(json.dumps(rows).encode(), 5))
            os.replace(part, path)
        return rows

    def _download(self, address: str) -> list[dict]:
        for attempt in range(ATTEMPTS):
            self._limiter.wait()
            try:
                reply = requests.get(address, timeout=TIMEOUT)
            except requests.RequestException as error:
                log.warning("OpenF1 request failed: %s", error)
                time.sleep(2**attempt)
                continue
            if reply.status_code == 404:  # its way of saying "no rows"
                return []
            if reply.status_code in (401, 403):
                raise OpenF1Error(
                    "OpenF1 closes its free access while an F1 session is running. "
                    "Try again about half an hour after it ends."
                )
            if reply.status_code == 429 or reply.status_code >= 500:
                log.warning("OpenF1 answered %s", reply.status_code)
                try:
                    pause = float(reply.headers.get("Retry-After", ""))
                except ValueError:
                    pause = 5.0 * (attempt + 1)
                time.sleep(min(pause, 60))
                continue
            if not reply.ok:
                raise OpenF1Error(f"OpenF1 refused the request (error {reply.status_code}).")
            try:
                rows = reply.json()
            except ValueError:
                log.warning("OpenF1 sent something other than data")
                continue
            return rows if isinstance(rows, list) else []
        raise OpenF1Error("OpenF1 isn't answering right now. Try again in a minute.")


# --- turning rows into tables -----------------------------------------------


def _table(rows: list[dict], columns: tuple[str, ...]) -> pd.DataFrame:
    """Rows with exactly these columns, whatever the reply left out."""
    return pd.DataFrame(rows).reindex(columns=list(columns))


def _dates(values) -> pd.Series:
    parsed = pd.to_datetime(pd.Series(values, dtype="object"), format="ISO8601", utc=True)
    return parsed.dt.tz_localize(None)


def _seconds(values) -> pd.Series:
    return pd.to_timedelta(pd.to_numeric(values, errors="coerce"), unit="s")


def track_status(messages: list[dict], zero: pd.Timestamp) -> pd.DataFrame:
    """Race control messages as FastF1's track status codes.

    1 clear, 2 yellow, 4 safety car, 5 red flag, 6 virtual safety car.
    """
    if not messages:
        return pd.DataFrame({"Time": pd.to_timedelta([]), "Status": []})
    table = _table(messages, ("date", "category", "flag", "scope", "sector", "message"))
    table["date"] = _dates(table["date"])
    # A red flag and the all-clear for its yellow sectors share a timestamp.
    table = table.sort_values("date", kind="stable")

    red, car, yellow = False, "", set()
    times, codes = [table["date"].iloc[0]], ["1"]
    for row in table.itertuples():
        message, flag = str(row.message).upper(), str(row.flag).upper()
        whole_track = str(row.scope).upper() == "TRACK"
        if row.category == "SafetyCar":
            virtual = "VIRTUAL" in message or "VSC" in message
            if "DEPLOYED" in message:
                car = "6" if virtual else "4"
            elif virtual and "ENDING" in message:
                car = ""
        elif flag == "RED":
            red, car, yellow = True, "", set()
        elif flag in ("GREEN", "CLEAR") and whole_track:
            red, car, yellow = False, "", set()
        elif flag == "CLEAR":
            yellow.discard(row.sector)
        elif flag in ("YELLOW", "DOUBLE YELLOW"):
            yellow.add(row.sector)
        code = "5" if red else car or ("2" if yellow else "1")
        if code != codes[-1]:
            times.append(row.date)
            codes.append(code)
    return pd.DataFrame({"Time": pd.Series(times) - zero, "Status": codes})


def deleted_laps(messages: list[dict]) -> set[tuple[str, float]]:
    """(car number, lap time) for times the stewards took away and didn't give back."""
    deleted = set()
    for row in messages:
        text = str(row.get("message") or "").upper()
        found = re.search(r"CAR (\d+) .*?TIME (\d+):(\d+\.\d+) (DELETED|REINSTATED)", text)
        if found:
            number, minutes, seconds, verdict = found.groups()
            lap = (number, round(int(minutes) * 60 + float(seconds), 3))
            (deleted.add if verdict == "DELETED" else deleted.discard)(lap)
    return deleted


def lap_table(
    laps: list[dict],
    stints: list[dict],
    pits: list[dict],
    codes: dict[str, str],
    deleted: set[tuple[str, float]],
    zero: pd.Timestamp,
    started: pd.Timedelta,
    race: bool,
) -> pd.DataFrame:
    """One row per lap, with FastF1's column names."""
    columns = ("driver_number", "lap_number", "date_start", "lap_duration", "is_pit_out_lap")
    sectors = tuple(f"duration_sector_{n}" for n in (1, 2, 3))
    raw = _table(laps, columns + sectors).dropna(subset=["driver_number", "lap_number"])
    raw = raw.drop_duplicates(["driver_number", "lap_number"], keep="last")
    raw = raw.sort_values(["driver_number", "lap_number"]).reset_index(drop=True)

    out = pd.DataFrame({"DriverNumber": raw["driver_number"].astype(int).astype(str)})
    out["Driver"] = out["DriverNumber"].map(codes).fillna(out["DriverNumber"])
    out["LapNumber"] = raw["lap_number"].astype(float)
    out["LapTime"] = _seconds(raw["lap_duration"])
    for n in (1, 2, 3):
        out[f"Sector{n}Time"] = _seconds(raw[f"duration_sector_{n}"])

    # A lap ends when it started plus how long it took. Where that is missing, or
    # is nonsense because the car sat in the garage, use the start of the next lap.
    begin = _dates(raw["date_start"]) - zero
    if race:
        begin = begin.mask(begin.isna() & (out["LapNumber"] == 1), started)
    end = begin + out["LapTime"]
    consecutive = out["LapNumber"].groupby(out["Driver"]).shift(-1) == out["LapNumber"] + 1
    following = begin.groupby(out["Driver"]).shift(-1).where(consecutive)
    wrong = (end - following).abs() > pd.Timedelta(seconds=1)
    end = end.mask(end.isna() | wrong, following)
    previous = end.groupby(out["Driver"]).shift(1)
    out["LapStartTime"] = begin.fillna(previous)
    out["Time"] = end.fillna(out["LapStartTime"] + out["LapTime"])

    times = raw["lap_duration"].astype(float).round(3)
    taken_away = [lap in deleted for lap in zip(out["DriverNumber"], times, strict=True)]
    out["IsPersonalBest"] = out["LapTime"].notna() & ~wrong & ~np.array(taken_away, dtype=bool)

    _add_stints(out, stints)
    _add_pit_stops(out, pits, zero, raw["is_pit_out_lap"].eq(True))
    out["Position"] = np.nan
    if race:
        out["Position"] = out.groupby("LapNumber")["Time"].rank(method="first")
    return out


def _add_stints(out: pd.DataFrame, stints: list[dict]) -> None:
    out["Stint"], out["TyreLife"], out["Compound"] = 1.0, np.nan, None
    for row in stints:
        first, last = row.get("lap_start"), row.get("lap_end")
        if first is None or last is None:
            continue
        mask = (out["DriverNumber"] == str(row.get("driver_number"))) & out["LapNumber"].between(
            first, last
        )
        out.loc[mask, "Stint"] = float(row.get("stint_number") or 1)
        out.loc[mask, "Compound"] = row.get("compound")
        if row.get("tyre_age_at_start") is not None:
            out.loc[mask, "TyreLife"] = row["tyre_age_at_start"] + out["LapNumber"] - first + 1


def _add_pit_stops(out: pd.DataFrame, pits, zero: pd.Timestamp, out_lap: pd.Series) -> None:
    out["PitInTime"] = pd.Series(pd.NaT, index=out.index, dtype="timedelta64[ns]")
    out["PitOutTime"] = out["LapStartTime"].where(out_lap).astype("timedelta64[ns]")
    for row in pits:
        lane = row.get("lane_duration") or row.get("pit_duration")
        if not lane or not row.get("date") or row.get("lap_number") is None:
            continue
        leave = _dates([row["date"]]).iloc[0] - zero
        own = out["DriverNumber"] == str(row.get("driver_number"))
        # `date` is when the car left the pit lane, on the lap after `lap_number`.
        out.loc[own & (out["LapNumber"] == row["lap_number"]), "PitInTime"] = leave - pd.Timedelta(
            seconds=float(lane)
        )
        out.loc[own & (out["LapNumber"] == row["lap_number"] + 1), "PitOutTime"] = leave


def _add_track_status(laps: pd.DataFrame, status: pd.DataFrame) -> None:
    """Every status seen during each lap, joined into one string as FastF1 does."""
    begin = laps["LapStartTime"].to_numpy()
    end = laps["Time"].fillna(laps["LapStartTime"]).to_numpy()
    text = np.full(len(laps), "", dtype=object)
    times = status["Time"].to_numpy()
    for i, code in enumerate(status["Status"]):
        seen = end >= times[i]
        if i + 1 < len(times):
            seen &= begin < times[i + 1]
        text[seen] += code
    laps["TrackStatus"] = text
    laps.loc[laps["TrackStatus"] == "", "TrackStatus"] = "1"


def result_table(
    drivers: list[dict],
    results: list[dict],
    grid: list[dict],
    laps: pd.DataFrame,
    race: bool,
) -> pd.DataFrame:
    """The classification, best first, with FastF1's column names."""
    slots = {str(row.get("driver_number")): row.get("position") for row in grid}
    by_number = {str(row.get("driver_number")): row for row in results}
    rows = []
    for driver in drivers:
        number = str(driver.get("driver_number"))
        result = by_number.get(number, {})
        first, last = driver.get("first_name"), driver.get("last_name")
        name = f"{first} {last}" if first and last else driver.get("full_name") or number
        duration, gap = result.get("duration"), result.get("gap_to_leader")
        parts = duration if isinstance(duration, list) else []
        parts = (parts + [None] * 3)[:3]
        position = result.get("position")
        winner = position == 1
        raced = duration if winner else gap
        rows.append(
            {
                "DriverNumber": number,
                "Abbreviation": driver.get("name_acronym") or number,
                "FullName": name,
                "LastName": last or name,
                "TeamName": driver.get("team_name") or "Unknown team",
                "TeamColor": driver.get("team_colour") or "",
                "Position": position,
                "ClassifiedPosition": _classified(result),
                "GridPosition": slots.get(number),
                "Q1": parts[0],
                "Q2": parts[1],
                "Q3": parts[2],
                "Time": raced if race and isinstance(raced, int | float) else None,
                "Status": _status(result, gap),
                "Points": result.get("points"),
                "Laps": result.get("number_of_laps"),
            }
        )
    out = pd.DataFrame(rows)
    for column in ("Position", "GridPosition", "Points", "Laps"):
        out[column] = pd.to_numeric(out[column], errors="coerce").astype(float)
    for column in ("Time", "Q1", "Q2", "Q3"):
        out[column] = _seconds(out[column])
    if race and out["Position"].isna().all():
        # No official result yet: most laps first, then whoever finished them first.
        timed = laps[laps["Time"].notna()].sort_values("LapNumber").groupby("Driver").last()
        order = timed.sort_values(["LapNumber", "Time"], ascending=[False, True]).index
        rank = {code: float(i + 1) for i, code in enumerate(order)}
        out["Position"] = out["Abbreviation"].map(rank)
        out["ClassifiedPosition"] = [str(int(p)) if p == p else "" for p in out["Position"]]
    out = out.sort_values(["Position", "Laps"], ascending=[True, False], na_position="last")
    return out.set_index("DriverNumber", drop=False).rename_axis(None)


def _classified(result: dict) -> str:
    for key, letter in (("dsq", "D"), ("dns", "W")):
        if result.get(key):
            return letter
    if result.get("position") is not None:
        return str(result["position"])
    return "R" if result.get("dnf") else ""


def _status(result: dict, gap) -> str:
    for key, text in (("dsq", "Disqualified"), ("dns", "Did not start"), ("dnf", "Retired")):
        if result.get(key):
            return text
    if isinstance(gap, str):
        return gap.lower()  # "+1 lap"
    return "Finished" if result else ""


# --- the session ------------------------------------------------------------


class _Positions:
    """Car positions by driver number, fetched the first time they are needed."""

    def __init__(self, session: OpenF1Session):
        self._session = session

    def fetch(self, numbers: list[str]) -> dict[str, pd.DataFrame]:
        """Several drivers at once. Leaves out any that fail, unless all do."""
        found, problem = {}, None
        with ThreadPoolExecutor(max_workers=4) as pool:
            waiting = {n: pool.submit(self._session.positions, n) for n in numbers}
            for number, job in waiting.items():
                try:
                    found[number] = job.result()
                except OpenF1Error as error:
                    log.warning("No positions for car %s: %s", number, error)
                    problem = error
        if problem and not found:
            raise problem
        return found


class OpenF1Session:
    source = "OpenF1"

    def __init__(self, client: Client, event, name: str, date: datetime):
        self._client, self.event, self.name, self.date = client, event, name, date
        info, grid_key = self._find()
        self._key, self._circuit_key = info["session_key"], info.get("circuit_key")
        self._year = info["year"]
        ended = _dates([info["date_end"]]).iloc[0]
        self._keep = ended + SETTLED_AFTER < datetime.now(UTC).replace(tzinfo=None)
        # Session time counts from an hour before the scheduled start.
        self._zero = _dates([info["date_start"]]).iloc[0] - pd.Timedelta(hours=1)
        race = name in ("Race", "Sprint")

        drivers = self._rows("drivers")
        raw_laps = self._rows("laps")
        if not drivers or not raw_laps:
            raise OpenF1Error("OpenF1 has no lap data for this session.")
        messages = self._rows("race_control")
        self.track_status = track_status(messages, self._zero)
        self.session_status = self._session_status(messages, raw_laps)
        codes = {str(d["driver_number"]): d.get("name_acronym") for d in drivers}
        self.laps = lap_table(
            raw_laps,
            self._rows("stints"),
            self._rows("pit"),
            codes,
            deleted_laps(messages),
            self._zero,
            self.session_status["Time"].iloc[0],
            race,
        )
        _add_track_status(self.laps, self.track_status)
        grid = client.get("starting_grid", self._keep, session_key=grid_key) if grid_key else []
        self.results = result_table(drivers, self._rows("session_result"), grid, self.laps, race)
        self.weather_data = self._weather()
        self.car_data = True  # fetched one lap at a time, by lap_telemetry
        self.pos_data = _Positions(self)

    def _rows(self, endpoint: str, **filters) -> list[dict]:
        return self._client.get(endpoint, self._keep, session_key=self._key, **filters)

    def _find(self) -> tuple[dict, int | None]:
        """This session's OpenF1 entry, and the key its starting grid is filed under."""
        year = self.date.year
        listed = self._client.get("sessions", year < datetime.now(UTC).year, year=year)
        # Match on time: the names of sprint sessions have changed over the years.
        nearest, best = None, pd.Timedelta(minutes=100)
        for row in listed:
            if row.get("is_cancelled") or not row.get("date_start"):
                continue
            apart = abs(_dates([row["date_start"]]).iloc[0] - self.date)
            if apart < best:
                nearest, best = row, apart
        if nearest is None:
            raise OpenF1Error("OpenF1 doesn't have this session.")
        set_by = {"Race": ("Qualifying",), "Sprint": ("Sprint Qualifying", "Sprint Shootout")}
        grids = [
            row["session_key"]
            for row in listed
            if row.get("meeting_key") == nearest.get("meeting_key")
            and row.get("session_name") in set_by.get(self.name, ())
        ]
        return nearest, grids[0] if grids else None

    def _session_status(self, messages, raw_laps) -> pd.DataFrame:
        begun = [
            row["date"]
            for row in messages
            if row.get("category") == "SessionStatus" and "STARTED" in str(row.get("message"))
        ]
        begun = begun or [row["date_start"] for row in raw_laps if row.get("date_start")]
        first = _dates(begun).min() - self._zero if begun else pd.Timedelta(hours=1)
        return pd.DataFrame({"Time": [first], "Status": ["Started"]})

    def _weather(self) -> pd.DataFrame | None:
        rows = self._rows("weather")
        if not rows:
            return None
        raw = _table(rows, ("date", "air_temperature", "track_temperature", "rainfall"))
        return pd.DataFrame(
            {
                "Time": _dates(raw["date"]) - self._zero,
                "AirTemp": pd.to_numeric(raw["air_temperature"], errors="coerce"),
                "TrackTemp": pd.to_numeric(raw["track_temperature"], errors="coerce"),
                "Rainfall": pd.to_numeric(raw["rainfall"], errors="coerce").fillna(0) > 0,
            }
        )

    def _between(self, start: pd.Timedelta, end: pd.Timedelta) -> dict[str, str]:
        return {
            "date_from": (self._zero + start).isoformat(timespec="milliseconds"),
            "date_to": (self._zero + end).isoformat(timespec="milliseconds"),
        }

    def _locations(self, number: str, start: pd.Timedelta, end: pd.Timedelta) -> pd.DataFrame:
        rows = self._rows("location", driver_number=number, **self._between(start, end))
        raw = _table(rows, ("date", "x", "y", "z"))
        out = raw[["x", "y", "z"]].apply(pd.to_numeric, errors="coerce").astype(float)
        out.columns = ["X", "Y", "Z"]
        out["SessionTime"] = _dates(raw["date"]) - self._zero
        # (0, 0, 0) means the feed had no fix on the car.
        out = out[out[["X", "Y", "Z"]].ne(0).any(axis=1)].dropna()
        return out.sort_values("SessionTime").drop_duplicates("SessionTime")

    def positions(self, number: str) -> pd.DataFrame:
        """A car's position from the start of the session to its last lap."""
        margin = pd.Timedelta(seconds=20)
        start = self.session_status["Time"].iloc[0] - margin
        return self._locations(number, start, self.laps["Time"].max() + margin)

    def lap_telemetry(self, lap: pd.Series) -> pd.DataFrame:
        """Speed, controls and position through one lap, on one timeline."""
        start, end = lap["LapStartTime"], lap["LapStartTime"] + lap["LapTime"]
        margin = pd.Timedelta(seconds=1.5)
        number = lap["DriverNumber"]
        rows = self._rows(
            "car_data", driver_number=number, **self._between(start - margin, end + margin)
        )
        raw = _table(rows, ("date", "speed", "throttle", "n_gear", "brake"))
        raw["at"] = _dates(raw["date"]) - self._zero
        car = raw.dropna(subset=["at", "speed"]).sort_values("at").drop_duplicates("at")
        place = self._locations(number, start - margin, end + margin)
        if len(car) < 10 or len(place) < 10:
            raise OpenF1Error(f"OpenF1 has no telemetry for {lap['Driver']}'s fastest lap.")

        car_at = (car["at"] - start).dt.total_seconds().to_numpy()
        place_at = (place["SessionTime"] - start).dt.total_seconds().to_numpy()
        length = (end - start).total_seconds()
        at = np.unique(np.concatenate([[0.0, length], car_at, place_at]))
        at = at[(at >= 0) & (at <= length)]
        speed = np.interp(at, car_at, car["speed"].astype(float))
        # Gear and brake are states: carry the last one forward.
        latest = np.clip(np.searchsorted(car_at, at, side="right") - 1, 0, len(car) - 1)
        travelled = np.diff(at) * (speed[1:] + speed[:-1]) / 2 / 3.6
        out = pd.DataFrame(
            {
                "Time": pd.to_timedelta(at, unit="s"),
                "Speed": speed,
                "Throttle": np.interp(at, car_at, car["throttle"].astype(float)).clip(0, 100),
                "nGear": car["n_gear"].fillna(0).astype(int).to_numpy()[latest],
                "Brake": car["brake"].fillna(0).astype(float).to_numpy()[latest] > 0,
                "Distance": np.concatenate([[0.0], np.cumsum(travelled)]),
                "Source": np.where(np.isin(at, place_at), "pos", "car"),
            }
        )
        for axis in ("X", "Y", "Z"):
            out[axis] = np.interp(at, place_at, place[axis])
        # The ends are interpolated, but the track outline needs them.
        out.loc[[0, len(out) - 1], "Source"] = "pos"
        return out

    def circuit(self) -> tuple[float, pd.DataFrame]:
        """Map rotation and corners, from the MultiViewer community API."""
        reply = requests.get(
            f"https://api.multiviewer.app/api/v1/circuits/{self._circuit_key}/{self._year}",
            headers={"User-Agent": "f1-telemetry-dashboard"},
            timeout=10,
        )
        reply.raise_for_status()
        info = reply.json()
        corners = pd.DataFrame(
            [
                {
                    "X": float(corner["trackPosition"]["x"]),
                    "Y": float(corner["trackPosition"]["y"]),
                    "Number": int(corner["number"]),
                    "Letter": corner.get("letter") or "",
                    "Angle": float(corner["angle"]),
                }
                for corner in info["corners"]
            ]
        )
        best = self.laps[self.laps["IsPersonalBest"]]
        lap = self.lap_telemetry(best.loc[best["LapTime"].idxmin()])
        corners["Distance"] = [
            lap["Distance"].iloc[int(np.hypot(lap["X"] - x, lap["Y"] - y).argmin())]
            for x, y in zip(corners["X"], corners["Y"], strict=True)
        ]
        return float(info["rotation"]), corners
