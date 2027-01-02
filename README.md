# Open-Meteo Dashboard

Tools and an interactive **Shiny for Python** dashboard for downloading, persisting, and analyzing historical hourly weather data from the [Open-Meteo Archive API](https://open-meteo.com/en/docs/historical-weather-api) using **Polars** and **Plotly**.

![Open-Meteo Dashboard — Time Series tab](docs/images/time-series.png)

*See [Shiny Dashboard](docs/dashboard.md#screenshots) for screenshots of all tabs and dark mode.*

## Requirements

- Python `>= 3.14` and [`uv`](https://docs.astral.sh/uv/) (for local development), **or**
- Docker with Docker Compose (for running the dashboard with persistent PostgreSQL storage)

## Quick Start

### Option 1: Docker Compose (with PostgreSQL)

```bash
cp .env.example .env  # optional: customize credentials and ports
docker compose up --build
```

Open `http://localhost:8000`. Downloaded weather data is persisted in PostgreSQL across sessions and container restarts; only missing date ranges are fetched from Open-Meteo.

### Option 2: Local Development with `uv`

```bash
uv sync
uv run shiny run --reload app.py
```

### Download Data via CLI

```bash
uv run open-meteo \
  --lat 43.5336 \
  --lon -5.7257 \
  --start 2026-10-01 \
  --end 2026-10-31
```

By default this saves a CSV file in `data/` using the local `.cache.sqlite` HTTP cache.

## Running Tests

```bash
uv run pytest
```

## Documentation

Detailed technical documentation is available in [`docs/`](docs/):

- **[CLI and Python API](docs/cli-and-api.md)** — `open-meteo` CLI options, output CSV/Parquet schema, the 14 hourly variables, HTTP caching/retries, and Python API examples.
- **[Shiny Dashboard](docs/dashboard.md)** — dashboard tabs (Time Series, Wind, Statistics, Data), wind calculations, unit conversions (`km/h` to `m/s`), and UI features.
- **[Docker and PostgreSQL](docs/database-and-docker.md)** — Compose setup, environment variables, database schema, partial date-range gap filling, fallback behavior, volume management, and `psql` query guide.
