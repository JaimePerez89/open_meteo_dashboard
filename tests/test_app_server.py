"""In-memory Shiny server tests for app.py using test_server()."""

from __future__ import annotations

import time
from pathlib import Path

from shiny.testserver import test_server

APP_PATH = Path(__file__).resolve().parent.parent / "app.py"


def _wait_for_initial_load(ts, timeout_secs: float = 5.0) -> None:
    deadline = time.monotonic() + timeout_secs
    while time.monotonic() < deadline:
        ts.flush()
        if ts.get_output("kpi_temp").status == "ok":
            return
        time.sleep(0.05)


def test_app_loads_and_renders_all_outputs() -> None:
    with test_server(APP_PATH, timeout_secs=10.0) as ts:
        ts.set_inputs(
            granularity="hourly",
            ts_variables=["temperature_2m", "wind_speed_10m", "wind_gusts_10m"],
            rose_metric="wind_speed_10m",
            rose_sectors="16",
            dist_variable="temperature_2m",
        )
        _wait_for_initial_load(ts)
        ts.flush()

        assert ts.is_ok
        assert "°C" in ts.get_output("kpi_temp").value
        assert "mm" in ts.get_output("kpi_precip").value
        assert "m/s" in ts.get_output("kpi_wind").value
        assert "m/s" in ts.get_output("kpi_wind_ctx").value
        assert "hPa" in ts.get_output("kpi_pressure").value
        assert "m/s" in ts.get_output("wind_kpi_mean").value
        assert "m/s" in ts.get_output("wind_kpi_gust").value
        assert ts.get_output("wind_kpi_dir").status == "ok"
        assert "%" in ts.get_output("wind_kpi_calm").value
        assert "hourly, 720 rows" in ts.get_output("data_header").value

        for output_id in (
            "temp_wind_plot",
            "precipitation_plot",
            "pressure_plot",
            "wind_rose_plot",
            "wind_scatter_plot",
            "distribution_plot",
            "stats_table",
            "data_table",
            "location_summary",
        ):
            assert ts.get_output(output_id).status == "ok", f"{output_id} failed"

        ts.set_inputs(granularity="daily")
        # shiny.testserver can deliver reactive calc -> text updates one cycle after
        # DataGrid/shinywidgets outputs invalidate on the same flush.
        if "daily," not in ts.get_output("data_header").value:
            ts.set_inputs(granularity="daily")
        assert "daily," in ts.get_output("data_header").value
        assert ts.get_output("temp_wind_plot").status == "ok"
        assert ts.get_output("precipitation_plot").status == "ok"
        assert ts.get_output("pressure_plot").status == "ok"


def test_app_handles_variable_toggles_and_wind_rose_options() -> None:
    with test_server(APP_PATH, timeout_secs=10.0) as ts:
        ts.set_inputs(granularity="hourly")
        _wait_for_initial_load(ts)

        ts.set_inputs(
            ts_variables=[],
            rose_metric="wind_gusts_10m",
            rose_sectors="8",
            dist_variable="pressure_msl",
        )
        ts.flush()
        assert ts.is_ok
        assert ts.get_output("temp_wind_plot").status == "ok"
        assert ts.get_output("wind_rose_plot").status == "ok"
        assert ts.get_output("distribution_plot").status == "ok"
