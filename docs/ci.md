# Continuous integration

Two GitHub Actions workflows run on every pull request and on pushes to `main`.

| Workflow | File | Steps |
| --- | --- | --- |
| Backend CI | `.github/workflows/backend.yml` | `pip install -e ".[dev]"`, `ruff check`, `ruff format --check`, `pytest --cov` on Python 3.11 and 3.12 |
| Frontend CI | `.github/workflows/frontend.yml` | `npm ci`, lint, Prettier check, type-check, Vitest, build (Node 22) |

pip and npm downloads are cached. Concurrent runs for the same branch are cancelled.

## Assumptions about other issues

- **A2 (backend project):** `backend/pyproject.toml` defines a `dev` extra that includes `ruff`, `pytest` and `pytest-cov`,
  and its `requires-python` matches the matrix in `backend.yml`. Until the file exists the backend job passes without
  running anything; remove the "Detect backend project" step and the `if:` conditions once A2 is merged.
- **A3 (frontend project):** scripts `lint`, `format:check`, `typecheck`, `test` and `build` exist in `frontend/package.json`
  and `frontend/package-lock.json` is committed.

## Making the checks required (do once, needs repo admin)

Settings > Branches > branch protection rule for `main` > **Require status checks to pass before merging**, then select:

- `lint + test (Python 3.11)`
- `lint + test (Python 3.12)`
- `lint + type-check + test + build`

Run each workflow once first; GitHub lists a check only after it has run. Branch protection itself is issue A5.
Do not add path filters to the workflows: a required check that is skipped by a filter stays "pending" and blocks the merge.

## README badges

Paste into the README (replace nothing; the repository path is already filled in):

```markdown
[![Backend CI](https://github.com/Fatmademrr/Ionosphere_3d_visualization/actions/workflows/backend.yml/badge.svg)](https://github.com/Fatmademrr/Ionosphere_3d_visualization/actions/workflows/backend.yml)
[![Frontend CI](https://github.com/Fatmademrr/Ionosphere_3d_visualization/actions/workflows/frontend.yml/badge.svg)](https://github.com/Fatmademrr/Ionosphere_3d_visualization/actions/workflows/frontend.yml)
```

The README is created in A1; add the badges there when it exists.
