"""Open-Meteo data fetching and CSV/Parquet persistence library."""

from open_meteo.client import (
    ARCHIVE_URL,
    HOURLY_VARIABLES,
    SUPPORTED_FORMATS,
    LocationMetadata,
    OutputFormat,
    WeatherDownloadResult,
    build_client,
    build_filename,
    build_parquet_filename,
    download_weather_data,
    download_weather_parquet,
    fetch_hourly_weather,
)

from open_meteo.db import (
    FetchSource,
    WeatherRepository,
    fetch_hourly_weather_with_store,
    get_database_url,
)

__all__ = [
    "ARCHIVE_URL",
    "HOURLY_VARIABLES",
    "SUPPORTED_FORMATS",
    "FetchSource",
    "LocationMetadata",
    "OutputFormat",
    "WeatherDownloadResult",
    "WeatherRepository",
    "build_client",
    "build_filename",
    "build_parquet_filename",
    "download_weather_data",
    "download_weather_parquet",
    "fetch_hourly_weather",
    "fetch_hourly_weather_with_store",
    "get_database_url",
]
