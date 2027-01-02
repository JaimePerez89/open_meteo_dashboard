# Interactive Open-Meteo weather dashboard built with Shiny for Python Express.

import asyncio
import logging
from datetime import date

import polars as pl
from faicons import icon_svg
from shiny import reactive
from shiny.express import input, render, ui
from shiny.types import SilentException
from shinywidgets import render_plotly

from open_meteo import fetch_hourly_weather_with_store
from open_meteo.analytics import (
    CALM_THRESHOLD_MS,
    DEFAULT_END,
    DEFAULT_LAT,
    DEFAULT_LON,
    DEFAULT_START,
    Granularity,
    PrevailingWind,
    WeatherPayload,
    aggregate_weather,
    compute_kpis,
    compute_prevailing_wind,
    compute_summary_stats,
    convert_wind_to_ms,
    format_display_df,
    variable_choices,
)
from open_meteo.charts import (
    make_distribution_figure,
    make_precipitation_figure,
    make_pressure_figure,
    make_temp_wind_figure,
    make_wind_rose_figure,
    make_wind_scatter_figure,
)


SOURCE_LABELS: dict[str, str] = {
    "database": "PostgreSQL",
    "api": "Open-Meteo API",
    "api+database": "PostgreSQL + API",
    "http_cache": "Open-Meteo / SQLite",
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _input_or(getter, default):
    """Read a Shiny input, falling back cleanly if the client has not sent it yet."""
    try:
        value = getter()
        return default if value is None else value
    except SilentException:
        return default


def _fmt(value: float | None, decimals: int = 1, suffix: str = "") -> str:
    if value is None:
        return "—"
    return f"{value:,.{decimals}f}{suffix}"


def _parse_query(
    lat_raw: float | None,
    lon_raw: float | None,
    date_range: tuple[date, date] | list[date] | None,
) -> tuple[float, float, str, str] | str:
    """Validate sidebar query inputs and return normalized values or an error message."""
    if lat_raw is None or lon_raw is None:
        return "Please enter both latitude and longitude."
    try:
        lat = float(lat_raw)
        lon = float(lon_raw)
    except (TypeError, ValueError):
        return "Latitude and longitude must be valid numbers."

    if not -90.0 <= lat <= 90.0:
        return f"Latitude must be between -90 and 90 (got {lat})."
    if not -180.0 <= lon <= 180.0:
        return f"Longitude must be between -180 and 180 (got {lon})."

    if not date_range or len(date_range) != 2 or date_range[0] is None or date_range[1] is None:
        return "Please select both a start date and an end date."

    start, end = date_range[0], date_range[1]
    if start > end:
        return f"Start date ({start.isoformat()}) must be on or before end date ({end.isoformat()})."

    return lat, lon, start.isoformat(), end.isoformat()


# ---------------------------------------------------------------------------
# Page options & global styles
# ---------------------------------------------------------------------------

ui.page_opts(
    title="Open-Meteo Weather",
    window_title="Open-Meteo Weather Dashboard",
    id="main_nav",
    theme=ui.Theme("shiny"),
    fillable=False,
)

# ---------------------------------------------------------------------------
# Shared sidebar (location, dates, load trigger, aggregation, metadata)
# ---------------------------------------------------------------------------

with ui.sidebar(title="Location & period", width=290, open="desktop"):
    ui.busy_indicators.use(spinners=True, pulse=False)
    ui.tags.style(
        """
        .om-meta-list {
            font-size: 0.82rem;
            line-height: 1.55;
            margin: 0;
            opacity: 0.9;
        }
        .om-meta-row {
            display: flex;
            justify-content: space-between;
            gap: 0.5rem;
        }
        .om-meta-label {
            opacity: 0.7;
        }
        .om-series-bar .shiny-input-checkboxgroup {
            margin-bottom: 0;
        }
        .om-series-bar .form-check-inline {
            margin-right: 1rem;
            margin-bottom: 0;
            font-size: 0.86rem;
        }
        .bslib-value-box .value-box-value {
            font-size: 1.55rem !important;
            font-weight: 600;
        }
        .bslib-value-box .value-box-title {
            font-size: 0.82rem;
            text-transform: uppercase;
            letter-spacing: 0.03em;
            opacity: 0.78;
        }
        """
    )
    with ui.layout_columns(col_widths=(6, 6), gap="0.5rem"):
        ui.input_numeric(
            "latitude",
            "Latitude (°)",
            value=DEFAULT_LAT,
            min=-90,
            max=90,
            step=0.01,
        )
        ui.input_numeric(
            "longitude",
            "Longitude (°)",
            value=DEFAULT_LON,
            min=-180,
            max=180,
            step=0.01,
        )

    ui.input_date_range(
        "date_range",
        "Date range",
        start=DEFAULT_START,
        end=DEFAULT_END,
        format="yyyy-mm-dd",
    )

    ui.input_task_button(
        "load_data",
        "Load data",
        icon=icon_svg("cloud-arrow-down"),
        label_busy="Loading...",
        width="100%",
    )

    ui.hr(class_="my-2")

    ui.input_radio_buttons(
        "granularity",
        "Time-series aggregation",
        choices={"hourly": "Hourly", "daily": "Daily"},
        selected="hourly",
        inline=True,
    )

    ui.hr(class_="my-2")

    @render.ui
    def location_summary():
        status = fetch_weather_task.status()
        if status == "running":
            return ui.p(
                "Fetching historical data from Open-Meteo…",
                class_="text-muted small mb-0",
            )
        if status == "initial":
            return ui.p("Waiting for initial load…", class_="text-muted small mb-0")

        payload = weather_payload()
        if payload.error:
            return ui.div(
                ui.strong("Load failed", class_="d-block mb-1"),
                payload.error,
                class_="alert alert-danger py-2 px-2 small mb-0",
                role="alert",
            )

        meta = payload.metadata
        if meta is None:
            return ui.p("No metadata available.", class_="text-muted small mb-0")

        return ui.div(
            ui.div(
                ui.span("Resolved location", class_="fw-semibold small d-block mb-1"),
                ui.div(
                    ui.div(
                        ui.span("Grid lat", class_="om-meta-label"),
                        ui.span(f"{meta.latitude:.4f}°"),
                        class_="om-meta-row",
                    ),
                    ui.div(
                        ui.span("Grid lon", class_="om-meta-label"),
                        ui.span(f"{meta.longitude:.4f}°"),
                        class_="om-meta-row",
                    ),
                    ui.div(
                        ui.span("Elevation", class_="om-meta-label"),
                        ui.span(f"{meta.elevation:.0f} m"),
                        class_="om-meta-row",
                    ),
                    ui.div(
                        ui.span("Timezone", class_="om-meta-label"),
                        ui.span(meta.timezone),
                        class_="om-meta-row",
                    ),
                    ui.div(
                        ui.span("Observations", class_="om-meta-label"),
                        ui.span(f"{payload.df.height:,} hrs"),
                        class_="om-meta-row",
                    ),
                    ui.div(
                        ui.span("Source", class_="om-meta-label"),
                        ui.span(SOURCE_LABELS.get(payload.source or "", "—")),
                        class_="om-meta-row",
                    ),
                    class_="om-meta-list",
                ),
            ),
        )

    ui.hr(class_="my-2")

    @render.download_button(
        label="Download hourly CSV",
        icon=icon_svg("download"),
        class_="btn-outline-secondary btn-sm w-100",
        filename=lambda: (
            f"open_meteo_{weather_payload().latitude:.4f}_{weather_payload().longitude:.4f}"
            f"_{weather_payload().start_date}_to_{weather_payload().end_date}.csv"
        ),
    )
    def download_hourly_csv():
        df = weather_payload().df
        yield df.write_csv()


# ---------------------------------------------------------------------------
# Background fetch task & shared reactive data pipeline
# ---------------------------------------------------------------------------

initialized = reactive.value(False)


@ui.bind_task_button(button_id="load_data")
@reactive.extended_task
async def fetch_weather_task(
    latitude: float,
    longitude: float,
    start_date: str,
    end_date: str,
) -> WeatherPayload:
    try:
        df, metadata, source = await asyncio.to_thread(
            fetch_hourly_weather_with_store,
            latitude,
            longitude,
            start_date,
            end_date,
        )
        df = convert_wind_to_ms(df)
        return WeatherPayload(
            df=df,
            metadata=metadata,
            latitude=latitude,
            longitude=longitude,
            start_date=start_date,
            end_date=end_date,
            source=source,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Failed to load weather data for (%s, %s).", latitude, longitude)
        return WeatherPayload(
            df=pl.DataFrame(),
            metadata=None,
            latitude=latitude,
            longitude=longitude,
            start_date=start_date,
            end_date=end_date,
            error=str(exc),
        )


@reactive.effect
def _initial_load():
    with reactive.isolate():
        already = initialized()
    if not already:
        initialized.set(True)
        fetch_weather_task(DEFAULT_LAT, DEFAULT_LON, DEFAULT_START, DEFAULT_END)


@reactive.effect
@reactive.event(input.load_data)
def _manual_load():
    with reactive.isolate():
        parsed = _parse_query(input.latitude(), input.longitude(), input.date_range())
    if isinstance(parsed, str):
        ui.notification_show(parsed, type="error", duration=6)
        return
    lat, lon, start_date, end_date = parsed
    fetch_weather_task(lat, lon, start_date, end_date)


@reactive.calc
def weather_payload() -> WeatherPayload:
    return fetch_weather_task.result()


@reactive.calc
def hourly_df() -> pl.DataFrame:
    payload = weather_payload()
    if payload.error or payload.df.is_empty():
        return pl.DataFrame()
    return payload.df


@reactive.calc
def display_df() -> pl.DataFrame:
    gran: Granularity = "daily" if _input_or(input.granularity, "hourly") == "daily" else "hourly"
    return aggregate_weather(hourly_df(), granularity=gran)


@reactive.calc
def kpis() -> dict[str, float | int | str | None]:
    return compute_kpis(hourly_df())


@reactive.calc
def prevailing_wind() -> PrevailingWind:
    sectors = int(_input_or(input.rose_sectors, "16"))
    return compute_prevailing_wind(hourly_df(), n_sectors=sectors)


@reactive.calc
def is_dark_mode() -> bool:
    return _input_or(input.color_mode, "light") == "dark"


# ---------------------------------------------------------------------------
# Tab 1: Overview & Time Series
# ---------------------------------------------------------------------------

with ui.nav_panel("Time Series", icon=icon_svg("chart-line")):
    with ui.layout_column_wrap(width="220px", fill=False, class_="mb-3"):
        with ui.value_box(showcase=icon_svg("temperature-half"), theme="primary"):
            "Mean temperature"

            @render.text
            def kpi_temp():
                return _fmt(kpis()["temp_mean"], 1, " °C")

            @render.text
            def kpi_temp_ctx():
                k = kpis()
                if k["temp_min"] is None or k["temp_max"] is None:
                    return "No data"
                return f"Min {_fmt(k['temp_min'], 1, '°')} · Max {_fmt(k['temp_max'], 1, '°')}"

        with ui.value_box(showcase=icon_svg("cloud-rain"), theme="info"):
            "Total precipitation"

            @render.text
            def kpi_precip():
                return _fmt(kpis()["precip_total"], 1, " mm")

            @render.text
            def kpi_precip_ctx():
                k = kpis()
                if k["precip_total"] is None:
                    return "No data"
                return f"Rain {_fmt(k['rain_total'], 1, ' mm')} · {k['rainy_hours']} wet hrs"

        with ui.value_box(showcase=icon_svg("wind"), theme="secondary"):
            "Mean wind speed"

            @render.text
            def kpi_wind():
                return _fmt(kpis()["wind_mean"], 1, " m/s")

            @render.text
            def kpi_wind_ctx():
                k = kpis()
                if k["gust_max"] is None:
                    return "No data"
                return f"Max gust {_fmt(k['gust_max'], 1, ' m/s')}"

        with ui.value_box(showcase=icon_svg("gauge-high"), theme="light"):
            "Mean sea-level pressure"

            @render.text
            def kpi_pressure():
                return _fmt(kpis()["pressure_mean"], 1, " hPa")

            @render.text
            def kpi_pressure_ctx():
                k = kpis()
                if k["pressure_min"] is None or k["pressure_max"] is None:
                    return "No data"
                return f"{_fmt(k['pressure_min'], 0)}–{_fmt(k['pressure_max'], 0)} hPa"

    with ui.card(full_screen=True, class_="mb-3"):
        with ui.card_header(class_="d-flex flex-wrap align-items-center justify-content-between gap-2"):
            with ui.div(class_="d-flex align-items-center gap-2"):
                ui.span("Temperature & wind time series")
                with ui.tooltip(placement="right"):
                    icon_svg("circle-info", title="Dual axis info", a11y="sem")
                    "Temperature (°C) is shown on the left axis and wind speed/gusts (m/s) on the right axis. Use the checkboxes or click legend items to toggle series."
            with ui.div(class_="om-series-bar"):
                ui.input_checkbox_group(
                    "ts_variables",
                    None,
                    choices={
                        "temperature_2m": "Temperature (2m)",
                        "wind_speed_10m": "Wind speed (10m)",
                        "wind_gusts_10m": "Wind gusts (10m)",
                    },
                    selected=["temperature_2m", "wind_speed_10m", "wind_gusts_10m"],
                    inline=True,
                )

        @render_plotly(height="410px")
        def temp_wind_plot():
            gran: Granularity = "daily" if _input_or(input.granularity, "hourly") == "daily" else "hourly"
            selected = list(_input_or(input.ts_variables, ["temperature_2m", "wind_speed_10m", "wind_gusts_10m"]))
            return make_temp_wind_figure(
                display_df(),
                variables=selected,
                granularity=gran,
                dark_mode=is_dark_mode(),
            )

    with ui.layout_columns(col_widths={"sm": (12,), "lg": (6, 6)}):
        with ui.card(full_screen=True):
            ui.card_header("Precipitation & rain")

            @render_plotly(height="320px")
            def precipitation_plot():
                gran: Granularity = "daily" if _input_or(input.granularity, "hourly") == "daily" else "hourly"
                return make_precipitation_figure(
                    display_df(),
                    granularity=gran,
                    dark_mode=is_dark_mode(),
                )

        with ui.card(full_screen=True):
            ui.card_header("Atmospheric pressure")

            @render_plotly(height="320px")
            def pressure_plot():
                gran: Granularity = "daily" if _input_or(input.granularity, "hourly") == "daily" else "hourly"
                return make_pressure_figure(
                    display_df(),
                    granularity=gran,
                    dark_mode=is_dark_mode(),
                )


# ---------------------------------------------------------------------------
# Tab 2: Wind Analysis & Wind Rose
# ---------------------------------------------------------------------------

with ui.nav_panel("Wind", icon=icon_svg("compass")):
    with ui.layout_column_wrap(width="220px", fill=False, class_="mb-3"):
        with ui.value_box(showcase=icon_svg("wind"), theme="primary"):
            "Mean wind speed"

            @render.text
            def wind_kpi_mean():
                return _fmt(kpis()["wind_mean"], 1, " m/s")

            @render.text
            def wind_kpi_mean_ctx():
                n = kpis()["n_hours"]
                return f"Across {n:,} hourly obs" if n else "No data"

        with ui.value_box(showcase=icon_svg("burst"), theme="secondary"):
            "Peak wind gust"

            @render.text
            def wind_kpi_gust():
                return _fmt(kpis()["gust_max"], 1, " m/s")

            "Maximum recorded hourly gust"

        with ui.value_box(showcase=icon_svg("compass"), theme="info"):
            with ui.div(class_="d-inline-flex align-items-center gap-1"):
                ui.span("Prevailing direction")
                with ui.tooltip(placement="top"):
                    icon_svg("circle-info", title="Prevailing wind method", a11y="sem")
                    (
                        "Most frequent compass sector (mode), excluding calm hours "
                        f"(< {CALM_THRESHOLD_MS:.1f} m/s), per WMO/AMS convention and synced "
                        "with the Wind rose sector selector. Vector mean is the speed-weighted "
                        "resultant direction with persistence (|V_res| / V_mean)."
                    )

            @render.text
            def wind_kpi_dir():
                return prevailing_wind().cardinal

            @render.text
            def wind_kpi_dir_ctx():
                pw = prevailing_wind()
                if pw.cardinal == "—":
                    return "No data"
                if pw.cardinal == "Calm":
                    return f"All obs < {CALM_THRESHOLD_MS:.1f} m/s"
                parts = [f"{_fmt(pw.frequency_pct, 1, '%')} of non-calm"]
                if pw.vector_mean_deg is not None and pw.persistence is not None:
                    parts.append(
                        f"Vec {_fmt(pw.vector_mean_deg, 0, '°')} ({pw.persistence * 100:.0f}%)"
                    )
                return " · ".join(parts)

        with ui.value_box(showcase=icon_svg("leaf"), theme="light"):
            "Calm hours"

            @render.text
            def wind_kpi_calm():
                return _fmt(kpis()["calm_pct"], 1, "%")

            f"Wind speed < {CALM_THRESHOLD_MS:.1f} m/s"

    with ui.layout_columns(col_widths={"sm": (12,), "lg": (6, 6)}):
        with ui.card(full_screen=True):
            with ui.card_header(class_="d-flex flex-wrap align-items-center justify-content-between gap-2"):
                ui.span("Wind rose")
                with ui.toolbar(align="right", gap="0.5rem"):
                    ui.toolbar_input_select(
                        "rose_metric",
                        "Wind metric",
                        choices={
                            "wind_speed_10m": "Speed (10m)",
                            "wind_gusts_10m": "Gusts (10m)",
                        },
                        selected="wind_speed_10m",
                        icon=icon_svg("wind"),
                    )
                    ui.toolbar_input_select(
                        "rose_sectors",
                        "Direction sectors",
                        choices={"8": "8 sectors", "16": "16 sectors"},
                        selected="16",
                        icon=icon_svg("compass"),
                    )

            @render_plotly(height="450px")
            def wind_rose_plot():
                speed_col = _input_or(input.rose_metric, "wind_speed_10m")
                sectors = int(_input_or(input.rose_sectors, "16"))
                return make_wind_rose_figure(
                    hourly_df(),
                    speed_col=speed_col,
                    n_sectors=sectors,
                    dark_mode=is_dark_mode(),
                )

        with ui.card(full_screen=True):
            with ui.card_header(class_="d-flex align-items-center justify-content-between gap-2"):
                ui.span("Direction vs. speed")
                with ui.tooltip(placement="left"):
                    icon_svg("circle-info", title="Scatter info", a11y="sem")
                    "Points are colored by air temperature (°C) to show which wind regimes bring warmer or cooler air."

            @render_plotly(height="450px")
            def wind_scatter_plot():
                speed_col = _input_or(input.rose_metric, "wind_speed_10m")
                return make_wind_scatter_figure(
                    hourly_df(),
                    speed_col=speed_col,
                    dark_mode=is_dark_mode(),
                )


# ---------------------------------------------------------------------------
# Tab 3: Statistics & Distributions
# ---------------------------------------------------------------------------

with ui.nav_panel("Statistics", icon=icon_svg("chart-column")):
    with ui.card(full_screen=True, class_="mb-3"):
        with ui.card_header(class_="d-flex flex-wrap align-items-center justify-content-between gap-2"):
            ui.span("Variable distribution")
            with ui.toolbar(align="right", gap="0.5rem"):
                ui.toolbar_input_select(
                    "dist_variable",
                    "Variable",
                    choices=variable_choices(),
                    selected="temperature_2m",
                    icon=icon_svg("sliders"),
                )

        @render_plotly(height="390px")
        def distribution_plot():
            var = _input_or(input.dist_variable, "temperature_2m")
            return make_distribution_figure(
                hourly_df(),
                variable=var,
                dark_mode=is_dark_mode(),
            )

    with ui.card(full_screen=True):
        with ui.card_header(class_="d-flex align-items-center justify-content-between"):
            ui.span("Summary statistics (hourly observations)")
            with ui.tooltip(placement="left"):
                icon_svg("circle-info", title="Statistics note", a11y="sem")
                "Descriptive statistics are computed on the full hourly dataset. Wind direction mean uses the circular vector mean."

        @render.data_frame
        def stats_table():
            return render.DataGrid(
                compute_summary_stats(hourly_df()),
                height="420px",
                summary=True,
                filters=False,
            )


# ---------------------------------------------------------------------------
# Tab 4: Raw / Aggregated Data Explorer
# ---------------------------------------------------------------------------

with ui.nav_panel("Data", icon=icon_svg("table")):
    with ui.card(full_screen=True):
        with ui.card_header(class_="d-flex flex-wrap align-items-center justify-content-between gap-2"):
            @render.text
            def data_header():
                df = display_df()
                gran = "daily" if _input_or(input.granularity, "hourly") == "daily" else "hourly"
                return f"Weather observations ({gran}, {df.height:,} rows)"

            @render.download_button(
                label="Download view CSV",
                icon=icon_svg("download"),
                class_="btn-outline-primary btn-sm",
                filename=lambda: (
                    f"open_meteo_{input.granularity()}_{weather_payload().latitude:.4f}"
                    f"_{weather_payload().longitude:.4f}_{weather_payload().start_date}"
                    f"_to_{weather_payload().end_date}.csv"
                ),
            )
            def download_view_csv():
                yield display_df().write_csv()

        @render.data_frame
        def data_table():
            return render.DataGrid(
                format_display_df(display_df()),
                height="560px",
                filters=True,
                summary=True,
            )


# ---------------------------------------------------------------------------
# Right-side navbar control: light / dark mode toggle
# ---------------------------------------------------------------------------

ui.nav_spacer()
with ui.nav_control():
    ui.input_dark_mode(id="color_mode", mode="light")
