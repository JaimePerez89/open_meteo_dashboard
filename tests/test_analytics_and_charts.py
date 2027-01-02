"""Unit tests for Open-Meteo dashboard analytics and Plotly figure builders."""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import polars as pl
import pytest

from open_meteo.analytics import (
    KMH_PER_MS,
    aggregate_weather,
    compute_kpis,
    compute_prevailing_wind,
    compute_summary_stats,
    compute_wind_rose,
    convert_wind_to_ms,
    degrees_to_cardinal,
    format_display_df,
    format_grid_df,
)
from open_meteo.charts import (
    make_distribution_figure,
    make_precipitation_figure,
    make_pressure_figure,
    make_temp_wind_figure,
    make_wind_rose_figure,
    make_wind_scatter_figure,
)


def _sample_weather_df() -> pl.DataFrame:
    dates = pl.datetime_range(
        start=datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc),
        end=datetime(2026, 9, 2, 23, 0, tzinfo=timezone.utc),
        interval="1h",
        eager=True,
    )
    n = len(dates)
    idx = np.arange(n, dtype=float)
    # Wind angles wrap around North (350..10 deg) to test circular mean & North binning.
    wind_dir = np.where(idx < 24, 355.0, 5.0)
    return pl.DataFrame(
        {
            "date": dates,
            "lon": [-5.68] * n,
            "lat": [43.55] * n,
            "elevacion": [17.0] * n,
            "temperature_2m": 15.0 + 5.0 * np.sin(idx / 4.0),
            "relative_humidity_2m": 70.0 + 10.0 * np.cos(idx / 6.0),
            "dew_point_2m": 10.0 + 2.0 * np.sin(idx / 4.0),
            "precipitation": np.where(idx % 6 == 0, 1.5, 0.0),
            "rain": np.where(idx % 6 == 0, 1.2, 0.0),
            "pressure_msl": 1012.0 + 4.0 * np.cos(idx / 12.0),
            "surface_pressure": 1010.0 + 4.0 * np.cos(idx / 12.0),
            "cloud_cover": np.full(n, 50.0),
            "cloud_cover_low": np.full(n, 20.0),
            "cloud_cover_mid": np.full(n, 20.0),
            "cloud_cover_high": np.full(n, 10.0),
            "wind_speed_10m": (1.0 + (idx % 20)) / KMH_PER_MS,
            "wind_direction_10m": wind_dir,
            "wind_gusts_10m": (4.0 + 1.4 * (idx % 20)) / KMH_PER_MS,
        }
    )


def test_convert_wind_to_ms() -> None:
    raw = pl.DataFrame(
        {
            "temperature_2m": [20.0, 22.0],
            "wind_speed_10m": [0.0, 3.6],
            "wind_gusts_10m": [7.2, 36.0],
            "wind_direction_10m": [90.0, 180.0],
        }
    )
    converted = convert_wind_to_ms(raw)
    assert converted["wind_speed_10m"].to_list() == pytest.approx([0.0, 1.0])
    assert converted["wind_gusts_10m"].to_list() == pytest.approx([2.0, 10.0])
    assert converted["temperature_2m"].to_list() == pytest.approx([20.0, 22.0])
    assert converted["wind_direction_10m"].to_list() == pytest.approx([90.0, 180.0])

    empty = pl.DataFrame()
    assert convert_wind_to_ms(empty).is_empty()

    no_wind = pl.DataFrame({"temperature_2m": [15.0]})
    assert convert_wind_to_ms(no_wind).equals(no_wind)


def test_degrees_to_cardinal_wrap_around() -> None:
    assert degrees_to_cardinal(0.0, sectors=16) == "N"
    assert degrees_to_cardinal(359.0, sectors=16) == "N"
    assert degrees_to_cardinal(90.0, sectors=8) == "E"
    assert degrees_to_cardinal(225.0, sectors=8) == "SW"
    assert degrees_to_cardinal(None) == "—"


def test_aggregate_weather_daily_rules() -> None:
    df = _sample_weather_df()
    daily = aggregate_weather(df, granularity="daily")
    assert daily.height == 2

    # Precipitation sums per day: 4 wet hours * 1.5 mm = 6.0 mm
    assert daily["precipitation"].to_list() == pytest.approx([6.0, 6.0])
    # Rain sums per day: 4 wet hours * 1.2 mm = 4.8 mm
    assert daily["rain"].to_list() == pytest.approx([4.8, 4.8])
    # Gusts use daily max
    day1_max_gust = df.slice(0, 24)["wind_gusts_10m"].max()
    assert daily["wind_gusts_10m"][0] == pytest.approx(day1_max_gust)
    # Circular mean across 355° stays near 355° (not 180°)
    assert daily["wind_direction_10m"][0] == pytest.approx(355.0, abs=0.1)


def test_compute_kpis_and_circular_prevailing_wind() -> None:
    df = _sample_weather_df()
    kpis = compute_kpis(df)
    assert kpis["n_hours"] == 48
    assert kpis["precip_total"] == pytest.approx(12.0)
    assert kpis["rain_total"] == pytest.approx(9.6)
    assert kpis["rainy_hours"] == 8
    assert kpis["prevailing_cardinal"] == "N"
    assert kpis["prevailing_pct"] == pytest.approx(100.0)
    assert kpis["calm_pct"] is not None and kpis["calm_pct"] > 0.0


def test_compute_prevailing_wind_bimodal_and_calm_exclusion() -> None:
    # Bimodal regime: 6 ENE (67.5°) + 4 SW (225°) + 3 calm hours pointing ESE (112.5°).
    # Modal non-calm direction must be ENE (60.0%), unaffected by calms or opposite lobe.
    df = pl.DataFrame(
        {
            "wind_speed_10m": [4.0] * 6 + [2.0] * 4 + [0.2] * 3,
            "wind_direction_10m": [67.5] * 6 + [225.0] * 4 + [112.5] * 3,
        }
    )
    pw16 = compute_prevailing_wind(df, n_sectors=16)
    assert pw16.cardinal == "ENE"
    assert pw16.sector_deg == pytest.approx(67.5)
    assert pw16.count == 6
    assert pw16.n_non_calm == 10
    assert pw16.frequency_pct == pytest.approx(60.0)
    assert pw16.vector_mean_deg is not None
    assert pw16.vector_mean_speed is not None
    assert pw16.persistence is not None and 0.0 < pw16.persistence < 1.0

    # 8-sector mode groups 67.5° into E (90°)
    pw8 = compute_prevailing_wind(df, n_sectors=8)
    assert pw8.cardinal == "E"
    assert pw8.frequency_pct == pytest.approx(60.0)

    # All-calm observations report "Calm" rather than a noisy direction
    calm_df = pl.DataFrame(
        {"wind_speed_10m": [0.1, 0.3], "wind_direction_10m": [112.5, 180.0]}
    )
    pw_calm = compute_prevailing_wind(calm_df, n_sectors=16)
    assert pw_calm.cardinal == "Calm"
    assert pw_calm.sector_deg is None
    assert pw_calm.n_non_calm == 0


def test_compute_summary_stats_schema() -> None:
    df = _sample_weather_df()
    stats = compute_summary_stats(
        df, variables=["temperature_2m", "wind_speed_10m", "wind_direction_10m"]
    )
    assert stats.height == 3
    assert set(stats.columns) == {
        "Variable",
        "Unit",
        "Count",
        "Missing",
        "Mean",
        "Std",
        "Min",
        "P25",
        "Median",
        "P75",
        "Max",
    }
    wind_unit = stats.filter(pl.col("Variable") == "Wind speed (10m)")["Unit"][0]
    assert wind_unit == "m/s"
    # Circular mean of half 355°, half 5° is 0° (or 360°)
    dir_mean = stats.filter(pl.col("Variable") == "Wind direction (10m)")["Mean"][0]
    assert min(dir_mean, 360.0 - dir_mean) < 0.5


def test_compute_wind_rose_percentages_sum_to_100() -> None:
    df = _sample_weather_df()
    for sectors in (8, 16):
        rose = compute_wind_rose(df, n_sectors=sectors)
        assert rose["pct"].sum() == pytest.approx(100.0)
        assert rose["count"].sum() == df.height
        assert all("m/s" in label for label in rose["speed_bin"].to_list())
        # All sample observations are 355° or 5° -> 100% in N sector
        north_pct = rose.filter(pl.col("direction") == "N")["pct"].sum()
        assert north_pct == pytest.approx(100.0)


def test_format_display_df_rounds_and_formats_dates() -> None:
    formatted = format_display_df(_sample_weather_df())
    assert formatted.schema["date"] == pl.Utf8
    assert ":" in formatted["date"][0]


def test_format_grid_df_drops_constant_meta_and_uses_english_labels() -> None:
    grid = format_grid_df(_sample_weather_df())
    assert "elevacion" not in grid.columns
    assert "lat" not in grid.columns
    assert "lon" not in grid.columns
    assert "Date" in grid.columns
    assert "Temp (°C)" in grid.columns
    assert "Wind speed (m/s)" in grid.columns
    assert grid.schema["Date"] == pl.Utf8
    assert format_grid_df(pl.DataFrame()).is_empty()


def test_chart_builders_light_dark_and_empty() -> None:
    df = _sample_weather_df()
    empty = pl.DataFrame()

    for dark in (False, True):
        fig_tw = make_temp_wind_figure(df, dark_mode=dark)
        assert len(fig_tw.data) == 3
        assert fig_tw.layout.yaxis2.title.text == "Wind (m/s)"

        fig_tw_one = make_temp_wind_figure(df, variables=("temperature_2m",), dark_mode=dark)
        assert len(fig_tw_one.data) == 1

        fig_tw_wind = make_temp_wind_figure(
            df, variables=("wind_speed_10m", "wind_gusts_10m"), dark_mode=dark
        )
        assert len(fig_tw_wind.data) == 2
        assert fig_tw_wind.layout.yaxis.title.text == "Wind (m/s)"

        fig_tw_none = make_temp_wind_figure(df, variables=(), dark_mode=dark)
        assert len(fig_tw_none.layout.annotations) == 1

        fig_p = make_precipitation_figure(df, dark_mode=dark)
        assert len(fig_p.data) == 2
        assert fig_p.layout.barmode == "overlay"

        fig_pr = make_pressure_figure(df, dark_mode=dark)
        assert len(fig_pr.data) == 2
        assert len(fig_pr.layout.annotations) == 1

        fig_rose = make_wind_rose_figure(df, n_sectors=16, dark_mode=dark)
        assert len(fig_rose.data) == 6
        assert fig_rose.layout.legend.orientation == "v"
        assert fig_rose.layout.legend.x > 1.0
        assert fig_rose.layout.legend.xanchor == "left"
        assert fig_rose.layout.legend.yanchor == "middle"

        fig_sc = make_wind_scatter_figure(df, dark_mode=dark)
        assert len(fig_sc.data) == 1

        fig_dist = make_distribution_figure(df, variable="temperature_2m", dark_mode=dark)
        assert len(fig_dist.data) == 2
        # Mean and Median pill annotations anchor on opposite sides to avoid overlap.
        ann_anchors = {a.xanchor for a in fig_dist.layout.annotations}
        assert ann_anchors == {"left", "right"}

        # Empty-state safety
        assert len(make_temp_wind_figure(empty, dark_mode=dark).layout.annotations) == 1
        assert len(make_precipitation_figure(empty, dark_mode=dark).layout.annotations) == 1
        assert len(make_pressure_figure(empty, dark_mode=dark).layout.annotations) == 1
        assert len(make_wind_rose_figure(empty, dark_mode=dark).layout.annotations) == 1
        assert len(make_wind_scatter_figure(empty, dark_mode=dark).layout.annotations) == 1
        assert len(make_distribution_figure(empty, dark_mode=dark).layout.annotations) == 1
