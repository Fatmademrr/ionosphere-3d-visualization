# Data-source inventory (issue B3)

Status: **draft prepared 2026-11-29 from provider web pages; partly field-checked on 2026-12-15** (IGS and analysis-centre
GIMs from the ESA GSSC mirror, GFZ Kp/ap/F10.7, Kyoto Dst; see the sample download log). CDDIS, MAPGPS and IMPC are still
unchecked. Everything marked *verify* must be confirmed by downloading a sample file or asking the provider before
adapters rely on it. Owner of open items: AB (assignee of B3) unless reassigned. Page links are in the last section.

## Inventory

| Source | Product / format | Grid and cadence | Coverage | Publication delay | Access | Licence, attribution, redistribution | Class |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **IGS GIM** (NASA CDDIS) | Combined global VTEC maps, IONEX, `IGS0OPS{FIN,RAP}_<YYYY><DDD>0000_01D_02H_GIM.INX.gz` (also rapid and 1-2 day predicted) | 2.5 deg lat x 5 deg lon, 2 h, one file per day | Global, 1998 to present | Rapid: *verify* (about a day); final: *verify* (days to about two weeks) | HTTPS archive `cddis.nasa.gov/archive/gnss/products/ionex/`; free NASA Earthdata Login (see `docs/ingestion.md`); rate limit not published | Open data under IGS/CDDIS policy; acknowledge IGS Ionosphere WG and CDDIS. Redistribution of derived data: *verify IGS data policy* | Core |
| **MIT Haystack MAPGPS** (Madrigal, instrument 8000) | Binned vertical TEC with error estimate, HDF5 (`gps*` files); slant `los*` files are far larger and not used | 1 x 1 deg, 5 min (3 x 3 deg global maps every 20 min also exist) | Global, 2000 to present; bins without data are empty | "A few days behind real time" per Haystack; exact figure *verify* | Madrigal web or `madrigalWeb`; no account, but name, e-mail and affiliation are logged | Acknowledgement text mandatory in publications and the Haystack GPS PI must be contacted before submission; redistribution not stated: **ask** | Core |
| **DLR IMPC** | Global TEC maps (near real time, forecast, and the SWACI long-term archive), ASCII (one header line plus matrix) and PNG; JSON announced | 2.5 x 5 deg, 15 min published (5 min on request) | Global (Europe maps 2 x 2 deg) | NRT latency below 5 min | Website; historical (archive) access path *verify*; some archived products by e-mail request to impc-uhd[at]dlr.de | Free for scientific use; acknowledge IMPC/DLR Neustrelitz; offer co-authorship for substantial use; commercial use needs written permission; redistribution: **ask** | Core |
| **Kp** (GFZ Potsdam) | Nowcast and definitive Kp, ap, Ap with F10.7 in one text file (`Kp_ap_Ap_SN_F107_nowcast.txt`) | 3 h | 1932 to present | Nowcast near real time; definitive monthly | Open HTTP/FTP download | CC BY 4.0 (acknowledge GFZ, cite Matzka et al. 2021); sunspot numbers in the file are CC BY-NC 4.0 (WDC-SILSO), so drop that column when redistributing | Core |
| **Dst** (WDC Kyoto) | Real-time (quicklook), provisional and final hourly Dst | 1 h | 1957 to present; final and provisional cover different year ranges (*verify* current ranges; final notes data gaps in 2017, 2018, 2020) | Real-time hourly; provisional and final later | Open download pages | **Non-commercial only**; acknowledge observatories and WDC Kyoto, cite DOI 10.17593/14515-74000; redistribution "in general not allowed"; contact WDC before using real-time data in publications | Core, with restriction |
| **F10.7** (NRCan / DRAO Penticton) | Daily observed and adjusted flux (also inside the GFZ file above) | Daily | 1947 to present | Daily | NRCan Space Weather site; the GFZ file is simplest | Terms of the NRCan site *verify*; the GFZ file is CC BY 4.0 | Core |
| **IRI-2020 / IRI-2026** | Empirical profile model, Fortran (CCMC runs-on-request and an open-source Python wrapper) | Computed on demand | Global, 60-2000 km | n/a | irimodel.org source; needs F10.7, sunspot, IG and ap index files | Package contains a LICENSE file: *read it* before bundling | Core (background profile) |
| **IRI-Plas / Chapman layer** | IRI-Plas via IONOLAB; Chapman is an analytic formula | On demand | Global | n/a | IRI-Plas source location *verify*; Chapman needs nothing | Chapman: none. IRI-Plas: *verify* | Chapman core fallback, IRI-Plas optional |
| GUARDIAN (NASA JPL) | Near-real-time TEC series, Pacific rim | Series | Regional | NRT | Web | *verify* | Future |
| US-TEC / GloTEC / D-RAP (NOAA SWPC) | Operational TEC maps, HF absorption | Minutes | US / global | NRT | NOAA | NOAA open data, D-RAP archive ends 2023 per NCEI | Future |
| IONOLAB products (TEC, MAP, CIT, RAY) | See study notes | Varies | Regional | Varies | Team-internal contacts | Same research group as the supervisor | Optional (comparison) |
| In-situ density (ISS FPMU, OSIRIS-3U) | Along-orbit Ne | Seconds | Orbit track | Varies | *verify* | *verify* | Future (validation, S10) |

Class reasons: GIM, MAPGPS and IMPC are the three independent VTEC products the merge in S4 needs; Kp, Dst and F10.7
select events and drive IRI; IRI or Chapman supplies the vertical shape. The others are out of the first scope (see
the proposal's core versus future split).

## Unclear items (each needs an owner)

| # | Item | Owner | Next step |
| --- | --- | --- | --- |
| 1 | IGS/CDDIS: exact rapid and final latency, redistribution terms | AB | Read the IGS data policy and the Ionosphere WG page; compare file timestamps (`http_last_modified` in the raw manifest) on real downloads |
| 2 | MAPGPS: real publication delay and redistribution of derived data | AB | E-mail the Haystack GPS PI (address in the acknowledgement text on Madrigal); record the answer here |
| 3 | IMPC: path to historical (2015, 2024) global maps and redistribution | AB | Ask impc-uhd[at]dlr.de; if unavailable, IMPC stays optional and IGS plus MAPGPS remain the two core products |
| 4 | Dst non-commercial and no-redistribution terms vs a public web viewer | AB | Decide whether to show Dst in the UI or only Kp and F10.7 (CC BY) |
| 5 | F10.7 terms at NRCan | AB | Read the site terms or use the GFZ copy |
| 6 | IRI and IRI-Plas licences and Python wrapper choice | AB | Read the packages' LICENSE files |
| 7 | One sample file per core source | AB | GIMs (GSSC), Kp/F10.7 and Dst done 2026-12-15 (log below); CDDIS needs Earthdata credentials and MAPGPS the Madrigal identity: run `IONOLANDER_NETWORK_TESTS=1 pytest -m network` with them set |

## Sample download log

Downloaded on 2026-12-15 (UTC) with the production downloaders into a temporary raw archive; the same downloads are
repeatable with `IONOLANDER_NETWORK_TESTS=1 pytest -m network` (`backend/tests/test_network.py`, issue #18). No
downloaded file is committed.

| Source | Date downloaded | File | Size | Surprises |
| --- | --- | --- | --- | --- |
| IGS GIM final, 2024 (ESA GSSC mirror) | 2026-12-15 | `gnss/products/ionex/2024/131/IGS0OPSFIN_20241310000_01D_02H_GIM.INX.gz` | 188 KiB | Same long name as on CDDIS; 13 maps (00-24 UT every 2 h), 71 x 73 grid; anonymous FTP, no account |
| IGS GIM final, 2015 (ESA GSSC mirror) | 2026-12-15 | `gnss/products/ionex/2015/076/igsg0760.15i.Z` | 192 KiB | Legacy short name, Unix `compress`; now read by `compression.decompress_lzw` (see below) |
| CODE GIM final, 2024 | 2026-12-15 | `COD0OPSFIN_20241310000_01D_01H_GIM.INX.gz` | 358 KiB | Hourly maps (`01H`), not 2 h like IGS; the pipeline resamples in time anyway |
| UPC GIM final, 2024 | 2026-12-15 | `UPC0OPSFIN_20241310000_01D_02H_GIM.INX.gz` | 119 KiB | none |
| IGS GIM via CDDIS | not run | | | Needs Earthdata credentials; the downloader falls back to the GSSC mirror |
| MAPGPS | not run | | | Needs the Madrigal identity (`MADRIGAL_USER_FULLNAME`, `_EMAIL`, `_AFFILIATION`); the reader is checked only against a synthetic file with the documented layout |
| IMPC | not run | | | The archive page returned HTTP 404 on 2026-12-15; access needs registration, so files are imported by hand (`ionolander import --source dlr-impc`) |
| Kp, ap, F10.7 (GFZ) | 2026-12-15 | `https://kp.gfz.de/app/json/?start=...&end=...&index=Kp` (`index=Kp`, `ap`, `Fobs`; one JSON per index and month) | 1-9 KiB | The JSON API is simpler than the text file and has no sunspot column, so no CC BY-NC data is fetched |
| Dst (Kyoto) | 2026-12-15 | `dst_provisional/202405/dst2405.for.request`, `dst_final/201503/dst1503.for.request` | 4 KiB | 2024-05 is provisional, 2015-03 final: the directory differs by status, so the downloader tries final, then provisional, then real-time. Not redistributable: tests use synthetic Dst only |
| IRI | not used | | | Replaced by the documented empirical parameterisation in the compute kernels (hmF2, H); IRI remains an option, see [architecture.md](architecture.md) |

## Follow-up issues to open

- ~~Legacy IGS GIM names before late 2022~~ **resolved 2026-12-16**: the ESA GSSC downloader builds the legacy short
  names (e.g. `igsg0760.15i.Z` for 2015-03-17) and `compression.py` reads Unix `compress` streams, so both 2015
  events in `data/events.yaml` now process from real IGS maps (`storm-2015-03__observed__2.5x5`, 192 epochs;
  `quiet-2015-03__observed__2.5x5`, 96 epochs). The CDDIS downloader still builds only long names; the 2015 files come
  from the mirror.
- Madrigal access fallback (D6 already raises `AccessBlockedError`): confirm one real download works.
- Madrigal day queries overlap: asking for 2024-05-10 also returned the 09may24 experiment, which ends at
  2024-05-10 00:00 UT. `MadrigalWebClient.list_vtec_files` collects files from every returned experiment, so check
  that a day's download does not also pull the previous day's file (D6).
- IMPC historical access (D7 blocker until item 3 is answered); check the IMPC reader against a real file.
- Licence review for redistribution of processed data before any public deployment.

## Sources (pages read 2026-11-29)

- GFZ Kp: <https://kp.gfz.de/en/about-kp>, <https://isdc.gfz.de/kp-index>
- WDC Kyoto: <https://wdc.kugi.kyoto-u.ac.jp/wdc/Sec3.html>, <https://wdc.kugi.kyoto-u.ac.jp/dst_final/index.html>, <https://wdc.kugi.kyoto-u.ac.jp/dst_realtime/index.html>, <https://wdc.kugi.kyoto-u.ac.jp/dstdir>
- IGS Ionosphere WG: <https://igs.org/wg/ionosphere/>; CDDIS: <https://www.earthdata.nasa.gov/data/space-geodesy-techniques/gnss/atmospheric-products>
- DLR IMPC: <https://impc.dlr.de/index.php?id=15>, <https://impc.dlr.de/faq>, <https://impc.dlr.de/products/ionospheric-perturbations/electron-density>
- MIT Haystack: <https://indico.ictp.it/event/9831/session/48/contribution/183/material/slides/2.pdf>, <https://www.haystack.mit.edu/the-millstone-hill-geospace-facility>
- F10.7: <https://spaceweather.gc.ca/solarflux/sx-5-en.php>; IRI: <https://irimodel.org/>, <https://ccmc.gsfc.nasa.gov/models/IRI~2020>
