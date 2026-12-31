"""Streamlit entry point: page layout and user input only."""

from __future__ import annotations

import logging
from html import escape

import pandas as pd
import streamlit as st

from f1dash import analysis, charts, data, openf1, replay, theme

log = logging.getLogger(__name__)

# Races shipped with the repository, so they open without a long download.
# The first one is shown to new visitors.
SAMPLES = {
    "2023 British Grand Prix": (2023, 10, "Race"),
    "2023 Bahrain Grand Prix": (2023, 1, "Race"),
    "2022 Bahrain Grand Prix": (2022, 1, "Race"),
}
DEFAULT_SELECTION = next(iter(SAMPLES.values()))


# --- cached loading ---------------------------------------------------------


@st.cache_resource
def set_up() -> None:
    data.set_up()


@st.cache_data(ttl="6h", show_spinner=False)
def get_schedule(year: int) -> pd.DataFrame:
    return pd.DataFrame(data.get_schedule(year))


# Sessions are large, so only a few stay in memory. They are shared between
# visitors and must be treated as read-only.
@st.cache_resource(max_entries=3, show_spinner=False)
def get_session(year: int, round_number: int, name: str):
    return data.load_session(year, round_number, name)


@st.cache_resource(max_entries=12, show_spinner=False)
def get_circuit(year: int, round_number: int, _session) -> data.Circuit:
    return data.get_circuit(_session)


@st.cache_resource(max_entries=24, show_spinner=False)
def get_comparison(key: tuple, _session, driver_a: str, driver_b: str):
    return analysis.compare_fastest_laps(_session, driver_a, driver_b)


@st.cache_resource(max_entries=3, show_spinner=False)
def get_replay(key: tuple, _session, _circuit) -> dict:
    return replay.build(_session, _circuit)


# --- light and dark ---------------------------------------------------------

# Streamlit has no call for switching theme, but its frontend reads the visitor's
# choice from this storage key when the page loads. The key can change between
# releases, which is why requirements.txt keeps Streamlit on one minor version.
THEME_BUTTON_JS = """
export default function ({ parentElement, data }) {
  const button = parentElement.querySelector("button");
  const next = data.dark ? "Light" : "Dark";
  button.querySelector("span").textContent = next + " mode";
  button.querySelector("path").setAttribute("d", data.dark
    ? "M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10zM11 1h2v4h-2zM11 19h2v4h-2zM1 11h4v2H1zM19 11h4v2h-4z"
      + "M3.5 4.9l1.4-1.4 2.8 2.8-1.4 1.4zM16.3 17.7l1.4-1.4 2.8 2.8-1.4 1.4z"
      + "M3.5 19.1l2.8-2.8 1.4 1.4-2.8 2.8zM16.3 6.3l2.8-2.8 1.4 1.4-2.8 2.8z"
    : "M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z");
  button.onclick = () => {
    const key = "stActiveTheme-" + window.location.pathname + "-v2";
    window.localStorage.setItem(key, JSON.stringify(next));
    window.location.reload();
  };
}
"""
THEME_BUTTON_CSS = """
div { display: flex; justify-content: flex-end; }
button { display: flex; align-items: center; gap: 8px; height: 36px; padding: 0 12px;
  font: 600 14px var(--st-font), sans-serif; color: var(--st-text-color); cursor: pointer;
  background: var(--st-secondary-background-color); border: 1px solid var(--st-border-color); }
button:hover { border-color: var(--st-primary-color); }
button:focus-visible { outline: 2px solid var(--st-primary-color); outline-offset: 2px; }
"""
THEME_BUTTON_HTML = """
<div><button type="button"><svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor"
aria-hidden="true"><path/></svg><span></span></button></div>
"""


def theme_button(dark: bool) -> None:
    button = st.components.v2.component(
        "theme_button", html=THEME_BUTTON_HTML, css=THEME_BUTTON_CSS, js=THEME_BUTTON_JS
    )
    button(data={"dark": dark}, key="theme-button", height=36)


def current_palette() -> theme.Palette:
    """The palette matching the theme this visitor is looking at."""
    return theme.DARK if st.context.theme.type == "dark" else theme.LIGHT


# --- small pieces of UI -----------------------------------------------------


def show(fig, key: str) -> None:
    st.plotly_chart(fig, theme=None, config=charts.CONFIG, width="stretch", key=key)


def note(text: str) -> None:
    st.html(f'<p class="note">{escape(text)}</p>')


def swatch(colour: str) -> str:
    return f'<span class="key" style="background:{colour}"></span>'


def open_session(year: int, round_number: int, name: str) -> None:
    """Button callback. Moves the sidebar along with the page."""
    st.session_state["season"] = year
    st.session_state[f"event-{year}"] = round_number
    st.session_state[f"session-{year}-{round_number}"] = name
    st.query_params.from_dict({"year": year, "round": round_number, "session": name})


def selection_from_url() -> tuple[int, int, str]:
    params = st.query_params
    try:
        return int(params["year"]), int(params["round"]), params["session"]
    except (KeyError, ValueError):
        return DEFAULT_SELECTION


# --- page sections ----------------------------------------------------------


def session_picker(current: tuple[int, int, str]) -> None:
    now = data.utc_now()
    with st.sidebar:
        st.header("Choose a session")
        years = list(range(now.year, data.FIRST_SEASON - 1, -1))
        year_index = years.index(current[0]) if current[0] in years else 0
        year = st.selectbox("Season", years, index=year_index, key="season")
        try:
            events = data.available_events(get_schedule(year), now)
        except Exception:
            log.exception("Schedule for %s failed to load", year)
            st.error(f"The {year} calendar didn't load. Check your connection and reload the page.")
            return
        if events.empty:
            st.info(f"No sessions have run in {year} yet. Pick an earlier season.")
            return

        rounds = events["RoundNumber"].astype(int).tolist()
        names = dict(zip(rounds, events["EventName"], strict=True))
        same_year = current[0] == year
        # Latest event by default
        index = rounds.index(current[1]) if same_year and current[1] in rounds else len(rounds) - 1
        chosen = st.selectbox(
            "Grand Prix", rounds, index=index, format_func=names.get, key=f"event-{year}"
        )
        event = events[events["RoundNumber"] == chosen].iloc[0]
        sessions = data.finished_sessions(event, now)
        index = 0
        if same_year and current[1] == chosen and current[2] in sessions:
            index = sessions.index(current[2])
        name = st.selectbox("Session", sessions, index=index, key=f"session-{year}-{chosen}")

        st.button(
            "Load session",
            type="primary",
            width="stretch",
            on_click=open_session,
            args=(year, chosen, name),
        )
        if data.can_sign_in():
            st.caption(
                "A session that isn't stored yet takes a few minutes to download. "
                "After that it opens in seconds."
            )
        elif data.is_free(year):
            st.caption(
                "Free data from OpenF1. A new session opens in under a minute, and its "
                "replay takes a minute or two more."
            )
        else:
            st.caption(
                f"Seasons before {openf1.FIRST_SEASON} need an F1 TV login, which hasn't been "
                "set up. The races below work without one."
            )


def sample_links() -> None:
    st.sidebar.subheader("Ready to open")
    with st.sidebar.container(gap=None):
        for label, selection in SAMPLES.items():
            st.button(
                label,
                type="tertiary",
                key=f"sample-{label}",
                on_click=open_session,
                args=selection,
            )


def event_header(session) -> None:
    event = session.event
    parts = [
        f"{session.name} at {event['Location']}, {session.date:%A} {session.date.day} "
        f"{session.date:%B %Y}."
    ]
    if weather := analysis.conditions(session):
        parts.append(f"{weather}.")
    if data.is_from_openf1(session):
        parts.append("Data from OpenF1.")
    st.html(
        f'<div class="event"><h1>{escape(str(event["EventName"]))}</h1>'
        f"<p>{escape(' '.join(parts))}</p></div>"
    )


def driver_pickers(session, key: tuple) -> tuple[str, str] | None:
    order = analysis.driver_order(session)
    if len(order) < 2:
        st.info("Only one driver set laps in this session, so there is nothing to compare.")
        return None
    names = dict(zip(session.results["Abbreviation"], session.results["FullName"], strict=True))
    teams = dict(zip(session.results["Abbreviation"], session.results["TeamName"], strict=True))

    def label(code: str) -> str:
        return f"{names.get(code, code)}, {teams.get(code, 'unknown team')}"

    def pick(column, title: str, options: list[str], param: str, fallback: int) -> str:
        wanted = st.query_params.get(param)
        index = options.index(wanted) if wanted in options else fallback
        return column.selectbox(
            title, options, index=index, format_func=label, key=f"{param}-{key}"
        )

    left, right = st.columns(2)
    a = pick(left, ":red[■] First driver", order, "a", 0)
    b = pick(right, "■ Second driver", [d for d in order if d != a], "b", 0)
    st.query_params["a"], st.query_params["b"] = a, b
    return a, b


def head_to_head(pal: theme.Palette, session, comparison, circuit) -> None:
    a, b = comparison.driver_a, comparison.driver_b
    surnames = dict(zip(session.results["Abbreviation"], session.results["LastName"], strict=True))
    name_a, name_b = surnames.get(a, a), surnames.get(b, b)
    sectors = analysis.mini_sectors(comparison)
    gap = comparison.gap
    if gap == 0:
        verdict = f"{name_a} and {name_b} set identical fastest laps"
    else:
        ahead, behind = (name_a, name_b) if gap > 0 else (name_b, name_a)
        verdict = f"{ahead}’s best lap was {abs(gap):.3f} s quicker than {behind}’s"

    map_column, table_column = st.columns([3, 2], gap="large")
    with table_column:
        st.html(f'<p class="verdict">{escape(verdict)}</p>')
        rows = "".join(
            f'<tr class="{"total" if row.label == "Lap" else ""}"><td>{row.label}</td>'
            f'<td class="num">{analysis.format_lap_time(row.a)}</td>'
            f'<td class="num">{analysis.format_lap_time(row.b)}</td>'
            f'<td class="num">{"–" if pd.isna(row.gap) else f"{row.gap:+.3f}"}</td></tr>'
            for row in analysis.sector_table(comparison).itertuples()
        )
        st.html(
            '<div class="scroll"><table class="sheet"><thead><tr><th></th>'
            f'<th class="num">{swatch(pal.driver_a)}{escape(a)}</th>'
            f'<th class="num">{swatch(pal.driver_b)}{escape(b)}</th>'
            f'<th class="num">Gap to {escape(a)}</th></tr></thead>'
            f"<tbody>{rows}</tbody></table></div>"
        )
        won = int((sectors["winner"] == a).sum())
        note(
            f"The map splits the lap into {len(sectors)} equal stretches. {name_a} was quicker "
            f"through {won} of them and {name_b} through {len(sectors) - won}. Lap "
            f"{int(comparison.lap_a['LapNumber'])} for {a}, lap "
            f"{int(comparison.lap_b['LapNumber'])} for {b}."
        )
    with map_column:
        show(charts.dominance_map(pal, comparison, sectors, circuit), "dominance")


def replay_view(pal: theme.Palette, session, key: tuple, circuit, a: str, b: str) -> None:
    try:
        text = "Preparing the replay."
        if data.is_from_openf1(session):
            text = "Fetching every car's position. A new session takes a minute or two."
        with st.spinner(text, show_time=True):
            payload = get_replay(key, session, circuit)
    except openf1.OpenF1Error as error:
        st.warning(f"The replay couldn't load. {error}")
        return
    except Exception:
        log.exception("Replay failed for %s", key)
        st.warning("Car positions are missing for this session, so it can't be replayed.")
        return
    page = replay.render(payload, "-".join(map(str, key)), a, b, pal.dark)
    if hasattr(st, "iframe"):
        st.iframe(page, height=replay.HEIGHT)
    else:  # Streamlit releases before st.iframe
        st.components.v1.html(page, height=replay.HEIGHT)
    order = "Each gap is the time since the leader passed the same point."
    if not analysis.is_race(session):
        order = "The order follows each driver's best lap so far."
    note(
        f"Replayed from recorded car positions. {order} "
        "Hills are drawn three times their real height, and squares are 200 m wide."
    )


def telemetry_view(pal: theme.Palette, comparison, circuit) -> None:
    a, b = comparison.driver_a, comparison.driver_b
    note(
        f"When the gap line rises, {a} is gaining time on {b}. "
        "Hover anywhere to read every channel at that point on the lap."
    )
    show(charts.telemetry_traces(pal, comparison, circuit), "telemetry")


def speed_view(pal: theme.Palette, comparison, circuit) -> None:
    speeds = pd.concat([comparison.a["Speed"], comparison.b["Speed"]])
    limits = (float(speeds.min()), float(speeds.max()))
    faster = "Lighter" if pal.dark else "Darker"
    note(f"Both maps use the same colour scale. {faster} is faster.")
    drivers = (
        (comparison.driver_a, comparison.a, pal.driver_a),
        (comparison.driver_b, comparison.b, pal.driver_b),
    )
    for column, (code, telemetry, colour) in zip(st.columns(2), drivers, strict=True):
        with column:
            top, slow = telemetry["Speed"].max(), telemetry["Speed"].min()
            st.html(
                f"<div>{swatch(colour)}<b>{escape(code)}</b> topped out at {top:.0f} km/h, "
                f"slowest point {slow:.0f} km/h</div>"
            )
            show(charts.speed_map(pal, telemetry, limits, circuit), f"speed-{code}")


def pace_view(pal: theme.Palette, session, a: str, b: str) -> None:
    slow = st.toggle("Include slow laps (pit stops, safety car)", key="slow-laps")
    laps_a = analysis.lap_times(session, a, slow)
    laps_b = analysis.lap_times(session, b, slow)
    if laps_a["Seconds"].isna().all() and laps_b["Seconds"].isna().all():
        st.info("Neither driver has a lap within 107% of the fastest. Turn on slow laps.")
    else:
        periods = analysis.neutralised_periods(session) if analysis.is_race(session) else []
        show(charts.lap_time_chart(pal, (a, laps_a), (b, laps_b), periods), "pace")

    st.subheader("Stints")
    note(
        "Median and trend use laps within 107% of the session's fastest. The trend mixes tyre "
        "wear with fuel burning off, so a falling number doesn't mean the tyres were improving."
    )
    rows = []
    for code, colour in ((a, pal.driver_a), (b, pal.driver_b)):
        for s in analysis.stints(session, code).itertuples():
            letter, tyre = theme.compound(s.Compound)
            trend = "–" if pd.isna(s.Trend) else f"{s.Trend:+.3f} s per lap"
            rows.append(
                f"<tr><td>{swatch(colour)}{escape(code)}</td>"
                f'<td><span class="tyre" style="background:{tyre}">{letter}</span>'
                f"{escape(s.Compound.capitalize())}</td>"
                f'<td class="num">{s.First} to {s.Last}</td><td class="num">{s.Laps}</td>'
                f'<td class="num">{analysis.format_lap_time(s.Median)}</td>'
                f'<td class="num">{trend}</td></tr>'
            )
    st.html(
        '<div class="scroll"><table class="sheet"><thead><tr><th>Driver</th><th>Tyre</th>'
        '<th class="num">Laps</th><th class="num">Length</th><th class="num">Median lap</th>'
        f'<th class="num">Trend</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
    )


def race_view(pal: theme.Palette, session, a: str, b: str) -> None:
    periods = analysis.neutralised_periods(session)
    st.subheader("Position by lap")
    show(charts.position_chart(pal, analysis.positions(session), a, b, periods), "positions")
    st.subheader("Tyre strategy")
    show(
        charts.strategy_chart(pal, analysis.stints(session), analysis.driver_order(session)),
        "tyres",
    )


def results_view(pal: theme.Palette, session, a: str, b: str) -> None:
    table = analysis.classification(session)
    extra = [c for c in table.columns if c not in ("Pos", "Code", "Driver", "Team", "Colour")]
    rows = []
    for row in table.to_dict("records"):
        colour = str(row["Colour"])
        colour = f"#{colour}" if len(colour) == 6 and colour.isalnum() else pal.faint
        cells = "".join(f'<td class="num">{escape(row[c])}</td>' for c in extra)
        picked = ' class="picked"' if row["Code"] in (a, b) else ""
        rows.append(
            f'<tr{picked}><td class="pos">{escape(row["Pos"])}</td>'
            f"<td>{escape(str(row['Driver']))}"
            f'<span class="code">{escape(str(row["Code"]))}</span></td>'
            f'<td><span class="team" style="background:{colour}"></span>'
            f"{escape(str(row['Team']))}</td>{cells}</tr>"
        )
    head = "".join(f'<th class="num">{c}</th>' for c in extra)
    st.html(
        '<div class="scroll"><table class="sheet"><thead><tr><th>Pos</th><th>Driver</th>'
        f"<th>Team</th>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
    )


def dashboard(pal: theme.Palette, selection: tuple[int, int, str]) -> None:
    try:
        with st.spinner("Loading the session.", show_time=True):
            session = get_session(*selection)
    except data.SignInNeededError:
        st.error(
            f"Sessions before {openf1.FIRST_SEASON} need an F1 TV login. Formula 1 has "
            "required one since October 2026."
        )
        st.markdown(
            f"Pick a session from {openf1.FIRST_SEASON} or later, which is free. "
            "Or add a login: set `F1_USERNAME` and "
            "`F1_PASSWORD` for an account with an F1 TV subscription, then restart the app. "
            "The README has the steps."
        )
        return
    except openf1.OpenF1Error as error:
        st.error(str(error))
        st.button("Try again")
        return
    except Exception as error:
        log.exception("Session %s failed to load", selection)
        st.error(
            "This session didn't load. Its data may not be published yet (it usually appears "
            "within an hour of the flag), the F1 TV login may have been refused, or the timing "
            "service may be down. "
            "Try again, or pick another session."
        )
        with st.expander("Technical details"):
            st.code(f"{type(error).__name__}: {error}")
        return

    if missing := data.missing_parts(session):
        st.warning(f"Some of this session didn't download: {', '.join(missing)}.")
        if st.button("Try the download again"):
            get_session.clear(*selection)
            get_replay.clear()
            get_comparison.clear()
            st.rerun()

    circuit = get_circuit(selection[0], selection[1], session)
    event_header(session)
    drivers = driver_pickers(session, selection)
    if drivers is None:
        results_view(pal, session, "", "")
        return
    a, b = drivers

    comparison = None
    try:
        comparison = get_comparison(selection, session, a, b)
    except analysis.NoLapError as error:
        st.info(f"{error} Pick another driver to compare fastest laps.")
    except openf1.OpenF1Error as error:
        st.warning(f"The laps can't be compared. {error}")
    except Exception:
        log.exception("Telemetry comparison failed for %s and %s", a, b)
        st.warning("Telemetry for one of these laps is missing. Pick another driver to compare.")
    else:
        head_to_head(pal, session, comparison, circuit)

    views = {"Track replay": lambda: replay_view(pal, session, selection, circuit, a, b)}
    if comparison is not None:
        views["Telemetry"] = lambda: telemetry_view(pal, comparison, circuit)
        views["Speed maps"] = lambda: speed_view(pal, comparison, circuit)
    views["Lap times"] = lambda: pace_view(pal, session, a, b)
    if analysis.is_race(session):
        views["Race story"] = lambda: race_view(pal, session, a, b)
    views["Results"] = lambda: results_view(pal, session, a, b)
    # Unlike tabs, this draws only the view on screen.
    # The choice is kept in the address, so it survives a reload and can be shared.
    names = list(views)
    wanted = st.query_params.get("view")
    choice = st.segmented_control(
        "View",
        names,
        default=wanted if wanted in names else names[0],
        key=f"view-{len(names)}",
        label_visibility="collapsed",
    )
    choice = choice or names[0]
    st.query_params["view"] = choice
    views[choice]()


def main() -> None:
    st.set_page_config(page_title="F1 telemetry dashboard", page_icon="🏁", layout="wide")
    pal = current_palette()
    st.html(theme.css(pal))
    theme_button(pal.dark)
    set_up()
    selection = selection_from_url()
    session_picker(selection)
    sample_links()
    dashboard(pal, selection)


main()
