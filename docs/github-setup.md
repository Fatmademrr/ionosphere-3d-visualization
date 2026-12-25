# GitHub repository setup (issue #5)

What is in the repository and what has to be set on GitHub by a repository admin. Settings cannot be
changed from a pull request, so the second part is a checklist.

## In the repository

| Item | File |
| --- | --- |
| Pull request template (summary, `Closes #n`, test evidence, screenshots, checklist) | `.github/pull_request_template.md` |
| Issue templates: feature, task / research, bug | `.github/ISSUE_TEMPLATE/` |
| CI workflows (backend, frontend, benchmark tools) | `.github/workflows/`, described in [ci.md](ci.md) |

## On GitHub (admin, once)

State checked on 2026-12-16 with read-only `gh` calls:

| Task from #5 | State | Next step |
| --- | --- | --- |
| Labels | **Exist**: `type:*` (feature, task, research, test, docs, bug), `area:*` (infra, ingestion, processing, api, frontend, docs), `step:S1`-`S7`, `priority:*`, `blocked`, `needs-review` | Add `step:S8`-`S12` if issues for those steps are opened |
| Milestones | **Exist**: Iteration 1-2, Iteration 3, Iteration 4, Iteration 5 | Add later iterations as they are planned |
| Protect `main` | **Not possible on the current plan**: GitHub answers "Upgrade to GitHub Pro or make this repository public" for branch protection and rulesets on a private repository | See below |
| Project board | Not checked (the local `gh` token has no `read:project` scope) | See below |

### Protecting `main`

Branch protection and rulesets for private repositories need GitHub Pro, Team or Enterprise. Options:

1. **GitHub Pro through the GitHub Student Developer Pack** (free for students with a university
   e-mail): the repository owner applies at <https://education.github.com/pack>; protection then
   works on the private repository.
2. **Make the repository public**, if the supervisor agrees and no restricted data or credentials
   are in its history.
3. **Until then, a team rule**: nobody pushes to `main`; every change goes through a pull request
   with one approving review from another member and green CI. Record it in `CONTRIBUTING.md` and
   check it in the iteration review.

When protection is available: Settings > Branches > Add branch protection rule (or Rules >
Rulesets) for `main`:

- Require a pull request before merging, with **1 approval**; dismiss stale approvals when new
  commits are pushed.
- Require status checks to pass: `lint + test (Python 3.12)`, `lint + test (Python 3.13)`,
  `lint + type-check + test + build`, `benchmark tools` (each workflow must have run once to be
  listed).
- Require branches to be up to date before merging.
- Do not allow bypassing the above settings; block force pushes and deletions.

### Project board

GitHub > Projects > New project > Board, then:

1. Columns (Status field): **Backlog**, **In progress**, **In review**, **Done**.
2. Settings > Workflows: turn on "Item added to project" → Backlog, "Pull request opened" → In
   review, "Item closed" and "Pull request merged" → Done.
3. Add the open issues (`#1`-`#30`) to the project; link the project from the repository's
   Projects tab.

The `gh` commands need the `project` scope: `gh auth refresh -s project`.
