"""Finds sessions and decides where to load them from.

The official feed, through FastF1, is used when a session is already stored or an
F1 TV login is set up. Otherwise sessions from 2023 on come from OpenF1.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import fastf1
import pandas as pd
import requests

from . import openf1

log = logging.getLogger(__name__)

# F1's live timing archive, which telemetry depends on, starts in 2018.
FIRST_SEASON = 2018

# Seconds to wait for a connection, for a reply, and for a whole session.
# FastF1 sets none of these, so one silent server would hang the page forever.
CONNECT_TIMEOUT = 10
REPLY_TIMEOUT = 30
SESSION_TIMEOUT = 300

# Rough length of a session, with room for delays and for the data to appear.
RACE_LENGTH = timedelta(hours=3)
OTHER_LENGTH = timedelta(hours=1, minutes=45)

DEFAULT_CACHE = Path(__file__).resolve().parent.parent / "cache"


class SignInNeededError(RuntimeError):
    """The session isn't stored here and there is no F1 TV login to download it with."""


_deadline = threading.local()


def _limit_waiting() -> None:
    """Give every FastF1 request a time limit."""
    base = getattr(fastf1.req, "_SessionWithRateLimiting", None)
    if base is None or getattr(base.send, "limited", False):
        return
    original = base.send

    def send(self, request, **kwargs):
        left = getattr(_deadline, "at", float("inf")) - time.monotonic()
        if left <= 0:
            raise requests.Timeout("The download took too long.")
        if kwargs.get("timeout") is None:
            kwargs["timeout"] = (min(CONNECT_TIMEOUT, left), min(REPLY_TIMEOUT, left))
        return original(self, request, **kwargs)

    send.limited = True
    base.send = send


def _never_prompt() -> None:
    """Stop FastF1 asking for a login in the terminal.

    Nobody using the page can see that question, so it would load forever.
    With no terminal to ask in, FastF1 fails straight away instead.
    """
    if sys.stdin is not None and sys.stdin.isatty():
        sys.stdin = open(os.devnull)  # noqa: SIM115 - stays open as long as the app runs


def can_sign_in() -> bool:
    """Whether FastF1 has an F1 TV login, or a saved one that still works."""
    if os.environ.get("F1_USERNAME") and os.environ.get("F1_PASSWORD"):
        return True
    try:
        from fastf1.internals.f1account import token_manager

        token = token_manager.get_stored()
        return token is not None and token.is_valid()
    except Exception:
        return False


def set_up() -> None:
    _never_prompt()
    _limit_waiting()
    enable_cache()


def cache_folder() -> Path:
    return Path(os.environ.get("FASTF1_CACHE", DEFAULT_CACHE))


def enable_cache() -> None:
    cache_dir = cache_folder()
    cache_dir.mkdir(parents=True, exist_ok=True)
    if hasattr(fastf1.Cache, "configure"):
        fastf1.Cache.configure(cache_dir=str(cache_dir))
    else:  # FastF1 releases before `configure` was added
        fastf1.Cache.enable_cache(str(cache_dir))


def utc_now() -> datetime:
    """Naive UTC, matching the `Session*DateUtc` columns."""
    return datetime.now(UTC).replace(tzinfo=None)


def get_schedule(year: int) -> pd.DataFrame:
    return fastf1.get_event_schedule(year, include_testing=False)


def finished_sessions(event: pd.Series, now: datetime) -> list[str]:
    """Names of the event's sessions that are over, main session first.

    A session still running would load half-finished, and FastF1 would then keep
    that half on disk.
    """
    names = []
    for i in range(1, 6):
        name, start = event.get(f"Session{i}"), event.get(f"Session{i}DateUtc")
        if isinstance(name, str) and name and pd.notna(start):
            length = RACE_LENGTH if name == "Race" else OTHER_LENGTH
            if start + length < now:
                names.append(name)
    return names[::-1]


def available_events(schedule: pd.DataFrame, now: datetime) -> pd.DataFrame:
    """Events with at least one session to look at."""
    keep = [bool(finished_sessions(event, now)) for _, event in schedule.iterrows()]
    return schedule[keep]


def is_stored(session) -> bool:
    """Whether the official feed for this session is already on disk."""
    folder = cache_folder() / str(session.api_path or "").replace("/static/", "").strip("/")
    names = ("_extended_timing_data", "car_data", "position_data")
    return bool(session.api_path) and all((folder / f"{n}.ff1pkl").is_file() for n in names)


def is_free(year: int) -> bool:
    """Whether a season can be downloaded without an F1 TV login."""
    return year >= openf1.FIRST_SEASON


def load_session(year: int, round_number: int, session_name: str):
    session = fastf1.get_session(year, round_number, session_name)
    if is_stored(session):
        return _load_official(session)
    if can_sign_in():
        try:
            return _load_official(session)
        except Exception:
            if not is_free(year):
                raise
            log.warning("The official feed failed, so trying OpenF1", exc_info=True)
    if not is_free(year):
        raise SignInNeededError("Downloading this session needs an F1 TV login.")
    client = openf1.Client(cache_folder() / "openf1")
    return openf1.OpenF1Session(client, session.event, session.name, session.date)


def _load_official(session):
    _deadline.at = time.monotonic() + SESSION_TIMEOUT
    try:
        session.load()
    finally:
        del _deadline.at
    laps = optional(session, "laps")
    if laps is None or laps.empty:
        raise ValueError("The timing service sent no laps for this session.")
    return session


def optional(session, name: str):
    """A part of the session, or None if that download failed.

    FastF1 raises when a missing part is read, but the rest is still usable.
    """
    try:
        return getattr(session, name)
    except fastf1.exceptions.DataNotLoadedError:
        return None


def is_from_openf1(session) -> bool:
    return isinstance(session, openf1.OpenF1Session)


def fastest_lap(laps: pd.DataFrame) -> pd.Series | None:
    """The quickest lap that counts, or None. Deleted laps don't."""
    counted = laps[laps["IsPersonalBest"].eq(True) & laps["LapTime"].notna()]
    return None if counted.empty else counted.loc[counted["LapTime"].idxmin()]


def lap_telemetry(session, lap) -> pd.DataFrame:
    return session.lap_telemetry(lap) if is_from_openf1(session) else lap.get_telemetry()


def car_positions(session, numbers: list[str]) -> dict[str, pd.DataFrame]:
    """Position feeds by driver number. The slowest part of an OpenF1 session."""
    if is_from_openf1(session):
        return session.pos_data.fetch(numbers)
    return {n: session.pos_data[n] for n in numbers if n in session.pos_data}


def missing_parts(session) -> list[str]:
    parts = {"car_data": "telemetry", "pos_data": "car positions", "weather_data": "weather"}
    return [label for name, label in parts.items() if optional(session, name) is None]


@dataclass(frozen=True)
class Circuit:
    """Map orientation and corner numbers. Empty when the lookup fails."""

    rotation: float = 0.0
    corners: pd.DataFrame = field(default_factory=pd.DataFrame)


def get_circuit(session) -> Circuit:
    # Corner data comes from a separate community API. The dashboard still
    # works without it, so a failure here must not take the page down.
    try:
        if is_from_openf1(session):
            return Circuit(*session.circuit())
        info = session.get_circuit_info()
    except Exception:
        log.warning("Circuit details unavailable", exc_info=True)
        return Circuit()
    if info is None:
        return Circuit()
    return Circuit(rotation=float(info.rotation), corners=info.corners)
