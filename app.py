# Interactive Open-Meteo weather dashboard built with Shiny for Python Express.

import asyncio
import logging
from datetime import date

import polars as pl
from faicons import icon_svg
from shiny import reactive
from shiny import ui as core_ui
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
    format_grid_df,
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

APP_CSS = """
:root {
    --om-bg: #f4f6f9;
    --om-surface: #ffffff;
    --om-sidebar-bg: #ffffff;
    --om-border: #e2e8f0;
    --om-border-strong: #cbd5e1;
    --om-text: #0f172a;
    --om-muted: #64748b;
    --om-accent: #1d6fd6;
    --om-accent-soft: rgba(29, 111, 214, 0.10);
    --om-shadow: 0 1px 2px rgba(15, 23, 42, 0.04), 0 1px 3px rgba(15, 23, 42, 0.03);
    --om-chip-bg: #f1f5f9;
    --om-temp: #e05a47;
    --om-precip: #0284c7;
    --om-wind: #2563eb;
    --om-gust: #7c3aed;
    --om-pressure: #0d9488;
    --om-dir: #0891b2;
    --om-calm: #64748b;
    --om-pending-bg: #fef3c7;
    --om-pending-text: #92400e;
    --om-pending-border: #fcd34d;
}

[data-bs-theme="dark"] {
    --om-bg: #0f172a;
    --om-surface: #1e293b;
    --om-sidebar-bg: #162033;
    --om-border: #334155;
    --om-border-strong: #475569;
    --om-text: #f1f5f9;
    --om-muted: #94a3b8;
    --om-accent: #3b82f6;
    --om-accent-soft: rgba(59, 130, 246, 0.16);
    --om-shadow: 0 1px 3px rgba(0, 0, 0, 0.28);
    --om-chip-bg: rgba(148, 163, 184, 0.12);
    --om-temp: #f87171;
    --om-precip: #38bdf8;
    --om-wind: #60a5fa;
    --om-gust: #a78bfa;
    --om-pressure: #2dd4bf;
    --om-dir: #22d3ee;
    --om-calm: #94a3b8;
    --om-pending-bg: rgba(245, 158, 11, 0.14);
    --om-pending-text: #fcd34d;
    --om-pending-border: rgba(245, 158, 11, 0.38);
}

body {
    background-color: var(--om-bg);
    color: var(--om-text);
    font-feature-settings: "cv02", "cv03", "cv04", "cv11";
}

/* Navbar */
.navbar {
    background-color: var(--om-surface) !important;
    border-bottom: 1px solid var(--om-border);
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
    padding-top: 0.45rem;
    padding-bottom: 0.45rem;
}

.navbar-brand {
    display: inline-flex;
    align-items: center;
    gap: 0.5rem;
    font-weight: 650;
    font-size: 1.02rem;
    letter-spacing: -0.015em;
    color: var(--om-text) !important;
}

.om-brand-mark {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 1.75rem;
    height: 1.75rem;
    border-radius: 0.5rem;
    background: var(--om-accent-soft);
    color: var(--om-accent);
    font-size: 0.95rem;
}

.navbar .nav-link {
    display: inline-flex;
    align-items: center;
    gap: 0.38rem;
    font-size: 0.89rem;
    font-weight: 500;
    color: var(--om-muted) !important;
    border-bottom: 2px solid transparent;
    padding: 0.5rem 0.75rem;
    transition: color 0.15s ease, border-color 0.15s ease;
}

.navbar .nav-link:hover {
    color: var(--om-text) !important;
}

.navbar .nav-link.active {
    color: var(--om-accent) !important;
    border-bottom-color: var(--om-accent);
    font-weight: 600;
}

/* Sidebar */
.bslib-sidebar-layout > .sidebar {
    background-color: var(--om-sidebar-bg) !important;
    border-right: 1px solid var(--om-border);
}

.bslib-sidebar-layout > .sidebar .sidebar-content {
    padding-top: 0.9rem;
    padding-bottom: 0.9rem;
    gap: 0.65rem;
}

.bslib-sidebar-layout > .sidebar .sidebar-title {
    font-size: 0.96rem;
    font-weight: 650;
    letter-spacing: -0.01em;
    color: var(--om-text);
    margin-bottom: 0.2rem;
}

.bslib-sidebar-layout > .main {
    background-color: var(--om-bg);
    padding: 1rem 1.25rem 1.5rem;
}

.om-section-label {
    font-size: 0.68rem;
    font-weight: 700;
    letter-spacing: 0.07em;
    text-transform: uppercase;
    color: var(--om-muted);
    margin: 0.1rem 0 0.25rem;
}

.om-sidebar-divider {
    border: 0;
    border-top: 1px solid var(--om-border);
    margin: 0.35rem 0;
    opacity: 1;
}

.bslib-sidebar-layout > .sidebar .control-label {
    font-size: 0.79rem;
    font-weight: 500;
    color: var(--om-muted);
    margin-bottom: 0.22rem;
}

.bslib-sidebar-layout > .sidebar .form-control {
    font-size: 0.85rem;
    font-variant-numeric: tabular-nums;
    border-color: var(--om-border-strong);
    background-color: var(--om-surface);
    color: var(--om-text);
}

.bslib-sidebar-layout > .sidebar .form-control:focus {
    border-color: var(--om-accent);
    box-shadow: 0 0 0 0.18rem var(--om-accent-soft);
}

.om-pending-hint {
    font-size: 0.76rem;
    font-weight: 500;
    color: var(--om-pending-text);
    background-color: var(--om-pending-bg);
    border: 1px solid var(--om-pending-border);
    border-radius: 0.45rem;
    padding: 0.32rem 0.55rem;
    margin-top: -0.25rem;
    line-height: 1.3;
    display: flex;
    align-items: center;
    gap: 0.38rem;
}

.om-meta-card {
    background-color: var(--om-chip-bg);
    border: 1px solid var(--om-border);
    border-radius: 0.55rem;
    padding: 0.6rem 0.72rem;
}

.om-meta-list {
    font-size: 0.79rem;
    line-height: 1.65;
    margin: 0;
    font-variant-numeric: tabular-nums;
}

.om-meta-row {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 0.5rem;
}

.om-meta-label {
    color: var(--om-muted);
}

.om-meta-value {
    color: var(--om-text);
    font-weight: 500;
    text-align: right;
}

.om-btn-download {
    background-color: var(--om-surface) !important;
    border: 1px solid var(--om-border-strong) !important;
    color: var(--om-text) !important;
    font-size: 0.82rem;
    font-weight: 500;
    transition: border-color 0.15s ease, color 0.15s ease, background-color 0.15s ease;
}

.om-btn-download:hover:not(:disabled) {
    border-color: var(--om-accent) !important;
    color: var(--om-accent) !important;
    background-color: var(--om-accent-soft) !important;
}

.om-btn-download:disabled,
.om-btn-download.disabled {
    opacity: 0.48;
}

/* Main context strip (visible even when sidebar is collapsed) */
.om-context-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem 1rem;
    padding: 0.5rem 0.85rem;
    margin-bottom: 0.9rem;
    background-color: var(--om-surface);
    border: 1px solid var(--om-border);
    border-radius: 0.65rem;
    box-shadow: var(--om-shadow);
    font-size: 0.8rem;
    color: var(--om-muted);
    font-variant-numeric: tabular-nums;
}

.om-context-primary {
    display: inline-flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.45rem;
    color: var(--om-text);
    font-weight: 500;
}

.om-context-sep {
    color: var(--om-border-strong);
}

.om-badge-pill {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    padding: 0.14rem 0.55rem;
    border-radius: 999px;
    background-color: var(--om-chip-bg);
    border: 1px solid var(--om-border);
    color: var(--om-text);
    font-size: 0.73rem;
    font-weight: 600;
    letter-spacing: 0.01em;
}

.om-badge-pill.is-accent {
    background-color: var(--om-accent-soft);
    border-color: transparent;
    color: var(--om-accent);
}

/* Cards */
.card {
    background-color: var(--om-surface);
    border: 1px solid var(--om-border);
    border-radius: 0.75rem;
    box-shadow: var(--om-shadow);
}

.card-header {
    background-color: transparent;
    border-bottom: 1px solid var(--om-border);
    padding: 0.72rem 1rem;
    font-size: 0.92rem;
    font-weight: 600;
    color: var(--om-text);
    min-height: 2.95rem;
}

.card-body {
    padding: 0.7rem 0.95rem 0.85rem;
}

.om-info-icon {
    color: var(--om-muted);
    font-size: 0.82rem;
    cursor: help;
    transition: color 0.15s ease;
}

.om-info-icon:hover {
    color: var(--om-accent);
}

/* Unified KPI Value Boxes */
.bslib-value-box.om-kpi {
    background-color: var(--om-surface) !important;
    color: var(--om-text) !important;
    border: 1px solid var(--om-border) !important;
    border-top: 3px solid var(--kpi-accent, var(--om-accent)) !important;
    border-radius: 0.75rem !important;
    box-shadow: var(--om-shadow) !important;
    min-height: 112px;
}

.bslib-value-box.om-kpi .value-box-grid {
    grid-template-columns: minmax(0, 1fr) auto !important;
    align-items: center !important;
    padding: 0.85rem 1rem !important;
    gap: 0.75rem !important;
}

.bslib-value-box.om-kpi .value-box-area {
    padding: 0 !important;
    gap: 0.18rem !important;
    min-width: 0;
}

.bslib-value-box.om-kpi .value-box-title {
    font-size: 0.71rem !important;
    font-weight: 700 !important;
    text-transform: uppercase;
    letter-spacing: 0.055em;
    color: var(--om-muted) !important;
    opacity: 1 !important;
    margin: 0 !important;
    display: flex;
    align-items: center;
    gap: 0.35rem;
}

.bslib-value-box.om-kpi .value-box-value {
    font-size: 1.68rem !important;
    font-weight: 700 !important;
    letter-spacing: -0.025em;
    line-height: 1.18 !important;
    color: var(--om-text) !important;
    font-variant-numeric: tabular-nums;
    margin: 0.12rem 0 0.1rem !important;
}

.bslib-value-box.om-kpi .value-box-area > :last-child:not(.value-box-value):not(.value-box-title) {
    font-size: 0.78rem !important;
    color: var(--om-muted) !important;
    font-variant-numeric: tabular-nums;
    line-height: 1.3;
    margin: 0 !important;
}

.bslib-value-box.om-kpi .value-box-showcase {
    padding: 0 !important;
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
    width: 2.65rem !important;
    height: 2.65rem !important;
    max-width: 2.65rem !important;
    max-height: 2.65rem !important;
    border-radius: 0.65rem;
    background-color: color-mix(in srgb, var(--kpi-accent, var(--om-accent)) 12%, transparent);
    color: var(--kpi-accent, var(--om-accent)) !important;
    flex-shrink: 0;
}

.bslib-value-box.om-kpi .value-box-showcase svg {
    width: 1.2rem !important;
    height: 1.2rem !important;
    max-width: 1.2rem !important;
    max-height: 1.2rem !important;
    fill: currentColor !important;
}

.om-kpi-temp { --kpi-accent: var(--om-temp); }
.om-kpi-precip { --kpi-accent: var(--om-precip); }
.om-kpi-wind { --kpi-accent: var(--om-wind); }
.om-kpi-gust { --kpi-accent: var(--om-gust); }
.om-kpi-pressure { --kpi-accent: var(--om-pressure); }
.om-kpi-dir { --kpi-accent: var(--om-dir); }
.om-kpi-calm { --kpi-accent: var(--om-calm); }

/* Color-coded time-series checkboxes */
.om-series-bar .shiny-input-checkboxgroup {
    margin-bottom: 0;
}

.om-series-bar .shiny-options-group {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.35rem 0.9rem;
}

.om-series-bar .form-check-inline {
    margin-right: 0;
    margin-bottom: 0;
    display: inline-flex;
    align-items: center;
    gap: 0.32rem;
    font-size: 0.81rem;
    font-weight: 500;
    color: var(--om-text);
}

.om-series-bar .form-check-input {
    margin-top: 0;
    cursor: pointer;
}

.om-series-bar .form-check-label {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    cursor: pointer;
}

.om-series-bar .form-check-input[value="temperature_2m"]:checked {
    background-color: var(--om-temp);
    border-color: var(--om-temp);
}
.om-series-bar .form-check-input[value="wind_speed_10m"]:checked {
    background-color: var(--om-wind);
    border-color: var(--om-wind);
}
.om-series-bar .form-check-input[value="wind_gusts_10m"]:checked {
    background-color: var(--om-gust);
    border-color: var(--om-gust);
}

/* Toolbar controls inside card headers */
.card-header .bslib-toolbar {
    font-weight: 500;
}

.card-header .bslib-toolbar select,
.card-header .bslib-toolbar .form-select {
    font-size: 0.8rem;
}

/* Data grid readability: prevent multi-line date wrapping & align numerals */
.shiny-data-grid table {
    font-size: 0.82rem;
    font-variant-numeric: tabular-nums;
}

.shiny-data-grid th,
.shiny-data-grid td {
    white-space: nowrap !important;
    padding-left: 0.7rem !important;
    padding-right: 0.7rem !important;
}

.shiny-data-grid th {
    font-weight: 600;
    font-size: 0.78rem;
}

.shiny-data-grid .html-fill-item {
    overflow: auto;
}

/* Mobile polish */
@media (max-width: 767.98px) {
    .bslib-sidebar-layout > .main {
        padding: 0.75rem 0.75rem 1.25rem;
    }
    .om-context-bar {
        font-size: 0.75rem;
        padding: 0.45rem 0.65rem;
    }
    .bslib-value-box.om-kpi .value-box-value {
        font-size: 1.45rem !important;
    }
}
"""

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


def _info_icon(title: str):
    """Return a muted semantic info icon styled for card headers and KPI labels."""
    return ui.tags.span(
        icon_svg("circle-info", title=title, a11y="sem"),
        class_="om-info-icon",
    )


def _format_coord_pair(lat: float, lon: float) -> str:
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    return f"{abs(lat):.4f}° {ns}, {abs(lon):.4f}° {ew}"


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


def _data_grid_styles(df: pl.DataFrame) -> list[dict[str, object]]:
    """Right-align numeric columns in DataGrid for quick vertical scanning."""
    numeric_cols = [
        idx
        for idx, dtype in enumerate(df.dtypes)
        if dtype.is_numeric()
    ]
    if not numeric_cols:
        return []
    return [
        {
            "cols": numeric_cols,
            "style": {"text-align": "right", "font-variant-numeric": "tabular-nums"},
        }
    ]


# ---------------------------------------------------------------------------
# Page options & global theme styles
# ---------------------------------------------------------------------------

ui.head_content(ui.tags.style(APP_CSS))

ui.page_opts(
    title=ui.tags.span(
        ui.tags.span(icon_svg("cloud-sun"), class_="om-brand-mark", aria_hidden="true"),
        ui.tags.span("Open-Meteo Weather"),
        class_="d-inline-flex align-items-center gap-2",
    ),
    window_title="Open-Meteo Weather Dashboard",
    id="main_nav",
    theme=ui.Theme("shiny"),
    fillable=False,
    header=core_ui.output_ui("context_banner"),
)

# ---------------------------------------------------------------------------
# Shared sidebar (location, dates, load trigger, aggregation, metadata)
# ---------------------------------------------------------------------------

with ui.sidebar(title="Location & period", width=304, open="desktop"):
    ui.busy_indicators.use(spinners=True, pulse=False)

    ui.p("Query", class_="om-section-label")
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
        class_="btn-primary btn-sm fw-semibold py-2",
    )

    @render.ui
    def pending_changes_hint():
        if not has_pending_changes():
            return None
        return ui.div(
            icon_svg("circle-exclamation", title="Pending filter changes", a11y="sem"),
            ui.span("Modified — click Load data to apply"),
            class_="om-pending-hint",
        )

    ui.hr(class_="om-sidebar-divider")

    ui.p("Display", class_="om-section-label")
    ui.input_radio_buttons(
        "granularity",
        "Time-series aggregation",
        choices={"hourly": "Hourly", "daily": "Daily"},
        selected="hourly",
        inline=True,
    )

    ui.hr(class_="om-sidebar-divider")

    ui.p("Resolved location", class_="om-section-label")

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
                ui.div(
                    ui.span("Grid lat", class_="om-meta-label"),
                    ui.span(f"{meta.latitude:.4f}°", class_="om-meta-value"),
                    class_="om-meta-row",
                ),
                ui.div(
                    ui.span("Grid lon", class_="om-meta-label"),
                    ui.span(f"{meta.longitude:.4f}°", class_="om-meta-value"),
                    class_="om-meta-row",
                ),
                ui.div(
                    ui.span("Elevation", class_="om-meta-label"),
                    ui.span(f"{meta.elevation:.0f} m", class_="om-meta-value"),
                    class_="om-meta-row",
                ),
                ui.div(
                    ui.span("Timezone", class_="om-meta-label"),
                    ui.span(meta.timezone, class_="om-meta-value"),
                    class_="om-meta-row",
                ),
                ui.div(
                    ui.span("Observations", class_="om-meta-label"),
                    ui.span(f"{payload.df.height:,} hrs", class_="om-meta-value"),
                    class_="om-meta-row",
                ),
                ui.div(
                    ui.span("Source", class_="om-meta-label"),
                    ui.span(
                        SOURCE_LABELS.get(payload.source or "", "—"),
                        class_="om-meta-value",
                    ),
                    class_="om-meta-row",
                ),
                class_="om-meta-list",
            ),
            class_="om-meta-card",
        )

    @render.download_button(
        label="Download hourly CSV",
        icon=icon_svg("download"),
        class_="btn-sm w-100 om-btn-download mt-1",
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
def has_pending_changes() -> bool:
    if fetch_weather_task.status() in ("initial", "running"):
        return False
    payload = weather_payload()
    lat_raw = _input_or(input.latitude, payload.latitude)
    lon_raw = _input_or(input.longitude, payload.longitude)
    dr = _input_or(input.date_range, None)
    try:
        lat_changed = abs(float(lat_raw) - payload.latitude) > 1e-6
        lon_changed = abs(float(lon_raw) - payload.longitude) > 1e-6
    except (TypeError, ValueError):
        return True
    date_changed = False
    if dr and len(dr) == 2 and dr[0] is not None and dr[1] is not None:
        date_changed = (
            dr[0].isoformat() != payload.start_date
            or dr[1].isoformat() != payload.end_date
        )
    return lat_changed or lon_changed or date_changed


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


with ui.hold():
    @render.ui
    def context_banner():
        status = fetch_weather_task.status()
        if status == "initial":
            return ui.div(
                ui.span("Preparing weather dashboard…", class_="om-context-primary"),
                class_="om-context-bar",
            )
        if status == "running":
            return ui.div(
                ui.span("Loading observations from Open-Meteo…", class_="om-context-primary"),
                ui.span("Syncing", class_="om-badge-pill is-accent"),
                class_="om-context-bar",
            )

        payload = weather_payload()
        if payload.error:
            return ui.div(
                icon_svg("triangle-exclamation", title="Error", a11y="sem"),
                ui.strong("Unable to load weather data: "),
                payload.error,
                class_="alert alert-danger d-flex align-items-center gap-2 py-2 px-3 mb-3 small",
                role="alert",
            )

        meta = payload.metadata
        gran = "Daily" if _input_or(input.granularity, "hourly") == "daily" else "Hourly"
        coords = (
            _format_coord_pair(meta.latitude, meta.longitude)
            if meta is not None
            else _format_coord_pair(payload.latitude, payload.longitude)
        )
        elev = f" · {meta.elevation:.0f} m" if meta is not None else ""
        source_label = SOURCE_LABELS.get(payload.source or "", "—")

        return ui.div(
            ui.div(
                icon_svg("location-dot", title="Location", a11y="sem"),
                ui.span(f"{coords}{elev}"),
                ui.span("|", class_="om-context-sep"),
                ui.span(f"{payload.start_date} to {payload.end_date}"),
                ui.span("|", class_="om-context-sep"),
                ui.span(f"{payload.df.height:,} hourly obs"),
                class_="om-context-primary",
            ),
            ui.div(
                ui.span(gran, class_="om-badge-pill is-accent"),
                ui.span(source_label, class_="om-badge-pill"),
                class_="d-inline-flex align-items-center gap-2",
            ),
            class_="om-context-bar",
        )


# ---------------------------------------------------------------------------
# Tab 1: Overview & Time Series
# ---------------------------------------------------------------------------

with ui.nav_panel("Time Series", icon=icon_svg("chart-line")):
    with ui.layout_column_wrap(width="225px", fill=False, class_="mb-3"):
        with ui.value_box(showcase=icon_svg("temperature-half"), class_="om-kpi om-kpi-temp"):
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

        with ui.value_box(showcase=icon_svg("cloud-rain"), class_="om-kpi om-kpi-precip"):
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

        with ui.value_box(showcase=icon_svg("wind"), class_="om-kpi om-kpi-wind"):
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

        with ui.value_box(showcase=icon_svg("gauge-high"), class_="om-kpi om-kpi-pressure"):
            "Sea-level pressure"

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
                    _info_icon("Dual axis info")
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
            with ui.card_header(class_="d-flex align-items-center justify-content-between gap-2"):
                ui.span("Precipitation & rain")
                with ui.tooltip(placement="left"):
                    _info_icon("Overlay bars info")
                    "Rain is plotted overlaid inside total precipitation because rain is a subset of total precipitation."

            @render_plotly(height="325px")
            def precipitation_plot():
                gran: Granularity = "daily" if _input_or(input.granularity, "hourly") == "daily" else "hourly"
                return make_precipitation_figure(
                    display_df(),
                    granularity=gran,
                    dark_mode=is_dark_mode(),
                )

        with ui.card(full_screen=True):
            ui.card_header("Atmospheric pressure")

            @render_plotly(height="325px")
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
    with ui.layout_column_wrap(width="225px", fill=False, class_="mb-3"):
        with ui.value_box(showcase=icon_svg("wind"), class_="om-kpi om-kpi-wind"):
            "Mean wind speed"

            @render.text
            def wind_kpi_mean():
                return _fmt(kpis()["wind_mean"], 1, " m/s")

            @render.text
            def wind_kpi_mean_ctx():
                n = kpis()["n_hours"]
                return f"Across {n:,} hourly obs" if n else "No data"

        with ui.value_box(showcase=icon_svg("burst"), class_="om-kpi om-kpi-gust"):
            "Peak wind gust"

            @render.text
            def wind_kpi_gust():
                return _fmt(kpis()["gust_max"], 1, " m/s")

            "Maximum hourly gust"

        with ui.value_box(showcase=icon_svg("compass"), class_="om-kpi om-kpi-dir"):
            with ui.div(class_="d-inline-flex align-items-center gap-1"):
                ui.span("Prevailing direction")
                with ui.tooltip(placement="top"):
                    _info_icon("Prevailing wind method")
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
                parts = [f"{_fmt(pw.frequency_pct, 1, '%')} non-calm"]
                if pw.vector_mean_deg is not None and pw.persistence is not None:
                    parts.append(
                        f"Vec {_fmt(pw.vector_mean_deg, 0, '°')} ({pw.persistence * 100:.0f}%)"
                    )
                return " · ".join(parts)

        with ui.value_box(showcase=icon_svg("leaf"), class_="om-kpi om-kpi-calm"):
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

            @render_plotly(height="460px")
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
                    _info_icon("Scatter info")
                    "Points are colored by air temperature (°C) to show which wind regimes bring warmer or cooler air."

            @render_plotly(height="460px")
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

        @render_plotly(height="380px")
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
                _info_icon("Statistics note")
                "Descriptive statistics are computed on the full hourly dataset. Wind direction mean uses the circular vector mean."

        @render.data_frame
        def stats_table():
            stats_df = compute_summary_stats(hourly_df())
            return render.DataGrid(
                stats_df,
                height="500px",
                summary=True,
                filters=False,
                styles=_data_grid_styles(stats_df),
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
                class_="btn-sm om-btn-download",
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
            grid_df = format_grid_df(display_df())
            return render.DataGrid(
                grid_df,
                height="580px",
                filters=True,
                summary=True,
                styles=_data_grid_styles(grid_df),
            )


# ---------------------------------------------------------------------------
# Right-side navbar control: light / dark mode toggle
# ---------------------------------------------------------------------------

ui.nav_spacer()
with ui.nav_control():
    ui.input_dark_mode(id="color_mode", mode="light")
