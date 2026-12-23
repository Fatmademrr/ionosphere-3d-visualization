"""IONEX parser and GIM adapter (issues #23 and #24).

Two fixtures (see tests/fixtures/README.md):

- ``tiny_synthetic.INX``: hand-made, 3 x 5 grid, header exponent -2, a block exponent -1 in map 2,
  9999 values, an RMS map only for map 1. Every value is known exactly.
- ``IGS0OPSFIN_..._first3maps.INX.gz``: the first three TEC and RMS maps of the real IGS final GIM
  of 10 May 2024. The spot values below were read from the text by column position, not with the
  parser.
"""

from __future__ import annotations

import gzip
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from ionolander.ingest.ionex import (
    IonexAdapter,
    IonexError,
    parse_ionex,
    product_of,
    read_ionex,
    sampling_minutes,
    to_unified_arrays,
)

FIXTURES = Path(__file__).parent / "fixtures"
TINY = FIXTURES / "tiny_synthetic.INX"
IGS = FIXTURES / "IGS0OPSFIN_20241310000_01D_02H_GIM_first3maps.INX.gz"


def tiny_text() -> str:
    return TINY.read_text()


# -- header and values ---------------------------------------------------------------------------


def test_tiny_header() -> None:
    h = read_ionex(TINY).header
    assert h.version == 1.0
    assert h.exponent == -2
    assert h.lat == (10.0, -10.0, -10.0)
    assert h.lon == (-180.0, 180.0, 90.0)
    assert h.hgt == (450.0, 450.0, 0.0)
    assert h.base_radius_km == 6371.0
    assert h.mapping_function == "COSZ"
    assert h.n_maps == 2 and h.interval_s == 3600
    assert h.run_datetime is not None and h.run_datetime.year == 2026


def test_tiny_values_exponents_and_missing_values() -> None:
    m = read_ionex(TINY)
    assert m.tec.shape == (2, 3, 5)
    np.testing.assert_array_equal(m.lat, [10.0, 0.0, -10.0])  # file order: north to south
    np.testing.assert_array_equal(m.lon, [-180.0, -90.0, 0.0, 90.0, 180.0])
    # map 1 uses the header exponent (-2): 1000 -> 10.00 TECU
    np.testing.assert_allclose(m.tec[0, 0], [10.0, 11.0, 12.0, 13.0, 10.0])
    assert np.isnan(m.tec[0, 1, 1])  # 9999 -> NaN
    # map 2 overrides the exponent with -1: 100 -> 10.0 TECU
    np.testing.assert_allclose(m.tec[1, 2], [30.0, 31.0, 32.0, 33.0, 30.0])
    assert m.rms is not None
    np.testing.assert_allclose(m.rms[0, 2], 2.5)
    assert np.isnan(m.rms[0, 1, 1])
    assert np.isnan(m.rms[1]).all()  # map 2 has no RMS map
    assert str(m.epochs[1]) == "2015-03-17T01:00:00"


def test_unified_orientation_drops_the_seam_and_sorts_latitude() -> None:
    lat, lon, tec, rms = to_unified_arrays(read_ionex(TINY))
    np.testing.assert_array_equal(lat, [-10.0, 0.0, 10.0])
    np.testing.assert_array_equal(lon, [-180.0, -90.0, 0.0, 90.0])
    np.testing.assert_allclose(tec[0, 0], [30.0, 31.0, 32.0, 33.0])  # southern row first now
    np.testing.assert_allclose(tec[0, 2], [10.0, 11.0, 12.0, 13.0])
    assert rms is not None and rms.shape == tec.shape


def test_real_igs_file_shapes_and_spot_values() -> None:
    m = read_ionex(IGS)
    assert m.tec.shape == (3, 71, 73)
    assert m.rms is not None and m.rms.shape == (3, 71, 73)
    assert [str(t) for t in m.epochs] == [
        "2024-05-10T00:00:00",
        "2024-05-10T02:00:00",
        "2024-05-10T04:00:00",
    ]
    lat, lon = list(m.lat), list(m.lon)
    # raw integers read from the file by column position, times 10**-1
    assert m.tec[0, lat.index(87.5), lon.index(-180.0)] == pytest.approx(26.1)
    assert m.tec[1, lat.index(0.0), lon.index(0.0)] == pytest.approx(17.6)
    assert m.tec[2, lat.index(-87.5), lon.index(180.0)] == pytest.approx(23.8)
    assert m.tec[2, lat.index(2.5), lon.index(70.0)] == pytest.approx(54.1)
    assert m.rms[1, lat.index(40.0), lon.index(35.0)] == pytest.approx(1.0)
    assert not np.isnan(m.tec).any()


def test_igs_adapter_dataset(tmp_path: Path) -> None:
    ds = IonexAdapter("igs").read([IGS])
    assert ds.sizes == {"time": 3, "lat": 71, "lon": 72}
    assert ds["vtec"].attrs["units"] == "TECU"
    assert ds["vtec_sigma"].attrs["units"] == "TECU"
    assert ds["lat"].attrs["units"] == "degrees_north"
    assert float(ds.lat[0]) == -87.5 and float(ds.lon[-1]) == 175.0
    assert float(ds["vtec"].sel(lat=87.5, lon=-180.0).isel(time=0)) == pytest.approx(26.1)
    assert ds.attrs["source"] == "igs-gim"
    assert ds.attrs["product"] == "final" and ds.attrs["quality_flag"] == "final"
    assert ds.attrs["shell_height_km"] == 450.0
    # processed on 28 May 2024 16:26 UT for 10 May: 17 days and 16.4 hours after the day ended
    assert ds.attrs["publication_delay_hours"] == pytest.approx(17 * 24 + 16.43, abs=0.01)
    assert "cmpcmb" in ds.attrs["version"]


def shift_epochs(text: str, hours: int) -> str:
    """Move every epoch record of an IONEX text by ``hours`` (same day)."""
    out = []
    for line in text.splitlines():
        if line[60:].strip() in ("EPOCH OF FIRST MAP", "EPOCH OF LAST MAP", "EPOCH OF CURRENT MAP"):
            parts = line[:60].split()
            parts[3] = str(int(parts[3]) + hours)
            line = "".join(f"{int(v):6d}" for v in parts).ljust(60) + line[60:]
        out.append(line)
    return "\n".join(out) + "\n"


def test_consecutive_files_share_one_epoch_and_the_later_file_wins(tmp_path: Path) -> None:
    later = (
        tmp_path / "later.INX"
    )  # 01:00 and 02:00; its 01:00 map repeats the first file's last map
    later.write_text(shift_epochs(tiny_text(), 1))

    ds = IonexAdapter("igs").read([TINY, later])

    assert [str(t)[:19] for t in ds.time.values] == [
        "2015-03-17T00:00:00",
        "2015-03-17T01:00:00",
        "2015-03-17T02:00:00",
    ]
    # at (0N, 90W) the first file's 01:00 map has 21.0 but the later file's 01:00 map has the
    # 9999 gap: NaN proves the later file won; its 02:00 map has 21.0 again
    cell = ds["vtec"].sel(lat=0, lon=-90)
    assert np.isnan(cell.isel(time=0))
    assert np.isnan(cell.isel(time=1))
    assert float(cell.isel(time=2)) == pytest.approx(21.0)


# -- malformed input ----------------------------------------------------------------------------------


def test_truncated_file_is_rejected() -> None:
    text = tiny_text()
    cut = text[: text.index("START OF RMS MAP") - 200]
    with pytest.raises(IonexError, match=r"truncated|not closed|ends inside"):
        parse_ionex(cut)
    with pytest.raises(IonexError, match="END OF HEADER"):
        parse_ionex(text[:500])


def test_missing_maps_are_detected() -> None:
    text = tiny_text().replace(
        "     2                                                      # OF MAPS",
        "     3                                                      # OF MAPS",
    )
    with pytest.raises(IonexError, match="announces 3 maps"):
        parse_ionex(text)


def test_bad_exponent_record_is_rejected() -> None:
    text = tiny_text().replace(
        "    -2                                                      EXPONENT",
        "    xx                                                      EXPONENT",
    )
    with pytest.raises(IonexError, match="EXPONENT"):
        parse_ionex(text)


def test_wrong_exponent_shows_up_in_validation(tmp_path: Path) -> None:
    from ionolander.ingest.dataset import validate

    text = tiny_text().replace(
        "    -2                                                      EXPONENT",
        "     1                                                      EXPONENT",
    )
    assert parse_ionex(text).tec[0, 0, 0] == pytest.approx(10000.0)  # 1000 * 10**1
    wrong = tmp_path / "wrong.INX"
    wrong.write_text(text)
    problems = validate(IonexAdapter("igs").read([wrong]))
    assert any("plausible range" in p for p in problems)


def test_short_rows_and_off_grid_latitudes_are_rejected() -> None:
    text = tiny_text().replace(" 1000 1100 1200 1300 1000", " 1000 1100 1200 1300", 1)
    with pytest.raises(IonexError, match="values"):
        parse_ionex(text)
    text = tiny_text().replace(
        "     0.0-180.0 180.0  90.0 450.0", "     5.0-180.0 180.0  90.0 450.0", 1
    )
    with pytest.raises(IonexError, match="latitude"):
        parse_ionex(text)


def test_three_dimensional_maps_are_not_supported() -> None:
    text = tiny_text().replace(
        "     2                                                      MAP DIMENSION",
        "     3                                                      MAP DIMENSION",
    )
    with pytest.raises(IonexError, match="2D"):
        parse_ionex(text)


def test_gzip_and_compress_variants_parse_identically(tmp_path: Path) -> None:
    gz = tmp_path / "tiny.INX.gz"
    gz.write_bytes(gzip.compress(TINY.read_bytes()))
    a, b, c = read_ionex(TINY), read_ionex(gz), read_ionex(FIXTURES / "tiny_synthetic.INX.Z")
    np.testing.assert_array_equal(a.tec, b.tec)
    np.testing.assert_array_equal(a.tec, c.tec)


# -- file names ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "product", "minutes"),
    [
        ("IGS0OPSFIN_20241310000_01D_02H_GIM.INX.gz", "final", 120),
        ("UPC0OPSRAP_20241310000_01D_15M_GIM.INX.gz", "rapid", 15),
        ("igsg0760.15i.Z", "final", None),
        ("uqrg0760.15i.Z", "rapid", None),
        ("notes.txt", None, None),
    ],
)
def test_file_names(name: str, product: str | None, minutes: float | None) -> None:
    assert product_of(name) == product
    assert sampling_minutes(name) == minutes


def test_unknown_centre_is_rejected() -> None:
    with pytest.raises(ValueError, match="analysis centre"):
        IonexAdapter("xyz")


def test_adapter_lists_igs_epochs() -> None:
    assert len(IonexAdapter("igs").available_epochs(date(2024, 5, 10))) == 12
