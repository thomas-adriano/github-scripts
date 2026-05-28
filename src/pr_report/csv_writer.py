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
]


def _row(pr: PullRequest) -> list[str]:
    elapsed = (pr.merged_at.date() - pr.created_at.date()).days
    return [
        pr.title,
        pr.repository,
        pr.author,
        pr.created_at.date().isoformat(),
        pr.merged_at.date().isoformat(),
        str(elapsed),
        str(pr.comments + pr.review_comments),
    ]


def write_csv(
    prs: list[PullRequest],
    *,
    output_dir: Path,
    start: date,
    end: date,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    path = output_dir / f"prs_{start.isoformat()}_to_{end.isoformat()}_{stamp}.csv"
    with path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(HEADER)
        for pr in prs:
            writer.writerow(_row(pr))
    return path
