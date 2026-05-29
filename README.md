# github-scripts

A small CLI that exports merged GitHub pull requests in a given date range to a CSV file.
Filter by author(s) and scope the search to specific orgs and/or repos.

## Requirements

- Python 3.14
- [uv](https://docs.astral.sh/uv/)
- A GitHub personal access token with:
  - `repo` scope if you want to include private repositories, or
  - `public_repo` scope for public-only

## Setup

```sh
cd ~/git/github-scripts
uv sync
cp .env.example .env
# then edit .env and set GITHUB_TOKEN (and any other defaults you want)
```

## Configuration (`.env`)

CLI flags override anything set in `.env`. `end-date` defaults to today if not provided.

| Variable       | Type            | Required | Example                                   | Notes |
|----------------|-----------------|----------|-------------------------------------------|-------|
| `GITHUB_TOKEN` | string          | yes      | `ghp_xxx...`                              | Personal access token |
| `START_DATE`   | `YYYY-MM-DD`    | yes\*    | `2026-01-01`                              | \*Required at runtime; may come from CLI |
| `END_DATE`     | `YYYY-MM-DD`    | no       | `2026-03-31`                              | Defaults to today |
| `AUTHORS`    | comma-separated | no       | `alice,bob`                               | Filter PR authors; empty = all authors |
| `ORGS`         | comma-separated | no       | `org1,org2`                   | Scope search to these orgs |
| `REPOS`        | comma-separated | no       | `org1/alpha,org2/beta`     | Scope search to these repos (owner/name) |
| `OUTPUT_DIR`   | path            | no       | `./output`                                | Directory for CSV output (created if missing) |

At least one of `ORGS` / `REPOS` (or their CLI equivalents) must be provided — the GitHub Search API requires a scope.

## CLI usage

```
usage: pr-report [-h] [--authors LOGIN] [--start-date START_DATE]
                 [--end-date END_DATE] [--org ORG] [--repo OWNER/NAME]
                 [--output-dir OUTPUT_DIR]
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
```

## Output

Files are written to `OUTPUT_DIR` with the pattern:

```
prs_<start>_to_<end>_<YYYYMMDDTHHMMSS>.csv
```

Columns:

| Column               | Source |
|----------------------|--------|
| `PR Title`           | PR title |
| `repository`         | Repo the PR was merged into (`owner/name`) |
| `authors`            | PR author login |
| `pr open date`       | PR creation date (UTC, `YYYY-MM-DD`) |
| `pr merge date`      | PR merge date (UTC, `YYYY-MM-DD`) |
| `pr elapsed days`    | Calendar days between open and merge |
| `amount of comments` | Issue comments + review comments |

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
