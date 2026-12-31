"""Runs the whole page against the race data stored in the repository."""

import pytest
from streamlit.testing.v1 import AppTest


def driver(app, position):
    return next(box for box in app.main.selectbox if position in box.label)


@pytest.fixture(scope="module")
def app():
    return AppTest.from_file("../app.py", default_timeout=300).run()


def test_opens_a_sample_race(app):
    assert not app.exception and not app.error
    assert driver(app, "First").value == "VER"
    assert driver(app, "Second").value == "NOR"


VIEWS = ["Speed maps", "Lap times", "Race story", "Results", "Telemetry", "Track replay"]


@pytest.mark.parametrize("view", VIEWS)
def test_every_view_draws(app, view):
    app.segmented_control[0].set_value(view).run()
    assert not app.exception and not app.error


def test_same_driver_cannot_be_picked_twice(app):
    driver(app, "First").set_value("NOR").run()
    assert not app.exception
    assert driver(app, "Second").value != "NOR"


def test_sidebar_follows_a_sample_race():
    page = AppTest.from_file("../app.py", default_timeout=300).run()
    page.sidebar.selectbox(key="event-2023").set_value(4).run()
    page.button(key="sample-2023 Bahrain Grand Prix").click().run()
    assert not page.exception and not page.error
    assert [box.value for box in page.sidebar.selectbox] == [2023, 1, "Race"]
    assert page.query_params["round"] == "1"


def test_session_without_a_login_explains_itself(monkeypatch):
    from f1dash import data

    def refuse(*args):
        raise data.SignInNeededError

    monkeypatch.setattr(data, "load_session", refuse)
    page = AppTest.from_file("../app.py", default_timeout=300)
    page.query_params.update({"year": "2023", "round": "4", "session": "Qualifying"})
    page.run()
    assert not page.exception
    assert "F1 TV login" in page.error[0].value
