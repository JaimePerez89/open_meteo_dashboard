# Open-Meteo Dashboard

Tools for downloading historical hourly weather data from the [Open-Meteo Archive API](https://open-meteo.com/en/docs/historical-weather-api) into Polars DataFrames and saving it as CSV or Parquet files for analysis and dashboarding.

## Requirements

- Python `>= 3.14`
- [`uv`](https://docs.astral.sh/uv/) for dependency and environment management

## Installation

Clone the repository and install dependencies with `uv`:

```bash
uv sync
```

This also installs the `open-meteo` CLI entry point in the virtual environment.

## Downloading Data with the `open-meteo` CLI

You can invoke the CLI with `uv run open-meteo` (or `uv run python -m open_meteo`).

### Basic Example (CSV, default)

Download hourly weather data for a coordinate pair and date range into `data/`:

```bash
uv run open-meteo \
  --lat 43.5336 \
  --lon -5.7257 \
  --start 2026-10-01 \
  --end 2026-10-31
```

By default, this writes:

```text
data/weather_lat_43.5336_lon_-5.7257_2026-10-01_to_2026-10-31.csv
```

And prints a summary of the saved file, row/column counts, and resolved location metadata:

```text
Saved: data/weather_lat_43.5336_lon_-5.7257_2026-10-01_to_2026-10-31.csv
Rows: 744, Columns: 18
Resolved location: lat=43.5501, lon=-5.6842, elevacion=17.0 m, timezone=Europe/Madrid
```

### More Examples

Download as Parquet:

```bash
uv run open-meteo \
  --lat 43.5336 \
  --lon -5.7257 \
  --start 2026-10-01 \
  --end 2026-10-31 \
  --format parquet
```

Customize the output directory, filename, timezone, and hourly variables:

```bash
uv run open-meteo \
  --lat 43.5336 \
  --lon -5.7257 \
  --start 2026-01-01 \
  --end 2026-01-31 \
  --output-dir data/custom \
  --filename weather_jan_2026.parquet \
  --format parquet \
  --timezone UTC \
  --variables temperature_2m relative_humidity_2m precipitation wind_speed_10m
```

View built-in help:

```bash
uv run open-meteo --help
```

### CLI Options

| Option | Required | Default | Description |
| --- | --- | --- | --- |
| `--lat` | Yes | — | Latitude in decimal degrees (`-90` to `90`). |
| `--lon` | Yes | — | Longitude in decimal degrees (`-180` to `180`). |
| `--start` | Yes | — | Start date in ISO format (`YYYY-MM-DD`). |
| `--end` | Yes | — | End date in ISO format (`YYYY-MM-DD`). Must be on or after `--start`. |
| `--format` | No | `csv` | Output file format: `csv` or `parquet`. |
| `--output-dir` | No | `data` | Directory where the output file is saved (created if missing). |
| `--filename` | No | Auto-generated | Custom output filename override (saved inside `--output-dir`). |
| `--timezone` | No | `auto` | Timezone parameter passed to the Open-Meteo API. |
| `--cache-path` | No | `.cache` | Path prefix for the `requests-cache` SQLite file (creates `<prefix>.sqlite`). |
| `--variables` | No | All 14 built-in | Space-separated list of hourly Open-Meteo variable names to fetch. |

### Output Format and Schema

When `--filename` is not provided, files follow the pattern:

```text
weather_lat_<lat:.4f>_lon_<lon:.4f>_<start>_to_<end>.<csv|parquet>
```

Each file contains these columns in order:

1. `date` (timestamp converted to the resolved timezone)
2. `lon` (resolved grid longitude)
3. `lat` (resolved grid latitude)
4. `elevacion` (resolved elevation in meters)
5. Requested hourly variables (defaulting to the 14 variables below):
   - `temperature_2m`
   - `relative_humidity_2m`
   - `dew_point_2m`
   - `precipitation`
   - `rain`
   - `pressure_msl`
   - `surface_pressure`
   - `cloud_cover`
   - `cloud_cover_low`
   - `cloud_cover_mid`
   - `cloud_cover_high`
   - `wind_speed_10m`
   - `wind_direction_10m`
   - `wind_gusts_10m`

### Caching and Retries

HTTP requests use `requests-cache` (indefinite expiration by default, stored in `.cache.sqlite`) wrapped with `retry-requests` (5 retries with a `0.2` backoff factor). Both `data/` and `.cache.sqlite` are ignored by git.

## Python API

The same functionality is available directly in Python via the `open_meteo` package:

```python
from open_meteo import download_weather_data, download_weather_parquet, fetch_hourly_weather

# Save as CSV (default)
result = download_weather_data(43.5336, -5.7257, "2026-10-01", "2026-10-31")
print(result.file_path, result.metadata)

# Save as Parquet
parquet_result = download_weather_parquet(43.5336, -5.7257, "2026-10-01", "2026-10-31")

# Or fetch into a Polars DataFrame without writing to disk
df, metadata = fetch_hourly_weather(43.5336, -5.7257, "2026-10-01", "2026-10-31")
```

## Running the Shiny Dashboard

Launch the interactive Shiny for Python Express dashboard with:

```bash
uv run shiny run --reload app.py
```

### Dashboard Features

- **Location & period sidebar**: Configure latitude, longitude, and start/end dates, click **Load data** to fetch from the Open-Meteo Archive API (reusing `.cache.sqlite`), switch between **Hourly** and **Daily** aggregation, inspect resolved grid metadata, and download the hourly CSV.
- **Time Series tab**: Summary KPIs, dual Y-axis line chart for `temperature_2m`, `wind_speed_10m`, and `wind_gusts_10m` (with variable checkboxes and clickable legend toggles), grouped bar chart for `precipitation` and `rain`, and pressure time series (`pressure_msl` and `surface_pressure` with 1013.25 hPa reference line).
- **Wind tab**: Wind KPIs, configurable polar **Wind rose** (`8` or `16` sectors, `wind_speed_10m` or `wind_gusts_10m`), and direction vs. speed scatter colored by temperature.
- **Statistics tab**: Combined box plot + histogram distribution viewer for any variable and a descriptive statistics grid (circular vector mean used for wind direction).
- **Data tab**: Filterable, sortable interactive data grid reflecting the selected aggregation with CSV export.
- **Light / dark mode**: Toggle in the top-right navbar; both Bootstrap UI and Plotly charts adapt reactively.

## Running Tests

```bash
uv run pytest
```
