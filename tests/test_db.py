"""Deterministic unit tests for the PostgreSQL persistence layer."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

import polars as pl
import pytest
import requests
import requests_cache

from open_meteo import HOURLY_VARIABLES, LocationMetadata, build_client
from open_meteo import db as db_mod
from open_meteo.db import (
    fetch_hourly_weather_with_store,
    find_missing_date_ranges,
    local_date_range_to_utc_bounds,
    normalize_coordinates,
)


def _sample_metadata(tz_name: str = "Europe/Madrid") -> LocationMetadata:
    return LocationMetadata(
        latitude=43.55,
        longitude=-5.68,
        elevation=17.0,
        timezone=tz_name,
        timezone_abbreviation="CEST",
        utc_offset_seconds=7200,
    )


def _sample_df(
    start_date: date, end_date: date, tz_name: str = "Europe/Madrid"
) -> pl.DataFrame:
    start_utc, end_utc = local_date_range_to_utc_bounds(start_date, end_date, tz_name)
    dates = pl.datetime_range(
        start=start_utc,
        end=end_utc,
        interval=timedelta(hours=1),
        closed="left",
        time_zone="UTC",
        eager=True,
    ).dt.convert_time_zone(tz_name)
    data: dict[str, Any] = {
        "date": dates,
        "lon": [-5.68] * dates.len(),
        "lat": [43.55] * dates.len(),
        "elevacion": [17.0] * dates.len(),
    }
    for idx, var in enumerate(HOURLY_VARIABLES):
        data[var] = [float(idx)] * dates.len()
    return pl.DataFrame(data).select("date", "lon", "lat", "elevacion", *HOURLY_VARIABLES)


class _InMemoryRepository:
    """Minimal in-memory stand-in for WeatherRepository."""

    def __init__(self) -> None:
        self.initialized = False
        self.locations: dict[tuple[float, float], tuple[int, LocationMetadata]] = {}
        self.cached_dates: dict[int, set[date]] = {}
        self.frames: dict[int, pl.DataFrame] = {}
        self.save_calls: list[tuple[date, date]] = []

    def initialize(self) -> None:
        self.initialized = True

    def get_location(
        self, req_lat: float, req_lon: float
    ) -> tuple[int, LocationMetadata] | None:
        return self.locations.get(normalize_coordinates(req_lat, req_lon))

    def get_cached_dates(
        self, location_id: int, start_date: date, end_date: date
    ) -> set[date]:
        return {
            day
            for day in self.cached_dates.get(location_id, set())
            if start_date <= day <= end_date
        }

    def save_weather_data(
        self,
        req_lat: float,
        req_lon: float,
        df: pl.DataFrame,
        metadata: LocationMetadata,
        start_date: date,
        end_date: date,
    ) -> int:
        key = normalize_coordinates(req_lat, req_lon)
        if key not in self.locations:
            location_id = len(self.locations) + 1
            self.locations[key] = (location_id, metadata)
        else:
            location_id = self.locations[key][0]
            self.locations[key] = (location_id, metadata)

        existing = self.frames.get(location_id)
        if existing is None:
            self.frames[location_id] = df
        else:
            self.frames[location_id] = (
                pl.concat([existing, df], how="vertical")
                .unique(subset=["date"], keep="last")
                .sort("date")
            )

        dates = self.cached_dates.setdefault(location_id, set())
        day = start_date
        while day <= end_date:
            dates.add(day)
            day += timedelta(days=1)

        self.save_calls.append((start_date, end_date))
        return location_id

    def load_weather_data(
        self,
        location_id: int,
        metadata: LocationMetadata,
        start_date: date,
        end_date: date,
        variables: tuple[str, ...] = HOURLY_VARIABLES,
    ) -> pl.DataFrame:
        start_utc, end_utc = local_date_range_to_utc_bounds(
            start_date, end_date, metadata.timezone
        )
        df = self.frames[location_id]
        filtered = df.filter(
            (pl.col("date").dt.convert_time_zone("UTC") >= start_utc)
            & (pl.col("date").dt.convert_time_zone("UTC") < end_utc)
        ).sort("date")
        return filtered.select("date", "lon", "lat", "elevacion", *variables)


def test_normalize_coordinates_rounds_and_validates() -> None:
    assert normalize_coordinates(43.533573, -5.725664) == (43.5336, -5.7257)
    with pytest.raises(ValueError):
        normalize_coordinates(91.0, 0.0)
    with pytest.raises(ValueError):
        normalize_coordinates(0.0, -181.0)


def test_find_missing_date_ranges() -> None:
    start = date(2026, 9, 1)
    end = date(2026, 9, 10)

    assert find_missing_date_ranges(start, end, set()) == [(start, end)]

    all_days = {start + timedelta(days=i) for i in range(10)}
    assert find_missing_date_ranges(start, end, all_days) == []

    cached = {date(2026, 9, 3), date(2026, 9, 4), date(2026, 9, 7)}
    assert find_missing_date_ranges(start, end, cached) == [
        (date(2026, 9, 1), date(2026, 9, 2)),
        (date(2026, 9, 5), date(2026, 9, 6)),
        (date(2026, 9, 8), date(2026, 9, 10)),
    ]


def test_local_date_range_to_utc_bounds_handles_dst() -> None:
    # Europe/Madrid spring forward (2026-03-29): 23 hours
    start_utc, end_utc = local_date_range_to_utc_bounds(
        date(2026, 3, 29), date(2026, 3, 29), "Europe/Madrid"
    )
    assert (end_utc - start_utc).total_seconds() == 23 * 3600
    assert start_utc == datetime(2026, 3, 28, 23, 0, tzinfo=timezone.utc)

    # Europe/Madrid fall back (2026-10-25): 25 hours
    start_utc, end_utc = local_date_range_to_utc_bounds(
        date(2026, 10, 25), date(2026, 10, 25), "Europe/Madrid"
    )
    assert (end_utc - start_utc).total_seconds() == 25 * 3600


def test_store_miss_then_hit_then_partial_gap(monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _InMemoryRepository()
    api_calls: list[tuple[date, date]] = []
    meta = _sample_metadata()

    def fake_fetch(
        latitude: float,
        longitude: float,
        start_date: date,
        end_date: date,
        **kwargs: Any,
    ) -> tuple[pl.DataFrame, LocationMetadata]:
        api_calls.append((start_date, end_date))
        return _sample_df(start_date, end_date, meta.timezone), meta

    monkeypatch.setattr(db_mod, "fetch_hourly_weather", fake_fetch)

    # 1. Cold miss: downloads entire range and stores it.
    df1, meta1, source1 = fetch_hourly_weather_with_store(
        43.53357,
        -5.72566,
        "2026-09-03",
        "2026-09-05",
        repository=repo,  # type: ignore[arg-type]
        client=object(),
    )
    assert repo.initialized
    assert source1 == "api"
    assert meta1 == meta
    assert df1.height == 3 * 24
    assert api_calls == [(date(2026, 9, 3), date(2026, 9, 5))]

    # 2. Exact hit (with rounded equivalent coordinates): no API call.
    df2, _, source2 = fetch_hourly_weather_with_store(
        43.5336,
        -5.7257,
        "2026-09-03",
        "2026-09-05",
        repository=repo,  # type: ignore[arg-type]
        client=object(),
    )
    assert source2 == "database"
    assert df2.height == 3 * 24
    assert len(api_calls) == 1

    # 3. Partial overlap: fetches only the two missing gaps on each side.
    df3, _, source3 = fetch_hourly_weather_with_store(
        43.5336,
        -5.7257,
        "2026-09-01",
        "2026-09-07",
        repository=repo,  # type: ignore[arg-type]
        client=object(),
    )
    assert source3 == "api+database"
    assert df3.height == 7 * 24
    assert api_calls[1:] == [
        (date(2026, 9, 1), date(2026, 9, 2)),
        (date(2026, 9, 6), date(2026, 9, 7)),
    ]


def test_store_falls_back_when_no_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    meta = _sample_metadata()
    called = False

    def fake_fetch(**kwargs: Any) -> tuple[pl.DataFrame, LocationMetadata]:
        nonlocal called
        called = True
        return _sample_df(date(2026, 9, 1), date(2026, 9, 1)), meta

    monkeypatch.setattr(db_mod, "fetch_hourly_weather", fake_fetch)

    df, _, source = fetch_hourly_weather_with_store(
        43.5336, -5.7257, "2026-09-01", "2026-09-01"
    )
    assert called
    assert source == "http_cache"
    assert df.height == 24


def test_store_bypasses_db_for_custom_variable_or_timezone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _InMemoryRepository()
    meta = _sample_metadata("UTC")
    calls: list[dict[str, Any]] = []

    def fake_fetch(**kwargs: Any) -> tuple[pl.DataFrame, LocationMetadata]:
        calls.append(kwargs)
        return _sample_df(date(2026, 9, 1), date(2026, 9, 1), "UTC"), meta

    monkeypatch.setattr(db_mod, "fetch_hourly_weather", fake_fetch)

    _, _, source_tz = fetch_hourly_weather_with_store(
        43.5336,
        -5.7257,
        "2026-09-01",
        "2026-09-01",
        timezone_param="UTC",
        repository=repo,  # type: ignore[arg-type]
    )
    _, _, source_var = fetch_hourly_weather_with_store(
        43.5336,
        -5.7257,
        "2026-09-01",
        "2026-09-01",
        variables=("temperature_2m", "apparent_temperature"),
        repository=repo,  # type: ignore[arg-type]
    )
    assert source_tz == "http_cache"
    assert source_var == "http_cache"
    assert not repo.initialized
    assert len(calls) == 2


def test_build_client_use_cache_flag(tmp_path) -> None:
    cached_client = build_client(cache_path=tmp_path / "test_cache", use_cache=True)
    plain_client = build_client(use_cache=False)

    assert isinstance(cached_client._session, requests_cache.CachedSession)
    assert isinstance(plain_client._session, requests.Session)
    assert not isinstance(plain_client._session, requests_cache.CachedSession)
