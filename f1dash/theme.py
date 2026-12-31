"""Colours and page styling, in a light and a dark version.

Base colours also live in .streamlit/config.toml, which styles the widgets.
"""

from __future__ import annotations

from dataclasses import dataclass

RED = "#e10600"
INK = "#15151e"
PAPER = "#f7f5f1"


@dataclass(frozen=True)
class Palette:
    dark: bool
    surface: str
    raised: str
    card: str
    rule: str
    text: str
    muted: str
    faint: str
    outline: str  # around tyre bars
    # Fixed for driver A and driver B on every chart. Team colours can't do this
    # job: teammates share one, and several teams are hard to tell apart. The two
    # differ in lightness as well as hue, so they hold up for colour-blind readers.
    driver_a: str
    driver_b: str
    # One hue for speed on the track map. The fast end stands out most.
    speed_scale: tuple[str, ...]


LIGHT = Palette(
    dark=False,
    surface=PAPER,
    raised="#e8e4db",
    card="#ffffff",
    rule="#cbc6bb",
    text=INK,
    muted="#5e5d66",
    faint="#bdb9b0",
    outline=INK,
    driver_a=RED,
    driver_b=INK,
    speed_scale=("#f6cfc6", "#f0705f", RED, "#5c0300"),
)
DARK = Palette(
    dark=True,
    surface=INK,
    raised="#2a2a36",
    card="#262631",
    rule="#454553",
    text=PAPER,
    muted="#aeacb6",
    faint="#5a5a69",
    outline=INK,
    driver_a="#ff3b2e",
    driver_b=PAPER,
    speed_scale=("#5a1512", "#c91a10", "#ff6a58", "#ffe9e3"),
)

COMPOUNDS = {
    "SOFT": ("S", "#e8414b"),
    "MEDIUM": ("M", "#f0bd1f"),
    "HARD": ("H", "#ffffff"),
    "INTERMEDIATE": ("I", "#43b05c"),
    "WET": ("W", "#4f93e6"),
    "UNKNOWN": ("?", "#b5b2ab"),
}


def compound(name) -> tuple[str, str]:
    """Letter and colour for a tyre compound."""
    return COMPOUNDS.get(name, COMPOUNDS["UNKNOWN"])


def css(pal: Palette) -> str:
    return f"""
<style>
@font-face {{ font-family: 'Saira Wide'; src: url('app/static/saira.woff2') format('woff2');
  font-weight: 100 900; font-stretch: 50% 125%; }}
.block-container {{ max-width: 1360px; padding-top: 4.5rem; }}
h1, h2, h3, .verdict {{ font-family: 'Saira Wide', 'Saira', sans-serif !important;
  font-stretch: 125%; font-weight: 800 !important; letter-spacing: -.01em; text-wrap: balance; }}
button[data-variant='segmented_control'][aria-checked='true'] {{ color: #fff !important;
  background: {RED} !important; }}
h2 {{ font-size: 1.25rem !important; }}
h3 {{ font-size: 1.15rem !important; }}
.event {{ position: relative; overflow: hidden; color: #fff; padding: 1.6rem 5.5rem 1.5rem 1.75rem;
  background: linear-gradient(112deg, {RED} 0 58%, #c20500 58% 74%, {RED} 74%); }}
.event::after {{ content: ''; position: absolute; inset: 0 0 0 auto; width: 48px;
  background: conic-gradient({INK} 25%, #fff 0 50%, {INK} 0 75%, #fff 0) 0 0 / 48px 48px; }}
.event h1 {{ color: #fff; font-size: clamp(1.8rem, 4.6vw, 3.9rem); font-weight: 900 !important;
  line-height: 1; padding: 0; margin: 0; }}
.event p {{ margin: .7rem 0 0; font-weight: 500; }}
.verdict {{ font-size: clamp(1.4rem, 2.2vw, 1.85rem); line-height: 1.18; margin: .5rem 0 1rem; }}
.note {{ color: {pal.muted}; font-size: .9rem; max-width: 65ch; margin: .25rem 0 .75rem; }}
.key {{ display: inline-block; width: .8em; height: .8em; margin-right: .45em;
  vertical-align: -.04em; }}
.scroll {{ overflow-x: auto; }}
table.sheet {{ width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums;
  margin: 0 0 1rem; }}
table.sheet th {{ text-align: left; font-weight: 500; font-size: .85rem; color: {pal.muted};
  border: 0; border-bottom: 2px solid {pal.text}; padding: .4rem .75rem .4rem 0;
  white-space: nowrap; }}
table.sheet td {{ border: 0; border-bottom: 1px solid {pal.raised};
  padding: .45rem .75rem .45rem 0; white-space: nowrap; }}
table.sheet .num {{ text-align: right; }}
table.sheet tr.total td {{ border-top: 1px solid {pal.text}; border-bottom: 0; font-weight: 700; }}
table.sheet tr.picked td {{ background: {pal.raised}; }}
table.sheet .pos {{ font-weight: 800; font-size: 1.1rem; line-height: 1; padding-left: .6rem;
  width: 3rem; }}
table.sheet .code {{ color: {pal.muted}; margin-left: .5em; }}
.team {{ display: inline-block; width: 5px; height: 1.1em; margin-right: .6em;
  vertical-align: -.2em; }}
.tyre {{ display: inline-block; width: 1.5em; height: 1.5em; line-height: 1.5em; margin-right: .5em;
  border-radius: 50%; text-align: center; font-size: .8rem; font-weight: 700; color: {INK};
  box-shadow: inset 0 0 0 1px rgba(21, 21, 30, .3); }}
</style>
"""
