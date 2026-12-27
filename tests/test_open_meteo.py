from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from open_meteo import (
    ARCHIVE_URL,
    HOURLY_VARIABLES,
    build_filename,
    build_parquet_filename,
    download_weather_data,
    download_weather_parquet,
    fetch_hourly_weather,
)
from open_meteo import cli


class _FakeVariable:
    def __init__(self, values: np.ndarray) -> None:
        self._values = values

    def ValuesAsNumpy(self) -> np.ndarray:
        return self._values


class _FakeHourly:
    def __init__(
        self,
        start_ts: int,
        end_ts: int,
        interval: int,
        series: list[np.ndarray],
    ) -> None:
        self._start_ts = start_ts
        self._end_ts = end_ts
        self._interval = interval
        self._series = series

    def Time(self) -> int:
        return self._start_ts

    def TimeEnd(self) -> int:
        return self._end_ts

    def Interval(self) -> int:
        return self._interval

    def Variables(self, index: int) -> _FakeVariable | None:
        if 0 <= index < len(self._series):
            return _FakeVariable(self._series[index])
        return None


class _FakeResponse:
    def __init__(
        self,
        latitude: float,
        longitude: float,
        elevation: float,
        tz: bytes,
        tz_abbrev: bytes,
        utc_offset: int,
        hourly: _FakeHourly | None,
    ) -> None:
        self._latitude = latitude
        self._longitude = longitude
        self._elevation = elevation
        self._tz = tz
        self._tz_abbrev = tz_abbrev
        self._utc_offset = utc_offset
        self._hourly = hourly

    def Latitude(self) -> float:
        return self._latitude

    def Longitude(self) -> float:
        return self._longitude

    def Elevation(self) -> float:
        return self._elevation

    def Timezone(self) -> bytes:
        return self._tz

    def TimezoneAbbreviation(self) -> bytes:
        return self._tz_abbrev

    def UtcOffsetSeconds(self) -> int:
        return self._utc_offset

    def Hourly(self) -> _FakeHourly | None:
        return self._hourly


class _FakeClient:
    def __init__(self, responses: list[_FakeResponse]) -> None:
        self._responses = responses
        self.last_url: str | None = None
        self.last_params: dict | None = None

    def weather_api(self, url: str, params: dict) -> list[_FakeResponse]:
        self.last_url = url
        self.last_params = params
        return self._responses


def _make_sample_client(start_dt: datetime, end_dt: datetime) -> _FakeClient:
    n_hours = int((end_dt - start_dt).total_seconds() // 3600)
    series = [
        np.full(n_hours, float(idx), dtype=np.float32)
        for idx in range(len(HOURLY_VARIABLES))
    ]
    hourly = _FakeHourly(
        start_ts=int(start_dt.timestamp()),
        end_ts=int(end_dt.timestamp()),
        interval=3600,
        series=series,
    )
    response = _FakeResponse(
        latitude=43.5336,
        longitude=-5.7257,
        elevation=12.0,
        tz=b"Europe/Madrid",
        tz_abbrev=b"CEST",
        utc_offset=7200,
        hourly=hourly,
    )
    return _FakeClient([response])


def test_build_filename_defaults_to_csv_and_supports_parquet() -> None:
    csv_name = build_filename(
        43.53357345266962,
        -5.725664284145747,
        "2026-10-01",
        date(2026, 10, 31),
    )
    assert csv_name == "weather_lat_43.5336_lon_-5.7257_2026-10-01_to_2026-10-31.csv"

    parquet_name = build_parquet_filename(
        43.53357345266962,
        -5.725664284145747,
        "2026-10-01",
        date(2026, 10, 31),
    )
    assert parquet_name == "weather_lat_43.5336_lon_-5.7257_2026-10-01_to_2026-10-31.parquet"


def test_fetch_hourly_weather_preserves_order_and_dst() -> None:
    start_dt = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc)
    end_dt = datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc)
    client = _make_sample_client(start_dt, end_dt)

    df, meta = fetch_hourly_weather(
        43.53357345266962,
        -5.725664284145747,
        "2026-10-01",
        "2026-10-31",
        client=client,  # type: ignore[arg-type]
    )

    assert client.last_url == ARCHIVE_URL
    assert client.last_params == {
        "latitude": 43.53357345266962,
        "longitude": -5.725664284145747,
        "start_date": "2026-10-01",
        "end_date": "2026-10-31",
        "hourly": list(HOURLY_VARIABLES),
        "timezone": "auto",
    }
    assert df.columns == ["date", "lon", "lat", "elevacion", *HOURLY_VARIABLES]
    assert df.height == 31 * 24
    assert df.schema["date"] == pl.Datetime(time_unit="us", time_zone="Europe/Madrid")
    for idx, var_name in enumerate(HOURLY_VARIABLES):
        assert df[var_name][0] == pytest.approx(float(idx))
    assert df["lon"].to_list() == pytest.approx([-5.7257] * df.height)
    assert df["lat"].to_list() == pytest.approx([43.5336] * df.height)
    assert df["elevacion"].to_list() == pytest.approx([12.0] * df.height)

    assert meta.timezone == "Europe/Madrid"
    assert meta.timezone_abbreviation == "CEST"
    assert meta.utc_offset_seconds == 7200
    assert meta.elevation == pytest.approx(12.0)


def test_download_weather_data_defaults_to_csv(tmp_path: Path) -> None:
    start_dt = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc)
    end_dt = datetime(2026, 10, 2, 0, 0, tzinfo=timezone.utc)
    client = _make_sample_client(start_dt, end_dt)
    output_dir = tmp_path / "data"

    result = download_weather_data(
        43.53357345266962,
        -5.725664284145747,
        "2026-10-01",
        "2026-10-01",
        output_dir=output_dir,
        client=client,  # type: ignore[arg-type]
    )

    assert result.file_path.exists()
    assert result.file_path.parent == output_dir
    assert (
        result.file_path.name
        == "weather_lat_43.5336_lon_-5.7257_2026-10-01_to_2026-10-01.csv"
    )
    loaded = pl.read_csv(result.file_path)
    assert loaded.columns == result.data.columns
    assert loaded.height == result.data.height


def test_download_weather_parquet_writes_readable_file(tmp_path: Path) -> None:
    start_dt = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc)
    end_dt = datetime(2026, 10, 2, 0, 0, tzinfo=timezone.utc)
    client = _make_sample_client(start_dt, end_dt)
    output_dir = tmp_path / "data"

    result = download_weather_parquet(
        43.53357345266962,
        -5.725664284145747,
        "2026-10-01",
        "2026-10-01",
        output_dir=output_dir,
        client=client,  # type: ignore[arg-type]
    )

    assert result.file_path.exists()
    assert result.file_path.parent == output_dir
    assert (
        result.file_path.name
        == "weather_lat_43.5336_lon_-5.7257_2026-10-01_to_2026-10-01.parquet"
    )
    loaded = pl.read_parquet(result.file_path)
    assert loaded.equals(result.data)


@pytest.mark.parametrize(
    ("lat", "lon", "start", "end"),
    [
        (95.0, 0.0, "2026-10-01", "2026-10-02"),
        (0.0, -185.0, "2026-10-01", "2026-10-02"),
        (43.5, -5.7, "2026-10-10", "2026-10-01"),
    ],
)
def test_validation_errors(lat: float, lon: float, start: str, end: str) -> None:
    with pytest.raises(ValueError):
        build_parquet_filename(lat, lon, start, end)
    with pytest.raises(ValueError):
        fetch_hourly_weather(lat, lon, start, end)


def test_empty_variables_raises() -> None:
    with pytest.raises(ValueError):
        fetch_hourly_weather(43.5, -5.7, "2026-10-01", "2026-10-02", variables=())


def test_invalid_file_format_raises(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        build_filename(43.5, -5.7, "2026-10-01", "2026-10-02", file_format="json")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        download_weather_data(
            43.5,
            -5.7,
            "2026-10-01",
            "2026-10-02",
            output_dir=tmp_path,
            file_format="json",  # type: ignore[arg-type]
        )


def test_cli_downloads_csv_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    start_dt = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc)
    end_dt = datetime(2026, 10, 2, 0, 0, tzinfo=timezone.utc)
    fake_client = _make_sample_client(start_dt, end_dt)
    monkeypatch.setattr(cli, "build_client", lambda cache_path=".cache": fake_client)

    exit_code = cli.main(
        [
            "--lat",
            "43.5336",
            "--lon",
            "-5.7257",
            "--start",
            "2026-10-01",
            "--end",
            "2026-10-01",
            "--output-dir",
            str(tmp_path / "data"),
        ]
    )

    assert exit_code == 0
    expected_file = (
        tmp_path / "data" / "weather_lat_43.5336_lon_-5.7257_2026-10-01_to_2026-10-01.csv"
    )
    assert expected_file.exists()
    out = capsys.readouterr().out
    assert str(expected_file) in out
    assert "Rows: 24, Columns: 18" in out


def test_cli_supports_parquet_and_invalid_coords(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    start_dt = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc)
    end_dt = datetime(2026, 10, 2, 0, 0, tzinfo=timezone.utc)
    fake_client = _make_sample_client(start_dt, end_dt)
    monkeypatch.setattr(cli, "build_client", lambda cache_path=".cache": fake_client)

    exit_code = cli.main(
        [
            "--lat",
            "43.5336",
            "--lon",
            "-5.7257",
            "--start",
            "2026-10-01",
            "--end",
            "2026-10-01",
            "--format",
            "parquet",
            "--output-dir",
            str(tmp_path / "data"),
        ]
    )

    assert exit_code == 0
    expected_file = (
        tmp_path
        / "data"
        / "weather_lat_43.5336_lon_-5.7257_2026-10-01_to_2026-10-01.parquet"
    )
    assert expected_file.exists()

    with pytest.raises(SystemExit) as exc_info:
        cli.main(
            [
                "--lat",
                "95",
                "--lon",
                "-5.7257",
                "--start",
                "2026-10-01",
                "--end",
                "2026-10-01",
            ]
        )
    assert exc_info.value.code == 2
