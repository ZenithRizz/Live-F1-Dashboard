from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from f1dash import analysis, data


def telemetry(seconds: float, length: float, samples: int = 300) -> pd.DataFrame:
    """A lap of a round track at constant speed."""
    f = np.linspace(0, 1, samples)
    return pd.DataFrame(
        {
            "Time": pd.to_timedelta(f * seconds, unit="s"),
            "Distance": f * length,
            "Speed": length / seconds * 3.6,
            "Throttle": 100.0,
            "nGear": 7,
            "Brake": False,
            "X": np.cos(2 * np.pi * f),
            "Y": np.sin(2 * np.pi * f),
        }
    )


def comparison(a: pd.DataFrame, b: pd.DataFrame) -> analysis.LapComparison:
    ra, rb = analysis.resample(a), analysis.resample(b)
    laps = [pd.Series({"LapTime": t["Time"].iloc[-1]}) for t in (a, b)]
    return analysis.LapComparison(
        "AAA",
        "BBB",
        *laps,
        np.linspace(0, 5000, len(ra)),
        ra,
        rb,
        (rb["Seconds"] - ra["Seconds"]).to_numpy(),
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (90.275, "1:30.275"),
        (29.078, "29.078"),
        (59.9996, "1:00.000"),
        (pd.Timedelta(hours=1, minutes=25, seconds=16.938), "1:25:16.938"),
        (pd.NaT, "–"),
        (None, "–"),
    ],
)
def test_format_lap_time(value, expected):
    assert analysis.format_lap_time(value) == expected


def test_delta_ends_at_lap_time_gap_when_measured_distances_differ():
    result = comparison(telemetry(90, 5000), telemetry(91, 5030))
    assert result.delta[0] == pytest.approx(0)
    assert result.delta[-1] == pytest.approx(1.0)
    assert result.gap == pytest.approx(1.0)


def test_mini_sectors_add_up_and_name_the_quicker_driver():
    sectors = analysis.mini_sectors(comparison(telemetry(90, 5000), telemetry(91, 5000)), 25)
    assert len(sectors) == 25
    assert sectors["gain_a"].sum() == pytest.approx(1.0)
    assert set(sectors["winner"]) == {"AAA"}
    assert sectors["start"].iloc[0] == 0
    assert (sectors["start"].iloc[1:].to_numpy() == sectors["end"].iloc[:-1].to_numpy()).all()


def test_gear_is_never_blended():
    lap = telemetry(90, 5000)
    lap["nGear"] = np.where(np.arange(len(lap)) < 150, 3, 7)
    assert set(analysis.resample(lap)["Gear"]) == {3, 7}


def test_resample_rejects_empty_telemetry():
    with pytest.raises(analysis.NoLapError):
        analysis.resample(telemetry(90, 5000).iloc[:1])


def test_neutralised_periods_joins_vsc_into_safety_car():
    status = {1: "1", 2: "6", 3: "64", 4: "4", 5: "1", 6: "67"}
    laps = pd.DataFrame({"LapNumber": status.keys(), "TrackStatus": status.values()})
    session = SimpleNamespace(laps=laps)
    assert analysis.neutralised_periods(session) == [
        (2, 4, "Safety car"),
        (6, 6, "Virtual safety car"),
    ]


def test_rotate_quarter_turn():
    x, y = analysis.rotate([1], [0], 90)
    assert (x[0], y[0]) == pytest.approx((0, 1))


def test_finished_sessions_hides_future_ones():
    now = pd.Timestamp("2024-03-02 12:00")
    event = pd.Series(
        {
            "Session1": "Practice 1",
            "Session1DateUtc": pd.Timestamp("2024-03-01"),
            "Session2": "Qualifying",
            "Session2DateUtc": pd.Timestamp("2024-03-02"),
            "Session3": "Race",
            "Session3DateUtc": pd.Timestamp("2024-03-03"),
            "Session4": np.nan,
            "Session4DateUtc": pd.NaT,
        }
    )
    assert data.finished_sessions(event, now) == ["Qualifying", "Practice 1"]


def test_missing_circuit_details_do_not_raise():
    def fail():
        raise ConnectionError

    circuit = data.get_circuit(SimpleNamespace(get_circuit_info=fail))
    assert circuit.rotation == 0 and circuit.corners.empty


def fake_session(name: str, **results) -> SimpleNamespace:
    base = {
        "Abbreviation": ["AAA", "BBB", "CCC"],
        "FullName": ["A", "B", "C"],
        "TeamName": ["T"] * 3,
        "TeamColor": ["ffffff"] * 3,
        "Position": [np.nan] * 3,
    }
    laps = pd.DataFrame(
        {"Driver": ["AAA", "BBB"], "LapTime": pd.to_timedelta([81.5, 80.0], unit="s")}
    )
    return SimpleNamespace(name=name, results=pd.DataFrame(base | results), laps=laps)


def test_practice_is_ranked_by_best_lap():
    session = fake_session("Practice 1")
    table = analysis.classification(session)
    assert table["Code"].tolist() == ["BBB", "AAA", "CCC"]
    assert table["Gap"].tolist() == ["–", "+1.500", "–"]
    assert analysis.driver_order(session) == ["BBB", "AAA"]


def test_qualifying_shows_each_part():
    times = pd.to_timedelta([80.0, 81.0, np.nan], unit="s")
    session = fake_session("Qualifying", Position=[1.0, 2.0, 3.0], Q1=times, Q2=times, Q3=times)
    table = analysis.classification(session)
    assert table["Pos"].tolist() == ["1", "2", "3"]
    assert table["Q3"].tolist() == ["1:20.000", "1:21.000", "–"]


def test_race_results_handle_pit_lane_start_and_retirement():
    session = fake_session(
        "Race",
        ClassifiedPosition=["1", "2", "R"],
        GridPosition=[1.0, 0.0, np.nan],
        Time=pd.to_timedelta([5400.0, 3.5, np.nan], unit="s"),
        Status=["Finished", "Finished", "Retired"],
        Points=[25.0, 18.0, 0.0],
    )
    table = analysis.classification(session)
    assert table["Pos"].tolist() == ["1", "2", "Ret"]
    assert table["Grid"].tolist() == ["1", "Pit lane", "–"]
    assert table["Time"].tolist() == ["1:30:00.000", "+3.500", "Retired"]
