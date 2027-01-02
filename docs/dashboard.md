# Shiny Dashboard Reference

The interactive dashboard is built with **Shiny for Python Express**, **Polars**, and **Plotly** (`app.py`, `src/open_meteo/analytics.py`, and `src/open_meteo/charts.py`).

## Launching the Dashboard

Local development:

```bash
uv run shiny run --reload app.py
```

With Docker Compose and PostgreSQL persistence, see [Database and Docker](database-and-docker.md).

## Features and Tabs

- **Location & period sidebar**: Configure latitude, longitude, and start/end dates; click **Load data** to fetch via `fetch_hourly_weather_with_store` (using PostgreSQL when `DATABASE_URL` is set, or the local `.cache.sqlite` HTTP cache otherwise); switch between **Hourly** and **Daily** aggregation; inspect resolved grid metadata and the data **Source** (`PostgreSQL`, `Open-Meteo API`, `PostgreSQL + API`, or `Open-Meteo / SQLite`); and download the hourly CSV.
- **Time Series tab**: Summary KPIs, dual Y-axis line chart for `temperature_2m`, `wind_speed_10m`, and `wind_gusts_10m` (with variable checkboxes and clickable legend toggles), grouped bar chart for `precipitation` and `rain`, and pressure time series (`pressure_msl` and `surface_pressure` with a `1013.25 hPa` reference line).
- **Wind tab**: Wind KPIs (prevailing direction uses the WMO/AMS modal sector excluding calm hours `< 0.5 m/s`, synced with the wind rose sector selector, with speed-weighted resultant vector mean and persistence shown as context), configurable polar **Wind rose** (`8` or `16` sectors, `wind_speed_10m` or `wind_gusts_10m`), and direction vs. speed scatter colored by temperature.
- **Statistics tab**: Combined box plot + histogram distribution viewer for any variable and a descriptive statistics grid (circular vector mean used for wind direction).
- **Data tab**: Filterable, sortable interactive data grid reflecting the selected aggregation with CSV export.
- **Light / dark mode**: Toggle in the top-right navbar; both Bootstrap UI and Plotly charts adapt reactively.

## Screenshots

### Time Series (Light & Dark Mode)

![Time Series tab (light mode)](images/time-series.png)

![Time Series tab (dark mode)](images/time-series-dark.png)

### Wind Analysis

![Wind tab with wind rose and direction vs. speed scatter](images/wind.png)

### Statistics & Distributions

![Statistics tab with distribution plot and summary statistics table](images/statistics.png)

### Data Explorer

![Data tab with filterable hourly observations grid](images/data.png)

## Units and Processing Notes

- All wind speeds and gusts displayed in the dashboard (KPIs, charts, statistics, data grid, and CSV exports) are converted from Open-Meteo's default `km/h` to **`m/s`** via `convert_wind_to_ms()`.
- Raw API downloads saved through the CLI or stored in PostgreSQL keep the original Open-Meteo units (`km/h` for wind variables).
- Data fetching runs inside a Shiny `@reactive.extended_task` using `asyncio.to_thread(...)` so the UI stays responsive while loading.
