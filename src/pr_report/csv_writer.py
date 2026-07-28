from __future__ import annotations

import csv
from datetime import date, datetime
from pathlib import Path

from pr_report.github_client import PullRequest

HEADER = [
    "PR Title",
    "repository",
    "authors",
    "pr open date",
    "pr merge date",
    "pr elapsed days",
    "amount of comments",
    "approved-to-merged days",
    "PR link",
]


def _row(pr: PullRequest, *, open_only: bool, run_date: date) -> list[str]:
    if open_only:
        # Open PRs have no merge date: blank the merge columns and measure
        # elapsed time from creation to the run date instead.
        elapsed = (run_date - pr.created_at.date()).days
        merge_date = ""
        approved_to_merged = ""
    else:
        assert pr.merged_at is not None  # always set in merged mode
        elapsed = (pr.merged_at.date() - pr.created_at.date()).days
        merge_date = pr.merged_at.date().isoformat()
        if pr.first_reviewed_at is not None:
            approved_to_merged = str((pr.merged_at.date() - pr.first_reviewed_at.date()).days)
        else:
            # No review of any kind was ever submitted: fall back to full elapsed time.
            approved_to_merged = str(elapsed)
    return [
        pr.title,
        pr.repository,
        pr.author,
        pr.created_at.date().isoformat(),
        merge_date,
        str(elapsed),
        str(pr.comments + pr.review_comments),
        approved_to_merged,
        pr.url,
    ]


def write_csv(
    prs: list[PullRequest],
    *,
    output_dir: Path,
    start: date | None = None,
    end: date | None = None,
    open_only: bool = False,
    run_date: date | None = None,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    run_date = run_date or date.today()
    if open_only:
        path = output_dir / f"open_prs_{run_date.isoformat()}_{stamp}.csv"
    else:
        assert start is not None and end is not None  # required in merged mode
        path = output_dir / f"prs_{start.isoformat()}_to_{end.isoformat()}_{stamp}.csv"
    with path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(HEADER)
        for pr in prs:
            writer.writerow(_row(pr, open_only=open_only, run_date=run_date))
    return path
