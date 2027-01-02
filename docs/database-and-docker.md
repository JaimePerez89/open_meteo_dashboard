# Docker and PostgreSQL Persistence

This document explains how to run the application with Docker Compose, how PostgreSQL caching works, and how to inspect or manage the database.

## Running with Docker Compose

Build and start both the Shiny dashboard and a persistent PostgreSQL 17 database:

```bash
cp .env.example .env  # optional: customize credentials and ports
docker compose up --build
```

Then open `http://localhost:8000` in your browser.

### Environment Variables

See [`.env.example`](../.env.example) for available configuration options:

| Variable | Default | Description |
| --- | --- | --- |
| `POSTGRES_DB` | `openmeteo` | PostgreSQL database name. |
| `POSTGRES_USER` | `openmeteo` | PostgreSQL username. |
| `POSTGRES_PASSWORD` | `openmeteo` | PostgreSQL password. |
| `POSTGRES_PORT` | `5432` | Host port mapped to PostgreSQL port `5432`. |
| `APP_PORT` | `8000` | Host port mapped to the Shiny server port `8000`. |
| `DATABASE_URL` | Set by Compose | PostgreSQL connection string used by the app (optional when running locally outside Docker). |

### Container Architecture

- **`db`** (`postgres:17-alpine`): stores data in the named volume `postgres_data` and exposes a `pg_isready` healthcheck.
- **`app`** (`Dockerfile`, based on `ghcr.io/astral-sh/uv:python3.14-trixie-slim`): installs dependencies with `uv sync --frozen --no-dev`, runs as the non-root `appuser`, waits until `db` is healthy, includes a Python HTTP healthcheck on port `8000`, and serves `app.py` on `0.0.0.0:8000`.

## How PostgreSQL Persistence Works

Implemented in [`src/open_meteo/db.py`](../src/open_meteo/db.py):

- Schema tables are created automatically and idempotently on first connection (`ensure_schema`):
  - **`locations`**: request coordinates rounded to 4 decimal places (`req_lat`, `req_lon`) mapped to Open-Meteo resolved grid metadata and timezone.
  - **`hourly_weather`**: hourly observations keyed by `(location_id, timestamp_utc)` with all 14 `HOURLY_VARIABLES` stored as `DOUBLE PRECISION` (`NaN` values are normalized to SQL `NULL`).
  - **`fetched_dates`**: tracks covered local calendar dates per location so DST transitions (23-hour/25-hour days) and missing (`NULL`) observations do not trigger spurious re-fetches.
- On each request, `fetch_hourly_weather_with_store(...)`:
  1. Checks `fetched_dates` for the requested range `[start_date, end_date]`.
  2. Computes only the missing contiguous date gaps (`find_missing_date_ranges`).
  3. Downloads only those gaps from Open-Meteo (`build_client(use_cache=False)` to avoid double-caching in `.cache.sqlite`) and upserts them into PostgreSQL.
  4. Reads the full requested range back from PostgreSQL using UTC bounds derived from `ZoneInfo(location.timezone)` and returns a Polars DataFrame in the local timezone.
- **Fallback**: when `DATABASE_URL` is unset, or when a caller requests custom variables outside `HOURLY_VARIABLES` or a timezone parameter other than `"auto"`, the function delegates to `fetch_hourly_weather` with the existing `.cache.sqlite` HTTP cache.

The dashboard sidebar's **Source** row reflects how the current dataset was resolved:

| Label | Meaning |
| --- | --- |
| `PostgreSQL` | Entire requested range was served from PostgreSQL. |
| `Open-Meteo API` | None of the dates were cached; downloaded from Open-Meteo and saved to PostgreSQL. |
| `PostgreSQL + API` | Part of the range came from PostgreSQL; missing gaps were downloaded and saved. |
| `Open-Meteo / SQLite` | `DATABASE_URL` is not configured; used the local HTTP/SQLite cache. |

## Querying the PostgreSQL Database

Open an interactive `psql` shell inside the running `db` container:

```bash
docker compose exec db psql -U openmeteo -d openmeteo
```

*(If you changed `POSTGRES_USER` or `POSTGRES_DB` in `.env`, use those values instead.)*

Useful commands once inside `psql`:

```sql
\dt                                    -- list tables (locations, fetched_dates, hourly_weather)
\d hourly_weather                      -- inspect columns and types
SELECT * FROM locations;               -- see cached locations and resolved metadata
SELECT location_id, MIN(local_date), MAX(local_date), COUNT(*) AS days
FROM fetched_dates
GROUP BY location_id;                  -- see which date ranges are stored per location
SELECT COUNT(*) FROM hourly_weather;   -- total hourly rows stored
SELECT * FROM hourly_weather ORDER BY timestamp_utc DESC LIMIT 10;
\q                                     -- exit psql
```

Run a single query directly without entering the interactive shell:

```bash
docker compose exec db psql -U openmeteo -d openmeteo -c "SELECT * FROM locations;"
```

Clear all cached weather data while keeping the schema:

```bash
docker compose exec db psql -U openmeteo -d openmeteo -c "TRUNCATE TABLE locations CASCADE;"
```

## Managing Containers and Volumes

- Check status and logs: `docker compose ps` and `docker compose logs -f db`
- Stop containers while **keeping** stored data: `docker compose down`
- Stop containers and **delete** all stored data (`postgres_data` volume): `docker compose down -v`
