"""Shared pytest setup: ``src/`` on the path, and network tests off unless asked for."""

import os
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Skip ``@pytest.mark.network`` tests unless ``IONOLANDER_NETWORK_TESTS=1`` (issue #18)."""
    if os.environ.get("IONOLANDER_NETWORK_TESTS") == "1":
        return
    skip = pytest.mark.skip(reason="network test: set IONOLANDER_NETWORK_TESTS=1 to run")
    for item in items:
        if "network" in item.keywords:
            item.add_marker(skip)
