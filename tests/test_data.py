"""Slow, failed and missing downloads."""

import os
import socket
import sys
import time
from types import SimpleNamespace

import fastf1
import numpy as np
import pandas as pd
import pytest
import requests

from f1dash import analysis, data, replay


@pytest.fixture
def race():
    data.set_up()
    return data.load_session(2023, 10, "Race")


@pytest.fixture
def silent_server():
    """Accepts connections and never answers."""
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(5)
        yield f"http://127.0.0.1:{server.getsockname()[1]}/"


@pytest.fixture
def no_login(monkeypatch):
    monkeypatch.delenv("F1_USERNAME", raising=False)
    monkeypatch.delenv("F1_PASSWORD", raising=False)
    from fastf1.internals.f1account import token_manager

    monkeypatch.setattr(token_manager, "get_stored", lambda: None)


def test_silent_server_times_out(silent_server, monkeypatch):
    data.set_up()
    monkeypatch.setattr(data, "REPLY_TIMEOUT", 0.5)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    began = time.monotonic()
    with pytest.raises(requests.Timeout):
        fastf1.req.Cache.requests_get(silent_server)
    assert time.monotonic() - began < 5


def test_nothing_is_requested_after_the_deadline(monkeypatch):
    data.set_up()
    monkeypatch.setattr(data._deadline, "at", time.monotonic() - 1, raising=False)
    with pytest.raises(requests.Timeout):
        fastf1.req.Cache.requests_get("http://127.0.0.1:9/")


def test_never_waits_for_a_login_in_the_terminal(monkeypatch, no_login):
    class Terminal:
        def isatty(self):
            return True

        def readline(self):
            raise AssertionError("asked for a login")

    monkeypatch.setattr(sys, "stdin", Terminal())
    data.set_up()
    from fastf1.internals.f1account.login import default_login

    with pytest.raises(fastf1.exceptions.F1AuthError):
        default_login()


def test_missing_login_is_reported(monkeypatch, no_login):
    class Refused:
        def load(self):
            pass

        @property
        def laps(self):
            raise fastf1.exceptions.DataNotLoadedError

    monkeypatch.setattr(fastf1, "get_session", lambda *a: Refused())
    with pytest.raises(data.SignInNeededError):
        data.load_session(2023, 4, "Qualifying")
    monkeypatch.setitem(os.environ, "F1_USERNAME", "someone")
    monkeypatch.setitem(os.environ, "F1_PASSWORD", "test")
    with pytest.raises(ValueError, match="no laps"):
        data.load_session(2023, 4, "Qualifying")


def test_running_session_is_not_offered():
    start = pd.Timestamp("2024-03-02 15:00")
    event = pd.Series({"Session5": "Race", "Session5DateUtc": start})
    assert data.finished_sessions(event, start + pd.Timedelta(minutes=10)) == []
    assert data.finished_sessions(event, start + pd.Timedelta(hours=4)) == ["Race"]


def test_page_survives_missing_weather_and_flags(race):
    del race._weather_data, race._track_status, race._session_status
    assert analysis.conditions(race) == ""
    assert data.missing_parts(race) == ["weather"]
    assert replay.build(race, data.Circuit())["flags"] == []


def test_comparison_does_not_hold_the_session(race):
    result = analysis.compare_fastest_laps(race, "VER", "NOR")
    assert type(result.lap_a) is pd.Series
    assert not hasattr(result.lap_a, "session")
    assert result.gap == pytest.approx(0.268)


def test_first_lap_retirement_and_missing_team(race):
    laps = race._laps
    race._laps = laps[(laps["Driver"] != "SAI") | (laps["LapNumber"] == 1)].copy()
    race._laps.loc[race._laps["Driver"] == "SAI", ["Time", "LapTime"]] = pd.NaT
    race._results.loc[race._results["Abbreviation"] == "SAI", "TeamName"] = np.nan
    payload = replay.build(race, data.Circuit())
    driver = next(d for d in payload["drivers"] if d["code"] == "SAI")
    assert 0 <= driver["out"] <= replay.LONGEST_LAST_LAP
    assert driver["team"] == "Unknown team"
    replay.render(payload, "k", "VER", "SAI")


def test_quick_lap_limit_is_the_same_for_everyone():
    laps = pd.DataFrame(
        {"Driver": ["AAA", "BBB"], "LapTime": pd.to_timedelta([80.0, 90.0], unit="s")}
    )
    session = SimpleNamespace(laps=laps)
    assert analysis.quick_laps(session, laps[laps["Driver"] == "BBB"]).empty
