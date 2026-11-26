# Contributing to IONOLANDER

Thanks for contributing! This guide describes how we name branches, write commit messages and review code.

## Workflow overview

1. Pick (or create) a GitHub issue and assign yourself.
2. Create a branch from an up-to-date `main`.
3. Commit your work in small, well-described commits.
4. Open a pull request that closes the issue.
5. Another team member reviews and approves it.
6. Merge once CI is green.

Direct pushes to `main` are not allowed. Every change goes through a pull request.

## Branch naming

Format: `<type>/<issue-no>-short-name`

```
feature/12-ionex-parser
fix/31-epoch-timezone-bug
docs/7-use-cases
chore/4-ci-caching
```

Rules:

- Use lowercase letters, digits and hyphens only.
- Always include the issue number.
- Keep the short name under about five words.
- Common types: `feature`, `fix`, `docs`, `test`, `chore`, `refactor`.

## Commit messages

We follow [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <summary> (#<issue-no>)
```

Example:

```
feat(ingest): parse IONEX TEC maps (#12)
```

Rules:

- Use the imperative mood ("add", "fix", not "added", "fixes").
- Keep the summary under 72 characters, without a trailing period.
- Add a body when the reason for the change is not obvious.
- One logical change per commit.

Types: `feat`, `fix`, `docs`, `test`, `refactor`, `chore`, `ci`, `perf`.

Scopes (match the repository areas): `infra`, `ingest`, `processing`, `api`, `frontend`, `docs`.

## Pull requests

- Use the pull request template (`.github/pull_request_template.md`).
- Link the issue in the description with `Closes #12`.
- Keep pull requests small and focused. Split large work (`size:L`) where possible.
- Include test evidence, and screenshots for UI changes.
- Mark the pull request as a draft while it is not ready for review.
- Use the shared labels and the milestone (iteration) of the linked issue.

## Review rules

- Every change is reviewed by another team member through a pull request. You cannot approve your own pull request.
- At least **1 approving review** and **passing CI** are required to merge.
- Reviewers should respond within 2 working days.
- Reviewers check correctness, tests, readability and documentation. Be kind and specific in comments.
- The author resolves comments and re-requests review after changes.
- Prefer squash merge to keep the history of `main` clean.

## Definition of Done

A pull request is done when all of the following are true:

- [ ] Code is written and works as described in the issue
- [ ] Tests are added or updated
- [ ] Documentation is updated if needed
- [ ] CI is green (lint, format, tests, build)
- [ ] Another member approved the pull request
- [ ] The acceptance criteria in the issue are met

## AI-assisted code

AI tools may be used, but:

- Every AI-assisted change goes through a pull request and is reviewed like any other.
- Make sure it is covered by tests.
- Scientific calculations must be verified independently, for example against a reference dataset or a known implementation.
- You are responsible for understanding and explaining the code you submit.

## Data and secrets

- Never commit large data files. `data/` is git-ignored, except `data/fixtures/` (small test samples) and `data/events.yaml`.
- Never commit credentials. Use `.env` locally and keep `.env.example` with placeholders only.

## Questions

Open a GitHub issue or ask in the team chat.
