"""Merge harmonised products into one VTEC field with uncertainty (proposal Eq. 5).

    V_f = sum_i w_i (V_i - b_i) / sum_i w_i,   w_i = 1 / (sigma_i^2 + sigma_r,i^2),
    sigma_f = (sum_i w_i)^(-1/2)

``sigma_i`` is the product's own uncertainty (RMS map, error map; ``default_sigma`` where it has
none), ``sigma_r,i`` its representativeness error and ``b_i`` its bias. Biases are estimated
against the reference product (the available product with the lowest ``priority`` in
:data:`~ionolander.processing.config.PRODUCT_SETTINGS`) as the median difference over all cells
and epochs where both have data, so the reference keeps b = 0. The weighted sum runs on the GPU.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ionolander.compute import ops
from ionolander.processing.config import FLAG_MODEL_FILLED, product_settings
from ionolander.processing.harmonize import Harmonized


@dataclass
class MergeResult:
    vtec: np.ndarray  # (time, lat, lon) float32 V_f, NaN where no product has data
    sigma: np.ndarray  # sigma_f
    count: np.ndarray  # uint8 number of contributing products
    mask: np.ndarray  # uint8 bit i set when product i contributed
    flag: np.ndarray  # uint8 OR of the contributing products' flags
    sources: list[str]
    reference: str
    bias: dict[str, float] = field(default_factory=dict)
    sigma_r: dict[str, float] = field(default_factory=dict)
    overlap: dict[str, int] = field(default_factory=dict)  # cells used for each bias estimate


def estimate_bias(
    product: np.ndarray, reference: np.ndarray, min_cells: int = 50
) -> tuple[float, int]:
    """Median of (product - reference) over cells where both are valid (0 if too few)."""
    both = np.isfinite(product) & np.isfinite(reference)
    n = int(both.sum())
    if n < min_cells:
        return 0.0, n
    return float(np.median(product[both].astype(np.float64) - reference[both])), n


def merge(products: list[Harmonized], *, estimate_biases: bool = True) -> MergeResult:
    if not products:
        raise ValueError("nothing to merge")
    shape = products[0].vtec.shape
    for p in products:
        if p.vtec.shape != shape or not np.array_equal(p.times, products[0].times):
            raise ValueError(
                f"{p.source} is not on the same grid and times as {products[0].source}"
            )
    if len(products) > 255:
        raise ValueError("at most 255 products can be merged")
    order = sorted(
        range(len(products)), key=lambda i: product_settings(products[i].source).priority
    )
    reference = products[order[0]]

    bias, overlap, sigma_r, sigmas = {}, {}, {}, []
    for p in products:
        settings = product_settings(p.source)
        b, n = (
            (0.0, 0)
            if (p is reference or not estimate_biases)
            else estimate_bias(p.vtec, reference.vtec)
        )
        bias[p.source], overlap[p.source], sigma_r[p.source] = round(b, 3), n, settings.sigma_r
        s = np.where(np.isfinite(p.sigma), p.sigma, settings.default_sigma).astype(np.float32)
        sigmas.append(np.where(np.isfinite(p.vtec), s, np.nan))

    merged = ops.merge_ivw(
        np.stack([p.vtec for p in products]),
        np.stack(sigmas),
        sigma_r=[sigma_r[p.source] for p in products],
        bias=[bias[p.source] for p in products],
    )
    flag = np.zeros(shape, np.uint8)
    for i, p in enumerate(products):
        used = (merged.mask >> min(i, 7)) & 1 if i < 8 else np.isfinite(p.vtec)
        flag |= np.where(used.astype(bool), p.flag, 0).astype(np.uint8)
    flag &= np.uint8(0xFF ^ FLAG_MODEL_FILLED)
    return MergeResult(
        vtec=merged.value.astype(np.float32),
        sigma=merged.sigma.astype(np.float32),
        count=merged.count,
        mask=merged.mask,
        flag=flag,
        sources=[p.source for p in products],
        reference=reference.source,
        bias=bias,
        sigma_r=sigma_r,
        overlap=overlap,
    )
