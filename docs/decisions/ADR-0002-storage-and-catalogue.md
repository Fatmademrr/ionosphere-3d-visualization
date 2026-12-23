# ADR-0002: Product storage and catalogue

- Status: **Proposed** (written with the implementation on 2026-12-16; to be reviewed by the team)
- Date: 2026-12-16
- Deciders: IONOLANDER team

## Context
The pipeline produces, for each event and grid, a time series of 2D maps (VTEC, uncertainty, flags,
profile parameters, every input product) and a 4D electron-density volume (time x 93 altitudes x lat x lon).
On the 2.5x5 grid one storm event is 192 epochs; on the 1x1 grid one epoch of the volume alone is about
6 million voxels. The API must:

- read one epoch of one variable quickly (NFR-3: first volume in under 2 s, NFR-4: a profile in under 0.3 s);
- list the available datasets, their time range, sources and provenance without opening every file;
- keep the provenance of every input file (name, SHA-256, retrieval time, quality flag) for reproducibility.

Everything must run on a laptop without a database server, and the format must be readable outside the project
(Python, and ideally other languages) so results can be checked independently.

## Decision
- **One Zarr v3 store per dataset** (`data/products/<event>__<kind>__<grid>.zarr`), written with xarray, chunked
  1 along time, so one epoch of one variable is one chunk read. The electron density is stored as `ne_q8`
  (uint8, log10 over [8, 13] m^-3, 0 = no data), the same encoding the client uploads as a 3D texture.
  Stores are written under a temporary name and renamed, so a reader never sees a half-written store.
- **One SQLite file** (`data/catalogue.sqlite`) as the index: a `datasets` table (id, event, kind, grid, path,
  time range, epochs, cadence, sources, creation time, device, summary JSON) and an `inputs` table (one row per raw
  file with SHA-256, retrieval time, quality flag and publication delay).
- Raw downloads stay as unmodified files under `data/raw/` with a JSON-lines manifest (see
  [ingestion.md](../ingestion.md)); the product store records the SHA-256 of every input it used.

## Alternatives considered
- **NetCDF-4 / HDF5 files per event.** Standard in the field and already used for the optional unified datasets
  (`build-dataset`). Rejected for products because concurrent reads from the API and partial rewrites are awkward,
  and chunk-per-epoch access needs careful tuning; Zarr gives the same data model with one file per chunk.
- **One file per epoch (raw binary or PNG slices).** Fastest to serve, but loses the self-describing metadata and
  makes provenance and multi-variable reads harder.
- **PostgreSQL / PostGIS or a time-series database.** Powerful queries, but a server to install and run on every
  development machine, for a catalogue of a few dozen rows.
- **A JSON index file.** Simple, but no atomic updates and no queries; SQLite is in the Python standard library.

## Consequences
- Positive: no server to run; one epoch is one chunk read (measured API volume latency 0.05-0.09 s cold, see
  [validation.md](../validation.md)); stores are readable with plain `xarray.open_zarr`; the catalogue can be rebuilt
  by reprocessing.
- Negative: Zarr v3 needs a recent `zarr` package (3.x); many small chunk files on disk; SQLite allows one writer at
  a time (fine for a single pipeline process).
- Neutral: the 8-bit log quantization limits the relative error of a stored density to about 2.3 % (half a step of
  5/255 decades), and the column-integral check (NFR-1) measures 0.2 %.

## Reversal conditions and review
Revisit if the data no longer fits on one machine (move stores to object storage; Zarr supports this unchanged),
if several writers must update the catalogue at once (move to PostgreSQL), or if partners need NetCDF products
(add an export, keep Zarr internally). Review at the Term 1 review R1.
