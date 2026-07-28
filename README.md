# github-scripts

A small CLI that exports merged GitHub pull requests to a CSV file. `START_DATE` bounds
the PR's creation ("open") date and `END_DATE` bounds its merge date — only PRs opened
on or after `START_DATE` **and** merged on or before `END_DATE` are included.
Filter by author(s) and scope the search to specific orgs and/or repos.

## Requirements

- Python 3.14
- [uv](https://docs.astral.sh/uv/)
- A GitHub personal access token with:
  - `repo` scope if you want to include private repositories, or
  - `public_repo` scope for public-only

## Setup

```sh
cd github-scripts
uv sync
cp .env.example .env
# then edit .env and set GITHUB_TOKEN (and any other defaults you want)
```

## Configuration (`.env`)

CLI flags override anything set in `.env`. `end-date` defaults to today if not provided.

| Variable       | Type            | Required | Example                                   | Notes |
|----------------|-----------------|----------|-------------------------------------------|-------|
| `GITHUB_TOKEN` | string          | yes      | `ghp_xxx...`                              | Personal access token |
| `START_DATE`   | `YYYY-MM-DD`    | yes\*    | `2026-01-01`                              | Inclusive lower bound on PR creation date; \*required at runtime, may come from CLI |
| `END_DATE`     | `YYYY-MM-DD`    | no       | `2026-03-31`                              | Inclusive upper bound on PR merge date; defaults to today |
| `AUTHORS`    | comma-separated | no       | `alice,bob`                               | Filter PR authors; empty = all authors |
| `ORGS`         | comma-separated | no       | `org1,org2`                   | Scope search to these orgs |
| `REPOS`        | comma-separated | no       | `org1/alpha,org2/beta`     | Scope search to these repos (owner/name) |
| `OUTPUT_DIR`   | path            | no       | `./output`                                | Directory for CSV output (created if missing) |

At least one of `ORGS` / `REPOS` (or their CLI equivalents) must be provided — the GitHub Search API requires a scope.

## CLI usage

```
usage: pr-report [-h] [--authors LOGIN] [--start-date START_DATE]
                 [--end-date END_DATE] [--org ORG] [--repo OWNER/NAME]
                 [--output-dir OUTPUT_DIR] [--open-only] [--not-approved]
```

### Examples

```sh
# All flags from .env; just override the date window:
uv run pr-report --start-date 2026-01-01 --end-date 2026-03-31

# Single user, single org:
uv run pr-report --authors thomas-adriano --org org1 \
  --start-date 2026-05-01

# Multiple users (repeatable), multiple repos:
uv run pr-report \
  --authors alice --authors bob \
  --repo org1/alpha --repo org1/beta \
  --start-date 2026-04-01 --end-date 2026-04-30

# Comma-separated form (equivalent to repeating the flag):
uv run pr-report --authors alice,bob --org org1,org2 \
  --start-date 2026-04-01

# Custom output location:
uv run pr-report --start-date 2026-04-01 --output-dir ~/reports

# Currently-open PRs for an author (date window ignored, no --start-date needed):
uv run pr-report --open-only --authors alice --org org1

# Only open PRs that have no approval yet:
uv run pr-report --open-only --not-approved --authors alice --org org1
```

## Output

Files are written to `OUTPUT_DIR` with the pattern:

```
prs_<start>_to_<end>_<YYYYMMDDTHHMMSS>.csv      # default (merged PRs)
open_prs_<run-date>_<YYYYMMDDTHHMMSS>.csv       # with --open-only
```

Columns:

| Column                    | Source |
|---------------------------|--------|
| `PR Title`                | PR title |
| `repository`              | Repo the PR belongs to (`owner/name`) |
| `authors`                 | PR author login |
| `pr open date`            | PR creation date (UTC, `YYYY-MM-DD`) |
| `pr merge date`           | PR merge date (UTC, `YYYY-MM-DD`); blank with `--open-only` |
| `pr elapsed days`         | Calendar days between open and merge; with `--open-only`, between open and the run date |
| `amount of comments`      | Issue comments + review comments |
| `approved-to-merged days` | Calendar days from first review (any state) to merge, falling back to full elapsed days if never reviewed; blank with `--open-only` |
| `PR link`                 | PR URL |

### `--open-only`

Lists every PR currently open for the scope, ignoring the date window
(`--start-date` / `--end-date` are not required and are ignored if passed).
Because open PRs have no merge date, `pr merge date` and `approved-to-merged days`
are left blank, and `pr elapsed days` is measured from the PR creation date to the
date the command was run.

#### `--not-approved`

Used together with `--open-only`, restricts the report to open PRs that have no
approval yet (any review with state `APPROVED` excludes the PR). Passing
`--not-approved` without `--open-only` is an error.

## Precedence

CLI flags override the same setting in `.env`. List flags (`--authors`, `--org`, `--repo`)
can be repeated or comma-separated, and the two forms are equivalent.

## Development

### Setup

After cloning and running `uv sync`, install the git hooks:

```sh
uv run pre-commit install                          # wires up the pre-commit stage
uv run pre-commit install --hook-type commit-msg   # wires up the commit-msg stage
```

The `commit-msg` hook enforces [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/).
Examples of valid commit messages:

```
feat: add CSV export for closed PRs
fix: handle missing merge date in API response
chore: bump httpx to 0.28
```

### Commands

```sh
uv run pytest -v             # run the test suite
uv run pre-commit run --all-files   # lint (same check as CI)
```
