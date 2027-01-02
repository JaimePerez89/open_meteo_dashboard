"""Interactive Plotly figure builders for the Open-Meteo dashboard."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import plotly.graph_objects as go
import polars as pl
from plotly.subplots import make_subplots

from open_meteo.analytics import (
    CARDINAL_8,
    Granularity,
    compute_wind_rose,
    get_variable_meta,
)

WIND_ROSE_PALETTE: tuple[str, ...] = (
    "#93c5fd",  # 0-2 m/s
    "#38bdf8",  # 2-4 m/s
    "#2dd4bf",  # 4-6 m/s
    "#facc15",  # 6-8 m/s
    "#fb923c",  # 8-10 m/s
    "#dc2626",  # >= 10 m/s
)

TEMP_WIND_DASH: dict[str, str] = {
    "temperature_2m": "solid",
    "wind_speed_10m": "solid",
    "wind_gusts_10m": "dash",
}

STANDARD_PRESSURE_HPA = 1013.25


def _theme_tokens(dark_mode: bool) -> dict[str, str]:
    if dark_mode:
        return {
            "template": "plotly_dark",
            "font_color": "#e2e8f0",
            "muted": "#94a3b8",
            "grid": "rgba(148, 163, 184, 0.16)",
            "line": "rgba(148, 163, 184, 0.35)",
            "polar_bg": "rgba(30, 41, 59, 0.35)",
        }
    return {
        "template": "plotly_white",
        "font_color": "#1e293b",
        "muted": "#64748b",
        "grid": "rgba(100, 116, 139, 0.15)",
        "line": "rgba(100, 116, 139, 0.35)",
        "polar_bg": "rgba(241, 245, 249, 0.6)",
    }


def _apply_base_layout(
    fig: go.Figure,
    *,
    dark_mode: bool,
    margin: dict[str, int] | None = None,
    legend_y: float = 1.12,
    hovermode: str = "x unified",
    show_legend: bool = True,
) -> go.Figure:
    tokens = _theme_tokens(dark_mode)
    fig.update_layout(
        template=tokens["template"],
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={
            "family": "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
            "color": tokens["font_color"],
            "size": 12,
        },
        margin=margin or {"l": 56, "r": 56, "t": 44, "b": 44},
        hovermode=hovermode,
        showlegend=show_legend,
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": legend_y,
            "xanchor": "left",
            "x": 0.0,
            "itemclick": "toggle",
            "itemdoubleclick": "toggleothers",
        },
    )
    return fig


def _date_values(df: pl.DataFrame) -> list:
    return df["date"].to_list()


def _float_values(df: pl.DataFrame, col: str) -> list[float | None]:
    return df[col].cast(pl.Float64).to_list()


def empty_figure(message: str = "No data available for the selected range.", *, dark_mode: bool = False) -> go.Figure:
    """Return a clean placeholder Plotly figure displaying an informative message."""
    tokens = _theme_tokens(dark_mode)
    fig = go.Figure()
    fig.add_annotation(
        text=message,
        xref="paper",
        yref="paper",
        x=0.5,
        y=0.5,
        showarrow=False,
        font={"size": 14, "color": tokens["muted"]},
    )
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return _apply_base_layout(
        fig,
        dark_mode=dark_mode,
        show_legend=False,
        hovermode="closest",
        margin={"l": 24, "r": 24, "t": 24, "b": 24},
    )


def make_temp_wind_figure(
    df: pl.DataFrame,
    *,
    variables: Sequence[str] = ("temperature_2m", "wind_speed_10m", "wind_gusts_10m"),
    granularity: Granularity = "hourly",
    dark_mode: bool = False,
) -> go.Figure:
    """Build a dual-Y-axis interactive line chart for temperature and wind variables."""
    if df.is_empty():
        return empty_figure("No weather observations to plot.", dark_mode=dark_mode)

    selected = [v for v in variables if v in df.columns]
    if not selected:
        return empty_figure(
            "Select at least one variable above to display the time series.",
            dark_mode=dark_mode,
        )

    tokens = _theme_tokens(dark_mode)
    dates = _date_values(df)
    has_temp = "temperature_2m" in selected
    has_wind = any(v in selected for v in ("wind_speed_10m", "wind_gusts_10m"))

    fig = make_subplots(specs=[[{"secondary_y": True}]])

    for var in selected:
        meta = get_variable_meta(var)
        is_wind = var != "temperature_2m"
        dash = TEMP_WIND_DASH.get(var, "solid")
        width = 2.2 if var == "temperature_2m" else (1.9 if var == "wind_speed_10m" else 1.5)
        if granularity == "daily" and var == "wind_gusts_10m":
            trace_name = "Max wind gusts (10m)"
        else:
            trace_name = meta.label

        fig.add_trace(
            go.Scatter(
                x=dates,
                y=_float_values(df, var),
                name=trace_name,
                mode="lines",
                line={"color": meta.color, "width": width, "dash": dash},
                opacity=0.92 if var != "wind_gusts_10m" else 0.85,
                hovertemplate=f"<b>{trace_name}</b>: %{{y:.1f}} {meta.unit}<extra></extra>",
            ),
            secondary_y=is_wind and has_temp,
        )

    fig.update_xaxes(
        gridcolor=tokens["grid"],
        linecolor=tokens["line"],
        showspikes=True,
        spikemode="across",
        spikesnap="cursor",
        spikethickness=1,
        spikecolor=tokens["muted"],
        rangeslider={"visible": True, "thickness": 0.06},
    )

    if has_temp:
        fig.update_yaxes(
            title_text="Temperature (°C)",
            title_font={"color": get_variable_meta("temperature_2m").color},
            gridcolor=tokens["grid"],
            linecolor=tokens["line"],
            secondary_y=False,
        )
        if has_wind:
            fig.update_yaxes(
                title_text="Wind (m/s)",
                title_font={"color": get_variable_meta("wind_speed_10m").color},
                showgrid=False,
                linecolor=tokens["line"],
                rangemode="tozero",
                secondary_y=True,
            )
        else:
            fig.update_yaxes(visible=False, secondary_y=True)
    else:
        fig.update_yaxes(
            title_text="Wind (m/s)",
            title_font={"color": get_variable_meta("wind_speed_10m").color},
            gridcolor=tokens["grid"],
            linecolor=tokens["line"],
            rangemode="tozero",
            secondary_y=False,
        )
        fig.update_yaxes(visible=False, secondary_y=True)

    return _apply_base_layout(fig, dark_mode=dark_mode, legend_y=1.08)


def make_precipitation_figure(
    df: pl.DataFrame,
    *,
    granularity: Granularity = "hourly",
    dark_mode: bool = False,
) -> go.Figure:
    """Build an interactive bar chart comparing precipitation and rain (mm)."""
    if df.is_empty():
        return empty_figure("No precipitation observations to plot.", dark_mode=dark_mode)

    cols = [c for c in ("precipitation", "rain") if c in df.columns]
    if not cols:
        return empty_figure("Precipitation columns are not available.", dark_mode=dark_mode)

    tokens = _theme_tokens(dark_mode)
    dates = _date_values(df)
    fig = go.Figure()

    for col in cols:
        meta = get_variable_meta(col)
        label = f"{meta.label} ({'daily sum' if granularity == 'daily' else 'hourly'})"
        fig.add_trace(
            go.Bar(
                x=dates,
                y=_float_values(df, col),
                name=meta.label,
                marker_color=meta.color,
                opacity=0.88 if col == "precipitation" else 0.95,
                hovertemplate=f"<b>{label}</b>: %{{y:.2f}} {meta.unit}<extra></extra>",
            )
        )

    fig.update_layout(barmode="group", bargap=0.15)
    fig.update_xaxes(gridcolor=tokens["grid"], linecolor=tokens["line"])
    fig.update_yaxes(
        title_text="Precipitation (mm)",
        gridcolor=tokens["grid"],
        linecolor=tokens["line"],
        rangemode="tozero",
    )

    return _apply_base_layout(
        fig,
        dark_mode=dark_mode,
        margin={"l": 56, "r": 24, "t": 44, "b": 44},
        legend_y=1.08,
    )


def make_pressure_figure(
    df: pl.DataFrame,
    *,
    granularity: Granularity = "hourly",
    dark_mode: bool = False,
) -> go.Figure:
    """Build an interactive line chart of sea-level and surface pressure (hPa)."""
    if df.is_empty():
        return empty_figure("No pressure observations to plot.", dark_mode=dark_mode)

    cols = [c for c in ("pressure_msl", "surface_pressure") if c in df.columns]
    if not cols:
        return empty_figure("Pressure columns are not available.", dark_mode=dark_mode)

    tokens = _theme_tokens(dark_mode)
    dates = _date_values(df)
    fig = go.Figure()

    for col in cols:
        meta = get_variable_meta(col)
        fig.add_trace(
            go.Scatter(
                x=dates,
                y=_float_values(df, col),
                name=meta.label,
                mode="lines",
                line={
                    "color": meta.color,
                    "width": 2.1 if col == "pressure_msl" else 1.8,
                    "dash": "solid" if col == "pressure_msl" else "dot",
                },
                hovertemplate=f"<b>{meta.label}</b>: %{{y:.1f}} {meta.unit}<extra></extra>",
            )
        )

    fig.add_hline(
        y=STANDARD_PRESSURE_HPA,
        line_dash="dash",
        line_width=1,
        line_color=tokens["muted"],
        annotation_text="1013.25 hPa (std)",
        annotation_position="top right",
        annotation_font={"size": 10, "color": tokens["muted"]},
    )

    fig.update_xaxes(gridcolor=tokens["grid"], linecolor=tokens["line"])
    y_title = "Mean pressure (hPa)" if granularity == "daily" else "Pressure (hPa)"
    fig.update_yaxes(title_text=y_title, gridcolor=tokens["grid"], linecolor=tokens["line"])

    return _apply_base_layout(
        fig,
        dark_mode=dark_mode,
        margin={"l": 60, "r": 24, "t": 44, "b": 44},
        legend_y=1.08,
    )


def make_wind_rose_figure(
    df: pl.DataFrame,
    *,
    speed_col: str = "wind_speed_10m",
    n_sectors: int = 16,
    dark_mode: bool = False,
) -> go.Figure:
    """Build an interactive polar stacked bar wind rose diagram."""
    rose = compute_wind_rose(df, speed_col=speed_col, n_sectors=n_sectors)
    if rose.is_empty():
        return empty_figure("Wind speed or direction data is unavailable.", dark_mode=dark_mode)

    tokens = _theme_tokens(dark_mode)
    speed_meta = get_variable_meta(speed_col)
    fig = go.Figure()

    ordered_bins = (
        rose.select("speed_bin", "bin_order")
        .unique()
        .sort("bin_order")["speed_bin"]
        .to_list()
    )

    for idx, bin_label in enumerate(ordered_bins):
        sub = rose.filter(pl.col("speed_bin") == bin_label).sort("theta")
        color = WIND_ROSE_PALETTE[min(idx, len(WIND_ROSE_PALETTE) - 1)]
        fig.add_trace(
            go.Barpolar(
                r=sub["pct"].to_list(),
                theta=sub["direction"].to_list(),
                name=bin_label,
                marker_color=color,
                marker_line_color=tokens["polar_bg"],
                marker_line_width=0.8,
                customdata=sub["count"].to_list(),
                hovertemplate=(
                    f"<b>%{{theta}}</b> · {bin_label}<br>"
                    "Share: %{r:.1f}%<br>"
                    "Hours: %{customdata}<extra></extra>"
                ),
            )
        )

    fig.update_layout(
        barmode="stack",
        polar={
            "bgcolor": tokens["polar_bg"],
            "radialaxis": {
                "ticksuffix": "%",
                "angle": 45,
                "tickfont": {"size": 10, "color": tokens["muted"]},
                "gridcolor": tokens["grid"],
                "linecolor": tokens["line"],
            },
            "angularaxis": {
                "direction": "clockwise",
                "rotation": 90,
                "gridcolor": tokens["grid"],
                "linecolor": tokens["line"],
                "tickfont": {"size": 11, "color": tokens["font_color"]},
            },
        },
    )

    fig = _apply_base_layout(
        fig,
        dark_mode=dark_mode,
        hovermode="closest",
        margin={"l": 40, "r": 40, "t": 36, "b": 36},
    )
    # Place the legend vertically to the right of the polar plot so it never
    # collides with southern petals or angular tick labels at any card width.
    fig.update_layout(
        legend={
            "orientation": "v",
            "x": 1.12,
            "xanchor": "left",
            "y": 0.5,
            "yanchor": "middle",
            "bgcolor": "rgba(0,0,0,0)",
            "title": {"text": speed_meta.label, "side": "top"},
            "itemclick": "toggle",
            "itemdoubleclick": "toggleothers",
        }
    )
    return fig


def make_wind_scatter_figure(
    df: pl.DataFrame,
    *,
    speed_col: str = "wind_speed_10m",
    dark_mode: bool = False,
) -> go.Figure:
    """Build a wind direction vs. speed scatter plot colored by temperature."""
    if df.is_empty() or speed_col not in df.columns or "wind_direction_10m" not in df.columns:
        return empty_figure("Wind direction and speed data are unavailable.", dark_mode=dark_mode)

    cols = ["date", speed_col, "wind_direction_10m"]
    has_temp = "temperature_2m" in df.columns
    if has_temp:
        cols.append("temperature_2m")

    valid = df.select(cols).drop_nulls().drop_nans()
    if valid.is_empty():
        return empty_figure("No valid wind observations to display.", dark_mode=dark_mode)

    # Cap plotted points for smooth browser interactivity on multi-year pulls.
    if valid.height > 2500:
        step = max(1, valid.height // 2500)
        valid = valid.gather_every(step)

    tokens = _theme_tokens(dark_mode)
    speed_meta = get_variable_meta(speed_col)
    dates_str = valid["date"].dt.strftime("%Y-%m-%d %H:%M").to_list()
    dirs = valid["wind_direction_10m"].cast(pl.Float64).to_list()
    speeds = valid[speed_col].cast(pl.Float64).to_list()

    marker: dict[str, object] = {"size": 6, "opacity": 0.68}
    if has_temp:
        marker.update(
            {
                "color": valid["temperature_2m"].cast(pl.Float64).to_list(),
                "colorscale": "RdYlBu_r",
                "showscale": True,
                "colorbar": {"title": "°C", "thickness": 12, "len": 0.8},
            }
        )
    else:
        marker["color"] = speed_meta.color

    customdata = (
        np.column_stack([dates_str, valid["temperature_2m"].cast(pl.Float64).to_numpy()])
        if has_temp
        else np.array(dates_str)
    )
    hover_tpl = (
        "<b>%{customdata[0]}</b><br>"
        "Direction: %{x:.0f}°<br>"
        f"{speed_meta.label}: %{{y:.1f}} {speed_meta.unit}<br>"
        "Temp: %{customdata[1]:.1f} °C<extra></extra>"
        if has_temp
        else (
            "<b>%{customdata}</b><br>"
            "Direction: %{x:.0f}°<br>"
            f"{speed_meta.label}: %{{y:.1f}} {speed_meta.unit}<extra></extra>"
        )
    )

    fig = go.Figure(
        data=[
            go.Scattergl(
                x=dirs,
                y=speeds,
                mode="markers",
                marker=marker,
                customdata=customdata,
                hovertemplate=hover_tpl,
                name=speed_meta.label,
            )
        ]
    )

    fig.update_xaxes(
        title_text="Wind direction (degrees)",
        range=[-5, 365],
        tickmode="array",
        tickvals=[0, 45, 90, 135, 180, 225, 270, 315, 360],
        ticktext=[*CARDINAL_8, "N"],
        gridcolor=tokens["grid"],
        linecolor=tokens["line"],
    )
    fig.update_yaxes(
        title_text=f"{speed_meta.label} ({speed_meta.unit})",
        rangemode="tozero",
        gridcolor=tokens["grid"],
        linecolor=tokens["line"],
    )

    return _apply_base_layout(
        fig,
        dark_mode=dark_mode,
        hovermode="closest",
        show_legend=False,
        margin={"l": 56, "r": 24, "t": 32, "b": 48},
    )


def make_distribution_figure(
    df: pl.DataFrame,
    *,
    variable: str = "temperature_2m",
    dark_mode: bool = False,
) -> go.Figure:
    """Build a combined box plot + histogram distribution figure for one variable."""
    if df.is_empty() or variable not in df.columns:
        return empty_figure("Select a valid variable to inspect its distribution.", dark_mode=dark_mode)

    clean = df[variable].cast(pl.Float64).drop_nulls().drop_nans()
    if clean.is_empty():
        return empty_figure("No valid observations for this variable.", dark_mode=dark_mode)

    tokens = _theme_tokens(dark_mode)
    meta = get_variable_meta(variable)
    values = clean.to_list()
    unit_suffix = f" {meta.unit}" if meta.unit else ""
    x_label = f"{meta.label} ({meta.unit})" if meta.unit else meta.label

    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.04,
        row_heights=[0.24, 0.76],
    )

    fig.add_trace(
        go.Box(
            x=values,
            name=meta.label,
            marker_color=meta.color,
            line_color=meta.color,
            boxmean=True,
            orientation="h",
            hovertemplate=f"%{{x:.2f}}{unit_suffix}<extra></extra>",
        ),
        row=1,
        col=1,
    )

    fig.add_trace(
        go.Histogram(
            x=values,
            name="Count",
            nbinsx=30,
            marker_color=meta.color,
            opacity=0.82,
            hovertemplate=f"Range: %{{x}}{unit_suffix}<br>Count: %{{y}}<extra></extra>",
        ),
        row=2,
        col=1,
    )

    mean_val = float(clean.mean())
    median_val = float(clean.median())
    fig.add_vline(
        x=mean_val,
        row=2,
        col=1,
        line_dash="dash",
        line_width=1.4,
        line_color=tokens["font_color"],
        annotation_text=f"Mean: {mean_val:.1f}",
        annotation_position="top right",
        annotation_font={"size": 10, "color": tokens["font_color"]},
    )
    fig.add_vline(
        x=median_val,
        row=2,
        col=1,
        line_dash="dot",
        line_width=1.4,
        line_color=tokens["muted"],
        annotation_text=f"Median: {median_val:.1f}",
        annotation_position="top left",
        annotation_font={"size": 10, "color": tokens["muted"]},
    )

    fig.update_yaxes(visible=False, row=1, col=1)
    fig.update_yaxes(
        title_text="Hours",
        gridcolor=tokens["grid"],
        linecolor=tokens["line"],
        row=2,
        col=1,
    )
    fig.update_xaxes(
        title_text=x_label,
        gridcolor=tokens["grid"],
        linecolor=tokens["line"],
        row=2,
        col=1,
    )

    return _apply_base_layout(
        fig,
        dark_mode=dark_mode,
        show_legend=False,
        hovermode="closest",
        margin={"l": 56, "r": 24, "t": 30, "b": 48},
    )
