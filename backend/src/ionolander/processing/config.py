"""Settings shared by the processing steps: data folders, quality flags and per-product defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ENV_DATA_DIR = "IONOLANDER_DATA_DIR"

# -- quality flag bits of the harmonised and merged maps ------------------------------------------
FLAG_FULL = 1  # the value used the full interpolation weight / cell area
FLAG_PARTIAL = 2  # part of the weight or area was missing (gaps in the source)
FLAG_POLE_FILLED = 4  # polar cap beyond the source coverage, blended towards the ring mean
FLAG_MODEL_FILLED = 8  # no product had data: the background model fills the cell
FLAG_TIME_INTERPOLATED = 16  # value interpolated in time between two source epochs

FLAG_NAMES = {
    FLAG_FULL: "full",
    FLAG_PARTIAL: "partial",
    FLAG_POLE_FILLED: "pole-filled",
    FLAG_MODEL_FILLED: "model-filled",
    FLAG_TIME_INTERPOLATED: "time-interpolated",
}


def data_dir() -> Path:
    """Root of all data: ``$IONOLANDER_DATA_DIR`` or ``./data``."""
    return Path(os.environ.get(ENV_DATA_DIR, "data"))


def raw_dir() -> Path:
    return data_dir() / "raw"


def processed_dir() -> Path:
    return data_dir() / "processed"


def products_dir() -> Path:
    return data_dir() / "products"


def catalogue_file() -> Path:
    return data_dir() / "catalogue.sqlite"


@dataclass(frozen=True)
class ProductSettings:
    """How a product enters the Eq. 5 merge.

    ``sigma_r``: representativeness error in TECU (the product's resolution versus the grid, and
    known systematic limits); ``default_sigma``: used where the product gives no uncertainty;
    ``priority``: lower is preferred as the bias reference.
    """

    sigma_r: float = 1.0
    default_sigma: float = 3.0
    priority: int = 50
    label: str = ""


PRODUCT_SETTINGS: dict[str, ProductSettings] = {
    "igs-gim": ProductSettings(0.5, 3.0, 0, "IGS combined GIM"),
    "cod-gim": ProductSettings(1.0, 3.0, 10, "CODE GIM"),
    "jpl-gim": ProductSettings(1.5, 3.5, 20, "JPL GIM"),
    "esa-gim": ProductSettings(1.5, 3.5, 20, "ESA GIM"),
    "upc-gim": ProductSettings(1.0, 3.0, 15, "UPC GIM"),
    "emr-gim": ProductSettings(1.5, 3.5, 25, "NRCan GIM"),
    "cas-gim": ProductSettings(1.0, 3.0, 15, "CAS GIM"),
    "madrigal-mapgps": ProductSettings(1.0, 2.0, 30, "MIT MAPGPS"),
    "dlr-impc": ProductSettings(1.5, 4.0, 40, "DLR IMPC"),
    "synthetic-gim": ProductSettings(0.5, 3.0, 5, "Synthetic GIM (demo)"),
    "synthetic-dense": ProductSettings(1.0, 2.0, 35, "Synthetic dense network (demo)"),
}


def product_settings(source: str) -> ProductSettings:
    return PRODUCT_SETTINGS.get(source, ProductSettings(label=source))
