import numpy as np
import pandas as pd
import pytest
import requests
from fake_openf1 import FakeOpenF1
from streamlit.testing.v1 import AppTest

from f1dash import analysis, data, openf1, replay


@pytest.fixture(scope="module")
def official():
    data.set_up()
    return data.load_session(2023, 10, "Race")


@pytest.fixture
def fake(official, monkeypatch):
    server = FakeOpenF1(official)
    monkeypatch.setattr(openf1.Client, "_download", lambda self, address: server.download(address))
    return server


@pytest.fixture
def converted(official, fake):
    return openf1.OpenF1Session(openf1.Client(), official.event, "Race", official.date)


# --- against the official feed ----------------------------------------------


def test_opening_a_session_leaves_the_big_downloads_for_later(converted, fake):
    assert len(fake.asked) == 9
    assert not {"car_data", "location"} & set(fake.asked)


def test_race_matches_the_official_feed(official, converted):
    pd.testing.assert_frame_equal(
        analysis.classification(official), analysis.classification(converted)
    )
    one, two = analysis.positions(official), analysis.positions(converted)
    assert (one - two).abs().max().max() == 0
    # The official feed also places Gasly on the lap he retired on.
    assert (one.notna() & two.isna()).sum().sum() <= 1
    assert analysis.driver_order(official) == analysis.driver_order(converted)
    assert analysis.neutralised_periods(official) == analysis.neutralised_periods(converted)
    assert analysis.conditions(official) == analysis.conditions(converted)
    columns = ["Driver", "Stint"]
    pd.testing.assert_frame_equal(
        analysis.stints(official).sort_values(columns).reset_index(drop=True),
        analysis.stints(converted).sort_values(columns).reset_index(drop=True),
    )


def test_lap_comparison_matches_the_official_feed(official, converted):
    one, two = (analysis.compare_fastest_laps(s, "VER", "NOR") for s in (official, converted))
    assert two.gap == pytest.approx(one.gap)
    assert np.abs(one.delta - two.delta).max() < 0.1
    assert analysis.mini_sectors(one)["winner"].equals(analysis.mini_sectors(two)["winner"])


def test_replay_matches_the_official_feed(official, converted):
    one, two = (replay.build(s, data.Circuit()) for s in (official, converted))
    assert [f[2] for f in one["flags"]] == [f[2] for f in two["flags"]]
    assert len(two["drivers"]) == 20
    assert two["pitLane"]
    outs = [{d["code"] for d in p["drivers"] if d["out"] is not None} for p in (one, two)]
    assert outs[0] == outs[1]
    replay.render(two, "k", "VER", "NOR")


# --- quirks seen in real replies --------------------------------------------

ZERO = pd.Timestamp("2023-07-08 13:00")


def make_laps(rows, **extra):
    options = {"stints": [], "pits": [], "codes": {"1": "VER"}, "deleted": set()} | extra
    return openf1.lap_table(rows, zero=ZERO, started=pd.Timedelta(hours=1), race=False, **options)


def lap(number, start, duration, out=False):
    date = start and f"2023-07-08T{start}+00:00"
    return {
        "driver_number": 1, "lap_number": number, "date_start": date,
        "lap_duration": duration, "is_pit_out_lap": out,
    }  # fmt: skip


def test_garage_time_is_not_a_lap():
    # Verstappen, qualifying: lap 9 is listed as 814.806 s because of a red flag.
    laps = make_laps(
        [
            lap(8, "14:14:25.116000", None),
            lap(9, "14:26:14.202000", 814.806, out=True),
            lap(10, "14:27:55.000000", 88.0),
        ]
    )
    ends = (laps["Time"] + ZERO).dt.strftime("%H:%M:%S").tolist()
    assert ends == ["14:26:14", "14:27:55", "14:29:23"]
    assert laps["IsPersonalBest"].tolist() == [False, False, True]


def test_missing_start_times_are_filled_from_the_lap_before():
    laps = make_laps([lap(1, "14:00:00", 90.0), lap(2, None, 91.0), lap(3, None, None)])
    assert laps["LapStartTime"].tolist()[1] == pd.Timedelta(hours=1, seconds=90)
    assert laps["Time"].isna().tolist()[-1]


def test_deleted_lap_cannot_be_the_fastest():
    messages = [
        {"message": "CAR 1 (VER) TIME 1:26.720 DELETED - TRACK LIMITS AT TURN 9 LAP 2 15:01:00"},
        {"message": "CAR 1 (VER) TIME 1:27.000 DELETED - TRACK LIMITS AT TURN 9 LAP 3 15:03:00"},
        {"message": "CAR 1 (VER) TIME 1:27.000 REINSTATED"},
    ]
    deleted = openf1.deleted_laps(messages)
    assert deleted == {("1", 86.72)}
    rows = [lap(2, "14:01:00", 86.72), lap(3, "14:02:26.720000", 87.0)]
    best = data.fastest_lap(make_laps(rows, deleted=deleted))
    assert best["LapNumber"] == 3


def test_red_flag_wins_over_the_yellow_that_led_to_it():
    def flag(at, colour, scope, sector=None):
        return {
            "date": f"2023-07-08T{at}+00:00", "category": "Flag", "flag": colour,
            "scope": scope, "sector": sector, "message": colour,
        }  # fmt: skip

    status = openf1.track_status(
        [
            flag("14:00:00", "GREEN", "Track"),
            flag("14:14:42", "DOUBLE YELLOW", "Sector", 15),
            flag("14:14:49", "RED", "Track"),
            flag("14:14:49", "CLEAR", "Sector", 15),
            flag("14:22:58", "CLEAR", "Track"),
        ],
        ZERO,
    )
    assert status["Status"].tolist() == ["1", "2", "5", "1"]


def test_virtual_safety_car_ends_without_a_clear_message():
    def car(at, message):
        return {"date": f"2023-07-08T{at}+00:00", "category": "SafetyCar", "message": message}

    status = openf1.track_status(
        [
            car("14:39:16", "VIRTUAL SAFETY CAR DEPLOYED"),
            car("14:40:44", "VIRTUAL SAFETY CAR ENDING"),
        ],
        ZERO,
    )
    assert status["Status"].tolist() == ["1", "6", "1"]


def test_results_with_missing_places_and_lapped_cars():
    drivers = [
        {"driver_number": n, "name_acronym": code, "full_name": code, "team_name": None}
        for n, code in ((1, "AAA"), (2, "BBB"), (3, "CCC"))
    ]
    qualifying = [
        {"driver_number": 1, "position": None, "duration": [89.798, None, None]},
        {"driver_number": 2, "position": 1, "duration": [89.4, 87.7, 86.72]},
    ]
    table = openf1.result_table(drivers, qualifying, [], pd.DataFrame(), race=False)
    assert table["Abbreviation"].tolist()[0] == "BBB"
    assert table.loc["2", "Q3"] == pd.Timedelta(seconds=86.72)
    assert pd.isna(table.loc["1", "Q2"])

    race = [
        {"driver_number": 1, "position": 1, "duration": 5000.0, "gap_to_leader": 0},
        {"driver_number": 2, "position": 2, "duration": None, "gap_to_leader": "+1 LAP"},
        {"driver_number": 3, "position": None, "gap_to_leader": None, "dns": True},
    ]
    table = openf1.result_table(drivers, race, [], pd.DataFrame(), race=True)
    assert table["Status"].tolist() == ["Finished", "+1 lap", "Did not start"]
    assert table["ClassifiedPosition"].tolist() == ["1", "2", "W"]
    assert pd.isna(table.loc["2", "Time"])


def test_race_without_a_published_result_is_ordered_by_distance(official, fake):
    fake.session_result = lambda filters, dates: []
    session = openf1.OpenF1Session(openf1.Client(), official.event, "Race", official.date)
    assert analysis.driver_order(session)[:3] == ["VER", "NOR", "HAM"]


def test_corners_get_a_place_on_the_lap(converted, monkeypatch):
    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            # Three of Silverstone's corners, as MultiViewer sends them.
            spots = ((1, 1192.5, 4503.8), (9, 5893.9, 12947.2), (15, 2399.0, -4099.2))
            corners = [
                {"number": n, "angle": 98.5, "trackPosition": {"x": x, "y": y}} for n, x, y in spots
            ]
            return {"rotation": 92, "corners": corners}

    monkeypatch.setattr(openf1.requests, "get", lambda *args, **kwargs: Reply())
    circuit = data.get_circuit(converted)
    assert circuit.rotation == 92
    assert circuit.corners["Letter"].tolist() == ["", "", ""]
    assert circuit.corners["Distance"].is_monotonic_increasing
    assert circuit.corners["Distance"].between(300, 5500).all()


# --- requests ---------------------------------------------------------------


def test_rate_limits_are_respected():
    now, sent = [0.0], []

    def sleep(seconds):
        now[0] += seconds

    limiter = openf1.RateLimiter(clock=lambda: now[0], sleep=sleep)
    for _ in range(70):
        limiter.wait()
        sent.append(now[0])
    for count, seconds in openf1.LIMITS:
        gaps = [b - a for a, b in zip(sent, sent[count:], strict=False)]
        assert min(gaps) >= seconds - 1e-6


class Reply:
    def __init__(self, status, rows=None):
        self.status_code, self.ok, self.headers = status, status < 400, {}
        self._rows = rows

    def json(self):
        return self._rows


@pytest.fixture
def replies(monkeypatch):
    queue = []

    def get(address, timeout):
        assert timeout
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(openf1.requests, "get", get)
    monkeypatch.setattr(openf1.time, "sleep", lambda seconds: None)
    return queue


def test_retries_when_busy_or_dropped(replies):
    replies += [Reply(429), requests.ConnectionError(), Reply(503), Reply(200, [{"a": 1}])]
    assert openf1.Client().get("laps", session_key=1) == [{"a": 1}]


def test_gives_up_with_a_message(replies):
    replies += [requests.Timeout()] * openf1.ATTEMPTS
    with pytest.raises(openf1.OpenF1Error, match="isn't answering"):
        openf1.Client().get("laps", session_key=1)


def test_no_rows_and_live_sessions(replies):
    replies += [Reply(404, {"detail": "No results found."}), Reply(401)]
    assert openf1.Client().get("pit", session_key=1) == []
    with pytest.raises(openf1.OpenF1Error, match="while an F1 session is running"):
        openf1.Client().get("pit", session_key=1)


def test_kept_replies_survive_damage(replies, tmp_path):
    replies += [Reply(200, [{"a": 1}]), Reply(200, [{"a": 2}]), Reply(200, [])]
    client = openf1.Client(tmp_path)
    assert client.get("laps", keep=True, session_key=1) == [{"a": 1}]
    assert client.get("laps", keep=True, session_key=1) == [{"a": 1}]  # from disk
    next(tmp_path.glob("*.gz")).write_bytes(b"broken")
    assert client.get("laps", keep=True, session_key=1) == [{"a": 2}]
    client.get("laps", keep=True, session_key=2)
    assert len(list(tmp_path.iterdir())) == 1  # an empty reply isn't kept


# --- choosing a source ------------------------------------------------------


def test_stored_races_use_the_official_feed(official, monkeypatch):
    monkeypatch.setattr(data, "can_sign_in", lambda: False)
    assert not data.is_from_openf1(data.load_session(2023, 10, "Race"))


def test_other_sessions_use_openf1_without_a_login(fake, monkeypatch):
    monkeypatch.setattr(data, "can_sign_in", lambda: False)
    monkeypatch.setattr(data, "is_stored", lambda session: False)
    assert data.is_from_openf1(data.load_session(2023, 10, "Race"))
    with pytest.raises(data.SignInNeededError):
        data.load_session(2022, 1, "Race")


def test_failed_login_falls_back_to_openf1(fake, monkeypatch):
    def fail(session):
        raise ValueError

    monkeypatch.setattr(data, "can_sign_in", lambda: True)
    monkeypatch.setattr(data, "is_stored", lambda session: False)
    monkeypatch.setattr(data, "_load_official", fail)
    assert data.is_from_openf1(data.load_session(2023, 10, "Race"))


# --- the page ---------------------------------------------------------------


@pytest.fixture
def page(fake, monkeypatch, tmp_path):
    import streamlit as st

    st.cache_resource.clear()
    monkeypatch.setattr(data, "is_stored", lambda session: False)
    monkeypatch.setattr(data, "can_sign_in", lambda: False)
    load = data.load_session

    def load_uncached(*args):
        monkeypatch.setattr(openf1, "SETTLED_AFTER", pd.Timedelta(days=36500))
        return load(*args)

    monkeypatch.setattr(data, "load_session", load_uncached)
    yield AppTest.from_file("../app.py", default_timeout=300)
    st.cache_resource.clear()


def test_every_view_works_from_openf1(page):
    page.run()
    for view in page.segmented_control[0].options:
        page.segmented_control[0].set_value(view).run()
        assert not page.exception and not page.error and not page.warning


def test_page_explains_an_outage(page, monkeypatch):
    def fail(self, address):
        raise openf1.OpenF1Error("OpenF1 isn't answering right now.")

    monkeypatch.setattr(openf1.Client, "_download", fail)
    page.run()
    assert not page.exception
    assert "isn't answering" in page.error[0].value


def test_replay_outage_leaves_the_rest_of_the_page(page, fake):
    def fail(filters, dates):
        if pd.Timestamp(dates["<="]) - pd.Timestamp(dates[">="]) > pd.Timedelta(minutes=5):
            raise openf1.OpenF1Error("OpenF1 isn't answering right now.")
        return FakeOpenF1.location(fake, filters, dates)

    fake.location = fail
    page.run()
    assert not page.exception and not page.error
    assert "replay couldn't load" in page.warning[0].value
