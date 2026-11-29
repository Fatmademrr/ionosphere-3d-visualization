# Data ingestion (S3)

## Raw archive and CLI (issue D2)

Raw files are stored unmodified under `data/raw/` (git-ignored; override the parent with `IONOLANDER_DATA_DIR`):

```
data/raw/<source>/<product>/<year>/<doy>/<filename>
data/raw/manifest.jsonl
```

`manifest.jsonl` has one JSON line per file: source, product, covered date, filename, relative path, SHA-256,
size, retrieval time (UTC), source URL and free-form `extra` metadata. Files are made read-only.
Storing identical content again does nothing; different content under the same name raises
`ChecksumMismatch` (raw data is never overwritten).

```bash
python -m ionolander ingest --source igs-gim --event storm-2015-03     # whole event
python -m ionolander ingest --source igs-gim --date 2015-03-17 --product rapid
python -m ionolander verify-archive                                    # re-hash everything
```

Exit codes: 0 success, 1 some days failed or the archive is damaged, 2 bad arguments (unknown source or event).
Failures and missing files are logged per day; the remaining days are still processed.
Once `pyproject.toml` (A2) defines `[project.scripts] ionolander = "ionolander.cli:main"`, the same commands
work as `ionolander ingest ...`.

### Adding a source

A downloader implements `Downloader.download(day, archive, product=None)`, checks `archive.find(...)`
first (idempotence), and registers itself with `register_source("name", Factory)` in a module listed in
`registry.BUILTIN_SOURCE_MODULES`.

### Integration points with other issues

- **D1:** `ingest/adapter.py` is a placeholder for the adapter interface and provenance schema.
- **B4:** `events.py` is a placeholder catalogue; the CLI only needs `get_event(id).dates()`.
