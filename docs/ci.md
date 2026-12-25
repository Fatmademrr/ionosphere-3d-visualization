# Continuous integration

Three GitHub Actions workflows run on every pull request and on pushes to `main`.

| Workflow | File | Steps |
| --- | --- | --- |
| Backend CI | `.github/workflows/backend.yml` | `pip install -e ".[dev]"`, `ruff check`, `ruff format --check`, `mypy`, `pytest --cov` on Python 3.12 and 3.13 |
| Frontend CI | `.github/workflows/frontend.yml` | `npm ci`, lint, Prettier check, type-check, Vitest, build (Node 22) |
| Benchmark tools CI | `.github/workflows/bench-tools.yml` | `node --test` for the browser harness, `pytest tools/bench/tests` for the scoring and build-size scripts |

CI has no GPU: the kernels run on the NumPy reference there, and tests marked `gpu` (CUDA) or `metal` are skipped.
Run them on a machine with the GPU (`make test-gpu`, `make test-metal` in `backend/`). Tests marked `network` are
skipped unless `IONOLANDER_NETWORK_TESTS=1`.

pip and npm downloads are cached. Concurrent runs for the same branch are cancelled.

## Assumptions

- `backend/pyproject.toml` defines a `dev` extra with `ruff`, `mypy`, `pytest` and `pytest-cov`, and its
  `requires-python` matches the matrix in `backend.yml`.
- `frontend/package.json` has the scripts `lint`, `format:check`, `typecheck`, `test` and `build`, and
  `frontend/package-lock.json` is committed.

## Making the checks required (do once, needs repo admin)

Settings > Branches > branch protection rule for `main` > **Require status checks to pass before merging**, then select:

- `lint + test (Python 3.12)`
- `lint + test (Python 3.13)`
- `lint + type-check + test + build`
- `benchmark tools`

Run each workflow once first; GitHub lists a check only after it has run. Branch protection itself is issue A5.
Do not add path filters to the workflows: a required check that is skipped by a filter stays "pending" and blocks the merge.

## README badges

Used in the README:

```markdown
[![Backend CI](https://github.com/Fatmademrr/ionosphere-3d-visualization/actions/workflows/backend.yml/badge.svg)](https://github.com/Fatmademrr/ionosphere-3d-visualization/actions/workflows/backend.yml)
[![Frontend CI](https://github.com/Fatmademrr/ionosphere-3d-visualization/actions/workflows/frontend.yml/badge.svg)](https://github.com/Fatmademrr/ionosphere-3d-visualization/actions/workflows/frontend.yml)
```

The badges are in the README.
