# CLI and Python API Reference

This document covers the `open-meteo` command-line interface, output schema, HTTP caching behavior, and Python API.

## Downloading Data with the `open-meteo` CLI

Invoke the CLI with `uv run open-meteo` (or `uv run python -m open_meteo`).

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

## Output Format and Schema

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
   - `wind_speed_10m` (API default: `km/h`; converted to `m/s` in the dashboard)
   - `wind_direction_10m`
   - `wind_gusts_10m` (API default: `km/h`; converted to `m/s` in the dashboard)

## HTTP Caching and Retries

For direct API calls without PostgreSQL (such as local CLI usage), `build_client()` wraps `requests-cache` (indefinite expiration by default, stored in `.cache.sqlite`) with `retry-requests` (5 retries with a `0.2` backoff factor).

Passing `use_cache=False` to `build_client()` disables the SQLite cache while keeping retry behavior—this is used automatically when PostgreSQL persistence is active. See [Database and Docker](database-and-docker.md) for details on PostgreSQL caching.

Both `data/` and `.cache.sqlite` are ignored by git.

## Python API

The same functionality is available directly in Python via the `open_meteo` package:

```python
from open_meteo import (
    download_weather_data,
    download_weather_parquet,
    fetch_hourly_weather,
    fetch_hourly_weather_with_store,
)

# Save as CSV (default)
result = download_weather_data(43.5336, -5.7257, "2026-10-01", "2026-10-31")
print(result.file_path, result.metadata)

# Save as Parquet
parquet_result = download_weather_parquet(43.5336, -5.7257, "2026-10-01", "2026-10-31")

# Fetch directly into a Polars DataFrame without writing to disk
df, metadata = fetch_hourly_weather(43.5336, -5.7257, "2026-10-01", "2026-10-31")

# Fetch using PostgreSQL when DATABASE_URL is set (otherwise falls back to SQLite HTTP cache)
df, metadata, source = fetch_hourly_weather_with_store(
    43.5336, -5.7257, "2026-10-01", "2026-10-31"
)
print(source)  # "database", "api", "api+database", or "http_cache"
```
