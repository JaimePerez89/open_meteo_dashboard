"""Open-Meteo archive API client returning Polars DataFrames and saving CSV/Parquet files."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

import openmeteo_requests
import polars as pl
import requests
import requests_cache
from retry_requests import retry

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"

OutputFormat = Literal["csv", "parquet"]
SUPPORTED_FORMATS: tuple[OutputFormat, ...] = ("csv", "parquet")

HOURLY_VARIABLES: tuple[str, ...] = (
    "temperature_2m",
    "relative_humidity_2m",
    "dew_point_2m",
    "precipitation",
    "rain",
    "pressure_msl",
    "surface_pressure",
    "cloud_cover",
    "cloud_cover_low",
    "cloud_cover_mid",
    "cloud_cover_high",
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_gusts_10m",
)


@dataclass(frozen=True, slots=True)
class LocationMetadata:
    """Metadata returned by Open-Meteo for a queried location."""

    latitude: float
    longitude: float
    elevation: float
    timezone: str
    timezone_abbreviation: str
    utc_offset_seconds: int


@dataclass(frozen=True, slots=True)
class WeatherDownloadResult:
    """Result of fetching weather data and saving it to disk."""

    data: pl.DataFrame
    metadata: LocationMetadata
    file_path: Path


def build_client(
    cache_path: str | Path = ".cache",
    *,
    expire_after: int = -1,
    retries: int = 5,
    backoff_factor: float = 0.2,
    use_cache: bool = True,
) -> openmeteo_requests.Client:
    """Build an Open-Meteo client with optional HTTP caching and retry on error."""
    base_session: requests.Session = (
        requests_cache.CachedSession(str(cache_path), expire_after=expire_after)
        if use_cache
        else requests.Session()
    )
    retry_session = retry(
        base_session, retries=retries, backoff_factor=backoff_factor
    )
    return openmeteo_requests.Client(session=retry_session)


def _validate_coordinates(latitude: float, longitude: float) -> None:
    if not -90.0 <= latitude <= 90.0:
        raise ValueError(f"latitude must be between -90 and 90, got {latitude}.")
    if not -180.0 <= longitude <= 180.0:
        raise ValueError(f"longitude must be between -180 and 180, got {longitude}.")


def _normalize_date(value: str | date) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise TypeError(f"Expected str (YYYY-MM-DD) or date, got {type(value).__name__}.")


def _decode_text(value: bytes | str | None, default: str = "") -> str:
    if value is None:
        return default
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return value


def _extract_hourly_dataframe(
    response: Any, variables: Sequence[str]
) -> tuple[pl.DataFrame, LocationMetadata]:
    hourly = response.Hourly()
    if hourly is None:
        raise ValueError("Open-Meteo response does not contain hourly data.")

    tz_name = _decode_text(response.Timezone(), default="UTC") or "UTC"
    tz_abbrev = _decode_text(response.TimezoneAbbreviation(), default="")

    metadata = LocationMetadata(
        latitude=float(response.Latitude()),
        longitude=float(response.Longitude()),
        elevation=float(response.Elevation()),
        timezone=tz_name,
        timezone_abbreviation=tz_abbrev,
        utc_offset_seconds=int(response.UtcOffsetSeconds()),
    )

    dates = pl.datetime_range(
        start=datetime.fromtimestamp(hourly.Time(), tz=timezone.utc),
        end=datetime.fromtimestamp(hourly.TimeEnd(), tz=timezone.utc),
        interval=timedelta(seconds=hourly.Interval()),
        closed="left",
        time_zone="UTC",
        eager=True,
    ).dt.convert_time_zone(tz_name)

    hourly_data: dict[str, Any] = {"date": dates}
    for idx, var_name in enumerate(variables):
        hourly_var = hourly.Variables(idx)
        if hourly_var is None:
            raise ValueError(
                f"Open-Meteo response is missing hourly variable {var_name!r} at index {idx}."
            )
        hourly_data[var_name] = hourly_var.ValuesAsNumpy()

    df = (
        pl.DataFrame(hourly_data)
        .with_columns(
            pl.lit(metadata.longitude).alias("lon"),
            pl.lit(metadata.latitude).alias("lat"),
            pl.lit(metadata.elevation).alias("elevacion"),
        )
        .select("date", "lon", "lat", "elevacion", *variables)
    )
    return df, metadata


def _validate_format(file_format: str) -> OutputFormat:
    normalized = file_format.lower()
    if normalized not in SUPPORTED_FORMATS:
        supported = ", ".join(SUPPORTED_FORMATS)
        raise ValueError(
            f"Unsupported file_format {file_format!r}. Expected one of: {supported}."
        )
    return normalized  # type: ignore[return-value]


def build_filename(
    latitude: float,
    longitude: float,
    start_date: str | date,
    end_date: str | date,
    *,
    file_format: OutputFormat = "csv",
    prefix: str = "weather",
    decimals: int = 4,
) -> str:
    """Build a descriptive filename encoding coordinates, date range, and format."""
    _validate_coordinates(latitude, longitude)
    fmt = _validate_format(file_format)
    start = _normalize_date(start_date)
    end = _normalize_date(end_date)
    if start > end:
        raise ValueError(f"start_date ({start}) must be on or before end_date ({end}).")

    return (
        f"{prefix}_lat_{latitude:.{decimals}f}_lon_{longitude:.{decimals}f}"
        f"_{start.isoformat()}_to_{end.isoformat()}.{fmt}"
    )


def build_parquet_filename(
    latitude: float,
    longitude: float,
    start_date: str | date,
    end_date: str | date,
    *,
    prefix: str = "weather",
    decimals: int = 4,
) -> str:
    """Build a descriptive Parquet filename encoding coordinates and date range."""
    return build_filename(
        latitude,
        longitude,
        start_date,
        end_date,
        file_format="parquet",
        prefix=prefix,
        decimals=decimals,
    )


def fetch_hourly_weather(
    latitude: float,
    longitude: float,
    start_date: str | date,
    end_date: str | date,
    *,
    variables: Sequence[str] = HOURLY_VARIABLES,
    timezone_param: str = "auto",
    url: str = ARCHIVE_URL,
    client: openmeteo_requests.Client | None = None,
) -> tuple[pl.DataFrame, LocationMetadata]:
    """Fetch hourly weather data from Open-Meteo and return a Polars DataFrame."""
    _validate_coordinates(latitude, longitude)
    start = _normalize_date(start_date)
    end = _normalize_date(end_date)
    if start > end:
        raise ValueError(f"start_date ({start}) must be on or before end_date ({end}).")
    if not variables:
        raise ValueError("variables must contain at least one hourly variable name.")

    api_client = client if client is not None else build_client()
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "hourly": list(variables),
        "timezone": timezone_param,
    }
    responses = api_client.weather_api(url, params=params)
    if not responses:
        raise ValueError("Open-Meteo returned no responses for the requested location.")

    return _extract_hourly_dataframe(responses[0], variables)


def download_weather_data(
    latitude: float,
    longitude: float,
    start_date: str | date,
    end_date: str | date,
    *,
    output_dir: str | Path = "data",
    file_format: OutputFormat = "csv",
    variables: Sequence[str] = HOURLY_VARIABLES,
    timezone_param: str = "auto",
    url: str = ARCHIVE_URL,
    client: openmeteo_requests.Client | None = None,
    filename: str | None = None,
) -> WeatherDownloadResult:
    """Download hourly weather data from Open-Meteo and save it as CSV (default) or Parquet."""
    fmt = _validate_format(file_format)
    data, metadata = fetch_hourly_weather(
        latitude=latitude,
        longitude=longitude,
        start_date=start_date,
        end_date=end_date,
        variables=variables,
        timezone_param=timezone_param,
        url=url,
        client=client,
    )

    target_dir = Path(output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    output_name = (
        filename
        if filename is not None
        else build_filename(
            latitude,
            longitude,
            start_date,
            end_date,
            file_format=fmt,
        )
    )
    file_path = target_dir / output_name
    if fmt == "csv":
        data.write_csv(file_path)
    else:
        data.write_parquet(file_path)

    return WeatherDownloadResult(
        data=data,
        metadata=metadata,
        file_path=file_path,
    )


def download_weather_parquet(
    latitude: float,
    longitude: float,
    start_date: str | date,
    end_date: str | date,
    *,
    output_dir: str | Path = "data",
    variables: Sequence[str] = HOURLY_VARIABLES,
    timezone_param: str = "auto",
    url: str = ARCHIVE_URL,
    client: openmeteo_requests.Client | None = None,
    filename: str | None = None,
) -> WeatherDownloadResult:
    """Download hourly weather data from Open-Meteo and save it as a Parquet file."""
    return download_weather_data(
        latitude=latitude,
        longitude=longitude,
        start_date=start_date,
        end_date=end_date,
        output_dir=output_dir,
        file_format="parquet",
        variables=variables,
        timezone_param=timezone_param,
        url=url,
        client=client,
        filename=filename,
    )
