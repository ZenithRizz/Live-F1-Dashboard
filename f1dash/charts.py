"""Plotly figures. Each takes prepared data and returns a figure."""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from . import theme
from .analysis import LapComparison, format_lap_time, rotate
from .data import Circuit
from .theme import Palette

CONFIG = {"displaylogo": False, "displayModeBar": False}


def _figure(pal: Palette, height: int, **layout) -> go.Figure:
    fig = go.Figure()
    fig.update_layout(
        height=height,
        margin=dict(l=60, r=8, t=8, b=52),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Saira, sans-serif", size=13, color=pal.muted),
        hoverlabel=dict(
            bgcolor=pal.card,
            bordercolor=pal.rule,
            font=dict(family="Saira, sans-serif", color=pal.text),
        ),
        legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom", font_color=pal.text),
        dragmode=False,
    )
    fig.update_xaxes(gridcolor=pal.raised, linecolor=pal.rule, zeroline=False)
    fig.update_yaxes(gridcolor=pal.raised, linecolor=pal.rule, zeroline=False)
    fig.update_layout(**layout)
    return fig


def _time_ticks(low: float, high: float) -> dict:
    """Axis ticks written as lap times."""
    span = max(high - low, 0.001)
    step = next((s for s in (0.2, 0.5, 1, 2, 5, 10, 20, 60) if span / s <= 7), 120)
    ticks = np.arange(np.ceil(low / step) * step, high + step / 1000, step)
    digits = 1 if step < 1 else 0
    text = []
    for tick in ticks:
        minutes, seconds = divmod(round(float(tick), digits), 60)
        text.append(f"{int(minutes)}:{seconds:0{3 + digits if digits else 2}.{digits}f}")
    return dict(tickvals=ticks, ticktext=text)


# --- track maps -------------------------------------------------------------


def _map_figure(pal: Palette, height: int) -> go.Figure:
    fig = _figure(pal, height, hovermode="closest", margin=dict(l=8, r=8, t=8, b=8))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False, scaleanchor="x", scaleratio=1)
    return fig


def _add_corners(
    pal: Palette, fig: go.Figure, circuit: Circuit, x: np.ndarray, y: np.ndarray
) -> None:
    if circuit.corners.empty:
        return
    # Numbers sit just outside the track, in the direction the data provides.
    offset = 0.045 * max(np.ptp(x), np.ptp(y))
    corners = circuit.corners
    angle = np.deg2rad(corners["Angle"].to_numpy(dtype=float))
    cx, cy = rotate(
        corners["X"] + offset * np.cos(angle),
        corners["Y"] + offset * np.sin(angle),
        circuit.rotation,
    )
    labels = corners["Number"].astype(int).astype(str) + corners["Letter"].fillna("")
    fig.add_trace(
        go.Scatter(
            x=cx,
            y=cy,
            text=labels,
            mode="text",
            hoverinfo="skip",
            showlegend=False,
            textfont=dict(size=12, color=pal.muted),
        )
    )


def _start_line(pal: Palette, fig: go.Figure, x: np.ndarray, y: np.ndarray) -> None:
    direction = np.array([x[5] - x[0], y[5] - y[0]])
    normal = np.array([-direction[1], direction[0]]) / (np.hypot(*direction) or 1)
    reach = 0.022 * max(np.ptp(x), np.ptp(y))
    fig.add_trace(
        go.Scatter(
            x=[x[0] - normal[0] * reach, x[0] + normal[0] * reach],
            y=[y[0] - normal[1] * reach, y[0] + normal[1] * reach],
            mode="lines",
            line=dict(color=pal.text, width=4),
            hovertemplate="Start and finish<extra></extra>",
            showlegend=False,
        )
    )


def dominance_map(
    pal: Palette, comparison: LapComparison, sectors: pd.DataFrame, circuit: Circuit
) -> go.Figure:
    """The circuit, coloured by who was quicker through each stretch."""
    fig = _map_figure(pal, 520)
    x, y = rotate(comparison.a["X"], comparison.a["Y"], circuit.rotation)
    x, y = np.append(x, x[0]), np.append(y, y[0])  # close the loop
    colours = {comparison.driver_a: pal.driver_a, comparison.driver_b: pal.driver_b}
    named = set()
    for row in sectors.itertuples():
        # Run slightly past the end so neighbouring stretches meet without a gap.
        part = slice(row.start, row.end + 3)
        start, end = comparison.distance[row.start], comparison.distance[row.end]
        fig.add_trace(
            go.Scatter(
                x=x[part],
                y=y[part],
                mode="lines",
                name=f"{row.winner} quicker",
                line=dict(color=colours[row.winner], width=9, simplify=False),
                legendgroup=row.winner,
                showlegend=row.winner not in named,
                legendrank=1 if row.winner == comparison.driver_a else 2,
                hovertemplate=(
                    f"<b>{row.winner} by {abs(row.gain_a):.3f} s</b><br>"
                    f"{start:,.0f} to {end:,.0f} m<extra></extra>"
                ),
            )
        )
        named.add(row.winner)
    _start_line(pal, fig, x, y)
    _add_corners(pal, fig, circuit, x, y)
    fig.update_layout(legend=dict(itemclick=False, itemdoubleclick=False))
    return fig


def speed_map(
    pal: Palette, telemetry: pd.DataFrame, limits: tuple[float, float], circuit: Circuit
) -> go.Figure:
    """The circuit coloured by speed. Pass the same limits to compare two maps."""
    fig = _map_figure(pal, 440)
    x, y = rotate(telemetry["X"], telemetry["Y"], circuit.rotation)
    fig.add_trace(
        go.Scatter(
            x=x,
            y=y,
            mode="markers",
            showlegend=False,
            marker=dict(
                size=8,
                color=telemetry["Speed"],
                colorscale=list(pal.speed_scale),
                cmin=limits[0],
                cmax=limits[1],
                colorbar=dict(
                    title=dict(text="km/h", side="top"), thickness=8, len=0.6, outlinewidth=0
                ),
            ),
            customdata=telemetry["Gear"],
            hovertemplate="<b>%{marker.color:.0f} km/h</b><br>Gear %{customdata}<extra></extra>",
        )
    )
    _start_line(pal, fig, x, y)
    _add_corners(pal, fig, circuit, x, y)
    return fig


# --- telemetry --------------------------------------------------------------

# Label, column, share of the height, axis settings, hover format, line shape
_PANELS = (
    ("Speed, km/h", "Speed", 0.40, {}, "%{y:.0f} km/h", "linear"),
    ("Gap, s", None, 0.20, {}, "%{y:+.3f} s", "linear"),
    (
        "Throttle, %",
        "Throttle",
        0.15,
        dict(range=[-6, 108], tickvals=[0, 100]),
        "%{y:.0f}%",
        "linear",
    ),
    ("Gear", "Gear", 0.15, dict(range=[0.5, 8.5], tickvals=[2, 4, 6, 8]), "%{y}", "hv"),
    (
        "Brake",
        "Brake",
        0.10,
        dict(range=[-0.15, 1.15], tickvals=[0, 1], ticktext=["Off", "On"]),
        "%{customdata}",
        "hv",
    ),
)


def telemetry_traces(pal: Palette, comparison: LapComparison, circuit: Circuit) -> go.Figure:
    """Stacked traces over one shared distance axis, with a single crosshair."""
    fig = _figure(pal, 860, hovermode="x unified", hoversubplots="axis")
    gap = 0.035
    usable = 1 - gap * (len(_PANELS) - 1)
    top = 1.0
    drivers = (
        (comparison.driver_a, comparison.a, pal.driver_a),
        (comparison.driver_b, comparison.b, pal.driver_b),
    )
    for number, (title, column, share, axis, hover, shape) in enumerate(_PANELS, start=1):
        ref = "y" if number == 1 else f"y{number}"
        bottom = max(top - share * usable, 0)
        fig.update_layout(
            {
                f"yaxis{'' if number == 1 else number}": dict(
                    domain=[bottom, top],
                    anchor="x",
                    gridcolor=pal.raised,
                    zeroline=False,
                    title=dict(text=title, font_size=12),
                    **axis,
                )
            }
        )
        if column is None:
            fig.add_trace(
                go.Scatter(
                    x=comparison.distance,
                    y=comparison.delta,
                    yaxis=ref,
                    name=f"{comparison.driver_b} behind {comparison.driver_a}",
                    line=dict(color=pal.muted, width=2),
                    showlegend=False,
                    hovertemplate=hover,
                )
            )
            fig.add_shape(
                type="line",
                xref="paper",
                x0=0,
                x1=1,
                yref=ref,
                y0=0,
                y1=0,
                line=dict(color=pal.faint, width=1),
            )
        else:
            for code, telemetry, colour in drivers:
                fig.add_trace(
                    go.Scatter(
                        x=comparison.distance,
                        y=telemetry[column],
                        yaxis=ref,
                        name=code,
                        line=dict(color=colour, width=2, shape=shape),
                        customdata=np.where(telemetry["Brake"] == 1, "On", "Off"),
                        legendgroup=code,
                        showlegend=number == 1,
                        hovertemplate=f"{title.split(',')[0]} {hover}",
                    )
                )
        top = bottom - gap
    fig.update_xaxes(
        title_text="Distance, m",
        range=[0, comparison.distance[-1]],
        hoverformat=",.0f",
        anchor=f"y{len(_PANELS)}",
        showspikes=True,
        spikemode="across",
        spikethickness=-1,
        spikecolor=pal.muted,
        spikedash="solid",
        tickformat=",",
    )
    if not circuit.corners.empty:
        for corner in circuit.corners.itertuples():
            fig.add_annotation(
                x=corner.Distance,
                y=1,
                yref="paper",
                yanchor="bottom",
                showarrow=False,
                text=f"{int(corner.Number)}{corner.Letter or ''}",
                font=dict(size=11, color=pal.muted),
            )
        fig.update_layout(legend_y=1.035)
    return fig


# --- race -------------------------------------------------------------------


def _shade_periods(pal: Palette, fig: go.Figure, periods: list[tuple[int, int, str]]) -> None:
    for first, last, label in periods:
        fig.add_vrect(
            x0=first - 0.5,
            x1=last + 0.5,
            fillcolor=pal.rule,
            opacity=0.45,
            line_width=0,
            layer="below",
            annotation_text=label,
            annotation_position="top left",
            annotation_font=dict(size=12, color=pal.muted),
        )


def lap_time_chart(
    pal: Palette,
    first: tuple[str, pd.DataFrame],
    second: tuple[str, pd.DataFrame],
    periods: list[tuple[int, int, str]],
) -> go.Figure:
    fig = _figure(pal, 460, hovermode="x unified")
    _shade_periods(pal, fig, periods)
    for (code, laps), colour in ((first, pal.driver_a), (second, pal.driver_b)):
        tyre = laps["Compound"].fillna("unknown tyre").astype(str).str.lower()
        age = [f", {int(a)} laps old" if pd.notna(a) else "" for a in laps["TyreLife"]]
        text = [
            f"{format_lap_time(s)}, {t}{a}"
            for s, t, a in zip(laps["Seconds"], tyre, age, strict=True)
        ]
        fig.add_trace(
            go.Scatter(
                x=laps["LapNumber"],
                y=laps["Seconds"],
                name=code,
                mode="lines+markers",
                line=dict(color=colour, width=2),
                connectgaps=False,
                marker=dict(size=8, color=colour, line=dict(color=pal.surface, width=2)),
                text=text,
                hovertemplate="%{text}",
            )
        )
    seconds = pd.concat([first[1]["Seconds"], second[1]["Seconds"]]).dropna()
    fig.update_xaxes(title_text="Lap", hoverformat="d")
    if not seconds.empty:
        fig.update_yaxes(**_time_ticks(seconds.min(), seconds.max()))
    return fig


def position_chart(
    pal: Palette,
    table: pd.DataFrame,
    driver_a: str,
    driver_b: str,
    periods: list[tuple[int, int, str]],
) -> go.Figure:
    """Everyone's position by lap, with the two chosen drivers picked out."""
    fig = _figure(
        pal, 620, hovermode="closest", showlegend=False, margin=dict(l=60, r=48, t=8, b=52)
    )
    _shade_periods(pal, fig, periods)
    colours = {driver_a: pal.driver_a, driver_b: pal.driver_b}
    last_lap = table.index.max()
    for code in sorted(table.columns, key=lambda c: c in colours):
        line = table[code].dropna()
        if line.empty:
            continue
        chosen = code in colours
        fig.add_trace(
            go.Scatter(
                x=line.index,
                y=line,
                name=code,
                mode="lines",
                line=dict(color=colours.get(code, pal.faint), width=3 if chosen else 1.25),
                hovertemplate=f"<b>{code}</b> P%{{y:.0f}}, lap %{{x}}<extra></extra>",
            )
        )
    # Label the right edge. Longest-running drivers go first, so a late retirement
    # can't print over whoever finished in that position.
    labelled = set()
    for code in table.apply(pd.Series.last_valid_index).sort_values(ascending=False).index:
        line = table[code].dropna()
        chosen = code in colours
        if not line.empty and line.index[-1] >= last_lap - 3 and line.iloc[-1] not in labelled:
            labelled.add(line.iloc[-1])
            fig.add_annotation(
                x=1,
                xref="paper",
                y=line.iloc[-1],
                text=f"<b>{code}</b>" if chosen else code,
                showarrow=False,
                xanchor="left",
                xshift=6,
                font=dict(size=12, color=pal.text if chosen else pal.muted),
            )
    fig.update_xaxes(title_text="Lap", range=[0, last_lap], showgrid=False)
    fig.update_yaxes(
        title_text="Position",
        range=[len(table.columns) + 0.5, -0.5],
        tickvals=[1, 5, 10, 15, 20],
        showgrid=False,
    )
    return fig


def strategy_chart(pal: Palette, stints: pd.DataFrame, order: list[str]) -> go.Figure:
    """One bar per driver, split where they changed tyres."""
    fig = _figure(pal, max(26 * len(order) + 70, 200), barmode="stack", bargap=0.3)
    for name, (letter, colour) in theme.COMPOUNDS.items():
        part = stints[stints["Compound"] == name]
        if name == "UNKNOWN":
            part = stints[~stints["Compound"].isin(set(theme.COMPOUNDS) - {"UNKNOWN"})]
        if part.empty:
            continue
        fig.add_trace(
            go.Bar(
                y=part["Driver"],
                x=part["Last"] - part["First"] + 1,
                base=part["First"] - 1,
                orientation="h",
                name=name.capitalize(),
                marker=dict(color=colour, line=dict(color=pal.outline, width=1)),
                text=[letter if n >= 3 else "" for n in part["Laps"]],
                textposition="inside",
                insidetextanchor="middle",
                textangle=0,
                textfont=dict(color=theme.INK, size=12, weight=700),
                customdata=part[["First", "Last", "Laps"]],
                hovertemplate=(
                    f"<b>%{{y}}, {name.lower()}</b><br>Laps %{{customdata[0]}} to "
                    "%{customdata[1]} (%{customdata[2]} laps)<extra></extra>"
                ),
            )
        )
    fig.update_xaxes(title_text="Lap")
    fig.update_yaxes(
        categoryorder="array",
        categoryarray=order[::-1],
        showgrid=False,
        tickfont_color=pal.text,
    )
    return fig
