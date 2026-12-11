"""Activates once issue D4 (IONEX parser) lands: the IGS GIM must pass the same validation as MAPGPS.

TODO(D4): adjust the import/class name to the real adapter and drop a small real IONEX file into
tests/fixtures/ (e.g. one day of an IGS final GIM, gzip, ~100 kB).
"""

from pathlib import Path

import pytest

from ionolander.ingest.dataset import validate_or_raise

FIXTURES = Path(__file__).parent / "fixtures"


def test_ionex_adapter_output_is_valid():
    module = pytest.importorskip("ionolander.ingest.ionex", reason="D4 not merged yet")
    files = sorted(FIXTURES.glob("*.INX*")) + sorted(FIXTURES.glob("*.*i"))
    if not files:
        pytest.skip("no IONEX fixture in tests/fixtures yet")
    validate_or_raise(module.IonexAdapter().read(files[:1]))
