# data/

Local data directory. Git ignores everything here except:

- `fixtures/`: small sample files for tests (keep each file well under 1 MB; the pre-commit hook rejects larger files)
- `events.yaml`: the event catalogue
- this README and `.gitignore`

`raw/` holds the immutable raw archive and its `manifest.jsonl`; `processed/` will hold unified datasets. See
`docs/ingestion.md`.
