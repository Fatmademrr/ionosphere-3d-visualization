# Event catalogue (issue #10, B4)

| | |
|---|---|
| Catalogue | [`data/events.yaml`](../data/events.yaml) (machine-readable; read by `ionolander.events`) |
| Status | Selected 2026-12-15; coverage checked against archive listings (no files downloaded yet) |
| Used by | `ionolander ingest --event <id>`, `ionolander build-dataset --event <id>`, `ionolander events` |

Term 1 works with archived events (proposal, Methodology S1). This document records which events were chosen, why, and what is known about their data coverage.

## 1. Selected events

Two quiet/storm pairs. Each storm is paired with a quiet day in the same season and at similar solar flux, so that differences between the two are mainly due to the storm.

| Id | Type | Dates (UTC) | Kp max | Ap | Dst min (nT) | F10.7 (sfu) | GFZ rank | Pair |
|---|---|---|---|---|---|---|---|---|
| `quiet-2015-03` | quiet | 2015-03-10 | 2− | 4 | −8 | 120.9 | Q1 | `storm-2015-03` |
| `storm-2015-03` | storm | 2015-03-17 | 8− | 108 | −234 | 114.3 | D1 | `quiet-2015-03` |
| | | 2015-03-18 | 6o | 47 | −200 | 114.8 | D2 | |
| `quiet-2024-05` | quiet | 2024-05-09 | 2+ | 5 | +13 | 233.2 | Q3 | `storm-2024-05` |
| `storm-2024-05` | storm | 2024-05-10 | 9− | 105 | −339 | 223.4 | D2 | `quiet-2024-05` |
| | | 2024-05-11 | 9o | 271 | −406 | 213.7 | D1 | |

Kp max is the largest 3-hourly Kp of the day. GFZ rank is the day's place among GFZ's ten international quietest (Q1–Q10) or five most disturbed (D1–D5) days of the month. Dst is **final** for 2015 and **provisional** for 2024; provisional values can still change.

List the catalogue from the command line:

```bash
ionolander events
```

## 2. Selection criteria

### Storms

1. Named in the proposal as well-documented storms (17 March 2015, 10–11 May 2024).
2. Severe or extreme: Kp ≥ 8− and Dst < −200 nT.
3. Inside the archive period of IGS GIM (1998–) and MAPGPS (2000–).
4. The event covers the days with the strongest activity: both storms span the month's two most disturbed days (D1 and D2).

### Quiet days

A candidate must meet all of these:

| Criterion | Reason |
|---|---|
| Among GFZ's ten international quietest days (Q1–Q10) of the month | Standard, reproducible definition of "quiet" |
| Within the 15 days **before** the storm | Same season; avoids the storm's recovery phase, which can last several days |
| Daily Kp max ≤ 2+, Ap ≤ 6, Dst min ≥ −20 nT | Geomagnetically quiet over the whole day, not only on average |
| F10.7 within ±10 % of the storm days' mean | Similar solar EUV input, so the background ionosphere is comparable |

Among the candidates that pass, the one with the best GFZ rank is chosen.

### Candidates considered

**March 2015** (storm-day mean F10.7 = 114.6 sfu)

| Date | GFZ rank | Kp max | Ap | Dst min | F10.7 (Δ) | Result |
|---|---|---|---|---|---|---|
| **2015-03-10** | **Q1** | 2− | 4 | −8 | 120.9 (+5.5 %) | **Chosen** |
| 2015-03-14 | Q4 | 2+ | 5 | −15 | 115.6 (+0.9 %) | Passes; alternative (3 days before the storm) |
| 2015-03-05 | Q3 | 2+ | 5 | −19 | 140.2 (+22 %) | F10.7 too high |
| 2015-03-09 | Q5 | 3+ | 5 | −23 | 122.9 | Kp and Dst too high |
| 2015-03-13 | Q7 | 3+ | 6 | −20 | 119.4 | Kp too high |
| 2015-03-12 | Q10 | 3+ | 8 | −24 | 126.7 | Kp, Ap and Dst too high |

**May 2024** (storm-day mean F10.7 = 218.6 sfu)

| Date | GFZ rank | Kp max | Ap | Dst min | F10.7 (Δ) | Result |
|---|---|---|---|---|---|---|
| **2024-05-09** | **Q3** | 2+ | 5 | +13 | 233.2 (+6.7 %) | **Chosen** |
| 2024-05-08 | Q6 | 2o | 5 | +3 | 227.1 (+3.9 %) | Passes; alternative |
| 2024-05-04 | Q4 | 3o | 5 | −18 | 166.6 (−24 %) | Kp too high, F10.7 too low |
| 2024-05-07 | Q9 | 3− | 6 | −15 | 203.6 (−6.8 %) | Kp too high |
| 2024-04-25 | Q1 (April) | 1− | 2 | −7 | 166.7 (−24 %) | F10.7 too low |
| 2024-04-29 | Q9 (April) | 3− | 6 | −10 | 137.6 (−37 %) | Kp too high, F10.7 too low |

### Reserve storm (not in the catalogue)

**10–11 October 2024** (Kp 9− and 8+, Ap 97 and 116, Dst −303 and −333 nT provisional, GFZ D2 and D1). Kept as a reserve in case a second storm with long-name IGS files is needed while the 2015 gap (below) is open. It is not catalogued because:

- no quiet day in the 15 days before it meets the F10.7 criterion (the closest, 1 October, Q4, is +14 %), and
- only the **rapid** IGS GIM was found for these days on the ESA GSSC mirror; the final solution was not.

## 3. Data coverage

Checked on 2026-12-15 against archive listings. "Ingestible" means the current adapters can download and read the files.

| Event | IGS GIM | MAPGPS (Madrigal) | DLR IMPC |
|---|---|---|---|
| `quiet-2015-03` | Available (final); **not ingestible** | Available (final); ingestible | Unknown |
| `storm-2015-03` | Available (final); **not ingestible** | Available (final); ingestible | Unknown |
| `quiet-2024-05` | Available (final and rapid); ingestible | Available (final); ingestible | Unknown |
| `storm-2024-05` | Available (final and rapid); ingestible | Available (final); ingestible | Unknown |

**Result:** the May 2024 pair is fully covered by two ingestible products (IGS GIM and MAPGPS), which meets the
acceptance criterion of #10. The March 2015 pair is covered by both products in the archives, but only MAPGPS can be
ingested today (gap 1 below). File names per day are in `data/events.yaml`.

How it was checked:

- **IGS GIM:** directory listings of the ESA GSSC IGS archive (`ftp://gssc.esa.int/gnss/products/ionex/<YYYY>/<DDD>/`), which uses the same layout and file names as CDDIS. CDDIS itself was not listed because no NASA Earthdata credentials were available; the first real `ionolander ingest` run should confirm it.
- **MAPGPS:** the Madrigal web services (`getExperimentsService.py`, `getExperimentFilesService.py`) for instrument 8000; listing needs no user identity. Every event day has exactly one default (category 1) `gps*.hdf5` file with status *final* and kindat 3500 (TEC binned 1° × 1° × 5 min); this is the file the MAPGPS adapter selects. The service was slow (about 100 s per query, with time-outs under parallel requests), so query it one day at a time.
- **Kp, Ap, F10.7, Q/D days:** GFZ Kp web service and the yearly Q/D-day files. **Dst:** WDC Kyoto monthly pages (final for 2015, provisional for 2024).

## 4. Known gaps and caveats

1. **2015 IGS GIMs use legacy file names.** Before the IGS long-name convention (late 2022), the final GIMs are named `igsg<DDD>0.<YY>i.Z` and compressed with Unix `compress` (`.Z`). The CDDIS adapter only builds long names (`IGS0OPSFIN_…_GIM.INX.gz`) and `compression.py` rejects `.Z`. Until that is added, `ionolander ingest --source igs-gim --event storm-2015-03` fails, and the 2015 pair can only be ingested from MAPGPS. Follow-up issue needed (D3).
2. **DLR IMPC** historical access for 2015 and 2024 is unknown (`docs/data-sources.md`, item 3). Until it is answered, MAPGPS is the second product for both pairs.
3. **Solar flares on the quiet days.** The quiet days are geomagnetically quiet, not free of solar activity: an M5.1 flare on 10 March 2015 and X2.2, X1.1 and several M-class flares on 9 May 2024 (NOAA SWPC event reports). Flares raise dayside TEC for minutes to about an hour. If this matters for an analysis, use the alternative quiet day or average several Q-days.
4. **A single quiet day is a simple baseline.** Ionospheric studies often use the mean of the month's five quietest days. This can be added later as a derived baseline without changing the catalogue.
5. **Dst for 2024 is provisional** and may be revised. Dst from WDC Kyoto is for non-commercial use; only daily minima are quoted here, with attribution.
6. **Recovery phase of May 2024.** 12–13 May (GFZ D3 and D5) are not included; extend `end` if the recovery is needed. This doubles the data volume of the event.

## 5. Sources and attribution

- Kp, Ap, F10.7 and international Q/D days: GFZ German Research Centre for Geosciences, CC BY 4.0. Matzka, J., Bronkalla, O., Tornow, K., Elger, K. and Stolle, C. (2021): Geomagnetic Kp index. V. 1.0. GFZ Data Services, <https://doi.org/10.5880/Kp.0001>. F10.7 originates from NRCan/DRAO Penticton.
- Dst: World Data Center for Geomagnetism, Kyoto, <https://doi.org/10.17593/14515-74000>.
- Solar flares: NOAA SWPC solar event reports, archived by NOAA NCEI.
- IGS GIM listings: ESA GSSC; IGS Ionosphere Working Group products.
- MAPGPS: MIT Haystack Observatory, Madrigal database.
