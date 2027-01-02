"""PostgreSQL persistence layer for Open-Meteo hourly weather data."""

from __future__ import annotations

import logging
import math
import os
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Literal
from zoneinfo import ZoneInfo

import polars as pl
import psycopg
from psycopg import sql

from open_meteo.client import (
    ARCHIVE_URL,
    HOURLY_VARIABLES,
    LocationMetadata,
    build_client,
    fetch_hourly_weather,
)

logger = logging.getLogger(__name__)

FetchSource = Literal["database", "api", "api+database", "http_cache"]

COORDINATE_PRECISION = 4

SCHEMA_STATEMENTS: tuple[sql.SQL, ...] = (
    sql.SQL(
        """
        CREATE TABLE IF NOT EXISTS locations (
            id SERIAL PRIMARY KEY,
            req_lat DOUBLE PRECISION NOT NULL,
            req_lon DOUBLE PRECISION NOT NULL,
            resolved_lat DOUBLE PRECISION NOT NULL,
            resolved_lon DOUBLE PRECISION NOT NULL,
            elevation DOUBLE PRECISION NOT NULL,
            timezone TEXT NOT NULL,
            timezone_abbreviation TEXT NOT NULL,
            utc_offset_seconds INTEGER NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (req_lat, req_lon)
        )
        """
    ),
    sql.SQL(
        """
        CREATE TABLE IF NOT EXISTS fetched_dates (
            location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
            local_date DATE NOT NULL,
            fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            PRIMARY KEY (location_id, local_date)
        )
        """
    ),
    sql.SQL(
        """
        CREATE TABLE IF NOT EXISTS hourly_weather (
            location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
            timestamp_utc TIMESTAMPTZ NOT NULL,
            temperature_2m DOUBLE PRECISION,
            relative_humidity_2m DOUBLE PRECISION,
            dew_point_2m DOUBLE PRECISION,
            precipitation DOUBLE PRECISION,
            rain DOUBLE PRECISION,
            pressure_msl DOUBLE PRECISION,
            surface_pressure DOUBLE PRECISION,
            cloud_cover DOUBLE PRECISION,
            cloud_cover_low DOUBLE PRECISION,
            cloud_cover_mid DOUBLE PRECISION,
            cloud_cover_high DOUBLE PRECISION,
            wind_speed_10m DOUBLE PRECISION,
            wind_direction_10m DOUBLE PRECISION,
            wind_gusts_10m DOUBLE PRECISION,
            PRIMARY KEY (location_id, timestamp_utc)
        )
        """
    ),
)


def get_database_url() -> str | None:
    """Return the configured ``DATABASE_URL`` environment variable, if non-empty."""
    value = os.environ.get("DATABASE_URL", "").strip()
    return value or None


def normalize_coordinates(latitude: float, longitude: float) -> tuple[float, float]:
    """Validate and round coordinates to the repository lookup precision."""
    if not -90.0 <= latitude <= 90.0:
        raise ValueError(f"latitude must be between -90 and 90, got {latitude}.")
    if not -180.0 <= longitude <= 180.0:
        raise ValueError(f"longitude must be between -180 and 180, got {longitude}.")
    return round(float(latitude), COORDINATE_PRECISION), round(
        float(longitude), COORDINATE_PRECISION
    )


def _normalize_date(value: str | date) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise TypeError(f"Expected str (YYYY-MM-DD) or date, got {type(value).__name__}.")


def iter_dates(start_date: date, end_date: date) -> list[date]:
    """Return every calendar date in the inclusive range ``[start_date, end_date]``."""
    if start_date > end_date:
        raise ValueError(
            f"start_date ({start_date}) must be on or before end_date ({end_date})."
        )
    span = (end_date - start_date).days + 1
    return [start_date + timedelta(days=offset) for offset in range(span)]


def find_missing_date_ranges(
    start_date: date,
    end_date: date,
    cached_dates: set[date],
) -> list[tuple[date, date]]:
    """Return contiguous inclusive date ranges missing from ``cached_dates``."""
    missing = [day for day in iter_dates(start_date, end_date) if day not in cached_dates]
    if not missing:
        return []

    ranges: list[tuple[date, date]] = []
    range_start = missing[0]
    range_end = missing[0]
    for day in missing[1:]:
        if day == range_end + timedelta(days=1):
            range_end = day
        else:
            ranges.append((range_start, range_end))
            range_start = day
            range_end = day
    ranges.append((range_start, range_end))
    return ranges


def local_date_range_to_utc_bounds(
    start_date: date,
    end_date: date,
    tz_name: str,
) -> tuple[datetime, datetime]:
    """Convert an inclusive local date range to half-open UTC ``[start, end)`` bounds."""
    if start_date > end_date:
        raise ValueError(
            f"start_date ({start_date}) must be on or before end_date ({end_date})."
        )
    tz = ZoneInfo(tz_name)
    start_local = datetime.combine(start_date, time.min, tzinfo=tz)
    end_local = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=tz)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def _clean_float(value: Any) -> float | None:
    if value is None:
        return None
    result = float(value)
    return None if math.isnan(result) else result


def ensure_schema(conn: psycopg.Connection[Any]) -> None:
    """Create the PostgreSQL schema tables if they do not already exist."""
    with conn.cursor() as cur:
        for statement in SCHEMA_STATEMENTS:
            cur.execute(statement)


class WeatherRepository:
    """Repository managing cached Open-Meteo hourly weather data in PostgreSQL."""

    def __init__(
        self,
        database_url: str,
        *,
        connect_fn: Callable[[str], AbstractContextManager[psycopg.Connection[Any]]]
        | None = None,
    ) -> None:
        self._database_url = database_url
        self._connect_fn = connect_fn or (lambda url: psycopg.connect(url))

    def _connect(self) -> AbstractContextManager[psycopg.Connection[Any]]:
        return self._connect_fn(self._database_url)

    def initialize(self) -> None:
        """Ensure required database tables exist."""
        with self._connect() as conn:
            ensure_schema(conn)

    def get_location(
        self, req_lat: float, req_lon: float
    ) -> tuple[int, LocationMetadata] | None:
        """Look up a previously stored location by rounded request coordinates."""
        norm_lat, norm_lon = normalize_coordinates(req_lat, req_lon)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, resolved_lat, resolved_lon, elevation,
                           timezone, timezone_abbreviation, utc_offset_seconds
                    FROM locations
                    WHERE req_lat = %s AND req_lon = %s
                    """,
                    (norm_lat, norm_lon),
                )
                row = cur.fetchone()
        if row is None:
            return None
        location_id = int(row[0])
        metadata = LocationMetadata(
            latitude=float(row[1]),
            longitude=float(row[2]),
            elevation=float(row[3]),
            timezone=str(row[4]),
            timezone_abbreviation=str(row[5]),
            utc_offset_seconds=int(row[6]),
        )
        return location_id, metadata

    def get_cached_dates(
        self,
        location_id: int,
        start_date: date,
        end_date: date,
    ) -> set[date]:
        """Return the set of local dates already fetched for a location."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT local_date
                    FROM fetched_dates
                    WHERE location_id = %s
                      AND local_date BETWEEN %s AND %s
                    """,
                    (location_id, start_date, end_date),
                )
                return {row[0] for row in cur.fetchall()}

    def save_weather_data(
        self,
        req_lat: float,
        req_lon: float,
        df: pl.DataFrame,
        metadata: LocationMetadata,
        start_date: date,
        end_date: date,
    ) -> int:
        """Upsert location metadata, hourly observations, and covered local dates."""
        norm_lat, norm_lon = normalize_coordinates(req_lat, req_lon)
        present_vars = [col for col in HOURLY_VARIABLES if col in df.columns]

        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO locations (
                        req_lat, req_lon, resolved_lat, resolved_lon,
                        elevation, timezone, timezone_abbreviation, utc_offset_seconds
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (req_lat, req_lon) DO UPDATE SET
                        resolved_lat = EXCLUDED.resolved_lat,
                        resolved_lon = EXCLUDED.resolved_lon,
                        elevation = EXCLUDED.elevation,
                        timezone = EXCLUDED.timezone,
                        timezone_abbreviation = EXCLUDED.timezone_abbreviation,
                        utc_offset_seconds = EXCLUDED.utc_offset_seconds,
                        updated_at = NOW()
                    RETURNING id
                    """,
                    (
                        norm_lat,
                        norm_lon,
                        metadata.latitude,
                        metadata.longitude,
                        metadata.elevation,
                        metadata.timezone,
                        metadata.timezone_abbreviation,
                        metadata.utc_offset_seconds,
                    ),
                )
                inserted = cur.fetchone()
                if inserted is None:
                    raise RuntimeError("Failed to upsert location row in PostgreSQL.")
                location_id = int(inserted[0])

                if not df.is_empty() and present_vars:
                    utc_df = df.with_columns(
                        pl.col("date").dt.convert_time_zone("UTC").alias("date")
                    )
                    timestamps = utc_df["date"].to_list()
                    var_columns = [utc_df[var].to_list() for var in present_vars]
                    rows = [
                        (
                            location_id,
                            ts,
                            *(_clean_float(col[idx]) for col in var_columns),
                        )
                        for idx, ts in enumerate(timestamps)
                    ]

                    insert_cols = [
                        sql.Identifier("location_id"),
                        sql.Identifier("timestamp_utc"),
                        *(sql.Identifier(var) for var in present_vars),
                    ]
                    placeholders = sql.SQL(", ").join(
                        sql.Placeholder() for _ in insert_cols
                    )
                    update_assignments = sql.SQL(", ").join(
                        sql.SQL("{col} = EXCLUDED.{col}").format(
                            col=sql.Identifier(var)
                        )
                        for var in present_vars
                    )
                    upsert_sql = sql.SQL(
                        """
                        INSERT INTO hourly_weather ({cols})
                        VALUES ({vals})
                        ON CONFLICT (location_id, timestamp_utc) DO UPDATE SET
                            {updates}
                        """
                    ).format(
                        cols=sql.SQL(", ").join(insert_cols),
                        vals=placeholders,
                        updates=update_assignments,
                    )
                    cur.executemany(upsert_sql, rows)

                covered_dates = iter_dates(start_date, end_date)
                cur.executemany(
                    """
                    INSERT INTO fetched_dates (location_id, local_date)
                    VALUES (%s, %s)
                    ON CONFLICT (location_id, local_date) DO UPDATE SET
                        fetched_at = NOW()
                    """,
                    [(location_id, day) for day in covered_dates],
                )

        logger.info(
            "Stored %d hourly rows in PostgreSQL for lat=%.4f lon=%.4f (%s to %s).",
            df.height,
            norm_lat,
            norm_lon,
            start_date.isoformat(),
            end_date.isoformat(),
        )
        return location_id

    def load_weather_data(
        self,
        location_id: int,
        metadata: LocationMetadata,
        start_date: date,
        end_date: date,
        variables: Sequence[str] = HOURLY_VARIABLES,
    ) -> pl.DataFrame:
        """Load hourly weather rows for ``[start_date, end_date]`` in the local timezone."""
        start_utc, end_utc = local_date_range_to_utc_bounds(
            start_date, end_date, metadata.timezone
        )
        selected_cols = [
            sql.Identifier("timestamp_utc"),
            *(sql.Identifier(var) for var in variables),
        ]
        query = sql.SQL(
            """
            SELECT {cols}
            FROM hourly_weather
            WHERE location_id = %s
              AND timestamp_utc >= %s
              AND timestamp_utc < %s
            ORDER BY timestamp_utc ASC
            """
        ).format(cols=sql.SQL(", ").join(selected_cols))

        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(query, (location_id, start_utc, end_utc))
                rows = cur.fetchall()

        timestamps = [row[0] for row in rows]
        date_series = pl.Series(
            "date",
            timestamps,
            dtype=pl.Datetime(time_unit="us", time_zone="UTC"),
        ).dt.convert_time_zone(metadata.timezone)

        data: dict[str, pl.Series] = {
            "date": date_series,
            "lon": pl.Series("lon", [metadata.longitude] * len(rows), dtype=pl.Float64),
            "lat": pl.Series("lat", [metadata.latitude] * len(rows), dtype=pl.Float64),
            "elevacion": pl.Series(
                "elevacion", [metadata.elevation] * len(rows), dtype=pl.Float64
            ),
        }
        for idx, var in enumerate(variables, start=1):
            data[var] = pl.Series(
                var,
                [row[idx] for row in rows],
                dtype=pl.Float64,
            )

        return pl.DataFrame(data).select("date", "lon", "lat", "elevacion", *variables)


def _can_use_database_store(
    variables: Sequence[str], timezone_param: str
) -> bool:
    schema_vars = set(HOURLY_VARIABLES)
    return timezone_param == "auto" and set(variables).issubset(schema_vars)


def fetch_hourly_weather_with_store(
    latitude: float,
    longitude: float,
    start_date: str | date,
    end_date: str | date,
    *,
    variables: Sequence[str] = HOURLY_VARIABLES,
    timezone_param: str = "auto",
    url: str = ARCHIVE_URL,
    database_url: str | None = None,
    repository: WeatherRepository | None = None,
    client: Any | None = None,
) -> tuple[pl.DataFrame, LocationMetadata, FetchSource]:
    """Fetch hourly weather data using PostgreSQL as persistent backing store.

    Checks PostgreSQL for already-stored dates first and only downloads missing
    contiguous ranges from Open-Meteo. When no ``database_url`` / ``repository``
    is configured (or the request asks for variables/timezone outside the table
    schema), falls back to ``fetch_hourly_weather`` with its HTTP/SQLite cache.
    """
    norm_lat, norm_lon = normalize_coordinates(latitude, longitude)
    start = _normalize_date(start_date)
    end = _normalize_date(end_date)
    if start > end:
        raise ValueError(f"start_date ({start}) must be on or before end_date ({end}).")
    if not variables:
        raise ValueError("variables must contain at least one hourly variable name.")

    repo = repository
    if repo is None:
        resolved_url = database_url if database_url is not None else get_database_url()
        if resolved_url and _can_use_database_store(variables, timezone_param):
            repo = WeatherRepository(resolved_url)

    if repo is None or not _can_use_database_store(variables, timezone_param):
        if repo is not None:
            logger.info(
                "Bypassing PostgreSQL store for custom variables or timezone_param=%r.",
                timezone_param,
            )
        df, metadata = fetch_hourly_weather(
            latitude=latitude,
            longitude=longitude,
            start_date=start,
            end_date=end,
            variables=variables,
            timezone_param=timezone_param,
            url=url,
            client=client,
        )
        return df, metadata, "http_cache"

    repo.initialize()

    location_entry = repo.get_location(norm_lat, norm_lon)
    if location_entry is not None:
        location_id, metadata = location_entry
        cached_dates = repo.get_cached_dates(location_id, start, end)
    else:
        location_id = None
        metadata = None
        cached_dates = set()

    missing_ranges = find_missing_date_ranges(start, end, cached_dates)
    if not missing_ranges and location_id is not None and metadata is not None:
        logger.info(
            "PostgreSQL cache hit for lat=%.4f lon=%.4f (%s to %s).",
            norm_lat,
            norm_lon,
            start.isoformat(),
            end.isoformat(),
        )
        df = repo.load_weather_data(location_id, metadata, start, end, variables)
        return df, metadata, "database"

    api_client = client if client is not None else build_client(use_cache=False)
    for gap_start, gap_end in missing_ranges:
        logger.info(
            "Downloading missing Open-Meteo range for lat=%.4f lon=%.4f (%s to %s).",
            norm_lat,
            norm_lon,
            gap_start.isoformat(),
            gap_end.isoformat(),
        )
        gap_df, fetched_metadata = fetch_hourly_weather(
            latitude=norm_lat,
            longitude=norm_lon,
            start_date=gap_start,
            end_date=gap_end,
            variables=HOURLY_VARIABLES,
            timezone_param="auto",
            url=url,
            client=api_client,
        )
        location_id = repo.save_weather_data(
            norm_lat,
            norm_lon,
            gap_df,
            fetched_metadata,
            gap_start,
            gap_end,
        )
        metadata = fetched_metadata

    if location_id is None or metadata is None:
        raise RuntimeError("Weather store failed to resolve location metadata.")

    df = repo.load_weather_data(location_id, metadata, start, end, variables)
    source: FetchSource = "api+database" if cached_dates else "api"
    return df, metadata, source
