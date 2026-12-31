# F1 telemetry dashboard
Designed with OpenF1 data(earlier ver with FastF1API, but it's no longer open source), compare the racing and quali data of any 2 selected drivers and also analyse the entire racing data

Live Data Dashboard: https://live-f1-dashboard.streamlit.app/ 

![The 2023 British Grand Prix: a map of where Verstappen and Norris were each quicker, above a replay of every car on track](docs/dashboard.png)

## What it shows

| View | What you get |
| :--- | :--- |
| Head to head | A track map coloured by who was quicker, sector times and the gap |
| Track replay | Every car moving around the circuit from recorded positions, with a running order. Click a driver to ride along, or drag to turn the map |
| Telemetry | Speed, time gap, throttle, gear and brake on one distance axis, with a shared crosshair |
| Speed maps | Both laps coloured by speed on the same scale |
| Lap times | Pace through the session, safety car periods, and each stint's tyre, median and trend |
| Race story | Every driver's position by lap, and tyre strategy |
| Results | Race, sprint, qualifying or practice classification |

The page follows your device's light or dark setting until you press the button at the top right, then remembers your choice.

The page address always holds the current session, drivers and view, so copying it shares exactly what you see.

This is analysis, not live timing. Data normally appears within an hour or so of a session ending.

## Run it

You need Python 3.11 or newer.

```bash
git clone https://github.com/ZenithRizz/Live-F1-Dashboard.git
cd Live-F1-Dashboard
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

## Where the data comes from

| Sessions | Source | Login |
| :--- | :--- | :--- |
| Bahrain 2022, Bahrain 2023, Britain 2023 | Included in the repository | None |
| Everything from 2023 on | [OpenF1](https://openf1.org) | None |
| 2018 to 2022 | Formula 1's archive, through FastF1 | F1 TV subscription |

OpenF1's free access allows 30 requests a minute, so a new session opens in under a minute and its replay takes a minute or two more. Afterwards both are stored in `cache/` and open quickly. OpenF1 closes its free access while an F1 session is running. Its data is for personal, non-commercial use, so check its terms before using this app for anything else.

Set `FASTF1_CACHE` to keep downloads somewhere other than `cache/`.

### Seasons before 2023

Since October 2026, Formula 1 has only served its own archive to accounts with an F1 TV subscription (Access or higher). To use one, set the login before starting the app. The app then prefers the official feed for every season.

```bash
read -r -p "F1 email: " F1_USERNAME
read -r -s -p "F1 password: " F1_PASSWORD
export F1_USERNAME F1_PASSWORD
streamlit run app.py
```

In a codespace, add `F1_USERNAME` and `F1_PASSWORD` as Codespaces secrets instead. On Streamlit Community Cloud, add them under the app's **Settings > Secrets**. Never commit them. On a public app, every visitor's download uses your account, so check that the F1 TV terms allow what you plan.

## How the comparison works

1. **Align the laps.** Distance is integrated from speed, so two cars on the same lap measure slightly different lengths. Each lap is resampled to 1,000 evenly spaced fractions of its own length, which keeps the corners lined up.
2. **Compare time, not speed.** The gap at any point is the difference in elapsed time. It ends at the real difference between the two lap times.
3. **Split the lap.** The circuit is cut into 25 equal stretches, and each goes to whoever took less time through it.

Telemetry is sampled a few times a second, so treat gaps of a few hundredths within one stretch as approximate.

## Code

```
app.py               Page layout and user input
f1dash/data.py       Schedules, and which source to load a session from
f1dash/openf1.py     Sessions from OpenF1
f1dash/analysis.py   Calculations, with no drawing or network access
f1dash/charts.py     Plotly figures
f1dash/replay.py     Packs car positions for the track replay
f1dash/replay.html   The replay player (plain canvas, no libraries)
f1dash/theme.py      Colours and CSS
tests/               Unit tests, plus a run of the whole page on an included race
```

```bash
pip install -r requirements-dev.txt
ruff check .
pytest
```

## Credits

Data comes from [OpenF1](https://openf1.org) and [FastF1](https://github.com/theOehrly/Fast-F1). The [Saira](https://github.com/Omnibus-Type/Saira) typeface is used under the SIL Open Font License (`static/OFL.txt`).

This project is unofficial and is not associated with Formula 1.
