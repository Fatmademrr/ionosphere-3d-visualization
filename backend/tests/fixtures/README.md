# Test fixtures

Small reference files for the parser tests. Each is under 1 MB; their origin is listed here.

| File | Origin | Used by |
| --- | --- | --- |
| `IGS0OPSFIN_20241310000_01D_02H_GIM_first3maps.INX.gz` | First 3 TEC maps and first 3 RMS maps (00, 02, 04 UT) of the IGS combined final GIM for 10 May 2024 (`IGS0OPSFIN_20241310000_01D_02H_GIM.INX.gz`, downloaded from the ESA GSSC mirror `ftp://gssc.esa.int/gnss/products/ionex/2024/131/` on 2026-12-15). Header unchanged except `EPOCH OF LAST MAP` (04:00) and `# OF MAPS IN FILE` (3). IGS products are openly available; credit: International GNSS Service. | `test_ionex.py`, `test_adapter_contract.py`, `test_dataset_ionex_integration.py` |
| `tiny_synthetic.INX` | Hand-made for the tests (invented values): 3 x 5 grid north to south, header exponent -2, block exponent -1 in map 2, `9999` gaps, an RMS map only for map 1. | `test_ionex.py`, `test_gssc.py` |
| `tiny_synthetic.INX.Z` | `tiny_synthetic.INX` compressed with the macOS `compress` program (Unix compress / LZW). | `test_compression.py`, `test_ionex.py`, `test_gssc.py` |

The spot values in `test_ionex.py` for the IGS file were read from the text by column position,
independently of the parser.

Not stored here on purpose:

- **Dst** (WDC Kyoto) may not be redistributed: `test_indices.py` builds synthetic files in the
  WDC format.
- **IMPC** and **MAPGPS** files: redistribution terms are unclear, so `test_impc.py` and
  `test_madrigal.py` write synthetic files in the documented layouts.
