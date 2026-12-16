"""DLR IMPC TEC and error matrices (issue #26), with synthetic files in the documented layout.

The values are invented so that orientation can be checked: TEC = 10 + row + column / 100,
where row 0 is the first matrix line.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from ionolander.ingest.impc import ImpcAdapter, ImpcFormatError, parse_impc


def impc_text(header: str, nlat: int = 71, nlon: int = 73, error: bool = False) -> str:
    rows = []
    for i in range(nlat):
        values = [(0.5 + 0.01 * j) if error else (10 + i + j / 100) for j in range(nlon)]
        if not error and i == 3:
            values[4] = -1.0  # missing value code
        rows.append(" ".join(f"{v:.2f}" for v in values))
    return header + "\n" + "\n".join(rows) + "\n"


def write_impc_pair(folder: Path, stamp: str = "2024-05-10T12:15:00Z") -> list[Path]:
    """A TEC file and its error file, as two separate files (the IMPC layout)."""
    folder.mkdir(parents=True, exist_ok=True)
    grid = "lat: 87.5 -87.5 -2.5 lon: -180 180 5"
    tec = folder / f"impc_tec_{stamp[:16].replace(':', '')}.txt"
    err = folder / f"impc_error_{stamp[:16].replace(':', '')}.txt"
    tec.write_text(impc_text(f"VTEC [TECU] {stamp} {grid}"))
    err.write_text(impc_text(f"VTEC error [TECU] {stamp} {grid}", error=True))
    return [tec, err]


def test_orientation_units_and_missing_values(tmp_path: Path) -> None:
    ds = ImpcAdapter().read(write_impc_pair(tmp_path))
    assert ds.sizes == {"time": 1, "lat": 71, "lon": 72}  # +180 seam column dropped
    assert float(ds.lat[-1]) == 87.5 and float(ds.lon[0]) == -180.0 and float(ds.lon[-1]) == 175.0
    # first matrix line is 87.5 N; its first value is -180 E
    assert float(ds["vtec"].sel(lat=87.5, lon=-180).isel(time=0)) == pytest.approx(10.0)
    assert float(ds["vtec"].sel(lat=-87.5, lon=175).isel(time=0)) == pytest.approx(10 + 70 + 0.71)
    assert np.isnan(float(ds["vtec"].sel(lat=80.0, lon=-160).isel(time=0)))  # row 3, column 4
    assert float(ds["vtec_sigma"].sel(lat=0, lon=-175).isel(time=0)) == pytest.approx(0.51)
    assert ds["vtec"].attrs["units"] == "TECU"
    assert ds.attrs["quality_flag"] == "model-filled"
    assert str(ds.time.values[0])[:19] == "2024-05-10T12:15:00"


def test_south_to_north_files_are_flipped(tmp_path: Path) -> None:
    path = tmp_path / "tec.txt"
    path.write_text(impc_text("TEC 2024-05-10 12:15 lat=-87.5,87.5,2.5 lon=-180,180,5"))
    m = parse_impc(path.read_text(), path.name)
    assert m.lat[0] == -87.5
    assert m.values[0, 0] == pytest.approx(10.0)  # first line is now the southern row


def test_grid_is_assumed_when_the_header_has_no_bounds(tmp_path: Path) -> None:
    m = parse_impc(impc_text("TECU 2024-05-10T12:15:00Z"), "x.txt")
    assert m.assumed_grid
    assert m.lat[-1] == 87.5 and m.values[-1, 0] == pytest.approx(10.0)


def test_error_only_and_malformed_files_are_rejected(tmp_path: Path) -> None:
    _, err = write_impc_pair(tmp_path)
    with pytest.raises(ImpcFormatError, match="no TEC map"):
        ImpcAdapter().read([err])
    with pytest.raises(ImpcFormatError, match="time stamp"):
        parse_impc(impc_text("TEC without time"), "x")
    with pytest.raises(ImpcFormatError, match="lengths"):
        parse_impc("TEC 2024-05-10T12:15Z\n1 2 3\n1 2\n1 2 3\n", "x")
    with pytest.raises(ImpcFormatError, match="shape"):
        parse_impc("TEC 2024-05-10T12:15Z\n1 2 3\n1 2 3\n1 2 3\n", "x")


def test_several_epochs_are_sorted(tmp_path: Path) -> None:
    files = write_impc_pair(tmp_path / "b", "2024-05-10T12:30:00Z") + write_impc_pair(
        tmp_path / "a"
    )
    ds = ImpcAdapter().read(files)
    assert [str(t)[11:16] for t in ds.time.values] == ["12:15", "12:30"]
