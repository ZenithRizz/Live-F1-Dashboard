import base64
import json

import numpy as np
import pandas as pd
import pytest

from f1dash import data, replay


def seconds(values):
    return pd.to_timedelta(values, unit="s")


def feed(at, x):
    return pd.DataFrame({"SessionTime": seconds(at), "X": x, "Y": x, "Z": 10.0})


def test_positions_are_metres_and_hidden_across_long_gaps():
    path = replay.resample_positions(
        feed([10.0, 12.0, 30.0, 31.0], [0.0, 200.0, 500.0, 510.0]), np.array([5, 11, 20, 30.5])
    )
    assert np.isnan(path[[0, 2]]).all()
    assert path[1] == pytest.approx([10, 10])
    assert path[3] == pytest.approx([50.5, 50.5])


def test_missing_fixes_are_ignored():
    position = feed([1.0, 2.0, 3.0], [0.0, 0.0, 0.0]).assign(Z=0.0)
    assert np.isnan(replay.resample_positions(position, np.array([1.5]))).all()


def test_pack_round_trips():
    raw = base64.b64decode(replay.pack(np.array([[1234.6, -20.2], [np.nan, np.nan]])))
    assert np.frombuffer(raw, "<i2").tolist() == [6173, -101, replay.MISSING, replay.MISSING]


def test_flag_periods_join_and_clip():
    status = pd.DataFrame(
        {"Time": seconds([0.0, 50.0, 60.0, 70.0, 90.0]), "Status": ["4", "1", "6", "7", "1"]}
    )
    assert replay.flag_periods(status, 40, 100) == [
        [0, 10, "Safety car"],
        [20, 50, "Virtual safety car"],
    ]


def test_render_cannot_be_broken_out_of():
    page = replay.render({"drivers": ["</script><script>alert(1)</script>"]}, "k", "A", "B")
    assert "<script>alert(1)" not in page
    text = page.split('type="application/json">')[1].split("</script>")[0]
    assert json.loads(text)["chosen"] == ["A", "B"]


def test_included_race_builds():
    data.enable_cache()
    payload = replay.build(data.load_session(2023, 10, "Race"), data.Circuit())
    json.dumps(payload, allow_nan=False)
    drivers = {d["code"]: d for d in payload["drivers"]}
    assert len(drivers) == 20
    assert payload["totalLaps"] == 52
    assert {code for code, d in drivers.items() if d["out"] is not None} == {"OCO", "MAG", "GAS"}
    gap = drivers["NOR"]["laps"][-1][1] - drivers["VER"]["laps"][-1][1]
    assert gap == pytest.approx(3.798, abs=0.05)
