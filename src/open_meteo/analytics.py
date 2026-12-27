"""Pure Polars and NumPy analytics helpers for the Open-Meteo dashboard."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
import polars as pl

from open_meteo.client import HOURLY_VARIABLES, LocationMetadata

Granularity = Literal["hourly", "daily"]


@dataclass(frozen=True, slots=True)
class WeatherPayload:
    """Result container returned by the dashboard's Open-Meteo fetch task."""

    df: pl.DataFrame
    metadata: LocationMetadata | None
    latitude: float
    longitude: float
    start_date: str
    end_date: str
    error: str | None = None

DEFAULT_LAT = 43.5336
DEFAULT_LON = -5.7257
DEFAULT_START = "2026-09-01"
DEFAULT_END = "2026-09-30"

CARDINAL_16: tuple[str, ...] = (
    "N",
    "NNE",
    "NE",
    "ENE",
    "E",
    "ESE",
    "SE",
    "SSE",
    "S",
    "SSW",
    "SW",
    "WSW",
    "W",
    "WNW",
    "NW",
    "NNW",
)

CARDINAL_8: tuple[str, ...] = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")

WIND_SPEED_BINS: tuple[float, ...] = (0.0, 5.0, 10.0, 15.0, 25.0, 35.0)
CALM_THRESHOLD_KMH = 2.0


@dataclass(frozen=True, slots=True)
class VariableMeta:
    """Display and aggregation metadata for an Open-Meteo hourly variable."""

    name: str
    label: str
    unit: str
    color: str
    daily_agg: Literal["mean", "sum", "max", "circular"]
    axis_group: str = "other"


VARIABLE_META: dict[str, VariableMeta] = {
    "temperature_2m": VariableMeta(
        "temperature_2m", "Temperature (2m)", "°C", "#e05a47", "mean", "temperature"
    ),
    "dew_point_2m": VariableMeta(
        "dew_point_2m", "Dew point (2m)", "°C", "#f59e0b", "mean", "temperature"
    ),
    "relative_humidity_2m": VariableMeta(
        "relative_humidity_2m", "Relative humidity (2m)", "%", "#06b6d4", "mean", "humidity"
    ),
    "precipitation": VariableMeta(
        "precipitation", "Precipitation", "mm", "#0ea5e9", "sum", "precip"
    ),
    "rain": VariableMeta(
        "rain", "Rain", "mm", "#1d4ed8", "sum", "precip"
    ),
    "pressure_msl": VariableMeta(
        "pressure_msl", "Sea-level pressure", "hPa", "#00a28a", "mean", "pressure"
    ),
    "surface_pressure": VariableMeta(
        "surface_pressure", "Surface pressure", "hPa", "#f0a202", "mean", "pressure"
    ),
    "cloud_cover": VariableMeta(
        "cloud_cover", "Cloud cover (total)", "%", "#64748b", "mean", "cloud"
    ),
    "cloud_cover_low": VariableMeta(
        "cloud_cover_low", "Cloud cover (low)", "%", "#94a3b8", "mean", "cloud"
    ),
    "cloud_cover_mid": VariableMeta(
        "cloud_cover_mid", "Cloud cover (mid)", "%", "#475569", "mean", "cloud"
    ),
    "cloud_cover_high": VariableMeta(
        "cloud_cover_high", "Cloud cover (high)", "%", "#cbd5e1", "mean", "cloud"
    ),
    "wind_speed_10m": VariableMeta(
        "wind_speed_10m", "Wind speed (10m)", "km/h", "#2c7be5", "mean", "wind"
    ),
    "wind_direction_10m": VariableMeta(
        "wind_direction_10m", "Wind direction (10m)", "°", "#14b8a6", "circular", "wind"
    ),
    "wind_gusts_10m": VariableMeta(
        "wind_gusts_10m", "Wind gusts (10m)", "km/h", "#6f42c1", "max", "wind"
    ),
}


def get_variable_meta(name: str) -> VariableMeta:
    """Return metadata for a known variable or a sensible fallback."""
    if name in VARIABLE_META:
        return VARIABLE_META[name]
    return VariableMeta(name, name.replace("_", " ").title(), "", "#2c7be5", "mean")


def variable_choices(df: pl.DataFrame | None = None) -> dict[str, str]:
    """Build UI select choices mapping column name to human-readable label."""
    candidates = HOURLY_VARIABLES if df is None else [c for c in HOURLY_VARIABLES if c in df.columns]
    choices: dict[str, str] = {}
    for col in candidates:
        meta = get_variable_meta(col)
        choices[col] = f"{meta.label} ({meta.unit})" if meta.unit else meta.label
    return choices


def available_numeric_vars(df: pl.DataFrame) -> list[str]:
    """Return supported weather variable columns present in the frame."""
    return [c for c in HOURLY_VARIABLES if c in df.columns]


def _circular_mean_expr(col_name: str) -> pl.Expr:
    """Compute circular mean angle in degrees [0, 360) for a Polars column."""
    radians = pl.col(col_name).cast(pl.Float64) * (np.pi / 180.0)
    sin_mean = radians.sin().mean()
    cos_mean = radians.cos().mean()
    return (pl.arctan2(sin_mean, cos_mean) * (180.0 / np.pi) + 360.0) % 360.0


def aggregate_weather(df: pl.DataFrame, granularity: Granularity = "hourly") -> pl.DataFrame:
    """Return hourly weather data or aggregate it to daily resolution.

    Daily aggregation uses physically meaningful reducers:
    - temperature, humidity, pressure, cloud cover, wind speed: mean
    - precipitation, rain: sum
    - wind gusts: max
    - wind direction: circular mean
    """
    if df.is_empty():
        return df

    sorted_df = df.sort("date")
    if granularity == "hourly":
        return sorted_df

    if granularity != "daily":
        raise ValueError(f"Unsupported granularity {granularity!r}. Expected 'hourly' or 'daily'.")

    agg_exprs: list[pl.Expr] = []
    for col in ("lon", "lat", "elevacion"):
        if col in sorted_df.columns:
            agg_exprs.append(pl.col(col).first().alias(col))

    for col in available_numeric_vars(sorted_df):
        meta = get_variable_meta(col)
        numeric = pl.col(col).cast(pl.Float64)
        if meta.daily_agg == "sum":
            agg_exprs.append(numeric.sum().alias(col))
        elif meta.daily_agg == "max":
            agg_exprs.append(numeric.max().alias(col))
        elif meta.daily_agg == "circular":
            agg_exprs.append(_circular_mean_expr(col).alias(col))
        else:
            agg_exprs.append(numeric.mean().alias(col))

    return (
        sorted_df.with_columns(pl.col("date").dt.date().alias("_day"))
        .group_by("_day", maintain_order=True)
        .agg(agg_exprs)
        .rename({"_day": "date"})
        .sort("date")
    )


def degrees_to_cardinal(degrees: float | None, sectors: int = 16) -> str:
    """Convert meteorological wind direction in degrees to a cardinal label."""
    if degrees is None or np.isnan(degrees):
        return "—"
    labels = CARDINAL_8 if sectors == 8 else CARDINAL_16
    step = 360.0 / len(labels)
    idx = int(((degrees % 360.0) + step / 2.0) // step) % len(labels)
    return labels[idx]


def _safe_stat(series: pl.Series, fn: str) -> float | None:
    cleaned = series.cast(pl.Float64).drop_nulls().drop_nans()
    if cleaned.is_empty():
        return None
    val = getattr(cleaned, fn)()
    return float(val) if val is not None else None


def compute_kpis(df: pl.DataFrame) -> dict[str, float | int | str | None]:
    """Compute summary KPI values from the hourly weather DataFrame."""
    if df.is_empty():
        return {
            "n_hours": 0,
            "temp_mean": None,
            "temp_min": None,
            "temp_max": None,
            "precip_total": None,
            "rain_total": None,
            "rainy_hours": 0,
            "wind_mean": None,
            "gust_max": None,
            "pressure_mean": None,
            "pressure_min": None,
            "pressure_max": None,
            "prevailing_deg": None,
            "prevailing_cardinal": "—",
            "calm_pct": None,
        }

    kpis: dict[str, float | int | str | None] = {"n_hours": df.height}

    if "temperature_2m" in df.columns:
        s = df["temperature_2m"]
        kpis["temp_mean"] = _safe_stat(s, "mean")
        kpis["temp_min"] = _safe_stat(s, "min")
        kpis["temp_max"] = _safe_stat(s, "max")
    else:
        kpis["temp_mean"] = kpis["temp_min"] = kpis["temp_max"] = None

    if "precipitation" in df.columns:
        p = df["precipitation"].cast(pl.Float64).drop_nulls().drop_nans()
        kpis["precip_total"] = float(p.sum()) if not p.is_empty() else None
        kpis["rainy_hours"] = int((p > 0.0).sum())
    else:
        kpis["precip_total"] = None
        kpis["rainy_hours"] = 0

    kpis["rain_total"] = _safe_stat(df["rain"], "sum") if "rain" in df.columns else None
    kpis["wind_mean"] = _safe_stat(df["wind_speed_10m"], "mean") if "wind_speed_10m" in df.columns else None
    kpis["gust_max"] = _safe_stat(df["wind_gusts_10m"], "max") if "wind_gusts_10m" in df.columns else None

    if "wind_speed_10m" in df.columns:
        ws = df["wind_speed_10m"].cast(pl.Float64).drop_nulls().drop_nans()
        kpis["calm_pct"] = float((ws < CALM_THRESHOLD_KMH).mean() * 100.0) if not ws.is_empty() else None
    else:
        kpis["calm_pct"] = None

    if "pressure_msl" in df.columns:
        pr = df["pressure_msl"]
        kpis["pressure_mean"] = _safe_stat(pr, "mean")
        kpis["pressure_min"] = _safe_stat(pr, "min")
        kpis["pressure_max"] = _safe_stat(pr, "max")
    else:
        kpis["pressure_mean"] = kpis["pressure_min"] = kpis["pressure_max"] = None

    if "wind_direction_10m" in df.columns:
        valid_dir = df.select(_circular_mean_expr("wind_direction_10m").alias("deg"))["deg"][0]
        deg = float(valid_dir) if valid_dir is not None and not np.isnan(valid_dir) else None
        kpis["prevailing_deg"] = deg
        kpis["prevailing_cardinal"] = degrees_to_cardinal(deg, sectors=16)
    else:
        kpis["prevailing_deg"] = None
        kpis["prevailing_cardinal"] = "—"

    return kpis


def compute_summary_stats(
    df: pl.DataFrame,
    variables: Sequence[str] | None = None,
) -> pl.DataFrame:
    """Compute descriptive statistics for the requested weather variables."""
    cols = list(variables) if variables is not None else available_numeric_vars(df)
    rows: list[dict[str, object]] = []

    for col in cols:
        if col not in df.columns:
            continue
        meta = get_variable_meta(col)
        raw = df[col].cast(pl.Float64)
        missing = int(raw.null_count() + raw.is_nan().fill_null(False).sum())
        clean = raw.drop_nulls().drop_nans()
        count = int(clean.len())

        if count == 0:
            rows.append(
                {
                    "Variable": meta.label,
                    "Unit": meta.unit,
                    "Count": 0,
                    "Missing": missing,
                    "Mean": None,
                    "Std": None,
                    "Min": None,
                    "P25": None,
                    "Median": None,
                    "P75": None,
                    "Max": None,
                }
            )
            continue

        mean_val = float(clean.mean())
        if meta.daily_agg == "circular":
            mean_val = float(df.select(_circular_mean_expr(col).alias("deg"))["deg"][0])

        std_raw = clean.std()
        rows.append(
            {
                "Variable": meta.label,
                "Unit": meta.unit,
                "Count": count,
                "Missing": missing,
                "Mean": round(mean_val, 2),
                "Std": round(float(std_raw), 2) if std_raw is not None else 0.0,
                "Min": round(float(clean.min()), 2),
                "P25": round(float(clean.quantile(0.25)), 2),
                "Median": round(float(clean.median()), 2),
                "P75": round(float(clean.quantile(0.75)), 2),
                "Max": round(float(clean.max()), 2),
            }
        )

    return pl.DataFrame(rows)


def _format_speed_bin_labels(edges: Sequence[float]) -> list[str]:
    labels: list[str] = []
    for idx in range(len(edges) - 1):
        low = int(edges[idx]) if edges[idx].is_integer() else edges[idx]
        high = int(edges[idx + 1]) if edges[idx + 1].is_integer() else edges[idx + 1]
        labels.append(f"{low}–{high} km/h")
    last = int(edges[-1]) if float(edges[-1]).is_integer() else edges[-1]
    labels.append(f"≥ {last} km/h")
    return labels


def compute_wind_rose(
    df: pl.DataFrame,
    *,
    speed_col: str = "wind_speed_10m",
    direction_col: str = "wind_direction_10m",
    n_sectors: int = 16,
    speed_bins: Sequence[float] = WIND_SPEED_BINS,
) -> pl.DataFrame:
    """Bin wind observations into direction sectors and speed classes.

    Returns a tidy Polars DataFrame with columns:
    ``direction``, ``theta``, ``speed_bin``, ``bin_order``, ``count``, ``pct``.
    """
    if n_sectors not in (8, 16):
        raise ValueError(f"n_sectors must be 8 or 16, got {n_sectors}.")

    labels = CARDINAL_8 if n_sectors == 8 else CARDINAL_16
    bin_labels = _format_speed_bin_labels(speed_bins)
    step = 360.0 / n_sectors

    if df.is_empty() or speed_col not in df.columns or direction_col not in df.columns:
        return pl.DataFrame(
            schema={
                "direction": pl.Utf8,
                "theta": pl.Float64,
                "speed_bin": pl.Utf8,
                "bin_order": pl.Int64,
                "count": pl.Int64,
                "pct": pl.Float64,
            }
        )

    valid = df.select(
        pl.col(speed_col).cast(pl.Float64).alias("speed"),
        pl.col(direction_col).cast(pl.Float64).alias("direction_deg"),
    ).drop_nulls().drop_nans()

    total = valid.height
    if total == 0:
        return pl.DataFrame(
            schema={
                "direction": pl.Utf8,
                "theta": pl.Float64,
                "speed_bin": pl.Utf8,
                "bin_order": pl.Int64,
                "count": pl.Int64,
                "pct": pl.Float64,
            }
        )

    speeds = valid["speed"].to_numpy()
    directions = valid["direction_deg"].to_numpy() % 360.0

    sector_idx = np.floor((directions + step / 2.0) / step).astype(int) % n_sectors
    # Assign speed bin index in [0, len(bin_labels) - 1]
    edges_arr = np.asarray(speed_bins, dtype=float)
    bin_idx = np.clip(np.searchsorted(edges_arr, speeds, side="right") - 1, 0, len(bin_labels) - 1)

    counts = np.zeros((n_sectors, len(bin_labels)), dtype=int)
    np.add.at(counts, (sector_idx, bin_idx), 1)

    rows: list[dict[str, object]] = []
    for s_i, dir_label in enumerate(labels):
        theta = s_i * step
        for b_i, bin_label in enumerate(bin_labels):
            cnt = int(counts[s_i, b_i])
            rows.append(
                {
                    "direction": dir_label,
                    "theta": theta,
                    "speed_bin": bin_label,
                    "bin_order": b_i,
                    "count": cnt,
                    "pct": (cnt / total) * 100.0,
                }
            )

    return pl.DataFrame(rows)


def format_display_df(df: pl.DataFrame) -> pl.DataFrame:
    """Format weather DataFrame columns cleanly for the interactive DataGrid."""
    if df.is_empty():
        return df

    exprs: list[pl.Expr] = []
    for col, dtype in df.schema.items():
        if col == "date":
            if dtype.is_temporal() and dtype != pl.Date:
                exprs.append(pl.col(col).dt.strftime("%Y-%m-%d %H:%M").alias(col))
            else:
                exprs.append(pl.col(col).cast(pl.Utf8).alias(col))
        elif dtype.is_float():
            decimals = 4 if col in ("lat", "lon") else (1 if col == "elevacion" else 2)
            exprs.append(pl.col(col).cast(pl.Float64).round(decimals).alias(col))
        else:
            exprs.append(pl.col(col))

    return df.select(exprs)
