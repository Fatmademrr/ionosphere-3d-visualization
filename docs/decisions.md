# Decision log (issue #11)

One line per decision that changes scope or design. Larger decisions get an ADR in
[decisions/](decisions/) and a line here that links it. Add new entries at the top.

**Status values:** *accepted* (confirmed by the team or the supervisor, with the meeting note
linked), *proposed* (taken while implementing, still to be confirmed at the next supervisor
meeting), *superseded* (replaced; link the newer entry).

The entries dated 2026-12-15/16 were taken while building the full system on branch
`feature/gpu-full-system` and are all *proposed*: confirm or change each at the next meeting and
fill in the owner and the meeting link.

| Date | Decision | Reason | Alternatives | Status | Owner | Record |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-12-16 | Draw the 3D volume at half resolution and composite it over the full-resolution scene | Full-resolution ray marching ran at 28.5 FPS at 1920x1080 on the M2; half resolution reaches the 60 FPS display cap | Fewer ray-march steps (visible banding); lower texture resolution | proposed | | [client-technology.md](decisions/client-technology.md) |
| 2026-12-16 | Store products as Zarr v3 with a SQLite catalogue | One epoch is one chunk read; no database server needed | NetCDF-4 per event, PostgreSQL, JSON index | proposed | | [ADR-0002](decisions/ADR-0002-storage-and-catalogue.md) |
| 2026-12-16 | Write GPU kernels once in portable C for CUDA (CuPy) and Metal (MLX), with a NumPy reference as fallback and ground truth | CUDA alone cannot run on the team's Apple-silicon machine or in CI | CUDA only, array-library code, OpenCL | proposed | | [ADR-0003](decisions/ADR-0003-gpu-compute.md) |
| 2026-12-16 | Background profile (hmF2, H) from a simple documented empirical parameterisation instead of IRI | No licence review or Fortran build needed; the volume's column integral is fixed by the observed VTEC anyway | IRI-2020 through a Python wrapper; IRI-Plas | proposed | | [architecture.md](architecture.md#4-processing-pipeline) |
| 2026-12-16 | Label the 3D density, hmF2, NmF2 and foF2 as a model-based estimate in the UI and in exports | The vertical shape is a scaled Chapman profile, not a reconstruction (US-5) | No label; label only in the documentation | proposed | | [requirements.md](requirements/requirements.md) |
| 2026-12-15 | Use the ESA GSSC mirror for analysis-centre GIMs and as fallback for IGS, including legacy `.Z` files | Anonymous access; it has the 2015 files under legacy names that CDDIS long names do not cover | CDDIS only (needs Earthdata login, no 2015 long names) | proposed | | [data-sources.md](data-sources.md) |
| 2026-12-15 | Use synthetic Dst in tests and fixtures only; do not commit or serve downloaded Dst | WDC Kyoto data is non-commercial and redistribution is "in general not allowed" | Show Dst only from a live download; drop Dst | proposed | | [data-sources.md](data-sources.md) |
| 2026-12-15 | Event catalogue: two storms (2015-03, 2024-05), each paired with a quiet day | Storms named in the proposal, severe (Kp ≥ 8−, Dst < −200 nT); quiet days from GFZ's Q1-Q10 days before the storm with similar F10.7 | Other candidates in [events.md](events.md#candidates-considered) | proposed | | [events.md](events.md) |
| 2026-11-29 | Client rendering technology: Three.js, CesiumJS as fallback (provisional) | Weighted comparison matrix; full control of the volume shader | CesiumJS, Unity WebGL | proposed (provisional ADR) | | [ADR-0001](decisions/ADR-0001-client-technology.md) |
