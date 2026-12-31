import tomllib
from pathlib import Path

import pytest

from f1dash import replay, theme

CONFIG = tomllib.loads((Path(__file__).parents[1] / ".streamlit/config.toml").read_text())


def luminance(colour: str) -> float:
    parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    parts = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(a: str, b: str) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize(("name", "pal"), [("light", theme.LIGHT), ("dark", theme.DARK)])
def test_palette_matches_widget_colours_and_is_readable(name, pal):
    widgets = CONFIG["theme"][name]
    assert widgets["backgroundColor"] == pal.surface
    assert widgets["textColor"] == pal.text
    assert widgets["redColor"] == pal.driver_a
    assert contrast(pal.text, pal.surface) >= 7
    assert contrast(pal.muted, pal.surface) >= 4.5
    assert contrast(pal.driver_a, pal.surface) >= 3
    assert contrast(pal.driver_b, pal.surface) >= 3
    assert contrast(pal.driver_a, pal.driver_b) >= 3


def test_replay_follows_the_theme():
    assert '"dark": true' in replay.render({}, "k", "A", "B", dark=True)
    assert '"dark": false' in replay.render({}, "k", "A", "B")
