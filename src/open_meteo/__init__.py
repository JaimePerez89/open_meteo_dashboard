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

__all__ = [
    "ARCHIVE_URL",
    "HOURLY_VARIABLES",
    "SUPPORTED_FORMATS",
    "LocationMetadata",
    "OutputFormat",
    "WeatherDownloadResult",
    "build_client",
    "build_filename",
    "build_parquet_filename",
    "download_weather_data",
    "download_weather_parquet",
    "fetch_hourly_weather",
]
