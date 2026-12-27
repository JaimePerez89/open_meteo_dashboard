"""Command-line interface for downloading Open-Meteo hourly weather data."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from open_meteo.client import (
    HOURLY_VARIABLES,
    SUPPORTED_FORMATS,
    build_client,
    download_weather_data,
)


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser for the ``open-meteo`` CLI."""
    parser = argparse.ArgumentParser(
        prog="open-meteo",
        description="Download hourly weather data from Open-Meteo into CSV (default) or Parquet.",
    )
    parser.add_argument("--lat", type=float, required=True, help="Latitude (-90 to 90).")
    parser.add_argument("--lon", type=float, required=True, help="Longitude (-180 to 180).")
    parser.add_argument(
        "--start",
        required=True,
        help="Start date in ISO format (YYYY-MM-DD).",
    )
    parser.add_argument(
        "--end",
        required=True,
        help="End date in ISO format (YYYY-MM-DD).",
    )
    parser.add_argument(
        "--format",
        dest="file_format",
        choices=SUPPORTED_FORMATS,
        default="csv",
        help="Output file format (default: csv).",
    )
    parser.add_argument(
        "--output-dir",
        default="data",
        help="Directory where the output file will be saved (default: data).",
    )
    parser.add_argument(
        "--filename",
        default=None,
        help="Optional output filename override.",
    )
    parser.add_argument(
        "--timezone",
        dest="timezone_param",
        default="auto",
        help="Open-Meteo timezone parameter (default: auto).",
    )
    parser.add_argument(
        "--cache-path",
        default=".cache",
        help="Path prefix for the requests_cache SQLite file (default: .cache).",
    )
    parser.add_argument(
        "--variables",
        nargs="+",
        default=None,
        help="Optional list of hourly variables (defaults to the 14 built-in variables).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the ``open-meteo`` CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)

    variables = tuple(args.variables) if args.variables else HOURLY_VARIABLES
    try:
        client = build_client(cache_path=args.cache_path)
        result = download_weather_data(
            latitude=args.lat,
            longitude=args.lon,
            start_date=args.start,
            end_date=args.end,
            output_dir=args.output_dir,
            file_format=args.file_format,
            variables=variables,
            timezone_param=args.timezone_param,
            client=client,
            filename=args.filename,
        )
    except ValueError as exc:
        parser.error(str(exc))

    meta = result.metadata
    print(f"Saved: {result.file_path}")
    print(f"Rows: {result.data.height}, Columns: {result.data.width}")
    print(
        f"Resolved location: lat={meta.latitude:.4f}, lon={meta.longitude:.4f}, "
        f"elevacion={meta.elevation} m, timezone={meta.timezone}"
    )
    return 0
